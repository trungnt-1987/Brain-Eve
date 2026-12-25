# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Code to audit, uploaded as a ``.zip`` (v0.0.3 Đợt 2 PR 2F, table 4 V4).

A workspace is a folder of the Brain's private area (``<brain>/audit/<id>/``), outside the
vault and outside git: ``code/`` holds the unpacked files, ``meta.json`` the name, size and
when it goes. It is removed when the owner presses "Xoá", when an audit run finishes with
``delete_workspace`` (V4: "xoá sau khi xong"), or :data:`KEEP_DAYS` after the upload.

Unpacking is strict: no absolute paths, no ``..``, no links, no devices, at most
:data:`MAX_FILES` files and :data:`MAX_UNPACKED` bytes, and a compression ratio check against
zip bombs. Files are written new (``O_EXCL``), owner-only.

Reading (``tree``, ``read``, ``grep``) never follows a link and refuses what the secret guard
protects (``.env``, private keys ...): the file is listed with a mark, its content never reaches
a model. The code is third-party content, so the tools mark the chat as untrusted (SR-01).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat
import subprocess  # nosec B404  # runs this interpreter with fixed code (the regex search)
import sys
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from eve.core import hostos
from eve.core.errors import EveError, NotFoundError
from eve.mcp.guard import SecretGuard

KEEP_DAYS = 7
MAX_WORKSPACES = 5
MAX_FILES = 20_000
MAX_UNPACKED = 1024 * 1024 * 1024
MAX_FILE = 64 * 1024 * 1024
MAX_RATIO = 200
READ_MAX_LINES = 2000
READ_MAX_BYTES = 256 * 1024
TREE_MAX = 800
GREP_MAX = 200
GREP_FILE_MAX = 2 * 1024 * 1024
GREP_PATTERN_MAX = 200
GREP_SECONDS = 10
GREP_LINE_MAX = 1000
#: The regex search, run by a child Python (``-I -S``): JSON job on stdin, JSON list on stdout.
_GREP_CHILD = """
import json, re, sys
job = json.loads(sys.stdin.buffer.read())
regex = re.compile(job["pattern"])
found = []
for rel, path in job["files"]:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        continue
    if b"\\x00" in data[:8192]:
        continue
    for number, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        if regex.search(line[: job["line"]]):
            found.append(f"{rel}:{number}: {line.strip()[:300]}")
            if len(found) >= job["max"]:
                sys.stdout.write(json.dumps(found))
                sys.exit(0)
sys.stdout.write(json.dumps(found))
"""
SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv"})
_ID = re.compile(r"^[0-9a-f]{12}$")
_NAME = re.compile(r"[^\w .@+-]+")
_MODEL_ID = re.compile(r"^[\w.:/@+-]{1,120}$")


class WorkspaceError(EveError):
    """The upload or the request is refused; the message is shown."""

    code = "invalid_workspace"


@dataclass(frozen=True)
class Workspace:
    id: str
    name: str
    files: int
    bytes: int
    created: int
    expires: int
    root: Path
    #: Upload time in nanoseconds: orders uploads made within the same second.
    stamp: int = 0

    @property
    def code(self) -> Path:
        return self.root / "code"

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "files": self.files,
            "bytes": self.bytes,
            "created": self.created,
            "expires": self.expires,
        }


def repo_name(name: str) -> str:
    """A folder-safe name for reports (``exports/security-audit/<repo>``)."""
    stem = re.sub(r"\.zip$", "", name.strip(), flags=re.IGNORECASE)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.").lower()
    return (stem or "ma-nguon")[:60]


