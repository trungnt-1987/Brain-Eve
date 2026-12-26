# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What customers send a chatbot besides words: pictures, short videos, voice messages (v0.1.32).

Two places, on purpose with different lives:

* **The files** (:class:`MediaStore`) are kept 24 hours under
  ``<data>/chatbot-media/<brain>/<account>/<chat>/<message>/``, so the bot can look again and the
  owner sees them in the Hộp thư. Not encrypted (the owner's choice); the folders are readable
  by Eve's own account only. They are in no backup and never reach GitHub. Folder names are
  hashes: no customer name or id on the disk.
* **What they show** (:class:`SeenNotes`) is text in the Second Brain, one note per chat and day:
  ``chatbot/<bot>/anh-video/<name>-<chat key>/<YYYY-MM-DD>.md``. It stays until the customer's
  data is erased. It is kept out of the vault's git history and of GitHub, no bot reads it as a
  document, and a turn gets only the entries of its own chat: the chat comes from the channel,
  never from a customer or a Model, so nothing one customer sent can reach another.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from eve.brain.notes import render_note
from eve.chatbots.store import DOCS_ROOT, slugify
from eve.core import hostos
from eve.core.log import redact_text

logger = logging.getLogger("eve.chatbots.media")

KEEP_SECONDS = 24 * 3600
#: Every chat of every Brain together, and one chat (so a flood in one chat pushes out only its
#: own older files).
TOTAL_MAX_BYTES = 2 * 1024 * 1024 * 1024
#: How often the whole folder is measured again; between two measures the store adds up what it
#: writes itself (another Brain writes to the same folder).
TOTAL_EVERY_S = 60.0
CHAT_MAX_BYTES = 200 * 1024 * 1024
#: Largest file taken from a channel (Telegram's Bot API itself stops at 20 MB).
FILE_MAX_BYTES = 25 * 1024 * 1024
#: Files of one message (an album on Messenger is one message).
MAX_FILES = 10
SWEEP_EVERY_S = 600.0

#: Message kinds with something to look at or listen to, and what each one is.
SHAPES = {"image": "image", "photo": "image", "video": "video", "voice": "voice"}
WORDS = {"image": "ảnh", "video": "video", "voice": "tin thoại"}

NOTES_FOLDER = "anh-video"
NOTE_MAX_BYTES = 800_000
ENTRY_MAX_CHARS = 6000

_META = "meta.json"
_PART = re.compile(r"^[a-z0-9_-]{1,40}$")
_ENTRY = re.compile(
    r"^## [^\n]*\n<!-- tin:(?P<ids>[0-9a-f.,]+) nguoi:(?P<who>[0-9a-f]+) -->\n"
    r"(?P<text>.*?)(?=^## [^\n]*\n<!-- tin:|\Z)",
    re.M | re.S,
)


@dataclass(frozen=True)
class Attachment:
    """One picture, video or voice message as its channel names it."""

    #: image, video or voice.
    shape: str
    #: Telegram's file id, Messenger's address, "" on Zalo (the message id is enough there).
    ref: str = ""
    size: int = 0


@dataclass
class MediaFile:
    """One file of a message. ``state``: pending, ready or failed (``why`` then says why)."""

    shape: str
    ref: str = ""
    state: str = "pending"
    why: str = ""
    name: str = ""
    mime: str = ""
    #: Video: pictures made of its frames, and seconds between two frames.
    frames: list[str] = field(default_factory=list)
    every: float = 0.0
    seconds: float = 0.0
    #: The frames and the sound of a video were read already.
    done: bool = False
    #: What was said in it (a voice message, or the sound of a video).
    heard: str = ""
    #: The sound (MP3) beside the file, and whether a Model listened to it already.
    sound: str = ""
    listened: bool = False
    #: The sound of a video could not be taken out.
    mute: bool = False


@dataclass
class MediaRecord:
    """The files of one message, and where they are."""

    folder: Path
    at: float
    who: str
    files: list[MediaFile]

    def path(self, name: str) -> Path:
        return self.folder / name


def _key(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()


def chat_key(account_id: str, chat_id: str) -> str:
    return _key(account_id, chat_id)[:24]


def message_key(msg_id: str) -> str:
    return _key(msg_id)[:24]


def file_key(msg_id: str, number: int) -> str:
    """One file of a message: an album or a picture with a video is one message."""
    return message_key(msg_id) + (f".{number}" if number else "")


def person_key(account_id: str, sender_id: str) -> str:
    return _key("person", account_id, sender_id)[:24]


class MediaStore:
    """The files, for 24 hours. Every call is short and safe from worker threads."""

    def __init__(
        self, root: Path, brain_id: str, *, clock: Callable[[], float] = time.time
    ) -> None:
        #: Shared by every Brain: any open Brain clears what a closed one left behind.
        self.root = root
        self.brain_id = brain_id if _PART.match(brain_id) else _key(brain_id)[:24]
        self._clock = clock
        self._lock = threading.RLock()
        #: The size of everything under ``root`` as this store knows it, and when it was measured
        #: (monotonic clock).
        self._total = 0
        self._measured = float("-inf")

    # ---------------------------------------------------------------- where
    def _account(self, account_id: str) -> Path:
        name = account_id if _PART.match(account_id) else _key(account_id)[:24]
        return self.root / self.brain_id / name

    def _chat(self, account_id: str, chat_id: str) -> Path:
        return self._account(account_id) / chat_key(account_id, chat_id)

    def _folder(self, account_id: str, chat_id: str, msg_id: str) -> Path:
        return self._chat(account_id, chat_id) / message_key(msg_id)

    # ---------------------------------------------------------------- read
    def _read(self, folder: Path) -> MediaRecord | None:
        try:
            data = json.loads((folder / _META).read_text(encoding="utf-8"))
            files = [MediaFile(**f) for f in data["files"]]
            return MediaRecord(folder, float(data["at"]), str(data["who"]), files)
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def load(self, account_id: str, chat_id: str, msg_id: str) -> MediaRecord | None:
        """The files of a message; None once 24 hours passed (also before the sweep ran)."""
        if not msg_id:
            return None
        found = self._read(self._folder(account_id, chat_id, msg_id))
        if found is None or self._clock() - found.at >= KEEP_SECONDS:
            return None
        return found

    # ---------------------------------------------------------------- write
    def open(
        self,
        account_id: str,
        chat_id: str,
        msg_id: str,
        sender_id: str,
        files: Iterable[Attachment],
    ) -> MediaRecord:
        """Start a message's record (a message read twice keeps the first one)."""
        with self._lock:
            found = self.load(account_id, chat_id, msg_id)
            if found is not None:
                return found
            folder = self._folder(account_id, chat_id, msg_id)
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            for part in (self.root, *reversed(folder.relative_to(self.root).parents[:-1])):
                with contextlib.suppress(OSError):
                    os.chmod(self.root / part, 0o700)  # nosemgrep  # owner-only folder
            record = MediaRecord(
                folder,
                self._clock(),
                person_key(account_id, sender_id),
                [MediaFile(f.shape, f.ref) for f in list(files)[:MAX_FILES]],
            )
            self.save(record)
            return record

    def _write(self, path: Path, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")  # created with mode 600
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            hostos.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def save(self, record: MediaRecord) -> None:
        """Keep a record's details. A record erased meanwhile is not brought back."""
        with self._lock:
            if not record.folder.is_dir():
                return
            body = {
                "at": record.at,
                "who": record.who,
                "files": [asdict(f) for f in record.files],
            }
            self._write(record.folder / _META, json.dumps(body, ensure_ascii=False).encode("utf-8"))

    def put(self, record: MediaRecord, name: str, data: bytes) -> bool:
        """Keep one file of a record; False when the record was erased meanwhile."""
        with self._lock:
            if not record.folder.is_dir():
                return False
            self._write(record.folder / name, data)
        self._trim(record.folder.parent, CHAT_MAX_BYTES, keep=record.folder)
        with self._lock:
            self._total += len(data)
            now = time.monotonic()
            if self._total > TOTAL_MAX_BYTES or now - self._measured >= TOTAL_EVERY_S:
                self._total = self._trim(self.root, TOTAL_MAX_BYTES, keep=record.folder)
                self._measured = now
        return True

    # ---------------------------------------------------------------- remove
    def drop_message(self, record: MediaRecord) -> None:
        with self._lock:
            shutil.rmtree(record.folder, ignore_errors=True)

    def drop_chat(self, account_id: str, chat_id: str) -> None:
        with self._lock:
            shutil.rmtree(self._chat(account_id, chat_id), ignore_errors=True)

    def drop_account(self, account_id: str) -> None:
        with self._lock:
            shutil.rmtree(self._account(account_id), ignore_errors=True)

    def drop_person(self, account_id: str, sender_id: str) -> int:
        """Everything one person sent on an account, in every chat."""
        who = person_key(account_id, sender_id)
        gone = 0
        with self._lock:
            for folder in self._messages(self._account(account_id)):
                record = self._read(folder)
                if record is not None and record.who == who:
                    shutil.rmtree(folder, ignore_errors=True)
                    gone += 1
        return gone

    @staticmethod
    def _messages(base: Path) -> list[Path]:
        return [p.parent for p in base.rglob(_META)] if base.is_dir() else []

    def _age(self, folder: Path) -> float:
        record = self._read(folder)
        if record is not None:
            return record.at
        try:
            return folder.stat().st_mtime
        except OSError:
            return 0.0

    def _trim(self, base: Path, limit: int, *, keep: Path) -> int:
        """Oldest messages first until ``base`` fits. Returns the size that is left."""
        with self._lock:
            sizes: dict[Path, int] = {}
            for folder in self._messages(base):
                with contextlib.suppress(OSError):
                    sizes[folder] = sum(f.stat().st_size for f in folder.iterdir())
            total = sum(sizes.values())
            if total <= limit:
                return total
            for folder in sorted(sizes, key=self._age):
                if total <= limit:
                    break
                if folder != keep:
                    shutil.rmtree(folder, ignore_errors=True)
                    total -= sizes[folder]
            return total

    def sweep(self) -> int:
        """Delete what is 24 hours old, in every Brain's part. Returns how many messages."""
        now = self._clock()
        gone = 0
        if not self.root.is_dir():
            return 0
        with self._lock:
            # <brain>/<account>/<chat>/<message>: a folder without readable details goes by the
            # time it was written.
            for folder in self.root.glob("*/*/*/*"):
                if folder.is_dir() and not folder.is_symlink():
                    age = now - self._age(folder)
                    # A clock set back must not keep a file for longer.
                    if age >= KEEP_SECONDS or age < -KEEP_SECONDS:
                        shutil.rmtree(folder, ignore_errors=True)
                        gone += 1
            for depth in ("*/*/*", "*/*", "*"):
                for folder in self.root.glob(depth):
                    if folder.is_dir():
                        with contextlib.suppress(OSError):
                            folder.rmdir()  # only when empty
        return gone


# --------------------------------------------------------------------------------- what they show
def clean_seen(text: str) -> str:
    """Text read from a picture, safe to keep between our own marks: no HTML comment can end or
    forge an entry, API keys are masked, and it is cut."""
    text = redact_text(text or "").replace("<!--", "(!--").replace("-->", "--)")
    text = re.sub(r"^## ", "### ", text.strip(), flags=re.M)
    return text[:ENTRY_MAX_CHARS]


class SeenNotes:
    """The Second Brain text of what customers sent, one folder per chat."""

    def __init__(self, vault: Callable[[], Path]) -> None:
        self._vault = vault
        self._lock = threading.RLock()

    def _folders(self, key: str) -> list[Path]:
        """The folders of one chat, under any bot (a channel may have moved to another bot)."""
        root = self._vault() / DOCS_ROOT
        if not root.is_dir() or root.is_symlink():
            return []
        out = []
        for path in root.glob(f"*/{NOTES_FOLDER}/*-{key}"):
            if path.is_dir() and not any(p.is_symlink() for p in (path, path.parent)):
                out.append(path)
        return sorted(out)

    @staticmethod
    def _files(folder: Path) -> list[Path]:
        return [p for p in sorted(folder.glob("*.md")) if p.is_file() and not p.is_symlink()]

    def add(
        self,
        bot_folder: str,
        account_id: str,
        chat_id: str,
        *,
        title: str,
        sender_id: str,
        sender_name: str,
        files: list[tuple[str, int]],
        what: str,
        text: str,
        when: datetime,
        actor: str,
        still: Callable[[], bool] = lambda: True,
    ) -> str:
        """Write one entry about ``files`` (message id, number of the file in it); returns the
        note's path in the vault ("" when it could not). ``still`` is asked right before
        writing, under the lock an erase takes: what is being erased is not written back."""
        body = clean_seen(text)
        ids = [file_key(m, n) for m, n in files if m]
        if not body or not ids:
            return ""
        key = chat_key(account_id, chat_id)
        name = " ".join((title or sender_name or "khach").split())[:80]
        writer = " ".join((sender_name or "Khách").replace("<", " ").split())[:60]
        entry = (
            f"## {when:%H:%M} · {writer} · {what}\n"
            f"<!-- tin:{','.join(ids)} nguoi:{person_key(account_id, sender_id)} -->\n{body}\n\n"
        )
        with self._lock:
            if not still():
                return ""
            root = self._vault()
            base = root / bot_folder / NOTES_FOLDER
            folder = next((f for f in self._folders(key) if f.parent == base), None)
            if folder is None:
                folder = base / f"{slugify(name)[:40] or 'khach'}-{key}"
            try:
                folder.mkdir(parents=True, exist_ok=True)
                if any(p.is_symlink() for p in (base.parent, base, folder)):
                    return ""
                path = folder / f"{when:%Y-%m-%d}.md"
                part = 1
                while path.exists() and path.stat().st_size + len(entry) * 3 > NOTE_MAX_BYTES:
                    part += 1
                    path = folder / f"{when:%Y-%m-%d}-{part}.md"
                if path.is_symlink():
                    return ""
                if path.exists():
                    current = path.read_text(encoding="utf-8", errors="replace").rstrip()
                    whole = f"{current}\n\n{entry}"
                else:
                    whole = render_note(
                        {
                            "title": f"Ảnh, video của {name}, ngày {when:%d/%m/%Y}",
                            "untrusted": True,
                            "created_by": actor,
                        },
                        entry,
                    )
                self._save(path, whole)
            except OSError as exc:
                # No traceback: the path holds the customer's name.
                logger.warning("what a customer sent was not noted: %s", type(exc).__name__)
                return ""
            return path.relative_to(root).as_posix()

    @staticmethod
    def _save(path: Path, text: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            hostos.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def read(self, account_id: str, chat_id: str, msg_ids: Iterable[str]) -> dict[str, str]:
        """``{message id: what it showed}`` for messages of THIS chat only."""
        out: dict[str, str] = {}
        for (msg_id, _), text in sorted(self.read_files(account_id, chat_id, msg_ids).items()):
            old = out.get(msg_id, "")
            if text not in old:  # an album is described in one entry
                out[msg_id] = f"{old}\n{text}" if old else text
        return out

    def read_files(
        self, account_id: str, chat_id: str, msg_ids: Iterable[str]
    ) -> dict[tuple[str, int], str]:
        """The same per file: ``{(message id, number of the file): what it showed}``."""
        wanted = {message_key(m): m for m in msg_ids if m}
        out: dict[tuple[str, int], str] = {}
        if not wanted:
            return out
        with self._lock:
            for folder in self._folders(chat_key(account_id, chat_id)):
                for path in reversed(self._files(folder)):
                    try:
                        text = path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    for found in _ENTRY.finditer(text):
                        for one in found["ids"].split(","):
                            key, _, number = one.partition(".")
                            if key in wanted and (not number or number.isdecimal()):
                                # What was said in a video may be a second entry.
                                at = (wanted[key], int(number or 0))
                                old, new = out.get(at), found["text"].strip()
                                out[at] = f"{old}\n{new}" if old else new
        return out

    def of_person(self, account_id: str, sender_id: str) -> list[dict[str, str]]:
        """What one person's files showed, in every chat (the export of a customer's data)."""
        who = person_key(account_id, sender_id)
        out: list[dict[str, str]] = []
        with self._lock:
            for path in sorted((self._vault() / DOCS_ROOT).glob(f"*/{NOTES_FOLDER}/*/*.md")):
                if path.is_symlink() or not path.is_file():
                    continue
                with contextlib.suppress(OSError):
                    text = path.read_text(encoding="utf-8", errors="replace")
                    out += [
                        {"day": path.stem[:10], "text": m["text"].strip()}
                        for m in _ENTRY.finditer(text)
                        if m["who"] == who
                    ]
        return out

    def drop_chat(self, account_id: str, chat_id: str) -> int:
        """Erase one chat's notes. Returns how many entries went."""
        gone = 0
        with self._lock:
            for folder in self._folders(chat_key(account_id, chat_id)):
                for path in self._files(folder):
                    with contextlib.suppress(OSError):
                        text = path.read_text(encoding="utf-8", errors="replace")
                        gone += sum(1 for _ in _ENTRY.finditer(text))
                shutil.rmtree(folder, ignore_errors=True)
        return gone

    def drop_person(self, account_id: str, sender_id: str) -> int:
        """Erase the entries of one person in every chat (the groups they wrote in)."""
        who = person_key(account_id, sender_id)
        gone = 0
        root = self._vault() / DOCS_ROOT
        with self._lock:
            for path in sorted(root.glob(f"*/{NOTES_FOLDER}/*/*.md")):
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    if f"nguoi:{who} -->" not in text:
                        continue
                    mine = [m for m in _ENTRY.finditer(text) if m["who"] == who]
                    left = text
                    for found in reversed(mine):
                        left = left[: found.start()] + left[found.end() :]
                    if _ENTRY.search(left):
                        self._save(path, left)
                    else:
                        path.unlink()
                        with contextlib.suppress(OSError):
                            path.parent.rmdir()
                    gone += len(mine)
                except OSError as exc:
                    logger.warning("a customer's notes were not erased: %s", type(exc).__name__)
        return gone
