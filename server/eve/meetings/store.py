# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The encrypted sound files of one Brain's meetings (v0.1.30).

``brains/<id>/meetings/<meeting>/`` holds the pieces as the browser sent them (``parts/``) and
the finished sound (``audio/``). Every file is one AES-256-GCM box: a random nonce, then the
ciphertext. The meeting, the kind of file and its number are bound to it, so a box moved or
renamed no longer opens. The key belongs to the meeting: removing it with the row makes any
forgotten file useless, and rotating the Brain's key re-encrypts one column instead of gigabytes.

ISO/IEC 27001:2022 A.8.24, A.8.10: nothing here is ever written unencrypted, temporary files
included.
"""

from __future__ import annotations

import base64
import errno
import os
import re
import shutil
import time
from collections.abc import Iterator
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from eve.core import hostos
from eve.core.errors import DiskFullError, EveError

_ID = re.compile(r"^[0-9a-f]{32}$")
_NONCE = 12
#: Seconds of sound in one file of the finished sound.
SEGMENT_SECONDS = 120


class SoundDamagedError(EveError):
    """A sound file is missing, was changed or belongs to another meeting."""

    status_code = 500
    code = "sound_damaged"


def new_key() -> str:
    """A fresh key, as text for :meth:`eve.security.vault.Vault.encrypt`."""
    return base64.b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")


class SoundStore:
    """Reads and writes the files. Which meeting may be touched is the service's business."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def folder(self, meeting_id: str) -> Path:
        """The folder of one meeting (maybe not there yet)."""
        if not _ID.match(meeting_id):
            raise ValueError("invalid meeting id")
        return self.root / meeting_id

    # ------------------------------------------------------------------------- one box
    @staticmethod
    def _aead(key: str) -> AESGCM:
        return AESGCM(base64.b64decode(key))

    def _write(self, path: Path, key: str, label: str, data: bytes) -> None:
        """Encrypt to a neighbouring name, flush to the disk, then put it in place."""
        # One after the other: ``parents=True`` would leave those above open to other accounts.
        for folder in (self.root, *reversed(path.relative_to(self.root).parents[:-1])):
            (self.root / folder).mkdir(parents=True, exist_ok=True, mode=0o700)
        nonce = os.urandom(_NONCE)
        box = nonce + self._aead(key).encrypt(nonce, data, label.encode("ascii"))
        tmp = path.with_name(f"{path.name}.{os.urandom(4).hex()}.tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(box)
                out.flush()
                os.fsync(out.fileno())
            hostos.replace(tmp, path)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            if exc.errno in (errno.ENOSPC, errno.EDQUOT):
                raise DiskFullError("the data disk is full") from exc
            raise

    def _read(self, path: Path, key: str, label: str) -> bytes:
        try:
            box = path.read_bytes()
            return self._aead(key).decrypt(box[:_NONCE], box[_NONCE:], label.encode("ascii"))
        except (OSError, InvalidTag, ValueError) as exc:
            raise SoundDamagedError("the sound cannot be read") from exc

    # ---------------------------------------------------------------------- pieces
    def _part(self, meeting_id: str, take: int, seq: int) -> Path:
        return self.folder(meeting_id) / "parts" / f"{take:03d}-{seq:05d}.enc"

    def write_part(self, meeting_id: str, key: str, take: int, seq: int, data: bytes) -> None:
        """Store one piece from the browser."""
        label = f"{meeting_id}/part/{take}/{seq}"
        self._write(self._part(meeting_id, take, seq), key, label, data)

    def read_part(self, meeting_id: str, key: str, take: int, seq: int) -> bytes:
        """One piece as the browser sent it."""
        label = f"{meeting_id}/part/{take}/{seq}"
        return self._read(self._part(meeting_id, take, seq), key, label)

    def drop_parts(self, meeting_id: str) -> None:
        """Remove the pieces, once the finished sound is in place."""
        shutil.rmtree(self.folder(meeting_id) / "parts", ignore_errors=True)

    # -------------------------------------------------------------------- finished sound
    def writer(self, meeting_id: str, key: str, segment: int) -> SoundWriter:
        """Write a new finished sound in files of ``segment`` bytes."""
        return SoundWriter(self, meeting_id, key, segment)

    def read_segment(self, meeting_id: str, key: str, index: int) -> bytes:
        """File ``index`` of the finished sound."""
        path = self.folder(meeting_id) / "audio" / f"{index:05d}.enc"
        return self._read(path, key, f"{meeting_id}/audio/{index}")

    def read_range(
        self, meeting_id: str, key: str, segment: int, start: int, end: int
    ) -> Iterator[bytes]:
        """Bytes ``start`` (included) to ``end`` (excluded) of the finished sound."""
        for index in range(start // segment, (end - 1) // segment + 1):
            data = self.read_segment(meeting_id, key, index)
            base = index * segment
            yield data[max(0, start - base) : end - base]

    def has_audio(self, meeting_id: str) -> bool:
        """Whether the finished sound is on this disk (a restored backup has none)."""
        return (self.folder(meeting_id) / "audio" / "00000.enc").is_file()

    # -------------------------------------------------------------------------- removing
    def remove(self, meeting_id: str) -> None:
        """Remove every sound file of a meeting. Raises when something stays behind."""
        folder = self.folder(meeting_id)
        if folder.exists():
            shutil.rmtree(folder)

    def folders(self) -> list[tuple[str, float]]:
        """Id and age in seconds of every meeting folder on the disk."""
        if not self.root.is_dir():
            return []
        now = time.time()
        return [
            (p.name, now - p.stat().st_mtime)
            for p in self.root.iterdir()
            if _ID.match(p.name) and p.is_dir() and not p.is_symlink()
        ]


class SoundWriter:
    """Collects the finished sound and writes it file by file, next to the old one."""

    def __init__(self, store: SoundStore, meeting_id: str, key: str, segment: int) -> None:
        self._store = store
        self._id = meeting_id
        self._key = key
        self._segment = segment
        self._new = store.folder(meeting_id) / "audio.new"
        self._buffer = bytearray()
        self._count = 0
        self.size = 0
        shutil.rmtree(self._new, ignore_errors=True)

    def write(self, data: bytes) -> None:
        """Add sound at the end."""
        self._buffer += data
        self.size += len(data)
        while len(self._buffer) >= self._segment:
            self._flush(bytes(self._buffer[: self._segment]))
            del self._buffer[: self._segment]

    def _flush(self, data: bytes) -> None:
        path = self._new / f"{self._count:05d}.enc"
        self._store._write(path, self._key, f"{self._id}/audio/{self._count}", data)
        self._count += 1

    def finish(self) -> None:
        """Write the rest and put the new sound in the place of the old one."""
        if self._buffer:
            self._flush(bytes(self._buffer))
            self._buffer.clear()
        final = self._new.with_name("audio")
        shutil.rmtree(final, ignore_errors=True)
        hostos.replace(self._new, final)

    def abort(self) -> None:
        """Forget what was written."""
        shutil.rmtree(self._new, ignore_errors=True)