class AuditWorkspaces:
    """The uploaded code of one Brain."""

    def __init__(self, root: Path, guard: SecretGuard | None = None) -> None:
        self.root = root
        self.guard = guard or SecretGuard()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ listing
    def _load(self, folder: Path) -> Workspace | None:
        try:
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            return Workspace(
                id=folder.name,
                name=str(meta["name"]),
                files=int(meta["files"]),
                bytes=int(meta["bytes"]),
                created=int(meta["created"]),
                expires=int(meta["expires"]),
                root=folder,
                stamp=int(meta.get("stamp", int(meta["created"]) * 10**9)),
            )
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def all(self) -> list[Workspace]:
        self.sweep()
        if not self.root.is_dir():
            return []
        found = [
            ws
            for folder in sorted(self.root.iterdir())
            if _ID.match(folder.name) and folder.is_dir() and not folder.is_symlink()
            if (ws := self._load(folder)) is not None
        ]
        return sorted(found, key=lambda w: w.stamp, reverse=True)

    def get(self, ws_id: str) -> Workspace:
        if not _ID.match(ws_id or ""):
            raise NotFoundError("no such code workspace")
        folder = self.root / ws_id
        ws = self._load(folder) if folder.is_dir() and not folder.is_symlink() else None
        if ws is None or ws.expires < time.time():
            raise NotFoundError("no such code workspace (it may have been removed)")
        return ws

    def sweep(self, now: float | None = None) -> int:
        """Remove workspaces past their time and half-finished uploads."""
        if not self.root.is_dir():
            return 0
        now = now or time.time()
        removed = 0
        for folder in self.root.iterdir():
            if folder.is_symlink() or not folder.is_dir():
                continue
            ws = self._load(folder) if _ID.match(folder.name) else None
            stale_tmp = folder.name.startswith(".up-") and folder.stat().st_mtime < now - 3600
            if (
                (ws is not None and ws.expires < now)
                or stale_tmp
                or (ws is None and _ID.match(folder.name) and folder.stat().st_mtime < now - 3600)
            ):
                hostos.rmtree(folder, ignore_errors=True)
                removed += 1
        return removed

    def delete(self, ws_id: str) -> None:
        ws = self.get(ws_id)
        hostos.rmtree(ws.root, ignore_errors=True)

    # ------------------------------------------------------------------ settings
    def settings(self) -> dict[str, str | None]:
        """The Model the delegated roles use (bảng 2F A4); None = the chat's order of use."""
        try:
            raw = json.loads((self.root / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        provider = raw.get("provider") if isinstance(raw, dict) else None
        model = raw.get("model") if isinstance(raw, dict) else None
        ok = isinstance(provider, str) and _MODEL_ID.match(provider)
        return {
            "provider": provider if ok else None,
            "model": model if ok and isinstance(model, str) and _MODEL_ID.match(model) else None,
        }

    def save_settings(self, provider: str | None, model: str | None) -> None:
        for value in (provider, model):
            if value is not None and not _MODEL_ID.match(value):
                raise WorkspaceError("provider and model must be plain ids")
        if not provider:
            provider, model = None, None
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = self.root / ".settings.json.tmp"
            tmp.write_text(
                json.dumps({"provider": provider, "model": model}), encoding="utf-8", newline="\n"
            )
            hostos.replace(tmp, self.root / "settings.json")

    # ------------------------------------------------------------------ upload
    def create(self, upload: BinaryIO, filename: str) -> tuple[Workspace, list[str]]:
        """Unpack an uploaded ``.zip`` into a new workspace; with :data:`MAX_WORKSPACES` already
        there, the oldest are removed once the new one is ready (bảng 2F A2). Returns the new
        workspace and the names of those removed."""
        name = _NAME.sub("-", PurePosixPath(filename.replace("\\", "/")).name).strip()[:120]
        if not name.lower().endswith(".zip"):
            raise WorkspaceError("Chỉ nhận tệp .zip chứa mã nguồn.")
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            ws_id = secrets.token_hex(6)
            tmp = self.root / f".up-{ws_id}"
            tmp.mkdir(mode=0o700)
        try:
            files, size = self._unpack(upload, tmp / "code")
            now = int(time.time())
            meta = {
                "name": name,
                "files": files,
                "bytes": size,
                "created": now,
                "expires": now + KEEP_DAYS * 86400,
                "stamp": time.time_ns(),
            }
            (tmp / "meta.json").write_text(json.dumps(meta), encoding="utf-8", newline="\n")
            hostos.replace(tmp, self.root / ws_id)
        except BaseException:
            hostos.rmtree(tmp, ignore_errors=True)
            raise
        removed: list[str] = []
        with self._lock:
            others = [w for w in self.all() if w.id != ws_id]
            # Oldest first, until the new one fits under the cap.
            extra = max(0, len(others) + 1 - MAX_WORKSPACES)
            for old in sorted(others, key=lambda w: w.stamp)[:extra]:
                hostos.rmtree(old.root, ignore_errors=True)
                removed.append(old.name)
        return self.get(ws_id), removed

    @staticmethod
    def _unpack(upload: BinaryIO, dest: Path) -> tuple[int, int]:
        try:
            archive = zipfile.ZipFile(upload)
        except (zipfile.BadZipFile, OSError) as exc:
            raise WorkspaceError("Tệp không phải .zip hợp lệ.") from exc
        dest.mkdir(mode=0o700)
        root = dest.resolve()
        infos = archive.infolist()
        if len(infos) > MAX_FILES * 2:
            raise WorkspaceError(f"Tệp .zip có quá nhiều mục (tối đa {MAX_FILES} tệp).")
        # One shared top folder ("repo-main/") is dropped, as GitHub's "Download ZIP" adds it.
        names = [i.filename for i in infos if i.filename.strip("/")]
        tops = {PurePosixPath(n).parts[0] for n in names}
        top = tops.pop() if len(tops) == 1 else ""
        prefix = f"{top}/" if top not in ("", ".", "..") and all("/" in n for n in names) else ""
        files = 0
        total = 0
        for info in infos:
            raw = info.filename.replace("\\", "/")
            rel = raw[len(prefix) :] if prefix and raw.startswith(prefix) else raw
            if not rel.strip("/"):
                continue
            parts = PurePosixPath(rel).parts
            if (
                rel.startswith("/")
                or any(
                    p in ("", ".", "..") or "\x00" in p or not hostos.plain_name(p) for p in parts
                )
                or len(rel) > 400
                or (len(parts[0]) == 2 and parts[0][1] == ":")
            ):
                raise WorkspaceError(f"Đường dẫn không hợp lệ trong .zip: {raw[:120]}")
            kind = stat.S_IFMT(info.external_attr >> 16)
            if kind and kind not in (stat.S_IFREG, stat.S_IFDIR):
                continue  # links and special files never land on disk
            target = (dest / rel).resolve()
            if not target.is_relative_to(root):
                raise WorkspaceError(f"Đường dẫn không hợp lệ trong .zip: {raw[:120]}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True, mode=0o700)
                continue
            if info.file_size > MAX_FILE:
                continue  # one huge file (a dump, a binary) is left out, not fatal
            files += 1
            total += info.file_size
            if files > MAX_FILES or total > MAX_UNPACKED:
                raise WorkspaceError("Bộ mã giải nén quá lớn (tối đa 20.000 tệp, 1 GB).")
            if (
                info.compress_size
                and info.file_size / info.compress_size > MAX_RATIO
                and info.file_size > 1024 * 1024
            ):
                raise WorkspaceError("Tệp .zip nén bất thường (có thể là zip bomb).")
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = hostos.open_fd(
                target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | hostos.O_NOFOLLOW, 0o600
            )
            written = 0
            with os.fdopen(fd, "wb") as out, archive.open(info) as src:
                while chunk := src.read(1024 * 1024):
                    written += len(chunk)
                    if written > info.file_size:
                        raise WorkspaceError("Tệp .zip nén bất thường (kích thước sai).")
                    out.write(chunk)
        if files == 0:
            raise WorkspaceError("Tệp .zip không có tệp nào.")
        return files, total

    # ------------------------------------------------------------------ reading
    def _path(self, ws: Workspace, raw: str) -> tuple[str, Path]:
        rel = (raw or "").replace("\\", "/").strip().strip("/")
        parts = PurePosixPath(rel).parts if rel else ()
        if any(p in ("", ".", "..") for p in parts) or rel.startswith("/") or len(rel) > 400:
            raise WorkspaceError("path must be relative to the code folder")
        if not all(hostos.plain_name(p) for p in parts):
            raise WorkspaceError("this is another name of a file: use the one in the tree")
        full = ws.code / rel if rel else ws.code
        for parent in [full, *full.parents]:
            if parent == ws.code:
                break
            if parent.is_symlink():
                raise WorkspaceError("links are not followed")
        if not full.resolve().is_relative_to(ws.code.resolve()):
            raise WorkspaceError("path leaves the code folder")
        return rel, full

    def secret(self, rel: str) -> bool:
        return self.guard.check_path(rel) is not None

    def tree(self, ws_id: str, path: str = "", depth: int = 3) -> str:
        ws = self.get(ws_id)
        rel, full = self._path(ws, path)
        if not full.is_dir():
            raise WorkspaceError("not a folder")
        depth = max(1, min(8, depth))
        lines = [f"{ws.name} ({ws.files} tệp) / {rel or '.'}"]
        base_depth = len(full.parts)
        count = 0
        for current, dirs, files in os.walk(full, followlinks=False):
            here = Path(current)
            level = len(here.parts) - base_depth
            dirs[:] = sorted(d for d in dirs if not (here / d).is_symlink())
            if level >= depth:
                dirs[:] = []
            for name in [*(f"{d}/" for d in dirs), *sorted(files)]:
                if count >= TREE_MAX:
                    lines.append("… (còn nữa: thu hẹp bằng path hoặc depth)")
                    return "\n".join(lines)
                item = (here / name.rstrip("/")).relative_to(ws.code).as_posix()
                skipped = name.rstrip("/") in SKIP_DIRS
                mark = (
                    " [bỏ qua]"
                    if skipped
                    else (" [tệp bí mật: không đọc]" if self.secret(item) else "")
                )
                lines.append("  " * (level + 1) + name + mark)
                count += 1
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        return "\n".join(lines)

    def read(self, ws_id: str, path: str, start: int = 1, lines: int = 400) -> str:
        ws = self.get(ws_id)
        rel, full = self._path(ws, path)
        if self.secret(rel):
            raise WorkspaceError("this is a secret file (.env, key ...): only its name is shown")
        if full.is_symlink() or not full.is_file():
            raise WorkspaceError("not a file")
        start = max(1, start)
        lines = max(1, min(READ_MAX_LINES, lines))
        out: list[str] = []
        size = 0
        with full.open("rb") as handle:
            head = handle.read(8192)
            if b"\x00" in head:
                return f"{rel}: tệp nhị phân ({full.stat().st_size} byte), không hiển thị."
            handle.seek(0)
            for number, raw in enumerate(handle, start=1):
                if number < start:
                    continue
                if number >= start + lines or size > READ_MAX_BYTES:
                    out.append(f"… (còn nữa: đọc tiếp với start={number})")
                    break
                text = raw.decode("utf-8", errors="replace").rstrip("\n")
                size += len(raw)
                out.append(f"{number:>6}  {text[:2000]}")
        return f"{rel}\n" + "\n".join(out)

    def grep(self, ws_id: str, pattern: str, path: str = "", glob: str = "") -> str:
        """A Python regex over the code's text files. The match runs in a child process with a
        time limit and shorter lines (bảng 2F A6): Python's ``re`` holds the GIL, so one slow
        pattern inside eve-server would stall every Brain (security review 2F, finding 5)."""
        ws = self.get(ws_id)
        if not pattern or len(pattern) > GREP_PATTERN_MAX:
            raise WorkspaceError(f"pattern must be 1 to {GREP_PATTERN_MAX} characters")
        if re.search(r"(\([^)]*[+*][^)]*\)[+*{])|(\\\d)", pattern):
            raise WorkspaceError("nested repetition and back-references are not allowed")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise WorkspaceError(f"bad pattern: {exc}") from exc
        _, base = self._path(ws, path)
        files: list[tuple[str, str]] = []
        for current, dirs, names in os.walk(base, followlinks=False):
            here = Path(current)
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (here / d).is_symlink())
            for name in sorted(names):
                full = here / name
                rel = full.relative_to(ws.code).as_posix()
                if glob and not PurePosixPath(rel).match(glob):
                    continue
                if full.is_symlink() or self.secret(rel):
                    continue
                try:
                    st = full.stat()
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode) and st.st_size <= GREP_FILE_MAX:
                    files.append((rel, str(full)))
                if len(files) >= MAX_FILES:
                    break
        if not files:
            return "Không tìm thấy."
        job = json.dumps(
            {"pattern": pattern, "files": files, "max": GREP_MAX, "line": GREP_LINE_MAX}
        )
        try:
            done = subprocess.run(  # noqa: S603  # nosec B603  # this interpreter, fixed code
                [sys.executable, "-I", "-S", "-c", _GREP_CHILD],
                input=job.encode(),
                capture_output=True,
                timeout=GREP_SECONDS,
                env={**hostos.system_env(), "LANG": "C.UTF-8"},
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise WorkspaceError(
                f"the search took over {GREP_SECONDS} seconds: use a simpler pattern or "
                "narrow path/glob (or run grep -rnE in eve_sandbox_run)"
            ) from exc
        if done.returncode != 0:
            raise WorkspaceError("the search failed")
        found: list[str] = json.loads(done.stdout or b"[]")
        if len(found) >= GREP_MAX:
            found.append(f"… (dừng ở {GREP_MAX} kết quả: thu hẹp path/glob)")
        return "\n".join(found) if found else "Không tìm thấy."
