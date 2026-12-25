# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Pictures the owner uploads for an assistant (v0.1.4).

Same rules as the owner's profile picture (``eve.auth.avatar``): the web app crops and scales
to a square PNG, the server only checks the bytes and stores them under a random name that
changes with every upload. They live in ``<data_dir>/agent-avatars`` (mode 700) and are served
only to signed-in sessions as ``image/png`` with ``nosniff`` and a CSP that allows nothing.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from eve.agents.store import AVATAR_FILE
from eve.auth.avatar import check_png
from eve.core import hostos


class AgentAvatars:
    """The ``agent-avatars`` folder: write a picture, find one to serve, remove an old one."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self) -> Path:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root.chmod(0o700)
        return self.root

    def save(self, data: bytes) -> str:
        """Store a checked picture under a fresh name and return that name."""
        check_png(data)
        name = f"a-{secrets.token_hex(8)}.png"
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
        """The file of a stored picture, or None for a name Eve never gives out."""
        if not name or not AVATAR_FILE.fullmatch(name):
            return None
        path = self.root / name
        return path if path.is_file() and not path.is_symlink() else None

    def remove(self, name: str | None) -> None:
        """Delete a picture no assistant uses any more (a missing file is fine)."""
        path = self.path(name)
        if path is not None:
            path.unlink(missing_ok=True)
