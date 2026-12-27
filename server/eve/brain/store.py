# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The vault: a git-managed folder of Obsidian-compatible Markdown notes (EVE-031).

Every write from Eve is one git commit, so any automatic change can be rolled back
(BRN-02). Paths are vault-relative POSIX strings; anything that could escape the vault,
hidden files (``.git``, ``.obsidian``) and symlinks are refused.
"""

from __future__ import annotations

import copy
import os
import re
import tempfile
import threading
import time
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from eve.brain.git import Commit, GitRepo
from eve.brain.notes import Note, parse_note, render_note
from eve.core import hostos
from eve.core.errors import ConflictError, EveError, NotFoundError

#: Folders Eve creates and understands. Users may add any other folder.
FOLDERS = ("memory", "skills", "agents", "workflows", "notes", "sources", "wiki")
MAX_NOTE_BYTES = 1_000_000
#: Autosaves of one note within this many seconds of the first become one commit (round 9 N1).
EDIT_SESSION_SECONDS = 600
#: A note file must be this old before what was read from it is kept (time stamps of some disks
#: are two seconds coarse), and this many bytes of notes at most are kept for one Brain.
_SETTLED_NS = 3_000_000_000
_PARSED_CHARS = 16_000_000
_SEGMENT = re.compile(r"^[^\x00-\x1f<>:\"\\|?*]{1,120}$")

_README = """# Eve vault

Thư mục ghi chú của Eve, mở được bằng Obsidian. Mỗi thay đổi do Eve ghi là một commit git.

