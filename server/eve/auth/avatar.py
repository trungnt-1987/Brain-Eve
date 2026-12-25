# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Profile pictures and display names (M12 D2-31, owner 03/12).

The web app crops and scales the chosen picture in the browser and sends a square PNG, so
the server never decodes an image: it only checks that the bytes are a PNG of the expected
size and stores them as they are. Pictures live in their own folder, ``<data_dir>/avatars``
(mode 700), under a random name that changes with every upload, so the old picture is never
served from a cache. They are served only to signed-in sessions, as ``image/png`` with
``nosniff`` and a CSP that allows nothing, so a crafted file cannot run as a page.
"""

from __future__ import annotations

import os
import re
import secrets
import struct
import unicodedata
from pathlib import Path

from eve.core import hostos
from eve.core.errors import EveError

#: Largest picture the server keeps. A 256 x 256 PNG of a photo is about 100-200 KB.
MAX_BYTES = 512 * 1024
#: Smallest and largest side in pixels; the web app sends 256 x 256.
MIN_SIDE = 64
MAX_SIDE = 512
#: Longest display name.
MAX_NAME = 60

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
#: ``u<user id>-<16 hex>.png``: no path parts, nothing a caller can choose.
_FILE = re.compile(r"^u[0-9]{1,9}-[0-9a-f]{16}\.png$")


class InvalidAvatarError(EveError):
    """The upload is not a square PNG of an accepted size."""

    code = "invalid_avatar"
    status_code = 422


class InvalidDisplayNameError(EveError):
    """The display name is too long or holds characters that cannot be shown."""

    code = "invalid_display_name"
    status_code = 422


_ZWJ = "\u200d"
_BLACK_FLAG = "\U0001f3f4"
_TAG_END = "\U000e007f"


def _emoji_glue(name: str, index: int) -> bool:
    """Whether the format character at ``index`` only builds one emoji out of several
    (QA1-005): a zero-width joiner between two pictures ("👩‍💻", "👨‍👩‍👧", "🏳️‍🌈"), or the
    tag letters of a flag such as England's, which follow the black flag and end with the
    cancel tag. Anywhere else (between letters, at either end) it stays refused."""
    ch = name[index]
    if ch == _ZWJ:
        if index == 0 or index == len(name) - 1:
            return False
        before = unicodedata.category(name[index - 1])
        return before in {"So", "Sk", "Mn"} and unicodedata.category(name[index + 1]) == "So"
    if "\U000e0020" <= ch <= _TAG_END:
        start = index
        while start > 0 and "\U000e0020" <= name[start - 1] <= _TAG_END:
            start -= 1
        end = index
        while end < len(name) - 1 and "\U000e0020" <= name[end + 1] <= _TAG_END:
            end += 1
        return start > 0 and name[start - 1] == _BLACK_FLAG and name[end] == _TAG_END
    return False


def clean_name(value: str | None) -> str | None:
    """The display name to keep: spaces trimmed and runs folded, ``None`` when empty.

    Control and format characters (bidi overrides, zero-width marks) are refused, so the
    name cannot reorder or hide text where it is shown. The one exception is the glue inside
    an emoji made of several pictures (:func:`_emoji_glue`)."""
    if value is None:
        return None
    name = " ".join(unicodedata.normalize("NFC", value).split())
    if not name:
        return None
    if len(name) > MAX_NAME:
        raise InvalidDisplayNameError(f"display name must be at most {MAX_NAME} characters")
    for index, ch in enumerate(name):
        kind = unicodedata.category(ch)
        if kind in {"Cc", "Co", "Cs", "Cn"} or (kind == "Cf" and not _emoji_glue(name, index)):
            raise InvalidDisplayNameError("display name holds characters that cannot be shown")
    return name


def check_png(data: bytes) -> tuple[int, int]:
    """Width and height of a PNG that Eve accepts as a picture, or raise."""
    if len(data) > MAX_BYTES:
        raise InvalidAvatarError(f"picture must be at most {MAX_BYTES // 1024} KB")
    # Signature, then the IHDR chunk: length 13, type, width, height.
    if len(data) < 33 or not data.startswith(_PNG_MAGIC) or data[12:16] != b"IHDR":
        raise InvalidAvatarError("picture must be a PNG file")
    length, width, height = struct.unpack(">I4xII", data[8:24])
    if length != 13:
        raise InvalidAvatarError("picture must be a PNG file")
    if width != height or not MIN_SIDE <= width <= MAX_SIDE:
        raise InvalidAvatarError(f"picture must be square, {MIN_SIDE} to {MAX_SIDE} pixels")
    if not data.rstrip(b"\x00").endswith(b"IEND\xaeB`\x82"):
        raise InvalidAvatarError("picture must be a PNG file")
    return width, height


class AvatarStore:
    """The ``avatars`` folder: write a new picture, find one to serve, remove an old one."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self) -> Path:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root.chmod(0o700)  # owner-only folder, stricter than the default
        return self.root

    def save(self, user_id: int, data: bytes) -> str:
        """Store a checked picture under a fresh name and return that name."""
        check_png(data)
        name = f"u{int(user_id)}-{secrets.token_hex(8)}.png"
        folder = self._folder()
        temp = folder / f".{name}.tmp"
        fd = hostos.open_fd(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
            hostos.replace(temp, folder / name)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return name

    def path(self, name: str | None) -> Path | None:
        """The file of a stored picture, or ``None`` for a name Eve never gives out."""
        if not name or not _FILE.fullmatch(name):
            return None
        path = self.root / name
        return path if path.is_file() and not path.is_symlink() else None

    def sweep(self, keep: set[str]) -> int:
        """Delete pictures no account uses and left-over temporary files (a crash, or two
        uploads at the same moment). Returns how many files went."""
        if not self.root.is_dir():
            return 0
        gone = 0
        for entry in self.root.iterdir():
            name = entry.name
            stale = (_FILE.fullmatch(name) and name not in keep) or (
                name.startswith(".u") and name.endswith(".png.tmp")
            )
            if stale and entry.is_file() and not entry.is_symlink():
                entry.unlink(missing_ok=True)
                gone += 1
        return gone

    def remove(self, name: str | None) -> None:
        """Delete a picture that is no longer used (a missing file is fine)."""
        path = self.path(name)
        if path is not None:
            path.unlink(missing_ok=True)
