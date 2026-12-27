# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
""" "Cải tiến" a skill with examples and a sealed verdict (v0.0.3 Đợt 5, part 5G, H7).

Like ma_nguon-mau's owner-started loop runs:

* The owner keeps examples with known answers next to the skill:
  ``skills/<slug>/examples.json``, a list of ``{"prompt": ..., "expected": ..., "family"?}``
  (13 to 40). Eve can write that file from a chat (``eve_improve``).
* The examples split by family hash into tuning cases (about a quarter, at least 3) and sealed
  qualification cases (at least 10). Families that already judged a candidate move to the
  tuning side; a sealed set used before can never say "helped" again.
* The loop (:mod:`eve.learning.loop`) runs text only on the skill BODY; the frontmatter never
  reaches the improver. Answers are checked by code: JSON field by field, or plain text.
* Nothing changes until the owner presses "Áp dụng", offered only for "helped", and only
  while the skill file is still the exact bytes the run started from. Apply is one commit in
  the Brain, so "Hoàn tác" reverts it. System skills are refused.

Runs are JSON files under ``<brain data>/skill-runs/``, one run at a time per Brain; a run
left "running" by a restart is marked interrupted.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from eve.brain.notes import unusable
from eve.brain.store import BrainStore
from eve.core import hostos
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.learning import loop as lp
from eve.providers.base import Message, ProviderRequest, Role
from eve.providers.registry import ProviderRegistry
from eve.skills.store import SkillStore, check_slug

logger = logging.getLogger("eve.learning")

MAX_EXAMPLES = 40
MAX_EXAMPLES_BYTES = 1_000_000
MIN_TUNING, MIN_QUALIFICATION = 3, 10
MAX_PROMPT_CHARS = 6000
SOLVE_MAX_TOKENS = 2000
IMPROVE_MAX_TOKENS = 6000
KEEP_RUNS = 50
_RUN = re.compile(r"^ilr_[0-9a-f]{24}$")
EXAMPLES = "examples.json"
SOLVE_SYSTEM = "Bạn là Eve. Làm theo kỹ năng dưới đây.\n\n<skill>\n{skill}\n</skill>"
IMPROVE_SYSTEM = "You improve the instructions of an Eve skill. Keep their language and style."


class SkillRunError(EveError):
    status_code = 422
    code = "skill_run_invalid"


class SkillRunBusyError(ConflictError):
    code = "skill_run_busy"


def _norm(value: Any) -> Any:
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, dict):
        return {str(k): _norm(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        items = [_norm(v) for v in value]
        try:
            return sorted(items, key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True))
        except TypeError:
            return items
    if isinstance(value, str):
        return value.strip()
    return value


def parse_json_output(text: str) -> Any:
    text = text.strip()
    if "```" in text:
        text = text.split("```")[1]
        text = text[4:] if text.startswith("json") else text
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise ValueError("no_json")
    last = max(text.rfind("}"), text.rfind("]"))
    return json.loads(text[min(starts) : last + 1])


def check(case: lp.Case, output: str) -> lp.Grade:
    """Structured answers compare field by field (lists as sets); text after trimming."""
    expected = case.answer
    if isinstance(expected, dict | list) or expected is None:
        try:
            got = (
                parse_json_output(output)
                if expected is not None
                else json.loads(output.strip() or "null")
            )
        except (ValueError, TypeError, RecursionError):
            return lp.Grade(False, 0.0, "the answer must be JSON in the skill's format")
        if isinstance(expected, dict) and isinstance(got, dict):
            keys = sorted(expected)
            right = [k for k in keys if _norm(got.get(k)) == _norm(expected[k])]
            wrong = [
                f"{k}: expected {json.dumps(expected[k], ensure_ascii=False)}, got "
                f"{json.dumps(got.get(k), ensure_ascii=False)}"
                for k in keys
                if k not in right
            ]
            return lp.Grade(
                not wrong,
                len(right) / max(1, len(keys)),
                "all fields correct" if not wrong else "; ".join(wrong)[:1500],
            )
        ok = _norm(got) == _norm(expected)
        return lp.Grade(ok, 1.0 if ok else 0.0, "correct" if ok else "different answer")
    ok = output.strip().casefold() == str(expected).strip().casefold()
    return lp.Grade(ok, 1.0 if ok else 0.0, "correct" if ok else f"expected {expected}")


def split_frontmatter(text: str) -> tuple[str, str]:
    """(frontmatter block with its fences, body). CRLF and a BOM are normalised first."""
    text = text.lstrip("﻿").replace("\r\n", "\n")
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end > 0:
            return text[: end + 5], text[end + 5 :]
    return "", text


def _family_key(family: str) -> str:
    return hashlib.sha256(family.encode("utf-8")).hexdigest()


def parse_examples(raw: Any) -> list[tuple[str, str, Any]]:
    if type(raw) is not list or not MIN_TUNING + MIN_QUALIFICATION <= len(raw) <= MAX_EXAMPLES:
        raise SkillRunError(
            f"cần {MIN_TUNING + MIN_QUALIFICATION} đến {MAX_EXAMPLES} ví dụ", reason="count"
        )
    out: list[tuple[str, str, Any]] = []
    families: set[str] = set()
    for index, item in enumerate(raw):
        if (
            type(item) is not dict
            or type(item.get("prompt")) is not str
            or "expected" not in item
            or not 1 <= len(item["prompt"]) <= MAX_PROMPT_CHARS
            or unusable(item)
        ):
            raise SkillRunError(f"ví dụ {index + 1} sai dạng", reason="shape")
        family = str(item.get("family") or f"example-{index + 1}")[:80]
        if family in families:
            raise SkillRunError(f"nhóm ví dụ '{family}' bị lặp", reason="family_repeated")
        families.add(family)
        out.append((family, item["prompt"], item["expected"]))
    return out


def split_cases(
    examples: list[tuple[str, str, Any]], consumed: frozenset[str] = frozenset()
) -> list[lp.Case]:
    """Deterministic split by family hash. ``consumed``: sealed families that already judged a
    candidate of this skill: they join the tuning side, the sealed side is only fresh ones."""
    used = sorted((c for c in examples if c[0] in consumed), key=lambda c: c[0])
    fresh = sorted((c for c in examples if c[0] not in consumed), key=lambda c: _family_key(c[0]))
    n_tuning = max(MIN_TUNING - len(used), len(examples) // 4 - len(used), 0)
    if len(fresh) - n_tuning < MIN_QUALIFICATION:
        raise SkillRunError(
            "cần thêm ví dụ mới cho phần chấm kín" if used else "chưa đủ ví dụ",
            reason="need_fresh_sealed" if used else "count",
        )
    tuning, sealed = used + fresh[:n_tuning], fresh[n_tuning:]
    return [lp.Case(f"t{i + 1:02d}", f, "tuning", p, e) for i, (f, p, e) in enumerate(tuning)] + [
        lp.Case(f"q{i + 1:02d}", f, "qualification", p, e) for i, (f, p, e) in enumerate(sealed)
    ]


def sealed_hash(cases: list[lp.Case]) -> str:
    data = sorted((c.family, c.prompt) for c in cases if c.split == "qualification")
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode("utf-8")).hexdigest()


def estimate_calls(cases: list[lp.Case], k: int = 1) -> int:
    n_t = sum(c.split == "tuning" for c in cases)
    n_q = len(cases) - n_t
    return n_t * (1 + 3 * k) + 3 * k + 4 * n_q


def consumed_families(runs: list[dict[str, Any]], slug: str) -> frozenset[str]:
    return frozenset(
        f
        for r in runs
        if r.get("slug") == slug
        and r.get("state") == "done"
        and (r.get("result") or {}).get("chosen") not in (None, "base")
        for f in r.get("sealed_families", [])
    )


class SkillRuns:
    """The "Cải tiến" runs of one Brain."""

    def __init__(
        self,
        brain: BrainStore,
        skills: SkillStore,
        registry: ProviderRegistry,
        folder: Path,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.brain = brain
        self.skills = skills
        self.registry = registry
        self.folder = folder
        self.clock = clock
        #: Re-entrant: apply/undo/start read runs while holding it.
        self._lock = threading.RLock()
        self._cancel: set[str] = set()
        self._live: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    # ------------------------------------------------------------------ storage
    def _path(self, run_id: str) -> Path:
        return self.folder / f"{run_id}.json"

    def _save(self, run: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(run, handle, ensure_ascii=False)
            hostos.replace(tmp, self._path(run["run_id"]))
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def runs(self, slug: str | None = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not self.folder.is_dir():
            return out
        for path in self.folder.glob("ilr_*.json"):
            try:
                run = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if run.get("state") == "running" and run.get("run_id") not in self._live:
                with self._lock:
                    # Read again under the lock: the run may have just finished and saved.
                    try:
                        run = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if run.get("state") == "running" and run.get("run_id") not in self._live:
                        # A restart cut it off: it never comes back and must not block the
                        # next run.
                        run.update(state="failed", error="interrupted", finished_at=self.clock())
                        self._save(run)
            if slug is None or run.get("slug") == slug:
                out.append(run)
        return sorted(out, key=lambda r: r.get("created_at", 0), reverse=True)

    def get(self, run_id: str) -> dict[str, Any]:
        if not _RUN.match(run_id or ""):
            raise NotFoundError("run not found")
        for run in self.runs():
            if run["run_id"] == run_id:
                return run
        raise NotFoundError("run not found")

    def _prune(self) -> None:
        for old in self.runs()[KEEP_RUNS:]:
            if old.get("state") != "running":
                with contextlib.suppress(OSError):
                    self._path(old["run_id"]).unlink()

    # ------------------------------------------------------------------ skill
    def _skill_file(self, slug: str) -> tuple[str, bytes]:
        check_slug(slug)
        skill = self.skills.get(slug)
        if skill.readonly:
            raise SkillRunError("kỹ năng hệ thống không cải tiến được", reason="protected")
        path = f"skills/{slug}/SKILL.md"
        full = self.brain.root / path
        if not full.is_file():
            raise NotFoundError("skill not found")
        return path, full.read_bytes()

    def examples(self, slug: str) -> list[tuple[str, str, Any]]:
        check_slug(slug)
        full = self.brain.root / "skills" / slug / EXAMPLES
        if not full.is_file():
            raise SkillRunError("kỹ năng chưa có tệp ví dụ examples.json", reason="missing")
        if full.stat().st_size > MAX_EXAMPLES_BYTES:
            raise SkillRunError("tệp ví dụ quá lớn", reason="too_large")
        try:
            raw = json.loads(full.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError) as exc:
            raise SkillRunError("tệp ví dụ không phải JSON hợp lệ", reason="json") from exc
        return parse_examples(raw)

    def save_examples(self, slug: str, items: list[Any], *, actor: str) -> str | None:
        """Write ``skills/<slug>/examples.json`` (one commit)."""
        self._skill_file(slug)
        parse_examples(items)
        text = json.dumps(items, ensure_ascii=False, indent=1) + "\n"
        return self.brain.apply(
            {f"skills/{slug}/{EXAMPLES}": text},
            message=f"eve: skill {slug} examples ({actor})",
            notes_only=False,
        )

    def status(self, slug: str) -> dict[str, Any]:
        check_slug(slug)
        skill = self.skills.get(slug)
        runs = self.runs(slug)
        info: dict[str, Any]
        try:
            cases = split_cases(self.examples(slug), consumed_families(runs, slug))
            info = {
                "ok": True,
                "tuning": sum(c.split == "tuning" for c in cases),
                "qualification": sum(c.split == "qualification" for c in cases),
                "estimated_calls": estimate_calls(cases),
            }
        except SkillRunError as exc:
            info = {"ok": False, "reason": exc.message}
        return {
            "examples": info,
            "protected": skill.readonly,
            "runs": [_public(r) for r in runs[:10]],
        }

    # ------------------------------------------------------------------ run
    def start(self, slug: str, *, actor: str, k: int = 1) -> dict[str, Any]:
        path, content = self._skill_file(slug)
        try:
            front, body = split_frontmatter(content.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise SkillRunError("kỹ năng không phải UTF-8", reason="encoding") from exc
        if not self.registry.route() or not self.registry.background("mid"):
            raise SkillRunError("chưa có Model nào để chạy thử", reason="no_model")
        with self._lock:
            runs = self.runs()
            if any(r.get("state") == "running" for r in runs):
                raise SkillRunBusyError("another improvement run is still running")
            cases = split_cases(self.examples(slug), consumed_families(runs, slug))
            seal = sealed_hash(cases)
            reused = any(
                r.get("slug") == slug
                and r.get("sealed_hash") == seal
                and r.get("state") == "done"
                and (r.get("result") or {}).get("chosen") not in (None, "base")
                for r in runs
            )
            run: dict[str, Any] = {
                "run_id": "ilr_" + secrets.token_hex(12),
                "slug": slug,
                "path": path,
                "state": "running",
                "k": max(1, min(int(k), 3)),
                "actor": actor,
                "base_hash": hashlib.sha256(content).hexdigest(),
                "sealed_hash": seal,
                "sealed_reused": reused,
                "sealed_families": sorted(c.family for c in cases if c.split == "qualification"),
                "created_at": self.clock(),
                "heartbeat_at": self.clock(),
                "estimated_calls": estimate_calls(cases, k),
                "progress": [],
                "result": None,
                "error": "",
            }
            self._live.add(run["run_id"])
            self._save(run)
        task = asyncio.get_running_loop().create_task(self._work(run, cases, front, body))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return _public(run)

    async def _solve(self, text: str, prompt: str) -> str:
        completion, _ = await self.registry.complete(
            ProviderRequest(
                messages=[Message(Role.USER, prompt)],
                system=SOLVE_SYSTEM.format(skill=text),
                max_tokens=SOLVE_MAX_TOKENS,
            ),
            self.registry.route(),
        )
        return completion.text

    async def _improve(self, instructions: str) -> str:
        completion, _ = await self.registry.complete(
            ProviderRequest(
                messages=[Message(Role.USER, instructions)],
                system=IMPROVE_SYSTEM,
                max_tokens=IMPROVE_MAX_TOKENS,
            ),
            self.registry.background("mid"),
        )
        return completion.text

    async def _work(self, run: dict[str, Any], cases: list[lp.Case], front: str, body: str) -> None:
        def on_event(kind: str, data: dict[str, Any]) -> None:
            run["progress"].append({"kind": kind, **data})
            run["heartbeat_at"] = self.clock()
            with contextlib.suppress(OSError):
                self._save(run)

        async def grade(case: lp.Case, output: str) -> lp.Grade:
            return check(case, output)

        try:
            result = await lp.Loop(
                cases,
                solve=self._solve,
                improve=self._improve,
                check=grade,
                width=3,
                on_event=on_event,
                stop=lambda: run["run_id"] in self._cancel,
            ).run(body, k=run["k"], qualification_repeats=2)
            report = dict(result.report)
            if run["sealed_reused"] and report.get("verdict") == "helped":
                # The same sealed cases already judged a candidate: a repeat proves nothing.
                report.update(verdict="inconclusive", reason="sealed_set_reused")
            run["result"] = {
                **result.summary(),
                "report": report,
                "chosen_text": front + result.versions.get(result.chosen, body),
            }
            run["state"] = "done"
        except lp.LoopStoppedError:
            run["state"], run["error"] = "cancelled", "owner_cancel"
        except lp.EngineUnavailableError as exc:
            run["state"], run["error"] = "failed", f"engine_unavailable: {exc}"[:300]
        except Exception as exc:  # a failed run is reported, nothing is applied
            logger.warning("skill improvement run failed", exc_info=True)
            run["state"], run["error"] = "failed", f"{type(exc).__name__}"[:300]
        run["finished_at"] = self.clock()
        self._cancel.discard(run["run_id"])
        with self._lock:  # the final state is on disk before the run stops being live
            with contextlib.suppress(OSError):
                self._save(run)
            self._live.discard(run["run_id"])
        with contextlib.suppress(OSError):
            self._prune()

    async def drain(self) -> None:
        """Wait for the runs of this process (tests)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    def cancel(self, run_id: str) -> dict[str, Any]:
        run = self.get(run_id)
        if run.get("state") != "running":
            raise ConflictError("the run is not running")
        self._cancel.add(run_id)
        return {"run_id": run_id, "cancelling": True}

    def apply(self, run_id: str, *, actor: str) -> dict[str, Any]:
        """The owner applies a "helped" result, only over the bytes the run started from."""
        with self._lock:
            run = self.get(run_id)
            result = run.get("result") or {}
            if run.get("state") != "done" or result.get("chosen") in (None, "base"):
                raise SkillRunError("lượt chạy này không có gì để áp dụng", reason="nothing")
            if run.get("undone_at"):
                raise SkillRunError(
                    "bản này đã được hoàn tác; chạy cải tiến lại nếu muốn dùng", reason="undone"
                )
            if run.get("applied_at"):
                return {"run_id": run_id, "applied": True, "commit": run.get("commit")}
            verdict = (result.get("report") or {}).get("verdict")
            if verdict != "helped":
                raise SkillRunError(f"kết quả là '{verdict}', giữ bản cũ", reason="verdict")
            path, content = self._skill_file(run["slug"])
            if hashlib.sha256(content).hexdigest() != run["base_hash"]:
                raise ConflictError("the skill changed since the run started")
            text = str(result["chosen_text"]).rstrip() + "\n"
            commit = self.brain.apply(
                {path: text}, message=f"eve: improve skill {run['slug']} ({actor})"
            )
            self.skills._cache = None
            run["applied_at"], run["commit"], run["applied_by"] = self.clock(), commit, actor
            run["applied_hash"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            self._save(run)
            return {"run_id": run_id, "applied": True, "commit": commit}

    def undo(self, run_id: str, *, actor: str) -> dict[str, Any]:
        with self._lock:
            run = self.get(run_id)
            if run.get("undone_at"):
                return {"run_id": run_id, "undone": True}
            if not run.get("commit"):
                raise SkillRunError("lượt chạy này chưa áp dụng", reason="not_applied")
            _path, content = self._skill_file(run["slug"])
            if hashlib.sha256(content).hexdigest() != run.get("applied_hash"):
                raise ConflictError("the skill changed after it was applied")
            self.brain.revert(str(run["commit"]))
            self.skills._cache = None
            run["undone_at"], run["undone_by"] = self.clock(), actor
            self._save(run)
            return {"run_id": run_id, "undone": True}


def _public(run: dict[str, Any]) -> dict[str, Any]:
    """What the page shows: no case answers, the chosen text only once done."""
    result = run.get("result") or {}
    report = result.get("report") or {}
    return {
        "run_id": run["run_id"],
        "slug": run.get("slug"),
        "state": run.get("state"),
        "created_at": run.get("created_at"),
        "finished_at": run.get("finished_at"),
        "estimated_calls": run.get("estimated_calls"),
        "progress": len(run.get("progress") or []),
        "error": run.get("error", ""),
        "chosen": result.get("chosen"),
        "verdict": report.get("verdict"),
        "outcomes": report.get("outcomes"),
        "p_value": report.get("p_value"),
        "regressions": report.get("regressions"),
        "base_pass_rate": report.get("base_pass_rate"),
        "candidate_pass_rate": report.get("candidate_pass_rate"),
        "chosen_text": result.get("chosen_text") if run.get("state") == "done" else None,
        "applied_at": run.get("applied_at"),
        "undone_at": run.get("undone_at"),
    }