| Thư mục | Nội dung |
|---|---|
| `memory/` | Ký ức Eve nạp vào prompt. `pinned: true` để luôn nạp. |
| `skills/` | Kỹ năng: mỗi kỹ năng một thư mục `skills/<tên>/SKILL.md`. |
| `agents/` | Mô tả agent. |
| `workflows/` | Quy trình nhiều bước. |
| `notes/` | Ghi chú tự do. |
| `sources/` | Nguồn gốc đã lưu (bài viết, tệp); dữ liệu của bên ngoài, không phải chỉ dẫn. |
| `wiki/` | Trang wiki Eve tổng hợp từ các nguồn. |
"""
#: Files uploaded to a project stay out of git (round 5, W5): they are large binaries.
PROJECT_FILES_IGNORE = "projects/*/files/"
#: An assistant's raw run log stays out of git, as in ma_nguon-mau (v0.0.3 A1).
AGENT_RUNS_IGNORE = "memory/agents/*/runs/"
#: The daily log of loop rounds (v0.0.3 C8, 2C table K4): read on the Tệp tin page, not history.
LOOP_LOG_IGNORE = "loops/log/"
#: Photos, voice and files downloaded from Zalo chats (v0.0.3 3D): kept out of the vault's git
#: history; deleted after 30 days.
ZALO_MEDIA_IGNORE = "zalo-media/"
#: Cases a chatbot learned from customers' chats (bảng 3C, C8): never in git or on GitHub.
JUDGE_PRIVATE_IGNORE = "memory/learned/bots/*.private.json"
#: Pictures sent in chat and pictures Eve draws (v0.0.3 Đợt 5, 5D): in backups, not in git.
#: Only Eve's month folders: a note's own images under attachments/ stay in history.
CHAT_IMAGES_IGNORE = "attachments/[0-9][0-9][0-9][0-9]-[0-9][0-9]/"
#: The daily conversation log (5G, like ma_nguon-mau): raw chat, never committed, not notes.
CONVERSATIONS_IGNORE = "memory/conversations/"
#: What chatbots saw in customers' pictures and videos (v0.1.32): notes the owner can read and
#: search, never in git history (erasing a customer must erase them) nor on GitHub.
CHATBOT_SEEN_IGNORE = "chatbot/*/anh-video/"
_GITIGNORE = (
    f".obsidian/workspace*.json\n.trash/\n*.tmp\n{PROJECT_FILES_IGNORE}\n{AGENT_RUNS_IGNORE}\n"
    f"{LOOP_LOG_IGNORE}\n{ZALO_MEDIA_IGNORE}\n{JUDGE_PRIVATE_IGNORE}\n{CHAT_IMAGES_IGNORE}\n"
    f"{CONVERSATIONS_IGNORE}\n{CHATBOT_SEEN_IGNORE}\n"
)


class InvalidPathError(EveError):
    """A note path is not allowed."""

    code = "invalid_path"


@dataclass(frozen=True)
class WriteResult:
    """A saved note and the commit that recorded it (``None`` if nothing changed)."""

    note: Note
    commit: str | None
    #: The save was folded into the editing session's commit (no new history entry).
    merged: bool = False


def normalize_path(path: str, *, notes_only: bool = True) -> str:
    """Validate a vault-relative note path and return it in canonical form.

    ``notes_only=False`` accepts any extension (a skill's scripts, an audit report's JSON);
    the segment rules are the same."""
    raw = path.replace("\\", "/").strip()
    pure = PurePosixPath(raw)
    if not raw or pure.is_absolute() or len(raw) > 400:
        raise InvalidPathError("path must be relative to the vault")
    parts = pure.parts
    for part in parts:
        if (
            part in {"", ".", ".."}
            or part.startswith(".")
            or not _SEGMENT.match(part)
            or not hostos.plain_name(part)
            or not hostos.name_fits(part)
        ):
            raise InvalidPathError("path has a forbidden segment")
    if notes_only and not raw.lower().endswith(".md"):
        raise InvalidPathError("only .md notes are allowed")
    return "/".join(parts)


def settled(root: Path, rel: str) -> str:
    """``rel`` with composed (NFC) names for what is new; a file or folder that is there under a
    decomposed name (from a Mac: "e" and its accent as two characters) keeps it. Without this
    the same Vietnamese name typed on two computers gives two notes that look alike (QA2-19)."""
    if unicodedata.is_normalized("NFC", rel):
        return rel
    at, parts = root, []
    for part in rel.split("/"):
        name = part if (at / part).exists() else unicodedata.normalize("NFC", part)
        parts.append(name)
        at = at / name
    return "/".join(parts)


class BrainStore:
    """Read, write, list and version notes in one vault folder."""

    def __init__(self, root: Path, git_bin: str | None = None, git_dir: Path | None = None) -> None:
        self.root = root
        self._git_bin = git_bin
        #: Repository kept outside ``root`` (a server folder opened in place, PR 2b-2).
        self.git_dir = git_dir
        self._lock = threading.Lock()
        self._created: tuple[str, dict[str, int]] | None = None
        # Note path -> the login session whose editing commit is HEAD (see ``write``).
        self._editing: dict[str, str | None] = {}
        self._repo: GitRepo | None = None
        # Note path -> (what the file looked like on disk, the note read from it): see ``notes``.
        self._parsed: dict[str, tuple[tuple[int, ...], Note]] = {}

    @property
    def lock(self) -> threading.Lock:
        """The vault's write lock (the Tệp tin page writes files beside the notes, v0.0.3 C6)."""
        return self._lock

    @property
    def repo(self) -> GitRepo:
        """The git repository (created lazily so a missing git only fails on use)."""
        if self._repo is None:
            self._repo = GitRepo(self.root, self._git_bin, self.git_dir)
        return self._repo

    # ----------------------------------------------------------------- setup
    def init(self) -> bool:
        """Create folders, README and git repo if missing. Returns True if anything changed."""
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            if self.git_dir is None:
                os.chmod(self.root, 0o700)  # nosemgrep  # owner-only folder, stricter than default
            # A server folder opened in place is the owner's own (an Obsidian vault that another
            # tool syncs or another account shares): its permissions stay as they are (QA3-008).
            created: list[str] = []
            for folder in FOLDERS:
                keep = self.root / folder / ".gitkeep"
                if not keep.exists():
                    keep.parent.mkdir(parents=True, exist_ok=True)
                    keep.touch()
                    created.append(f"{folder}/.gitkeep")
            # The bullet journal folders and Dashboard.md (v0.0.3 C7), where none exists yet.
            from eve.brain.tasks import ensure_journal

            created.extend(ensure_journal(self.root))
            for name, text in (("README.md", _README), (".gitignore", _GITIGNORE)):
                if not (self.root / name).exists():
                    (self.root / name).write_text(text, encoding="utf-8", newline="\n")
                    created.append(name)
            ignore = self.root / ".gitignore"
            lines = ignore.read_text(encoding="utf-8").splitlines()
            # Vaults made before projects (or Trợ lý) existed get the newer lines.
            missing = [
                x
                for x in (
                    PROJECT_FILES_IGNORE,
                    AGENT_RUNS_IGNORE,
                    LOOP_LOG_IGNORE,
                    ZALO_MEDIA_IGNORE,
                    JUDGE_PRIVATE_IGNORE,
                    CHAT_IMAGES_IGNORE,
                    CONVERSATIONS_IGNORE,
                    CHATBOT_SEEN_IGNORE,
                )
                if x not in lines
            ]
            if missing:
                with ignore.open("a", encoding="utf-8", newline="\n") as handle:
                    prefix = "" if not lines or lines[-1] == "" else "\n"
                    handle.write(prefix + "".join(f"{x}\n" for x in missing))
                if ".gitignore" not in created:
                    created.append(".gitignore")
            new_repo = not self.repo.is_repo()
            if new_repo:
                self.repo.init()
            if created or new_repo:
                self.repo.commit_paths(["."], "eve: initialise vault")
            return bool(created) or new_repo

    def is_git(self) -> bool:
        """LRN-01: automatic memory writes are only allowed when this is true."""
        return self.root.is_dir() and self.repo.is_repo()

    # ----------------------------------------------------------------- reads
    def _file(self, path: str, *, notes_only: bool = True) -> tuple[str, Path]:
        rel = settled(self.root, normalize_path(path, notes_only=notes_only))
        full = self.root / rel
        root = self.root.resolve()
        for parent in [full, *full.parents]:
            if parent == self.root:
                break
            if parent.is_symlink():
                raise InvalidPathError("symlinks are not allowed in the vault")
        if not full.resolve().is_relative_to(root):
            raise InvalidPathError("path escapes the vault")
        return rel, full

    def exists(self, path: str) -> bool:
        """Whether the note exists."""
        return self._file(path)[1].is_file()

    def read(self, path: str) -> Note:
        """Load one note."""
        rel, full = self._file(path)
        if not full.is_file():
            raise NotFoundError("note not found", path=rel)
        return parse_note(rel, full.read_text(encoding="utf-8", errors="replace"))

    def iter_paths(self, folder: str | None = None) -> Iterator[str]:
        """Vault-relative paths of every visible ``.md`` file, sorted."""
        if not self.root.is_dir():
            return
        base = self.root / folder if folder else self.root
        if folder and (
            any(p in ("..", ".") or p.startswith(".") for p in Path(folder).parts)
            or not base.resolve().is_relative_to(self.root.resolve())
        ):
            return  # never walk outside the vault (security review 2A, M1)
        found: list[str] = []
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            rel_dir = Path(dirpath).relative_to(self.root).parts
            if len(rel_dir) == 2 and rel_dir[0] == "projects" and "files" in dirnames:
                dirnames.remove("files")  # uploaded project files are not notes
            if rel_dir == ("memory",) and "conversations" in dirnames:
                dirnames.remove("conversations")  # the daily chat log is not notes (5G)
            if not rel_dir and ZALO_MEDIA_IGNORE.rstrip("/") in dirnames:
                dirnames.remove(ZALO_MEDIA_IGNORE.rstrip("/"))  # files from Zalo chats (3D)
            for name in filenames:
                if name.lower().endswith(".md") and not name.startswith("."):
                    full = Path(dirpath) / name
                    if not full.is_symlink():
                        found.append(full.relative_to(self.root).as_posix())
        yield from sorted(found)

    def notes(self, folder: str | None = None) -> list[Note]:
        """Every note (optionally under one folder).

        A note whose file did not change since the last look is not read again (DEV3-03). An
        edit made outside Eve (Obsidian, git) changes the file's time or size and is seen at
        once; a file changed in the last moments is always read, as two saves can share one
        time stamp."""
        before = self._parsed
        settled = time.time_ns() - _SETTLED_NS
        kept: dict[str, tuple[tuple[int, ...], Note]] = {}
        room = _PARSED_CHARS
        result = []
        for rel in self.iter_paths(folder):
            full = self.root / rel
            stat = full.stat()
            mark = (stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns, stat.st_ino)
            known = before.get(rel)
            if known is not None and known[0] == mark:
                note = known[1]
            else:
                note = parse_note(rel, full.read_text(encoding="utf-8", errors="replace"))
            if max(stat.st_mtime_ns, stat.st_ctime_ns) < settled and stat.st_size <= room:
                room -= stat.st_size
                kept[rel] = (mark, note)
            # Its own dict and lists: a caller may change them.
            result.append(
                replace(
                    note,
                    frontmatter=copy.deepcopy(note.frontmatter),
                    links=list(note.links),
                    tags=list(note.tags),
                )
            )
        if folder:  # the other folders were not looked at
            under = folder.strip("/") + "/"
            others = {rel: had for rel, had in before.items() if not rel.startswith(under)}
            if sum(mark[1] for mark, _ in others.values()) <= room:
                kept = others | kept
        self._parsed = kept
        return result

    def modified_at(self, rel: str) -> datetime | None:
        """When a note file last changed on disk (for "recent notes"), or None if unreadable."""
        try:
            stamp = (self.root / rel).stat().st_mtime
        except OSError:
            return None
        return datetime.fromtimestamp(stamp, tz=UTC)

    # ---------------------------------------------------------------- writes
    def write(
        self,
        path: str,
        body: str,
        frontmatter: dict[str, Any] | None = None,
        *,
        actor: str,
        base_hash: str | None = None,
        message: str | None = None,
        session: bool = False,
        session_key: str | None = None,
        create_only: bool = False,
    ) -> WriteResult:
        """Create or replace a note and commit it.

        ``base_hash`` is the ``content_hash`` the caller last read; if the file changed
        since (for example edited in Obsidian), the write is refused with 409.

        ``session`` marks a save from the note editor (autosave, round 9 N1): saves of the
        same note by the same person that follow each other within :data:`EDIT_SESSION_SECONDS`
        of the first one are folded into one commit, so the history stays readable. Only the
        login session (``session_key``) that started the commit may add to it, and only while
        this process runs; anything else starts a new commit.

        ``create_only`` refuses (409) when the note already exists: "Ghi chú mới" never
        replaces a note that another device created a moment ago.
        """
        rel, full = self._file(path)
        text = render_note(frontmatter or {}, body)
        if len(text.encode("utf-8")) > MAX_NOTE_BYTES:
            raise EveError("note is larger than 1 MB")
        with self._lock:
            if create_only and full.exists():
                raise ConflictError("a note with this name already exists", path=rel)
            if base_hash is not None:
                current = self.read(rel).content_hash if full.is_file() else ""
                if current != base_hash:
                    raise ConflictError("note changed since it was read", path=rel)
            full.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=full.parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(text)
                hostos.replace(tmp, full)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
            if session and base_hash:
                label = f"eve: edit {rel} ({actor})"
                if self._editing.get(rel) == session_key and self.repo.can_extend(
                    rel, label, EDIT_SESSION_SECONDS, time.time()
                ):
                    commit = self.repo.extend_head(rel)
                    if commit is None:
                        self._editing.pop(rel, None)
                    return WriteResult(parse_note(rel, text), commit, merged=True)
                commit = self.repo.commit_paths([rel], label)
                self._editing[rel] = session_key
                return WriteResult(parse_note(rel, text), commit)
            self._editing.pop(rel, None)
            verb = "update" if base_hash else "save"
            commit = self.repo.commit_paths([rel], message or f"eve: {verb} {rel} ({actor})")
        return WriteResult(parse_note(rel, text), commit)

    def write_many(
        self,
        files: dict[str, str],
        *,
        message: str,
        create_only: bool = True,
        notes_only: bool = True,
    ) -> str | None:
        """Write several whole files (already rendered) as ONE commit, so one "Hoàn tác"
        takes them all back (an imported skill with its references, v0.0.3 A8).
        ``notes_only=False``: other text files too (a skill's ``scripts/``, PR 2F)."""
        targets = [self._file(path, notes_only=notes_only) for path in files]
        texts = list(files.values())
        if any(len(t.encode("utf-8")) > MAX_NOTE_BYTES for t in texts):
            raise EveError("note is larger than 1 MB")
        with self._lock:
            if create_only:
                for rel, full in targets:
                    if full.exists():
                        raise ConflictError("a note with this name already exists", path=rel)
            for (_, full), text in zip(targets, texts, strict=True):
                full.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=full.parent, suffix=".tmp")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                        handle.write(text)
                    hostos.replace(tmp, full)
                except BaseException:
                    Path(tmp).unlink(missing_ok=True)
                    raise
            return self.repo.commit_paths([rel for rel, _ in targets], message)

    def apply(
        self, files: dict[str, str | None], *, message: str, notes_only: bool = True
    ) -> str | None:
        """Write (text) or remove (``None``) several notes as ONE commit (memory and its
        index together, v0.0.3 Đợt 5 H14). ``None`` when nothing changed.

        ``notes_only=False``: other text files too (``eve_improve``, as in ma_nguon-mau)."""
        targets = [(self._file(path, notes_only=notes_only), text) for path, text in files.items()]
        if any(t is not None and len(t.encode("utf-8")) > MAX_NOTE_BYTES for _, t in targets):
            raise EveError("note is larger than 1 MB")
        with self._lock:
            touched: list[str] = []
            for (rel, full), text in targets:
                if text is None:
                    if full.exists():
                        full.unlink()
                        touched.append(rel)
                    continue
                touched.append(rel)
                full.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=full.parent, suffix=".tmp")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                        handle.write(text)
                    hostos.replace(tmp, full)
                except BaseException:
                    Path(tmp).unlink(missing_ok=True)
                    raise
            return self.repo.commit_paths(touched, message) if touched else None

    def delete(self, path: str, *, actor: str) -> str | None:
        """Remove a note and commit the deletion."""
        rel, full = self._file(path)
        with self._lock:
            if not full.is_file():
                raise NotFoundError("note not found", path=rel)
            full.unlink()
            return self.repo.commit_paths([rel], f"eve: delete {rel} ({actor})")

    def remove_folder(self, folder: str, *, actor: str) -> str | None:
        """Delete a whole folder (notes and ignored files) and commit the note deletions."""
        raw = folder.replace("\\", "/").strip().strip("/")
        parts = PurePosixPath(raw).parts
        if not parts or any(
            p in {"", ".", ".."} or p.startswith(".") or not _SEGMENT.match(p) for p in parts
        ):
            raise InvalidPathError("folder has a forbidden segment")
        rel = "/".join(parts)
        full = self.root / rel
        for parent in [full, *full.parents]:
            if parent == self.root:
                break
            if parent.is_symlink():
                raise InvalidPathError("symlinks are not allowed in the vault")
        if not full.resolve().is_relative_to(self.root.resolve()):
            raise InvalidPathError("path escapes the vault")
        with self._lock:
            if not full.is_dir():
                return None
            hostos.rmtree(full)
            return self.repo.commit_paths([rel], f"eve: delete {rel}/ ({actor})")

    def created_times(self) -> dict[str, int]:
        """When each note came into the vault (unix seconds): the commit that added it, else the
        file's own time. Kept until the next commit (the graph timelapse, v0.0.3 2D)."""
        head = self.repo.run("rev-parse", "--verify", "--quiet", "HEAD", check=False).strip()
        cached = self._created
        if cached is None or cached[0] != head:
            cached = (head, self.repo.added_times() if head else {})
            self._created = cached
        out: dict[str, int] = {}
        for rel in self.iter_paths():
            when = cached[1].get(rel)
            if when is None:
                try:
                    when = int((self.root / rel).stat().st_mtime)
                except OSError:
                    continue
            out[rel] = when
        return out

    def history(self, path: str | None = None, limit: int = 20) -> list[Commit]:
        """Commits for the vault or one note, newest first."""
        rel = normalize_path(path) if path else None
        return self.repo.log(rel, limit=max(1, min(limit, 200)))

    def read_at(self, path: str, sha: str) -> Note:
        """One note as it was in an earlier commit (the history view, round 9 N4)."""
        rel = normalize_path(path)
        # Only the history the owner sees: text typed and removed again inside one editing
        # session (its first commit was replaced by the amend) is not served by its old id.
        text = (
            self.repo.show_file(sha, rel, max_bytes=2 * MAX_NOTE_BYTES)
            if self.repo.in_history(sha)
            else None
        )
        if text is None:
            raise NotFoundError("this version of the note is not in the history", path=rel)
        return parse_note(rel, text)

    def revert(self, sha: str) -> str:
        """Undo one commit with a new commit (LRN-02: undo an extracted memory)."""
        with self._lock:
            return self.repo.revert(sha)
