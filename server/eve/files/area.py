# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The "Tệp tin" page (v0.0.3 C6): every file of one Brain, not only its notes.

Like ma_nguon-mau's file manager, but the browse ceiling is always the Brain folder (Eve runs
as a server; there is no "whole drive" mode). Hidden entries (``.git``, ``.obsidian``),
symlinks and anything that would leave the Brain are refused. Every change is one git commit
of the vault, so a deletion or a rename can be undone from the history; files too large for
git (:data:`GIT_MAX_BYTES`) and the folders the vault already keeps out of git are written but
not committed, and the answer says so (``commit`` is ``None``).
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from eve.brain.notes import fold
from eve.brain.store import BrainStore, settled
from eve.core import hostos
from eve.core.errors import ConflictError, EveError, NotFoundError

#: Files the page opens in its text editor (ma_nguon-mau's list).
TEXT_EXTS = frozenset(
    [
        ".md",
        ".txt",
        ".json",
        ".yaml",
        ".yml",
        ".csv",
        ".js",
        ".ts",
        ".py",
        ".html",
        ".css",
        ".toml",
        ".ini",
        ".log",
        ".sh",
        ".bat",
        ".xml",
        ".svg",
        ".env",
        ".tsv",
        ".sql",
        ".mjs",
        ".cjs",
        ".jsx",
        ".tsx",
    ]
)
IMAGE_EXTS = frozenset([".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".avif"])
#: The editor opens text files up to this size; larger ones are offered for download.
TEXT_MAX_BYTES = 2 * 1024 * 1024
#: The content search reads text files up to this size.
SEARCH_MAX_BYTES = 1024 * 1024
SEARCH_LIMIT = 200
#: Folders the search and the zip skip (hidden folders are always skipped).
SKIP_DIRS = frozenset({"node_modules", "__pycache__", ".venv"})
#: "Tải thư mục": ask first above this size, refuse above the caps (ma_nguon-mau's values).
ZIP_WARN_BYTES = 200 * 1024 * 1024
ZIP_MAX_BYTES = 2 * 1024 * 1024 * 1024
ZIP_MAX_FILES = 20_000
#: Files larger than this stay out of git (a video would double the vault on disk).
GIT_MAX_BYTES = 25 * 1024 * 1024
#: Top folders Eve runs on: they can be opened and changed, never deleted or renamed here.
SYSTEM_FOLDERS = frozenset(
    {"memory", "skills", "agents", "workflows", "notes", "sources", "wiki", "loops", "projects"}
)
_SEGMENT = re.compile(r"^[^\x00-\x1f<>:\"\\|?*/]{1,120}$")
_UNSAFE_NAME = re.compile(r"[^\w\s.\-()\[\]]", re.UNICODE)
#: Parts of an emoji that are not symbols themselves: the joiner, the picture selector and the
#: five skin tones.
_EMOJI_PARTS = frozenset("\u200d\ufe0f\U0001f3fb\U0001f3fc\U0001f3fd\U0001f3fe\U0001f3ff")


class FilePathError(EveError):
    """A path is not allowed on the Tệp tin page."""

    code = "invalid_path"


class FolderTooLargeError(EveError):
    """A folder is above the zip caps."""

    status_code = 413
    code = "folder_too_large"


@dataclass(frozen=True)
class Entry:
    """One row of a folder listing or a search result."""

    name: str
    path: str
    kind: str  # "dir" | "file"
    size: int | None = None
    modified_at: datetime | None = None
    #: Search only: how it matched ("name" or "content"), the line and a short excerpt.
    match: str | None = None
    line: int | None = None
    snippet: str | None = None


@dataclass(frozen=True)
class TextFile:
    """A text file opened in the editor."""

    path: str
    text: str
    content_hash: str
    size: int
    modified_at: datetime


@dataclass(frozen=True)
class Change:
    """The result of a change: the paths it touched and its commit (``None``: not in git)."""

    path: str
    commit: str | None


@dataclass(frozen=True)
class FolderSize:
    """What "Tải thư mục" would pack."""

    files: int
    bytes: int
    too_large: bool
    ask_first: bool


def sanitize_name(name: str) -> str:
    """A file or folder name typed by the owner, made safe: odd characters become ``_``.

    Vietnamese letters, dots, dashes, underscores, spaces, brackets are kept, and so are emoji
    and other picture symbols, as in the name of a note (QA3-011). An accent written as a
    character of its own (names from a Mac) joins its letter instead of becoming ``_``."""

    def safe(match: re.Match[str]) -> str:
        char = match.group()
        return char if char in _EMOJI_PARTS or unicodedata.category(char) == "So" else "_"

    name = unicodedata.normalize("NFC", name)
    clean = _UNSAFE_NAME.sub(safe, name.replace("/", "_").replace("\\", "_")).strip()
    clean = clean.strip(".").strip()
    if (
        not clean
        or clean in {".", ".."}
        or not _SEGMENT.match(clean)
        or not hostos.name_fits(clean)
    ):
        raise FilePathError("invalid name", reason="invalid_name")
    return clean[:120]


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)


class FileArea:
    """Every file of one Brain, for its owner."""

    def __init__(self, store: BrainStore) -> None:
        self.store = store

    @property
    def root(self) -> Path:
        return self.store.root

    # ------------------------------------------------------------------ paths
    def normalize(self, path: str) -> str:
        """A Brain-relative path in canonical form; ``""`` is the Brain folder itself."""
        raw = path.replace("\\", "/").strip().strip("/")
        if not raw:
            return ""
        if len(raw) > 600:
            raise FilePathError("path is too long", reason="path_too_long")
        parts = PurePosixPath(raw).parts
        for part in parts:
            if (
                part in {"", ".", ".."}
                or part.startswith(".")
                or not _SEGMENT.match(part)
                or not hostos.plain_name(part)
                or not hostos.name_fits(part)
            ):
                raise FilePathError("path has a forbidden segment", reason="invalid_name")
        return "/".join(parts)

    def resolve(self, path: str) -> tuple[str, Path]:
        """The canonical path and its place on disk; symlinks and escapes are refused."""
        rel = settled(self.root, self.normalize(path))
        full = self.root / rel if rel else self.root
        for parent in [full, *full.parents]:
            if parent == self.root:
                break
            if parent.is_symlink():
                raise FilePathError("symlinks are not allowed", reason="symlink")
        if not full.resolve().is_relative_to(self.root.resolve()):
            raise FilePathError("path escapes the Brain", reason="invalid_name")
        return rel, full

    def _guard_system(self, rel: str) -> None:
        if not rel:
            raise FilePathError("the Brain folder itself cannot be changed", reason="system_folder")
        if "/" not in rel and rel.lower() in SYSTEM_FOLDERS:
            raise FilePathError(
                "Eve's own folders cannot be deleted or renamed", path=rel, reason="system_folder"
            )

    def _guard_skill(self, rel: str) -> None:
        """No new Brain skill over a system skill through Files either (QA4-008, R2-N02)."""
        from eve.skills.store import shadows_system_skill

        if shadows_system_skill(self.root, rel):
            raise FilePathError(
                "system skills cannot be replaced", path=rel, reason="system_folder"
            )

    # ------------------------------------------------------------------ reads
    def list_dir(self, path: str) -> list[Entry]:
        """The visible entries of one folder: folders first, then files, by name."""
        rel, full = self.resolve(path)
        if not full.is_dir():
            raise NotFoundError("folder not found", path=rel)
        dirs: list[Entry] = []
        files: list[Entry] = []
        with os.scandir(full) as it:
            for item in it:
                if item.name.startswith(".") or item.is_symlink():
                    continue
                child = f"{rel}/{item.name}" if rel else item.name
                stat = item.stat(follow_symlinks=False)
                when = datetime.fromtimestamp(stat.st_mtime, tz=UTC)
                if item.is_dir(follow_symlinks=False):
                    dirs.append(Entry(item.name, child, "dir", None, when))
                elif item.is_file(follow_symlinks=False):
                    files.append(Entry(item.name, child, "file", stat.st_size, when))
        key = lambda e: fold(e.name)  # noqa: E731
        return sorted(dirs, key=key) + sorted(files, key=key)

    def file_path(self, path: str) -> tuple[str, Path]:
        """An existing regular file (for download and preview)."""
        rel, full = self.resolve(path)
        if not rel or not full.is_file():
            raise NotFoundError("file not found", path=rel)
        return rel, full

    def read_text(self, path: str) -> TextFile:
        """A text file for the editor (up to :data:`TEXT_MAX_BYTES`, UTF-8)."""
        rel, full = self.file_path(path)
        size = full.stat().st_size
        if size > TEXT_MAX_BYTES:
            raise EveError("file is larger than 2 MB; download it instead", path=rel)
        data = full.read_bytes()
        if b"\x00" in data[:8192]:
            raise EveError("not a text file; download it instead", path=rel)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise EveError("not a UTF-8 text file; download it instead", path=rel) from exc
        return TextFile(rel, text, _hash(data), size, _mtime(full))

    # ----------------------------------------------------------------- writes
    def write_text(self, path: str, text: str, *, base_hash: str | None, actor: str) -> Change:
        """Save a text file. ``base_hash`` from the last read refuses a lost update (409)."""
        rel, full = self.resolve(path)
        self._guard_skill(rel)
        data = text.encode("utf-8")
        if not rel or len(data) > TEXT_MAX_BYTES:
            raise EveError("file is larger than 2 MB")
        with self.store.lock:
            if full.is_dir():
                raise FilePathError("a folder has this name", path=rel, reason="name_exists")
            if base_hash is not None:
                current = _hash(full.read_bytes()) if full.is_file() else ""
                if current != base_hash:
                    raise ConflictError("file changed since it was read", path=rel)
            full.parent.mkdir(parents=True, exist_ok=True)
            self._atomic_write(full, data)
            return Change(rel, self._commit([rel], f"eve: save {rel} ({actor})"))

    def create(self, folder: str, name: str, *, kind: str, actor: str) -> Change:
        """ "+ Thư mục" / "+ Tệp": a new empty folder or file in ``folder``."""
        parent_rel, parent = self.resolve(folder)
        if not parent.is_dir():
            raise NotFoundError("folder not found", path=parent_rel)
        clean = sanitize_name(name)
        rel = f"{parent_rel}/{clean}" if parent_rel else clean
        self._guard_skill(rel)
        _, full = self.resolve(rel)
        with self.store.lock:
            if full.exists():
                raise ConflictError(
                    "a file or folder with this name already exists",
                    path=rel,
                    reason="name_exists",
                )
            if kind == "dir":
                full.mkdir()
                (full / ".gitkeep").touch()
                keep = f"{rel}/.gitkeep"
                commit = None
                if self.store.is_git() and not self.store.repo.ignored([keep]):
                    commit = self.store.repo.commit_paths([keep], f"eve: new folder {rel}")
                return Change(rel, commit)
            full.touch()
            return Change(rel, self._commit([rel], f"eve: new file {rel} ({actor})"))

    def upload_target(self, folder: str, name: str) -> tuple[str, Path]:
        """Where an uploaded file goes: a free name in ``folder`` (``bao-cao_1.pdf`` if taken)."""
        parent_rel, parent = self.resolve(folder)
        if not parent.is_dir():
            raise NotFoundError("folder not found", path=parent_rel)
        clean = sanitize_name(name)
        stem, dot, ext = clean.rpartition(".")
        if not stem:
            stem, dot, ext = clean, "", ""
        candidate = clean
        for n in range(1, 1000):
            if not (parent / candidate).exists():
                break
            candidate = f"{stem}_{n}{dot}{ext}"
        else:
            raise ConflictError("too many files with this name")
        rel = f"{parent_rel}/{candidate}" if parent_rel else candidate
        self._guard_skill(rel)
        return self.resolve(rel)

    def place_upload(self, tmp: Path, folder: str, name: str, *, actor: str) -> Change:
        """Move a fully received upload into the Brain and commit it."""
        with self.store.lock:
            rel, full = self.upload_target(folder, name)
            hostos.replace(tmp, full)
            os.chmod(full, 0o600)  # nosemgrep  # owner-only, like every vault file
            return Change(rel, self._commit([rel], f"eve: upload {rel} ({actor})"))

    def rename(self, path: str, new_name: str, *, actor: str) -> Change:
        """Rename a file or folder inside its own folder."""
        rel, full = self.resolve(path)
        self._guard_system(rel)
        if not full.exists():
            raise NotFoundError("file not found", path=rel)
        clean = sanitize_name(new_name)
        parent = rel.rpartition("/")[0]
        target_rel = f"{parent}/{clean}" if parent else clean
        if target_rel == rel:
            return Change(rel, None)
        self._guard_skill(target_rel)
        _, target = self.resolve(target_rel)
        with self.store.lock:
            # A case-only rename on a case-insensitive disk is the same entry.
            if target.exists() and not (
                target_rel.lower() == rel.lower() and target.samefile(full)
            ):
                raise ConflictError(
                    "a file or folder with this name already exists", reason="name_exists"
                )
            before = self._tracked(rel)
            hostos.replace(full, target)
            after = self._committable(target_rel)
            commit = self._commit(before + after, f"eve: rename {rel} -> {target_rel} ({actor})")
            return Change(target_rel, commit)

    def delete(self, path: str, *, actor: str) -> Change:
        """Delete a file or a whole folder. Only what git tracked can be undone."""
        rel, full = self.resolve(path)
        self._guard_system(rel)
        with self.store.lock:
            if full.is_dir():
                before = self._tracked(rel)
                hostos.rmtree(full)
            elif full.is_file():
                before = self._tracked(rel)
                full.unlink()
            else:
                raise NotFoundError("file not found", path=rel)
            return Change(rel, self._commit(before, f"eve: delete {rel} ({actor})"))

    def unrecoverable(self, path: str) -> int:
        """How many files at or under ``path`` a delete removes for good: git does not track
        them (larger than :data:`GIT_MAX_BYTES`, or in a folder the vault keeps out of git), so
        there is nothing to undo from. The page asks this before it asks "Xoá?" (QA3-009)."""
        rel, full = self.resolve(path)
        self._guard_system(rel)
        with self.store.lock:
            if full.is_dir():
                files = [item for item, _ in self._walk(full, keep_empty_dirs=False)]
            elif full.is_file():
                files = [rel]
            else:
                raise NotFoundError("file not found", path=rel)
            tracked = set(self._tracked(rel))
        return sum(1 for item in files if item not in tracked)

    # ----------------------------------------------------------------- search
    def search(self, query: str, *, content: bool) -> list[Entry]:
        """Files of the whole Brain by name (accent-insensitive) or by text inside."""
        needle = fold(query.strip())
        if not needle or (content and len(needle) < 2):
            return []
        hits: list[Entry] = []
        for rel, full in self._walk(self.root):
            if len(hits) >= SEARCH_LIMIT:
                break
            name = rel.rpartition("/")[2]
            if not content:
                if needle in fold(name):
                    stat = full.stat()
                    hits.append(Entry(name, rel, "file", stat.st_size, _mtime(full), match="name"))
                continue
            if full.suffix.lower() not in TEXT_EXTS:
                continue
            try:
                if full.stat().st_size > SEARCH_MAX_BYTES:
                    continue
                text = full.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                folded = fold(line)
                at = folded.find(needle)
                if at >= 0:
                    start = max(0, at - 60)
                    snippet = line[start : start + 160].strip()
                    hits.append(
                        Entry(
                            name, rel, "file", full.stat().st_size, _mtime(full),
                            match="content", line=number, snippet=snippet,
                        )
                    )  # fmt: skip
                    break
        return hits

    # -------------------------------------------------------------------- zip
    def measure(self, path: str) -> FolderSize:
        """Count what a zip of ``path`` would hold, stopping as soon as a cap is passed."""
        rel, full = self.resolve(path)
        if not full.is_dir():
            raise NotFoundError("folder not found", path=rel)
        files = total = 0
        for _, item in self._walk(full, keep_empty_dirs=False):
            files += 1
            total += item.stat().st_size
            if files > ZIP_MAX_FILES or total > ZIP_MAX_BYTES:
                return FolderSize(files, total, too_large=True, ask_first=True)
        return FolderSize(files, total, too_large=False, ask_first=total > ZIP_WARN_BYTES)

    def zip_folder(self, path: str) -> tuple[str, Path]:
        """Pack a folder into a temporary .zip; the caller sends and then deletes it."""
        rel, full = self.resolve(path)
        size = self.measure(rel)
        if size.too_large:
            raise FolderTooLargeError(
                "folder is too large to download at once",
                max_files=ZIP_MAX_FILES,
                max_bytes=ZIP_MAX_BYTES,
            )
        if size.files == 0 and not any(self._walk(full, keep_empty_dirs=True)):
            raise NotFoundError("the folder is empty", path=rel)
        fd, tmp = tempfile.mkstemp(prefix="eve-zip-", suffix=".zip")
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                for child, item in self._walk(full, keep_empty_dirs=True):
                    inner = Path(child).relative_to(rel).as_posix() if rel else child
                    if item.is_dir():
                        archive.writestr(inner + "/", b"")
                    else:
                        archive.write(item, inner)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        name = (rel.rpartition("/")[2] or "brain") + ".zip"
        return name, Path(tmp)

    # ---------------------------------------------------------------- helpers
    def _walk(self, base: Path, *, keep_empty_dirs: bool = False) -> Iterator[tuple[str, Path]]:
        """Visible regular files under ``base`` (and empty folders when asked), no symlinks."""
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not d.startswith(".")
                and d not in SKIP_DIRS
                and _SEGMENT.match(d)
                and not (Path(dirpath) / d).is_symlink()
            )
            here = Path(dirpath)
            # A name Eve would refuse (a "\\" or ":" made outside Eve) is left out: inside a zip it
            # could unpack outside the chosen folder on Windows.
            visible = [n for n in sorted(filenames) if not n.startswith(".") and _SEGMENT.match(n)]
            if keep_empty_dirs and here != base and not dirnames and not visible:
                yield here.relative_to(self.root).as_posix(), here
            for name in visible:
                item = here / name
                if item.is_symlink() or not item.is_file():
                    continue
                yield item.relative_to(self.root).as_posix(), item

    @staticmethod
    def _atomic_write(full: Path, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(dir=full.parent, prefix=".eve-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            hostos.replace(tmp, full)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _tracked(self, rel: str) -> list[str]:
        """Paths git tracks at or under ``rel`` (their deletion is what gets committed)."""
        if not self.store.is_git():
            return []
        out = self.store.repo.run("ls-files", "-z", "--", rel, check=False)
        return [p for p in out.split("\0") if p]

    def _committable(self, rel: str) -> list[str]:
        """Files at or under ``rel`` that may go into git: not ignored, not too large."""
        if not self.store.is_git():
            return []
        _, full = self.resolve(rel)
        items = [(rel, full)] if full.is_file() else list(self._walk(full, keep_empty_dirs=False))
        small = [r for r, f in items if f.stat().st_size <= GIT_MAX_BYTES]
        if not small:
            return []
        skip = self.store.repo.ignored(small)
        return [p for p in small if p not in skip]

    def _commit(self, paths: list[str], message: str) -> str | None:
        """Commit ``paths`` (additions, edits, deletions) as one change."""
        if not self.store.is_git():
            return None
        wanted: list[str] = []
        for rel in paths:
            full = self.root / rel
            if full.exists():
                wanted.extend(self._committable(rel))
            else:
                wanted.append(rel)  # a deletion of a tracked path
        if not wanted:
            return None
        return self.store.repo.commit_paths(sorted(set(wanted)), message)
