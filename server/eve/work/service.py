# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A working folder for a chat, the tools that work in it, and the undo (v0.1.0).

* Only subfolders of ``EVE_WORK_ROOTS`` can be pinned. The list is server configuration, empty
  turns the feature off, and the page only ever sees a root's position and a path inside it.
  A folder that holds, or sits inside, Eve's data, keys, backups or any Brain is refused.
* Four tools, offered only in a chat that has a folder: ``folder_list`` and ``folder_read``
  (read-only), ``folder_write`` and ``folder_edit`` (level ``safe``; in a chat that has read
  outside content the owner is asked first). They take relative paths only. Every call
  re-checks the folder against the roots as they are now, refuses links, hidden dirs such as
  ``.git``, secret files and anything that leaves the folder.
* A change is recorded before it is applied, with the text it replaces (encrypted). The
  "Hoàn tác" under the answer brings it back, but only when the file is still as Eve left it:
  a file the owner edited since is never overwritten.
* Text only (UTF-8, at most 1 MB a file); no shell, no deletes in this version.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import stat
import threading
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import delete, func, select

from eve.core import hostos
from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.mcp.guard import SecretGuard
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.security.audit import AuditLog
from eve.security.vault import Vault
from eve.work.models import WorkChange, WorkFolder

TOOL_NAMES = ("folder_list", "folder_read", "folder_write", "folder_edit")
MAX_FILE_BYTES = 1_000_000
MAX_LISTED = 300
#: A folder the owner makes from the picker: letters (any script), digits, space, dot, - and _.
NEW_NAME = re.compile(r"^[\w][\w .+-]{0,59}$")
MAX_DEPTH = 8
#: Kept per chat, and in all; the oldest are dropped first (their undo goes with them).
KEEP_PER_CHAT = 200
KEEP_DAYS = 30
#: Names never read or written, wherever they are in the folder.
HIDDEN = (".git", ".ssh", ".gnupg", ".aws", ".env", ".netrc", ".npmrc", ".pypirc")
_LOCK = threading.Lock()


class WorkFolderOffError(NotFoundError):
    """``EVE_WORK_ROOTS`` is empty: working folders are off."""

    code = "work_folder_off"


