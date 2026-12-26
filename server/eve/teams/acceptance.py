# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Acceptance of a team job ("Nghiệm thu", v0.0.3 Đợt 4, 4E; F1 and S1-S3 of the Đợt 4
questions, like ma_nguon-mau's team acceptance).

The owner sets criteria on a job: a file exists, a file holds enough text and the words it
must, a JSON file has its keys, a check command exits 0, or the owner confirms by hand. When
the team hands in its result, the job does not close at once: it waits as
``acceptance_checking`` while the product is checked in the background, then

* every criterion passed: the job is done;
* one failed and a fix round is left: the team gets a fix step with the failed lines, then
  summarizes again and the product is checked again;
* one failed and no round is left: the job stops as ``acceptance_failed`` (the owner can set
  new criteria, which checks the same product again, or try again);
* a criterion could not be decided (``unknown``) or one is the owner's confirmation: the job
  waits as ``acceptance_review`` with a card in the team chat; "Đạt" closes it with the
  product exactly as it was checked (sha256), "Chưa đạt" sends it back with the owner's note.

Product paths are relative to the Brain, never outside it (symlinks resolved). A check
command is written by the owner only (S3) and runs in the shared eve-sandbox without network,
on a temporary copy of what it needs (the team's working folder, the product files and the
files the command names) with its exit code and the last 4000 characters of output kept (S1,
S2). An assistant has no command that sets or changes criteria.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shlex
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, cast

from sqlalchemy import delete, func, select, update

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.resonance import pulse
from eve.resonance.models import PulseSignal
from eve.teams.models import (
    Team,
    TeamAcceptance,
    TeamAcceptanceCheck,
    TeamAcceptanceDecision,
    TeamJob,
    TeamMessage,
    TeamStep,
)

logger = logging.getLogger(__name__)

KINDS = ("file_exists", "file_contains", "json_keys", "command_ok", "owner_confirm")
VERDICTS = ("pass", "fail", "unknown")
DEFAULT_FIX_ROUNDS = 2
MAX_FIX_ROUNDS = 5
MAX_CRITERIA = 12
#: A file larger than this is not read for its text (verdict at most unknown).
READ_MAX = 2_000_000
#: Bigger products are recorded by size and time only (no sha256, verdict at most unknown).
HASH_MAX = 200_000_000
#: The end of a check command's output that is kept (S2).
OUTPUT_TAIL = 4000

CHECKING = "acceptance_checking"
REVIEW = "acceptance_review"
FAILED = "acceptance_failed"
BLOCKS = (CHECKING, REVIEW, FAILED)
BRIEF_CHARS = 8000
#: Where the words of a fix round start in a step's brief.
FIX_MARK = "\n\n# SỬA SAU NGHIỆM THU\n"
SYSTEM = "system"

MARK = {"pass": "đạt", "fail": "chưa đạt", "unknown": "chưa rõ"}  # nosec B105 - verdict words


class AcceptanceError(EveError):
    code = "invalid_acceptance"
    status_code = 422


# ---------------------------------------------------------------------- criteria
def rel_ok(path: Any) -> bool:
    """A plain relative path: no drive, no root, no ``..``."""
    raw = str(path or "").strip()
    if not raw or "\x00" in raw:
        return False
    win, posix = PureWindowsPath(raw), PurePosixPath(raw)
    return (
        not win.drive
        and not win.root
        and not posix.is_absolute()
        and ".." not in win.parts
        and ".." not in posix.parts
    )


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def clean_fix_rounds(value: Any) -> int:
    try:
        n = int(DEFAULT_FIX_ROUNDS if value in (None, "") else value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise AcceptanceError("số vòng sửa không hợp lệ") from exc
    return max(0, min(MAX_FIX_ROUNDS, n))


def _text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def clean_criteria(raw: Any) -> list[dict[str, Any]]:
    """The owner's criteria, checked and trimmed; :class:`AcceptanceError` when one is wrong."""
    if not isinstance(raw, list) or not raw:
        raise AcceptanceError("cần ít nhất một tiêu chí")
    if len(raw) > MAX_CRITERIA:
        raise AcceptanceError(f"tối đa {MAX_CRITERIA} tiêu chí")
    out: list[dict[str, Any]] = []
    for c in raw:
        if not isinstance(c, dict) or c.get("kind") not in KINDS:
            raise AcceptanceError(f"tiêu chí không hợp lệ: {str(c)[:80]}")
        kind = c["kind"]
        item: dict[str, Any] = {"kind": kind, "label": _text(c.get("label"), 200)}
        path = _text(c.get("path"), 400)
        if kind in ("file_exists", "file_contains", "json_keys") or (
            kind == "owner_confirm" and path
        ):
            if not rel_ok(path):
                raise AcceptanceError(
                    "đường dẫn sản phẩm phải nằm trong Brain (tương đối, không '..')"
                )
            item["path"] = path.replace("\\", "/")
        if kind == "owner_confirm":
            item["target"] = "file" if path else "message"
        if kind == "file_contains":
            try:
                item["min_chars"] = max(0, min(10_000_000, int(c.get("min_chars") or 0)))
            except (TypeError, ValueError, OverflowError) as exc:
                raise AcceptanceError("min_chars phải là số") from exc
            item["must_contain"] = [
                str(x)[:200] for x in (c.get("must_contain") or []) if str(x or "").strip()
            ][:10]
        if kind == "json_keys":
            item["keys"] = [str(x)[:100] for x in (c.get("keys") or []) if str(x or "").strip()][
                :20
            ]
            if not item["keys"]:
                raise AcceptanceError("json_keys cần danh sách khoá")
        if kind == "command_ok":
            command = _text(c.get("command"), 400)
            if not command:
                raise AcceptanceError("command_ok cần lệnh")
            try:
                if not shlex.split(command):
                    raise ValueError
            except ValueError as exc:
                raise AcceptanceError("lệnh kiểm tra không đọc được") from exc
            item["command"] = command
        out.append(item)
    return out


def clean_outputs(value: Any) -> list[dict[str, Any]]:
    """Expected products or pinned sources of a contract (template, E4): a file inside the
    Brain or the result message; at most :data:`MAX_CRITERIA`."""
    if value in (None, ""):
        return []
    if not isinstance(value, list) or len(value) > MAX_CRITERIA:
        raise AcceptanceError("danh sách sản phẩm không hợp lệ")
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            raise AcceptanceError("danh sách sản phẩm không hợp lệ")
        if item.get("target") == "message":
            entry: dict[str, Any] = {"target": "message"}
        else:
            path = _text(item.get("path"), 400)
            if not rel_ok(path):
                raise AcceptanceError("đường dẫn sản phẩm không hợp lệ")
            entry = {"target": "file", "path": path.replace("\\", "/")}
        if item.get("label"):
            entry["label"] = _text(item.get("label"), 200)
        if isinstance(item.get("sha256"), str) and len(item["sha256"]) <= 64:
            entry["sha256"] = item["sha256"]
        out.append(entry)
    return out


# ---------------------------------------------------------------------- evidence
def sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def resolve_in(root: Path, rel: str) -> Path | None:
    """The product path inside ``root``, symlinks resolved; None when it leaves the root."""
    if not rel_ok(rel):
        return None
    try:
        base = Path(root).resolve()
        path = (base / rel).resolve()
        path.relative_to(base)
        return path
    except (ValueError, OSError):
        return None


def _brain_rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return ""


def file_evidence(root: Path, rel: str, since: float = 0.0) -> tuple[dict[str, Any], bytes | None]:
    """(evidence, the bytes read when small enough to check their text). The hash is of the
    bytes read, so the evidence describes exactly what was checked. Over :data:`HASH_MAX`
    only size and time are kept."""
    path = resolve_in(root, rel)
    if path is None:
        return {"path": rel, "error": "ngoài Brain"}, None
    if not path.is_file():
        return {"path": rel, "exists": False}, None
    try:
        st = path.stat()
    except OSError:
        return {"path": rel, "error": "không đọc được"}, None
    ev: dict[str, Any] = {"path": rel, "exists": True, "size": st.st_size, "mtime": st.st_mtime}
    if since and st.st_mtime < since:
        ev["older_than_job"] = True
    if st.st_size > HASH_MAX:
        ev["too_big"] = True
        return ev, None
    try:
        if st.st_size <= READ_MAX:
            data: bytes | None = path.read_bytes()
            ev["sha256"] = hashlib.sha256(data or b"").hexdigest()
        else:
            data, ev["sha256"] = None, sha256_file(path)
    except OSError:
        return dict(ev, error="không đọc được"), None
    if not ev.get("sha256"):
        return dict(ev, error="không đọc được"), None
    return ev, data


def _argv(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


def command_paths(root: Path, command: str) -> list[tuple[str, Path]]:
    """Files and folders of the Brain a check command names (``python check.py out.md``)."""
    out: list[tuple[str, Path]] = []
    for arg in _argv(command)[1:]:
        if not rel_ok(arg) or arg.startswith("-"):
            continue
        path = resolve_in(root, arg)
        if path is not None and path.exists():
            out.append((arg.replace("\\", "/").strip("/"), path))
    return out


def script_sha(root: Path, command: str) -> dict[str, Any]:
    """The hash of the script file a check command runs, so the evidence says WHICH checker
    passed: an assistant can write files in the Brain, a changed checker is visible."""
    for rel, path in command_paths(root, command):
        if path.is_file():
            return {"script": rel, "script_sha256": sha256_file(path)}
    return {}


def pin_criteria(
    root: Path | None, criteria: list[dict[str, Any]], isolated: bool = False
) -> list[dict[str, Any]]:
    """The criteria with each check command's checker as it is now (E1). ``isolated`` (a
    team with the quality policy on, or a template contract): a command must run in the
    sandbox, and a command without a script file is pinned "unavailable" (like the sample),
    so it is never passed without the owner."""
    out: list[dict[str, Any]] = []
    for c in criteria:
        item = dict(c)
        item.pop("checker_sha256", None)
        item.pop("requires_isolated_checker", None)
        if item["kind"] == "command_ok":
            pinned = script_sha(root, item["command"]).get("script_sha256") if root else None
            if isolated:
                item["requires_isolated_checker"] = True
            if pinned or isolated:
                item["checker_sha256"] = pinned or "unavailable"
        out.append(item)
    return out


def pin_sources(root: Path | None, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Source files with their sha256 as they are when the contract is set. This runs in the
    transaction that opens a job, so only files up to :data:`READ_MAX` are hashed (review
    M3); a bigger or missing one is "unavailable" and its check waits for the owner."""
    out: list[dict[str, Any]] = []
    for src in sources:
        item = dict(src)
        if item.get("target") == "file" and item.get("path") and not item.get("sha256"):
            path = resolve_in(root, item["path"]) if root is not None else None
            sha = None
            try:
                if path is not None and path.is_file() and path.stat().st_size <= READ_MAX:
                    sha = sha256_file(path)
            except OSError:
                sha = None
            item["sha256"] = sha or "unavailable"
        out.append(item)
    return out


def command_inputs(
    root: Path, command: str, criteria: list[dict[str, Any]], folder: str | None
) -> dict[str, Path]:
    """What a check command gets in the sandbox, under ``brain/`` (its working folder): the
    team's working folder, the product files of the criteria and what the command names."""
    inputs: dict[str, Path] = {}
    base = Path(root).resolve()
    picked: list[tuple[str, Path]] = []
    if folder:
        path = resolve_in(root, folder)
        if path is not None and path.is_dir():
            picked.append((folder.strip("/"), path))
    for c in criteria:
        rel = c.get("path")
        if rel:
            path = resolve_in(root, rel)
            if path is not None and path.is_file():
                picked.append((rel, path))
    picked.extend(command_paths(root, command))
    for _rel, path in picked:
        clean = _brain_rel(root, path)
        if path == base or not clean:
            continue
        if any(clean == k or clean.startswith(k + "/") for k in inputs):
            continue  # already inside a folder sent
        inputs = {k: v for k, v in inputs.items() if not k.startswith(clean + "/")}
        inputs[clean] = path
    return {f"brain/{k}": v for k, v in inputs.items()}


Result = tuple[dict[str, Any], str, dict[str, Any]]


def check_one(
    c: dict[str, Any],
    root: Path,
    run_command: Callable[[str], dict[str, Any]] | None = None,
    since: float = 0.0,
) -> tuple[str, dict[str, Any]]:
    """(verdict, evidence) for one criterion on the product as it is now. ``since``: the job's
    start; a product file not touched since then did not come from this job, so it is only
    "unknown" (the owner decides)."""
    kind = c["kind"]
    if kind == "command_ok":
        pinned = c.get("checker_sha256")
        if pinned and script_sha(root, c["command"]).get("script_sha256") != pinned:
            return "unknown", dict(
                script_sha(root, c["command"]),
                command=c["command"],
                detail="bộ kiểm khác lúc Trưởng nhóm đặt tiêu chí",
            )
        if run_command is None:
            return "unknown", {
                "command": c["command"],
                "detail": (
                    "chưa có hộp cát kiểm độc lập bảo vệ bộ kiểm; cần Trưởng nhóm xem kết quả"
                    if c.get("requires_isolated_checker")
                    else "Eve không chạy được lệnh kiểm tra"
                ),
            }
        before = script_sha(root, c["command"])
        res = run_command(c["command"]) or {}
        after = script_sha(root, c["command"])
        if before != after:
            return "unknown", dict(
                after, command=c["command"], detail="bộ kiểm đã đổi trong lúc kiểm"
            )
        if not res.get("ran"):
            return "unknown", dict(
                before,
                command=c["command"],
                detail=_text(res.get("error") or "lệnh không chạy", 300),
            )
        code = int(res.get("exit") or 0)
        ev = dict(
            before,
            command=c["command"],
            exit=code,
            output=str(res.get("output") or "")[-OUTPUT_TAIL:],
            inputs=dict(res.get("hashed") or {}),
        )
        if code == 0:
            return "pass", ev
        return "fail", dict(ev, detail=f"mã thoát {code}")
    if kind == "owner_confirm":
        if not c.get("path"):
            return "unknown", {"detail": "chờ Trưởng nhóm xác nhận"}
        ev, _ = file_evidence(root, c["path"], since)
        if ev.get("error") or not ev.get("exists"):
            return "fail", dict(ev, detail="chưa có file để xác nhận")
        return "unknown", dict(ev, detail="chờ Trưởng nhóm xác nhận")
    ev, data = file_evidence(root, c["path"], since)
    if ev.get("error"):
        return "fail", dict(ev, detail=ev["error"])
    if not ev.get("exists"):
        return "fail", dict(ev, detail="chưa có file")
    if ev.get("older_than_job"):
        return "unknown", dict(
            ev, detail="file có từ trước khi giao việc, không phải sản phẩm của việc này"
        )
    if kind == "file_exists":
        if ev.get("too_big"):
            return "unknown", dict(ev, detail="file quá lớn để băm")
        return "pass", ev
    if data is None or ev["size"] > READ_MAX:
        return "unknown", dict(ev, detail="file quá lớn để đọc kiểm")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "unknown", dict(ev, detail="không đọc được nội dung dạng chữ")
    if kind == "file_contains":
        low = text.lower()
        miss = [m for m in c.get("must_contain") or [] if m.lower() not in low]
        chars = len(text.strip())
        short = chars < int(c.get("min_chars") or 0)
        if miss or short:
            why = []
            if short:
                why.append(f"chỉ có {chars} ký tự, cần {c.get('min_chars')}")
            if miss:
                why.append("thiếu: " + ", ".join(miss))
            return "fail", dict(ev, detail="; ".join(why))
        return "pass", dict(ev, chars=chars)
    if kind == "json_keys":
        try:
            parsed = json.loads(text)
        except ValueError:
            return "fail", dict(ev, detail="không phải JSON hợp lệ")
        if not isinstance(parsed, dict):
            return "fail", dict(ev, detail="JSON không phải object")
        miss = [k for k in c["keys"] if k not in parsed]
        if miss:
            return "fail", dict(ev, detail="thiếu khoá: " + ", ".join(miss))
        return "pass", ev
    return "unknown", ev


def message_evidence(message: tuple[int, str] | None) -> dict[str, Any]:
    if message is None:
        return {"target": "message", "error": "thiếu tin kết quả"}
    return {
        "target": "message",
        "message_id": message[0],
        "sha256": hashlib.sha256(message[1].encode("utf-8")).hexdigest(),
    }


def run_checks(
    criteria: list[dict[str, Any]],
    root: Path,
    run_command: Callable[[str], dict[str, Any]] | None = None,
    since: float = 0.0,
    message: tuple[int, str] | None = None,
    expected_outputs: list[dict[str, Any]] | None = None,
    source_refs: list[dict[str, Any]] | None = None,
) -> list[Result]:
    results: list[Result] = []
    for c in criteria:
        if c["kind"] == "owner_confirm" and c.get("target") == "message":
            ev = dict(message_evidence(message), detail="chờ Trưởng nhóm xác nhận")
            results.append((c, "unknown", ev))
            continue
        try:
            verdict, ev = check_one(c, root, run_command, since)
        except Exception as exc:  # one broken check never stops the others
            logger.warning("acceptance check failed", exc_info=True)
            verdict, ev = "unknown", {"detail": f"lỗi khi kiểm: {type(exc).__name__}"}
        results.append((c, verdict, ev))
    # The template's contract (E4, like the sample): products the job must hand in, and
    # sources that must still be what they were when the contract was set.
    for out in expected_outputs or []:
        if out.get("target") == "message":
            ev = message_evidence(message)
            results.append(
                ({"kind": "expected_message"}, "pass" if ev.get("sha256") else "unknown", ev)
            )
            continue
        c = {"kind": "file_exists", "path": out["path"], "label": out.get("label", "")}
        try:
            results.append((c, *check_one(c, root, run_command, since)))
        except Exception as exc:
            logger.warning("acceptance check failed", exc_info=True)
            results.append((c, "unknown", {"detail": f"lỗi khi kiểm: {type(exc).__name__}"}))
    for src in source_refs or []:
        if src.get("target") == "file" and src.get("path") and src.get("sha256"):
            ev, _ = file_evidence(root, src["path"])
            same = ev.get("sha256") == src["sha256"]
            c = {"kind": "source_snapshot", "path": src["path"], "label": src.get("label", "")}
            if same:
                results.append((c, "pass", ev))
            else:
                results.append(
                    (c, "unknown", dict(ev, pinned=src["sha256"], detail="nguồn đã thay đổi"))
                )
    return results


def output_manifest(results: list[Result]) -> list[dict[str, Any]]:
    """What a round checked: the product files, the checker scripts and the result message."""
    seen: dict[str, dict[str, Any]] = {}
    for _c, _v, ev in results:
        if ev.get("path"):
            seen["file:" + ev["path"]] = {
                "target": "file",
                "path": ev["path"],
                "sha256": ev.get("sha256"),
                "size": ev.get("size"),
                "mtime": ev.get("mtime"),
            }
        elif ev.get("target") == "message":
            seen["message"] = {k: ev.get(k) for k in ("target", "message_id", "sha256")}
        if ev.get("script"):
            seen["file:" + ev["script"]] = {
                "target": "file",
                "path": ev["script"],
                "sha256": ev.get("script_sha256"),
            }
        # Files a check command was given: the owner's "Đạt" is bound to them too.
        for rel, sha in (ev.get("inputs") or {}).items():
            seen.setdefault("file:" + rel, {"target": "file", "path": rel, "sha256": sha})
    return [seen[k] for k in sorted(seen)]


def manifest_changes(
    manifest: list[dict[str, Any]], root: Path, message: tuple[int, str] | None
) -> list[str]:
    """Items of a manifest that are no longer what was checked."""
    out: list[str] = []
    for item in manifest or []:
        if item.get("target") == "message":
            now = message_evidence(message)
            if now.get("sha256") != item.get("sha256") or now.get("message_id") != item.get(
                "message_id"
            ):
                out.append("message")
            continue
        rel = str(item.get("path") or "")
        path = resolve_in(root, rel)
        if path is None or not path.is_file():
            if item.get("sha256") or item.get("size") is not None:
                out.append(rel)  # it was there when checked
            continue
        if item.get("sha256"):
            if sha256_file(path) != item["sha256"]:
                out.append(rel)
            continue
        # Too big to hash when checked: bound by size and time instead.
        try:
            st = path.stat()
        except OSError:
            out.append(rel)
            continue
        if item.get("size") is None or (st.st_size, st.st_mtime) != (item["size"], item["mtime"]):
            out.append(rel)
    return out


def summarize(results: list[Result]) -> str:
    """``pass`` (every criterion), ``fail`` (any failure), ``review`` (something unknown)."""
    verdicts = [v for _c, v, _e in results]
    if "fail" in verdicts:
        return "fail"
    if "unknown" in verdicts:
        return "review"
    return "pass"


def lines(results: list[Result]) -> list[str]:
    out = []
    for c, verdict, ev in results:
        what = (
            c.get("label")
            or c.get("path")
            or c.get("command")
            or {"expected_message": "tin kết quả"}.get(c["kind"], c["kind"])
        )
        detail = f" ({ev['detail']})" if ev.get("detail") else ""
        out.append(f"- {what}: {MARK[verdict]}{detail}")
    return out


_SHA_CACHE: dict[tuple[str, int, int], str | None] = {}


def _sha_cached(path: Path) -> str | None:
    """sha256 of a file, remembered by (path, size, mtime) so a page polling the
    acceptance panel does not hash the same large products every few seconds."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _SHA_CACHE:
        if len(_SHA_CACHE) >= 512:
            _SHA_CACHE.clear()
        _SHA_CACHE[key] = sha256_file(path)
    return _SHA_CACHE[key]


def stale(
    status: str, confirmed: dict[str, Any], last: list[dict[str, Any]], root: Path
) -> list[str]:
    """Checked product files that changed since the passing round or the owner's "Đạt"."""
    if status not in ("passed", "accepted"):
        return []
    hashes = dict(confirmed or {})
    if not hashes:
        for row in last:
            ev = row["evidence"]
            if ev.get("path") and ev.get("sha256"):
                hashes[ev["path"]] = ev["sha256"]
    out = []
    for rel, sha in hashes.items():
        path = resolve_in(root, rel)
        if path is None or not path.is_file() or _sha_cached(path) != sha:
            out.append(rel)
    return out


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------- service
@dataclass(frozen=True)
class Snapshot:
    """What a check round looks at, taken when it starts; its results are void if any of it
    changed meanwhile."""

    job_id: int
    team_id: str
    rev: int
    criteria: list[dict[str, Any]]
    message: tuple[int, str] | None
    since: float
    folder: str | None
    contract_version: int = 1
    expected_outputs: list[dict[str, Any]] | None = None
    source_refs: list[dict[str, Any]] | None = None


class AcceptanceService:
    """Criteria, check rounds and the owner's decisions of team jobs."""

    def __init__(self, db: Database, teams: Any, *, clock: Callable[[], datetime] = utcnow) -> None:
        self._db = db
        self.teams = teams
        self._clock = clock
        #: The Brain's folder (wired by the app).
        self.root: Callable[[], Path] | None = None
        #: Runs a check command in the sandbox: (command, inputs) -> {ran, exit, output, error}.
        self.run_command: Callable[[str, dict[str, Path]], dict[str, Any]] | None = None
        #: Wakes the team loop (wired by the runner).
        self.kick: Callable[[], None] = lambda: None
        #: The team quality policy (E4), wired by the team service.
        self.quality: Any = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ reading
    def _root(self) -> Path | None:
        return self.root() if self.root is not None else None

    def _claim(
        self,
        session: Any,
        job_id: int,
        *,
        blocked: str = "",
        rev: int | None = None,
        any_block: bool = False,
    ) -> bool:
        """Compare-and-set on the job as the transaction's FIRST statement: it holds the
        database's write lock from here on, so an owner's cancel or edit committed meanwhile
        is seen (no lost update) and none can slip in before this transaction ends.
        ``blocked``: the job must still wait there; empty: it must still be open and not in
        a check or a review (``any_block``: in a check or a review too)."""
        q = update(TeamJob).where(TeamJob.id == job_id)
        if blocked:
            q = q.where(TeamJob.status == "blocked", TeamJob.blocked == blocked)
        elif any_block:
            q = q.where(TeamJob.status.in_(("queued", "running", "blocked")))
        else:
            q = q.where(
                TeamJob.status.in_(("queued", "running", "blocked")),
                TeamJob.blocked.not_in((CHECKING, REVIEW)),
            )
        if rev is not None:
            q = q.where(TeamJob.rev == rev)
        result = session.execute(q.values(updated_at=self._clock()))
        return int(getattr(result, "rowcount", 0) or 0) == 1

    def _job(self, session: Any, team_id: str, job_id: int) -> TeamJob:
        job: TeamJob | None = session.get(TeamJob, job_id)
        if job is None or job.team_id != team_id:
            raise NotFoundError("job not found")
        return job

    @staticmethod
    def _checks(session: Any, job_id: int, round_: int | None = None) -> list[TeamAcceptanceCheck]:
        q = select(TeamAcceptanceCheck).where(TeamAcceptanceCheck.job_id == job_id)
        if round_ is not None:
            q = q.where(TeamAcceptanceCheck.round == round_)
        return list(
            session.scalars(q.order_by(TeamAcceptanceCheck.round, TeamAcceptanceCheck.idx)).all()
        )

    @staticmethod
    def _last_round(session: Any, job_id: int) -> int:
        value = session.scalar(
            select(func.max(TeamAcceptanceCheck.round)).where(TeamAcceptanceCheck.job_id == job_id)
        )
        return int(value or 0)

    @staticmethod
    def _message(session: Any, message_id: int | None) -> tuple[int, str] | None:
        if not message_id:
            return None
        row = session.get(TeamMessage, message_id)
        return (int(row.id), row.text or "") if row is not None else None

    def view(self, team_id: str, job_id: int) -> dict[str, Any] | None:
        with self._db.session() as session:
            job = self._job(session, team_id, job_id)
            acc = session.get(TeamAcceptance, job_id)
            if acc is None:
                return None
            policy_on = self.quality is not None and self.quality.enabled(session, team_id)
            rows = self._checks(session, job_id)
            last = max((r.round for r in rows), default=0)
            status = acc.status
            if status in ("checking", "review") and (
                acc.revision != job.rev or job.status != "blocked" or job.blocked not in BLOCKS
            ):
                status = "pending"  # the request was edited or the job stopped meanwhile
            rounds: dict[int, dict[str, Any]] = {}
            for r in rows:
                entry = rounds.setdefault(
                    r.round, {"round": r.round, "revision": r.revision, "at": r.at, "verdicts": []}
                )
                entry["verdicts"].append(r.verdict)
            history = [
                {
                    "round": e["round"],
                    "revision": e["revision"],
                    "at": e["at"],
                    "verdict": summarize([({}, v, {}) for v in e["verdicts"]]),
                }
                for e in rounds.values()
            ]
            last_rows = [
                {
                    "idx": r.idx,
                    "kind": r.kind,
                    "verdict": r.verdict,
                    "evidence": dict(r.evidence or {}),
                }
                for r in rows
                if r.round == last
            ]
            data: dict[str, Any] = {
                "job_id": job_id,
                "criteria": list(acc.criteria or []),
                "fix_rounds": acc.fix_rounds,
                "rounds_used": acc.rounds_used,
                "status": status,
                "revision": acc.revision,
                "job_rev": job.rev,
                "round": last,
                "result_message_id": acc.result_message_id,
                "card_message_id": acc.card_message_id,
                "confirmed_by": acc.confirmed_by,
                "confirmed_at": acc.confirmed_at,
                "set_by": acc.set_by,
                "set_at": acc.set_at,
                "last": last_rows,
                "history": history,
                "waiting": status == "review" and job.blocked == REVIEW,
                "editable": job.status not in ("done", "cancelled", "failed")
                and (
                    policy_on or not (job.status == "blocked" and job.blocked in (CHECKING, REVIEW))
                ),
                "origin": acc.origin,
                "template_version": acc.template_version,
                "contract_version": acc.contract_version,
                "contract_hash": acc.contract_hash,
                "expected_outputs": list(acc.expected_outputs or []),
                "source_refs": list(acc.source_refs or []),
                "manifest_hash": digest(acc.manifest or []),
            }
            confirmed = dict(acc.confirmed_hashes or {})
            has_manifest = bool(acc.manifest)
        root = self._root()
        data["stale"] = stale(status, confirmed, last_rows, root) if root is not None else []
        done = status in ("passed", "accepted")
        data["completion_valid"] = done and not data["stale"] and has_manifest
        data["verification"] = (
            "verified"
            if data["completion_valid"]
            else "legacy_unverified"
            if done and not has_manifest
            else "pending"
        )
        return data

    # ------------------------------------------------------------------ the owner
    def set(
        self, team_id: str, job_id: int, criteria: Any, fix_rounds: Any, *, actor: str
    ) -> dict[str, Any] | None:
        """The owner sets the criteria of a job not finished yet; a new set restarts the
        rounds and is a new contract version. On a job stopped at ``acceptance_failed`` the
        same product is checked again against the new criteria, without redoing the work;
        with the team's quality policy on (E4, like the sample) the owner may also amend the
        contract while the product is being checked or waits for a decision."""
        crit = clean_criteria(criteria)
        rounds = clean_fix_rounds(fix_rounds)
        root = self._root()
        # Read first, in its own transaction: the write transaction below starts with the CAS.
        with self._db.session() as session:
            self._job(session, team_id, job_id)
            policy_on = self.quality is not None and self.quality.enabled(session, team_id)
            old = session.get(TeamAcceptance, job_id)
            isolated = policy_on or bool(
                old is not None
                and (
                    old.origin in ("template", "fallback")
                    or any(c.get("requires_isolated_checker") for c in old.criteria or [])
                )
            )
        crit = pin_criteria(root, crit, isolated)
        now = self._clock()
        with self._lock, self._db.session() as session:
            claimed = self._claim(session, job_id, any_block=policy_on)
            job = self._job(session, team_id, job_id)
            team = session.get(Team, team_id)
            if team is None or team.status != "active":
                raise ConflictError("the team is archived")
            if job.status in ("done", "cancelled", "failed"):
                raise ConflictError("the job is finished")
            if not claimed:
                raise ConflictError(
                    "the product is being checked or waits for your decision: decide on the "
                    "card first"
                )
            acc = session.get(TeamAcceptance, job_id)
            if acc is None:
                acc = TeamAcceptance(
                    job_id=job_id, team_id=team_id, revision=0, set_at=now, contract_version=0
                )
                session.add(acc)
            acc.criteria = crit
            acc.fix_rounds = rounds
            acc.rounds_used = 0
            acc.status = "pending"
            acc.manifest = []
            acc.confirmed_by, acc.confirmed_at, acc.confirmed_hashes = "", None, {}
            acc.set_by, acc.set_at, acc.updated_at = actor[:40], now, now
            acc.origin, acc.template_version = "owner", None
            acc.expected_outputs, acc.source_refs = [], []
            acc.contract_version = int(acc.contract_version or 0) + 1
            acc.contract_hash = digest([crit, [], [], rounds])
            self._close_card(session, acc, "stale")
            # In a check or a review (policy on) it is always checked again, even without a
            # result message (review M2: never left waiting on a card that is gone).
            recheck = job.status == "blocked" and (
                job.blocked in (CHECKING, REVIEW)
                or (job.blocked == FAILED and acc.result_message_id)
            )
            if recheck:
                acc.status, acc.revision = "checking", job.rev
                job.blocked, job.blocked_note = CHECKING, "Đang kiểm lại sản phẩm theo tiêu chí mới"
                job.updated_at = now
            self.teams.add_message(
                session,
                team_id,
                SYSTEM,
                f'Trưởng nhóm đã đặt tiêu chí nghiệm thu cho việc "{job.title}" '
                f"({len(crit)} tiêu chí, {rounds} vòng sửa).",
                kind="system",
                job_id=job_id,
                meta={"acceptance_set": True},
            )
        self.teams._audit.record(
            "team.acceptance",
            "success",
            actor=actor,
            target=team_id,
            details={
                "job": job_id,
                "action": "set",
                "criteria": len(crit),
                "commands": sum(1 for c in crit if c["kind"] == "command_ok"),
                "fix_rounds": rounds,
            },
        )
        self.kick()
        return self.view(team_id, job_id)

    def ensure_contract(
        self,
        session: Any,
        job: TeamJob,
        template: dict[str, Any] | None,
        *,
        root: Path | None = None,
    ) -> bool:
        """A job of a team whose quality policy is on always has a contract (E4, like the
        sample): the team's template, or the owner confirms the result message. Called in the
        transaction that opened the job (or turned the policy on). Never replaces one."""
        if session.get(TeamAcceptance, job.id) is not None:
            return False
        body = template or {}
        crit = body.get("criteria") or [{"kind": "owner_confirm", "target": "message"}]
        crit = pin_criteria(root, clean_criteria(crit), isolated=True)
        rounds = clean_fix_rounds(body.get("fix_rounds"))
        outputs = clean_outputs(body.get("expected_outputs"))
        sources = pin_sources(root, clean_outputs(body.get("source_refs")))
        now = self._clock()
        session.add(
            TeamAcceptance(
                job_id=job.id,
                team_id=job.team_id,
                criteria=crit,
                fix_rounds=rounds,
                rounds_used=0,
                status="pending",
                revision=0,
                manifest=[],
                confirmed_by="",
                confirmed_hashes={},
                set_by="eve",
                set_at=now,
                updated_at=now,
                origin="template" if template else "fallback",
                template_version=body.get("version") if template else None,
                contract_version=1,
                contract_hash=digest([crit, outputs, sources, rounds]),
                expected_outputs=outputs,
                source_refs=sources,
            )
        )
        return True

    # ------------------------------------------------------------------ the runner
    def start(self, session: Any, job: TeamJob, result_message_id: int | None) -> bool:
        """The team handed in its result: when the job has criteria, it waits for the check
        instead of closing. Called in the runner's transaction."""
        acc = session.get(TeamAcceptance, job.id)
        if acc is None or not acc.criteria:
            return False
        now = self._clock()
        if acc.revision != job.rev:
            acc.rounds_used = 0  # an edited request starts its rounds again
        acc.status, acc.revision = "checking", job.rev
        if result_message_id is not None:
            acc.result_message_id = result_message_id
        acc.updated_at = now
        self._close_card(session, acc, "stale")
        job.status, job.blocked = "blocked", CHECKING
        job.blocked_note = "Đang kiểm sản phẩm theo tiêu chí nghiệm thu"
        job.updated_at = now
        return True

    def checking(self) -> list[int]:
        """Jobs whose product waits to be checked (after a restart too)."""
        with self._db.session() as session:
            return [
                int(i)
                for i in session.scalars(
                    select(TeamJob.id).where(
                        TeamJob.status == "blocked", TeamJob.blocked == CHECKING
                    )
                ).all()
            ]

    def snapshot(self, job_id: int) -> Snapshot | None:
        with self._db.session() as session:
            job = session.get(TeamJob, job_id)
            acc = session.get(TeamAcceptance, job_id)
            if job is None or job.status != "blocked" or job.blocked != CHECKING:
                return None
            if acc is None or acc.status != "checking" or acc.revision != job.rev:
                # Never left waiting for a check that will not come.
                self._stop(session, job, "Không kiểm được sản phẩm (tiêu chí đã đổi); bấm Thử lại.")
                return None
            team = session.get(Team, job.team_id)
            return Snapshot(
                job_id=job_id,
                team_id=job.team_id,
                rev=job.rev,
                criteria=list(acc.criteria or []),
                message=self._message(session, acc.result_message_id),
                since=job.created_at.timestamp() if job.created_at else 0.0,
                folder=team.folder if team is not None else None,
                contract_version=acc.contract_version,
                expected_outputs=list(acc.expected_outputs or []),
                source_refs=list(acc.source_refs or []),
            )

    def _stop(self, session: Any, job: TeamJob, why: str) -> None:
        job.blocked, job.blocked_note = "error", why
        job.updated_at = self._clock()

    def give_up(self, job_id: int, why: str) -> None:
        """A check that broke: the job stops with a reason instead of being checked forever."""
        with self._lock, self._db.session() as session:
            job = session.get(TeamJob, job_id)
            if job is not None and job.status == "blocked" and job.blocked == CHECKING:
                self._stop(session, job, why)

    def run(self, snap: Snapshot) -> list[Result]:
        """Check the product (files, then commands in the sandbox). Slow: never under a lock."""
        root = self._root()
        if root is None:
            return [
                (c, "unknown", {"detail": "không mở được Brain để kiểm"}) for c in snap.criteria
            ]
        runner = self.run_command

        def run(command: str) -> dict[str, Any]:
            if runner is None:
                return {"ran": False, "error": "Eve không chạy được lệnh kiểm tra"}
            inputs = command_inputs(root, command, snap.criteria, snap.folder)
            # Each file sent is hashed, so the owner's "Đạt" is bound to what the command saw.
            hashed = {
                key.removeprefix("brain/"): sha256_file(path)
                for key, path in inputs.items()
                if path.is_file()
            }
            out = dict(runner(command, inputs))
            out["hashed"] = hashed
            return out

        return run_checks(
            snap.criteria,
            root,
            run if runner is not None else None,
            snap.since,
            snap.message,
            snap.expected_outputs,
            snap.source_refs,
        )

    def apply(self, snap: Snapshot, results: list[Result]) -> str | None:
        """Apply a check round, only if nothing changed meanwhile (same revision, same
        criteria, still checking). Returns done, fixing, failed, review or None (void)."""
        root = self._root()
        notify: tuple[str, str, bool] | None = None
        untrusted = False
        # Hashing can take a while: before the transaction, never under its write lock.
        changed = bool(
            root is not None and manifest_changes(output_manifest(results), root, snap.message)
        )
        with self._lock, self._db.session() as session:
            if not self._claim(session, snap.job_id, blocked=CHECKING, rev=snap.rev):
                return None
            job = session.get(TeamJob, snap.job_id)
            acc = session.get(TeamAcceptance, snap.job_id)
            if (
                job is None
                or acc is None
                or acc.status != "checking"
                or acc.revision != snap.rev
                or list(acc.criteria or []) != snap.criteria
                or acc.contract_version != snap.contract_version
            ):
                return None
            untrusted = bool(job.untrusted)
            message = self._message(session, acc.result_message_id)
            if changed or message != snap.message:
                results = [
                    (c, "unknown", dict(ev, detail="sản phẩm đã đổi trong lúc kiểm"))
                    if v == "pass"
                    else (c, v, ev)
                    for c, v, ev in results
                ]
            now = self._clock()
            rnd = self._last_round(session, job.id) + 1
            for idx, (c, verdict, ev) in enumerate(results):
                session.add(
                    TeamAcceptanceCheck(
                        job_id=job.id,
                        team_id=job.team_id,
                        revision=snap.rev,
                        round=rnd,
                        idx=idx,
                        kind=c["kind"],
                        verdict=verdict,
                        evidence=ev,
                        at=now,
                    )
                )
            acc.manifest = output_manifest(results)
            acc.updated_at = now
            summary = summarize(results)
            if summary == "pass" and any(c["kind"] == "owner_confirm" for c in snap.criteria):
                summary = "review"
            shown = lines(results)
            title = job.title
            if summary == "pass":
                self._close(session, job, acc, "passed", message)
                self._signal(session, job, "objective_pass")
                self.teams.add_message(
                    session,
                    job.team_id,
                    SYSTEM,
                    "Nghiệm thu đạt:\n" + "\n".join(shown),
                    kind="system",
                    job_id=job.id,
                    meta={"acceptance_result": "pass", "round": rnd},
                )
                outcome = "done"
                body = message[1][:600] if message else ""
                notify = (f'xong việc "{title}" (nghiệm thu đạt)', body, False)
            elif summary == "fail" and acc.rounds_used < acc.fix_rounds:
                used = acc.rounds_used + 1
                brief = (
                    f"NGHIỆM THU CHƯA ĐẠT (vòng sửa {used}/{acc.fix_rounds}). Sửa đúng các điểm "
                    "sau trên chính sản phẩm (file), rồi trả kết quả:\n" + "\n".join(shown)
                )
                failed = [c for c, verdict, _ in results if verdict == "fail"]
                if self._fix(session, job, acc, brief, failed):
                    acc.rounds_used = used
                    self.teams.add_message(
                        session,
                        job.team_id,
                        SYSTEM,
                        f"Nghiệm thu chưa đạt (vòng sửa {used}/{acc.fix_rounds}):\n"
                        + "\n".join(shown),
                        kind="system",
                        job_id=job.id,
                        meta={"acceptance_result": "fail", "round": rnd},
                    )
                    outcome = "fixing"
                else:
                    outcome = self._failed(session, job, acc, shown, rnd)
                    notify = (f'việc "{title}" chưa đạt nghiệm thu', "", True)
            elif summary == "fail":
                outcome = self._failed(session, job, acc, shown, rnd)
                notify = (f'việc "{title}" chưa đạt nghiệm thu', "", True)
            else:
                acc.status = "review"
                job.blocked = REVIEW
                job.blocked_note = "Chờ Trưởng nhóm xác nhận nghiệm thu sản phẩm"
                job.updated_at = now
                card = self.teams.add_message(
                    session,
                    job.team_id,
                    SYSTEM,
                    "Nghiệm thu chờ Trưởng nhóm xác nhận:\n" + "\n".join(shown),
                    kind="system",
                    job_id=job.id,
                    meta={
                        "acceptance": {
                            "job": job.id,
                            "revision": snap.rev,
                            "round": rnd,
                            "contract_version": acc.contract_version,
                            "manifest_hash": digest(acc.manifest or []),
                            "decided": "",
                        }
                    },
                )
                acc.card_message_id = card.id
                outcome = "review"
                notify = (f'chờ nghiệm thu việc "{title}"', "", True)
            team_id = job.team_id
        if notify is not None:
            title_text, body, warn = notify
            self.teams.notify(team_id, title_text, body, warn=warn, untrusted=untrusted)
        self.kick()
        return outcome

    def _failed(
        self, session: Any, job: TeamJob, acc: TeamAcceptance, shown: list[str], rnd: int
    ) -> str:
        acc.status = "failed"
        job.blocked = FAILED
        job.blocked_note = (
            "Sản phẩm chưa đạt tiêu chí nghiệm thu sau các vòng sửa. Đặt lại tiêu chí để kiểm "
            "lại, hoặc bấm Thử lại."
        )
        job.updated_at = self._clock()
        self.teams.add_message(
            session,
            job.team_id,
            SYSTEM,
            "Nghiệm thu chưa đạt, đã hết vòng sửa:\n" + "\n".join(shown),
            kind="system",
            job_id=job.id,
            meta={"acceptance_result": "fail", "round": rnd},
        )
        self._signal(session, job, "objective_fail")
        return "failed"

    def _signal(self, session: Any, job: TeamJob, event: str) -> None:
        """The reward signal of an acceptance (owner table 7 E5, like ma_nguon-mau): written
        by Eve, never from an assistant's words, once per (job, revision, event), shared
        between who made the result as on a summary (0.8 to the parts, 0.2 to the summary)."""
        value, weight = pulse.HOST_EVENT[event]
        steps = list(
            session.scalars(
                select(TeamStep)
                .where(
                    TeamStep.job_id == job.id,
                    TeamStep.job_rev == job.rev,
                    TeamStep.status == "done",
                )
                .order_by(TeamStep.id)
            ).all()
        )
        synth = [s for s in steps if s.kind == "synthesize"]
        work = [s.agent for s in steps if s.kind == "work"]
        if synth:
            shares = pulse.attribute(synth[-1].agent, work)
        else:
            authors = list(dict.fromkeys(work))
            shares = {a: 1.0 / len(authors) for a in authors} if authors else {}
        # The team is part of the key: a job id can come back after a team is deleted (L2).
        ref = f"acceptance:{job.team_id}:{job.id}:{job.rev}:{event}"
        done = set(
            session.scalars(select(PulseSignal.agent).where(PulseSignal.source_ref == ref)).all()
        )
        for agent, share in shares.items():
            if agent and share > 0 and agent not in done:
                session.add(
                    PulseSignal(
                        agent=agent,
                        source_ref=ref,
                        kind="host_event",
                        value=value,
                        weight=weight * min(1.0, share),
                        created_at=self._clock(),
                    )
                )

    def _close(
        self,
        session: Any,
        job: TeamJob,
        acc: TeamAcceptance,
        status: str,
        message: tuple[int, str] | None,
    ) -> None:
        now = self._clock()
        acc.status = status
        job.status, job.blocked, job.blocked_note = "done", "", ""
        job.result = _clip(message[1] if message else job.result or "", 20000)
        job.finished_at = job.updated_at = now

    def _fix(
        self,
        session: Any,
        job: TeamJob,
        acc: TeamAcceptance,
        extra: str,
        failed: list[dict[str, Any]],
    ) -> bool:
        """The steps of a fix round. The step whose message is the result is set aside
        (``continued``) and the same member gets the same kind of step again, with the failed
        lines and the result it handed in. A summary step has no tools, so the member who made
        the product (``failed``: the criteria it missed) repairs it first in a step that has
        them (QA3-10). No such step: no fix round (the job stops)."""
        msg = session.get(TeamMessage, acc.result_message_id) if acc.result_message_id else None
        step_id = (msg.meta or {}).get("step_id") if msg is not None else None
        step = session.get(TeamStep, int(step_id)) if isinstance(step_id, int) else None
        if (
            step is None
            or step.job_id != job.id
            or step.job_rev != job.rev
            or step.status != "done"
            or not step.agent
        ):
            return False
        before = msg.text or "" if msg is not None else ""
        if step.kind == "synthesize":
            made = self._maker(session, job, failed)
            if made is not None:
                self._again(session, job, made, extra, made.output)
            else:  # no part was done: whoever hands in the result repairs it
                self._add_step(session, job, step, "work", 10, _clip(extra, BRIEF_CHARS))
        self._again(session, job, step, extra, before)
        acc.status = "fixing"
        job.status, job.blocked, job.blocked_note = "queued", "", ""
        job.updated_at = self._clock()
        return True

    @staticmethod
    def _maker(session: Any, job: TeamJob, failed: list[dict[str, Any]]) -> TeamStep | None:
        """The part that made the product: the last one that names a failed file, else the
        last one."""
        parts = session.scalars(
            select(TeamStep)
            .where(
                TeamStep.job_id == job.id,
                TeamStep.job_rev == job.rev,
                TeamStep.kind == "work",
                TeamStep.status == "done",
            )
            .order_by(TeamStep.seq.desc(), TeamStep.id.desc())
        ).all()
        paths = [str(c["path"]) for c in failed if c.get("path")]
        for part in parts:
            if any(p in f"{part.brief}\n{part.output}" for p in paths):
                return cast(TeamStep, part)
        return parts[0] if parts else None

    def _again(self, session: Any, job: TeamJob, step: TeamStep, extra: str, before: str) -> None:
        """``step`` once more for the same member: its own brief (without the notes of an
        earlier fix round), then what to repair and what it handed in."""
        step.status = "continued"
        note = f"{extra}\n\n# KẾT QUẢ ĐÃ NỘP LẦN TRƯỚC\n{_clip(before, 4000)}" if before else extra
        own = step.brief.partition(FIX_MARK)[0]
        room = max(0, BRIEF_CHARS - len(FIX_MARK) - len(note))
        brief = _clip(f"{_clip(own, room) if room else ''}{FIX_MARK}{note}", BRIEF_CHARS)
        # A summary step reads the owner's words from ``feedback`` (its prompt has no brief).
        feedback = _clip(note, BRIEF_CHARS) if step.kind == "synthesize" else ""
        self._add_step(session, job, step, step.kind, step.seq, brief, feedback)

    @staticmethod
    def _add_step(
        session: Any,
        job: TeamJob,
        like: TeamStep,
        kind: str,
        seq: int,
        brief: str,
        feedback: str = "",
    ) -> None:
        session.add(
            TeamStep(
                job_id=job.id,
                team_id=job.team_id,
                kind=kind,
                agent=like.agent,
                brief=brief,
                status="pending",
                output="",
                seq=seq,
                job_rev=job.rev,
                depth=like.depth,
                parent_id=like.parent_id,
                feedback=feedback,
                used=[],
                resumes=0,
            )
        )

    def void_card(self, session: Any, job_id: int) -> None:
        """The job was cancelled or its request edited: its card can no longer be decided."""
        acc = session.get(TeamAcceptance, job_id)
        if acc is None:
            return
        self._close_card(session, acc, "stale")
        if acc.status in ("checking", "review"):
            acc.status = "pending"
            acc.updated_at = self._clock()

    def _close_card(self, session: Any, acc: TeamAcceptance, decided: str) -> None:
        if not acc.card_message_id:
            return
        msg = session.get(TeamMessage, acc.card_message_id)
        if msg is not None and isinstance((msg.meta or {}).get("acceptance"), dict):
            card = dict(msg.meta["acceptance"])
            if not card.get("decided"):
                card["decided"] = decided
                msg.meta = {**msg.meta, "acceptance": card}
        acc.card_message_id = None

    def decide(
        self,
        team_id: str,
        job_id: int,
        decision: str,
        *,
        note: str = "",
        revision: int | None = None,
        round_: int | None = None,
        contract_version: int | None = None,
        manifest_hash: str | None = None,
        decision_key: str,
        actor: str,
    ) -> dict[str, Any]:
        """The owner's "Đạt" (accept) or "Chưa đạt" (reject, with what to change) on the card.
        Bound to what the owner saw (revision, round, contract version and the manifest of
        the round), once per ``decision_key``. With the quality policy on, or on a contract
        from the template, all four are required (like the sample)."""
        decision = (decision or "").strip().lower()
        note = (note or "").strip()[:2000]
        key = (decision_key or "").strip()[:64]
        if not key:
            raise AcceptanceError("decision_key is required")
        payload = digest(
            [team_id, decision, note, revision, round_, contract_version, manifest_hash]
        )
        root = self._root()
        notify: tuple[str, str, bool] | None = None
        # The product is hashed before the transaction (it can be large); the transaction then
        # only compares, and only if the manifest hashed is still the one stored.
        with self._db.session() as session:
            self._job(session, team_id, job_id)
            acc0 = session.get(TeamAcceptance, job_id)
            manifest = list(acc0.manifest or []) if acc0 is not None else []
            message0 = self._message(session, acc0.result_message_id) if acc0 else None
            protected = bool(acc0 is not None and acc0.origin in ("template", "fallback")) or (
                self.quality is not None and self.quality.enabled(session, team_id)
            )
        changes = (
            manifest_changes(manifest, root, message0)
            if decision == "accept" and root is not None
            else []
        )
        with self._lock, self._db.session() as session:
            prior = session.get(TeamAcceptanceDecision, (job_id, key))
            if prior is not None:
                if prior.payload_hash != payload:
                    return {"ok": False, "error": "decision_key_conflict"}
                return dict(prior.result or {})
            claimed = self._claim(session, job_id, blocked=REVIEW)
            job = self._job(session, team_id, job_id)
            acc = session.get(TeamAcceptance, job_id)
            team = session.get(Team, team_id)
            if acc is None:
                return {"ok": False, "error": "not_found"}
            if not claimed:
                return {"ok": False, "error": "not_waiting"}
            if team is None or team.status != "active":
                return {"ok": False, "error": "not_waiting"}
            if protected and None in (revision, round_, contract_version, manifest_hash):
                return {"ok": False, "error": "snapshot_required"}
            if (contract_version is not None and contract_version != acc.contract_version) or (
                manifest_hash is not None and manifest_hash != digest(acc.manifest or [])
            ):
                return {"ok": False, "error": "stale_card"}
            if decision == "accept" and (
                root is None
                or list(acc.manifest or []) != manifest
                or message0 != self._message(session, acc.result_message_id)
            ):
                changes = changes or ["message"]
            result = self._decide(
                session, job, acc, decision, note, revision, round_, actor, changes
            )
            if result.get("ok"):
                session.add(
                    TeamAcceptanceDecision(
                        job_id=job_id,
                        decision_key=key,
                        team_id=team_id,
                        payload_hash=payload,
                        result=result,
                        at=self._clock(),
                    )
                )
                if decision == "accept":
                    notify = (f'xong việc "{job.title}" (Trưởng nhóm nghiệm thu)', "", False)
        if result.get("ok"):
            self.teams._audit.record(
                "team.acceptance",
                "success",
                actor=actor,
                target=team_id,
                details={"job": job_id, "action": decision},
            )
        if notify is not None:
            self.teams.notify(team_id, notify[0], notify[1], warn=notify[2])
        self.kick()
        return result

    def _decide(
        self,
        session: Any,
        job: TeamJob,
        acc: TeamAcceptance,
        decision: str,
        note: str,
        revision: int | None,
        round_: int | None,
        actor: str,
        changes: list[str],
    ) -> dict[str, Any]:
        if decision not in ("accept", "reject"):
            return {"ok": False, "error": "bad_decision"}
        if decision == "reject" and not note:
            return {"ok": False, "error": "note_required"}
        if job.status != "blocked" or job.blocked != REVIEW or acc.status != "review":
            return {"ok": False, "error": "not_waiting"}
        last = self._last_round(session, job.id)
        if (
            acc.revision != job.rev
            or (revision is not None and revision != acc.revision)
            or (round_ is not None and round_ != last)
        ):
            return {"ok": False, "error": "stale_card"}
        message = self._message(session, acc.result_message_id)
        if decision == "accept":
            if any(r.verdict == "fail" for r in self._checks(session, job.id, last)):
                return {"ok": False, "error": "objective_failed"}
            if changes:
                return {"ok": False, "error": "product_changed", "path": changes[0]}
            self._close(session, job, acc, "accepted", message)
            self._signal(session, job, "accept")
            acc.confirmed_by, acc.confirmed_at = actor[:40], self._clock()
            acc.confirmed_hashes = {
                i["path"]: i["sha256"]
                for i in acc.manifest or []
                if i.get("target") == "file" and i.get("path") and i.get("sha256")
            }
            text = "Trưởng nhóm xác nhận nghiệm thu đạt." + (f" Ghi chú: {note}" if note else "")
        else:
            back = f"TRƯỞNG NHÓM CHƯA NGHIỆM THU: {note}"
            if not self._fix(session, job, acc, back, list(acc.criteria or [])):
                return {"ok": False, "error": "no_member"}
            text = f"Trưởng nhóm chưa nghiệm thu: {note}"
        self._close_card(session, acc, decision)
        acc.updated_at = self._clock()
        self.teams.add_message(
            session,
            job.team_id,
            SYSTEM,
            text,
            kind="system",
            job_id=job.id,
            meta={"acceptance_decided": decision},
        )
        return {"ok": True, "decision": decision, "round": last, "revision": acc.revision}

    # ------------------------------------------------------------------ cleanup
    def forget_team(self, session: Any, team_id: str) -> None:
        for model in (TeamAcceptanceDecision, TeamAcceptanceCheck, TeamAcceptance):
            session.execute(delete(model).where(model.team_id == team_id))


__all__ = [
    "BLOCKS",
    "CHECKING",
    "FAILED",
    "KINDS",
    "REVIEW",
    "AcceptanceError",
    "AcceptanceService",
    "Snapshot",
    "clean_criteria",
    "command_inputs",
    "run_checks",
    "summarize",
]