class WorkFolderRefusedError(EveError):
    """This folder cannot be a chat's working folder."""

    status_code = 400
    code = "work_folder_refused"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _overlaps(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


class WorkService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        vault: Vault,
        guard: SecretGuard,
        audit: AuditLog,
        *,
        others: Callable[[], list[Path]],
    ) -> None:
        self._db = db
        self._settings = settings
        self._vault = vault
        self._guard = guard
        self._audit = audit
        self._others = others

    # ------------------------------------------------------------------ roots and picking
    def roots(self) -> list[Path]:
        out: list[Path] = []
        for raw in self._settings.work_roots:
            try:
                path = Path(raw).resolve(strict=True)
            except OSError:
                continue
            if path.is_dir():
                out.append(path)
        return out

    def enabled(self) -> bool:
        return bool(self.roots())

    @staticmethod
    def _clean_rel(rel: str) -> PurePosixPath:
        if rel.startswith(("/", "\\")):
            raise WorkFolderRefusedError("invalid folder path")
        text = rel.replace("\\", "/").strip().strip("/")
        pure = PurePosixPath(text)
        if pure.is_absolute() or len(text) > 400 or "\x00" in text or ":" in text:
            raise WorkFolderRefusedError("invalid folder path")
        if any(p in {"..", "."} or p.startswith(".") for p in pure.parts):
            raise WorkFolderRefusedError("hidden folders and '..' are not allowed")
        return pure

    def _root(self, index: int) -> Path:
        found = self.roots()
        if not found:
            raise WorkFolderOffError("working folders are off (EVE_WORK_ROOTS)")
        if not 0 <= index < len(found):
            raise NotFoundError("no such folder")
        return found[index]

    def resolve(self, index: int, rel: str) -> Path:
        """The real folder for ``rel`` under root ``index``; no link may lead out of the root."""
        root = self._root(index)
        pure = self._clean_rel(rel)
        candidate = root.joinpath(*pure.parts)
        try:
            real = candidate.resolve(strict=True)
        except OSError as exc:
            raise NotFoundError("no such folder") from exc
        if real != candidate or (real != root and root not in real.parents):
            raise WorkFolderRefusedError("links are not allowed in the folder path")
        if not real.is_dir():
            raise NotFoundError("no such folder")
        return real

    def browse(self, index: int, rel: str) -> dict[str, Any]:
        """Subfolders of one folder (no files, no hidden folders) for the picker."""
        found = self.roots()
        if not found:
            return {
                "enabled": False,
                "roots": [],
                "root": 0,
                "path": "",
                "folders": [],
                "writable": False,
            }
        folder = self.resolve(index, rel)
        names: list[str] = []
        with os.scandir(folder) as it:
            for entry in sorted(it, key=lambda e: e.name.casefold()):
                if entry.name.startswith(".") or not entry.is_dir(follow_symlinks=False):
                    continue
                names.append(entry.name)
                if len(names) >= MAX_LISTED:
                    break
        return {
            "enabled": True,
            "roots": [r.name or str(i + 1) for i, r in enumerate(found)],
            "root": index,
            "path": self._clean_rel(rel).as_posix() if rel.strip("/ ") else "",
            "folders": names,
            "writable": os.access(folder, os.R_OK | os.W_OK | os.X_OK),
        }

    def make_folder(self, index: int, rel: str, name: str, *, actor: str) -> str:
        """A new empty folder inside the one being browsed, so the owner can start a project
        without a shell. Returns its path under the root."""
        clean = (name or "").strip()
        if not NEW_NAME.match(clean) or clean.endswith((".", " ")):
            raise WorkFolderRefusedError("use letters, digits, spaces, dots, - and _ (up to 60)")
        parent = self.resolve(index, rel)
        self._check_free(parent)
        target = parent / clean
        if target.exists() or target.is_symlink():
            raise ConflictError("a folder with this name already exists")
        try:
            target.mkdir(mode=0o775)
        except OSError as exc:
            raise WorkFolderRefusedError("Eve cannot create a folder here") from exc
        inside = self._clean_rel(rel).joinpath(clean) if rel.strip("/ ") else PurePosixPath(clean)
        self._audit.record("chat.work_folder.create", "success", actor=actor, target=clean)
        return inside.as_posix()

    def _check_free(self, folder: Path) -> None:
        own = [
            self._settings.data_dir,
            self._settings.resolved_master_key_file.parent,
            self._settings.resolved_backup_dir,
            self._settings.brains_dir,
            *self._others(),
        ]
        for path in own:
            try:
                real = Path(path).resolve()
            except OSError:  # pragma: no cover
                continue
            if _overlaps(folder, real):
                raise WorkFolderRefusedError("this folder holds Eve's own data, keys or Brains")
        if not os.access(folder, os.R_OK | os.W_OK | os.X_OK):
            raise WorkFolderRefusedError("Eve cannot read and write this folder")

    # ------------------------------------------------------------------ the pin
    def pin(self, conversation_id: str, index: int, rel: str, *, actor: str) -> dict[str, Any]:
        """Pin a folder to a chat (the caller has checked that the chat is the owner's)."""
        folder = self.resolve(index, rel)
        if folder == self._root(index):
            raise WorkFolderRefusedError("choose a folder inside the allowed folder")
        self._check_free(folder)
        with self._db.session() as session:
            row = session.get(WorkFolder, conversation_id)
            if row is None:
                session.add(WorkFolder(conversation_id=conversation_id, path=str(folder)))
            else:
                row.path = str(folder)
        self._audit.record(
            "chat.work_folder.set",
            "success",
            actor=actor,
            target=f"{conversation_id}:{folder.name}",
        )
        return {"name": folder.name, "exists": True}

    def unpin(self, conversation_id: str, *, actor: str) -> None:
        """Let go of the folder. Nothing on disk is touched; the recorded changes stay."""
        with self._db.session() as session:
            session.execute(delete(WorkFolder).where(WorkFolder.conversation_id == conversation_id))
        self._audit.record("chat.work_folder.clear", "success", actor=actor, target=conversation_id)

    def info(self, conversation_id: str) -> dict[str, Any] | None:
        """``{name, exists}`` of the chat's folder (never the path), or None."""
        with self._db.session() as session:
            row = session.get(WorkFolder, conversation_id)
            path = Path(row.path) if row else None
        if path is None:
            return None
        return {"name": path.name, "exists": self._folder(path) is not None}

    def _folder(self, path: Path) -> Path | None:
        """The pinned folder if it is still inside a root, still there, still allowed."""
        try:
            real = path.resolve(strict=True)
        except OSError:
            return None
        if real != path or not real.is_dir():
            return None
        if not any(real != root and root in real.parents for root in self.roots()):
            return None
        try:
            self._check_free(real)
        except EveError:
            return None
        return real

    def folder_of(self, conversation_id: str | None) -> Path | None:
        if not conversation_id:
            return None
        with self._db.session() as session:
            row = session.get(WorkFolder, conversation_id)
            path = Path(row.path) if row else None
        return self._folder(path) if path else None

    def has_folder(self, conversation_id: str) -> bool:
        with self._db.session() as session:
            return session.get(WorkFolder, conversation_id) is not None

    # ------------------------------------------------------------------ paths inside the folder
    def _inside(self, folder: Path, raw: str, *, must_exist: bool) -> tuple[Path, str]:
        """``(real path, relative text)`` of ``raw`` inside ``folder``; raises ToolError."""
        text = str(raw or "").replace("\\", "/").strip()
        if not text or len(text) > 400 or "\x00" in text or ":" in text or text.startswith("/"):
            raise ToolError("use a path inside the working folder, such as notes/plan.md")
        pure = PurePosixPath(text)
        if any(p in {"", ".", ".."} for p in pure.parts):
            raise ToolError("'..' is not allowed")
        if len(pure.parts) > MAX_DEPTH:
            raise ToolError("path is too deep")
        for part in pure.parts:
            if part.casefold() in HIDDEN or part.startswith(".git") or not hostos.plain_name(part):
                raise ToolError(f"'{part}' is protected")
        current = folder
        for part in pure.parts:
            current = current / part
            try:
                st = current.lstat()
            except FileNotFoundError:
                if must_exist:
                    raise ToolError("no such file or folder") from None
                # A file or folder still to be created: nothing below it exists yet.
                current = folder.joinpath(*pure.parts)
                break
            except OSError as exc:
                raise ToolError("cannot read this path") from exc
            if stat.S_ISLNK(st.st_mode) or _is_link_like(st):
                raise ToolError("links are not followed")
        reason = self._guard.check_path(str(current))
        if reason:
            raise ToolError(f"blocked by the secret guard: {reason}")
        if folder not in current.parents:
            raise ToolError("path is outside the working folder")
        return current, pure.as_posix()

    # ------------------------------------------------------------------ the four tools
    def _need(self, ctx: ToolContext) -> Path:
        folder = self.folder_of(ctx.conversation_id)
        if folder is None:
            raise ToolError("this chat has no working folder, or it is not available now")
        return folder

    def list_dir(self, ctx: ToolContext, raw: str) -> str:
        folder = self._need(ctx)
        base = folder
        if str(raw or "").strip() not in {"", "."}:
            base, _ = self._inside(folder, raw, must_exist=True)
        if not base.is_dir():
            raise ToolError("not a folder")
        lines = []
        with os.scandir(base) as it:
            for i, entry in enumerate(sorted(it, key=lambda e: e.name.casefold())):
                if i >= MAX_LISTED:
                    lines.append("…")
                    break
                if entry.name.casefold() in HIDDEN or entry.name.startswith(".git"):
                    continue
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    lines.append(f"dir   {entry.name}/")
                else:
                    lines.append(f"{entry.stat().st_size:>8}  {entry.name}")
        return "\n".join(lines) or "(empty)"

    def read(self, ctx: ToolContext, raw: str, offset: int, max_chars: int) -> str:
        folder = self._need(ctx)
        path, rel = self._inside(folder, raw, must_exist=True)
        if not path.is_file():
            raise ToolError("not a file")
        with path.open("rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise ToolError("file is too large (1 MB at most)")
        if b"\x00" in data[:4096]:
            raise ToolError("binary files are not supported")
        text = data.decode("utf-8", errors="replace")
        page = text[max(offset, 0) : max(offset, 0) + max_chars]
        return f"{rel} ({len(text)} characters)\n\n{page}"

    def _record(
        self, conversation_id: str, rel: str, kind: str, before: bytes | None, after: bytes
    ) -> int:
        with self._db.session() as session:
            row = WorkChange(
                conversation_id=conversation_id,
                rel_path=rel,
                kind=kind,
                before=self._vault.encrypt(before.decode("utf-8")) if before is not None else None,
                before_sha=sha(before) if before is not None else None,
                after_sha=sha(after),
                created_at=utcnow(),
            )
            session.add(row)
            session.flush()
            change = int(row.id)
            # The oldest changes of the chat and the ones past their days go; their undo with them.
            old = session.scalars(
                select(WorkChange.id)
                .where(WorkChange.conversation_id == conversation_id)
                .order_by(WorkChange.id.desc())
                .offset(KEEP_PER_CHAT)
            ).all()
            if old:
                session.execute(delete(WorkChange).where(WorkChange.id.in_(old)))
        return change

    def write(self, ctx: ToolContext, raw: str, content: str) -> Receipt:
        folder = self._need(ctx)
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise ToolError("file is too large (1 MB at most)")
        path, rel = self._inside(folder, raw, must_exist=False)
        before: bytes | None = None
        if path.exists():
            if not path.is_file():
                raise ToolError("that is a folder")
            before = path.read_bytes()
            if len(before) > MAX_FILE_BYTES or b"\x00" in before[:4096]:
                raise ToolError("the existing file is binary or too large to replace")
        with _LOCK:
            kind = "modify" if before is not None else "create"
            change = self._record(ctx.conversation_id or "", rel, kind, before, data)
            self._put(folder, path, data)
        verb = "sửa" if before is not None else "tạo"
        return Receipt(
            text=f"Saved {rel} ({len(data)} bytes).",
            label=f"Đã {verb} tệp «{rel}»",
            undo={"kind": "folder", "id": str(change)},
        )

    def edit(self, ctx: ToolContext, raw: str, old: str, new: str) -> Receipt:
        folder = self._need(ctx)
        path, rel = self._inside(folder, raw, must_exist=True)
        if not path.is_file():
            raise ToolError("not a file")
        before = path.read_bytes()
        if len(before) > MAX_FILE_BYTES or b"\x00" in before[:4096]:
            raise ToolError("binary or too large")
        text = before.decode("utf-8", errors="replace")
        if not old:
            raise ToolError("old must not be empty")
        count = text.count(old)
        if count != 1:
            raise ToolError(
                "old text not found" if count == 0 else f"old text appears {count} times; add more"
            )
        data = text.replace(old, new, 1).encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise ToolError("file is too large (1 MB at most)")
        with _LOCK:
            change = self._record(ctx.conversation_id or "", rel, "modify", before, data)
            self._put(folder, path, data)
        return Receipt(
            text=f"Edited {rel}.",
            label=f"Đã sửa tệp «{rel}»",
            undo={"kind": "folder", "id": str(change)},
        )

    @staticmethod
    def _put(folder: Path, path: Path, data: bytes) -> None:
        """Write through a temp file in the same folder and rename it into place."""
        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)
        real_parent = parent.resolve(strict=True)
        if real_parent != folder and folder not in real_parent.parents:
            raise ToolError("path is outside the working folder")
        tmp = real_parent / f".eve-{os.urandom(6).hex()}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | hostos.O_NOFOLLOW
        fd = hostos.open_fd(tmp, flags, 0o644)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            hostos.replace(tmp, real_parent / path.name)
        finally:
            tmp.unlink(missing_ok=True)

    # ------------------------------------------------------------------ undo
    def undo(self, conversation_id: str, change_id: int, *, actor: str) -> None:
        """Take one change back, only if the file is still as Eve left it."""
        with _LOCK, self._db.session() as session:
            row = session.get(WorkChange, change_id)
            if row is None or row.conversation_id != conversation_id:
                raise NotFoundError("this change is not kept any more")
            if row.undone_at is not None:
                raise ConflictError("already undone")
            later = session.scalar(
                select(func.count())
                .select_from(WorkChange)
                .where(
                    WorkChange.conversation_id == conversation_id,
                    WorkChange.rel_path == row.rel_path,
                    WorkChange.id > row.id,
                    WorkChange.undone_at.is_(None),
                )
            )
            if later:
                raise ConflictError("a later change touched this file; undo that one first")
            folder = self.folder_of(conversation_id)
            if folder is None:
                raise ConflictError("the working folder is not available")
            try:
                path, _ = self._inside(folder, row.rel_path, must_exist=False)
            except ToolError as exc:
                raise ConflictError(str(exc)) from exc
            current = path.read_bytes() if path.is_file() else None
            if current is None or sha(current) != row.after_sha:
                raise ConflictError("the file changed after this; it was left as it is")
            if row.kind == "create":
                path.unlink()
            else:
                if row.before is None:  # pragma: no cover - a modify always has its text
                    raise ConflictError("the earlier text is not kept")
                self._put(folder, path, self._vault.decrypt(row.before).encode("utf-8"))
            row.undone_at = utcnow()
        self._audit.record(
            "work.undo", "success", actor=actor, target=f"{conversation_id}:{change_id}"
        )

    def changes(self, conversation_id: str) -> list[dict[str, Any]]:
        """What Eve changed in this chat, newest first (never a path outside the folder)."""
        with self._db.session() as session:
            rows = session.scalars(
                select(WorkChange)
                .where(WorkChange.conversation_id == conversation_id)
                .order_by(WorkChange.id.desc())
                .limit(KEEP_PER_CHAT)
            ).all()
            return [
                {
                    "id": r.id,
                    "path": r.rel_path,
                    "kind": r.kind,
                    "at": r.created_at.isoformat(),
                    "undone": r.undone_at is not None,
                }
                for r in rows
            ]

    def purge_old(self) -> int:
        """Drop kept changes older than ``KEEP_DAYS`` (called at start-up)."""
        from datetime import timedelta

        with self._db.session() as session:
            cutoff = utcnow() - timedelta(days=KEEP_DAYS)
            result = session.execute(delete(WorkChange).where(WorkChange.created_at < cutoff))
            return int(getattr(result, "rowcount", 0) or 0)

    # ------------------------------------------------------------------ registration
    def tools(self) -> list[Tool]:
        if not self.enabled():
            return []

        async def run(fn: Callable[..., Any], *args: Any) -> Any:
            return await asyncio.to_thread(fn, *args)

        async def list_handler(args: dict[str, Any], ctx: ToolContext) -> str:
            return str(await run(self.list_dir, ctx, str(args.get("path", ""))))

        async def read_handler(args: dict[str, Any], ctx: ToolContext) -> str:
            try:
                offset = int(args.get("offset", 0))
                max_chars = max(1, min(int(args.get("max_chars", 20000)), 200_000))
            except (TypeError, ValueError) as exc:
                raise ToolError("offset and max_chars must be integers") from exc
            return str(await run(self.read, ctx, str(args.get("path", "")), offset, max_chars))

        async def write_handler(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            content = args.get("content")
            if not isinstance(content, str):
                raise ToolError("content must be text")
            receipt: Receipt = await run(self.write, ctx, str(args.get("path", "")), content)
            return receipt

        async def edit_handler(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            old, new = args.get("old"), args.get("new")
            if not isinstance(old, str) or not isinstance(new, str):
                raise ToolError("old and new must be text")
            receipt: Receipt = await run(self.edit, ctx, str(args.get("path", "")), old, new)
            return receipt

        path = {"type": "string", "description": "Relative path inside the working folder."}
        return [
            Tool(
                name="folder_list",
                description="List a folder inside this chat's working folder (default: its top).",
                parameters={"type": "object", "properties": {"path": path}},
                level=Level.READONLY,
                source="builtin",
                handler=list_handler,
            ),
            Tool(
                name="folder_read",
                description="Read a text file of this chat's working folder.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": path,
                        "offset": {"type": "integer", "minimum": 0},
                        "max_chars": {"type": "integer", "minimum": 1, "maximum": 200000},
                    },
                    "required": ["path"],
                },
                level=Level.READONLY,
                source="builtin",
                handler=read_handler,
            ),
            Tool(
                name="folder_write",
                description=(
                    "Create or overwrite a UTF-8 text file in this chat's working folder "
                    "(1 MB at most). The owner can undo it."
                ),
                parameters={
                    "type": "object",
                    "properties": {"path": path, "content": {"type": "string"}},
                    "required": ["path", "content"],
                },
                level=Level.SAFE,
                source="builtin",
                handler=write_handler,
                guard_tainted=True,
            ),
            Tool(
                name="folder_edit",
                description=(
                    "Replace one exact piece of text (it must appear once) in a file of this "
                    "chat's working folder. The owner can undo it."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "path": path,
                        "old": {"type": "string"},
                        "new": {"type": "string"},
                    },
                    "required": ["path", "old", "new"],
                },
                level=Level.SAFE,
                source="builtin",
                handler=edit_handler,
                guard_tainted=True,
            ),
        ]


def _is_link_like(st: os.stat_result) -> bool:
    """A Windows junction or reparse point (``lstat`` shows it, ``is_symlink`` may not)."""
    return bool(getattr(st, "st_file_attributes", 0) & 0x400)
