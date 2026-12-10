# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Clean the pictures of the chats (v0.0.3 Đợt 5, 5D; bảng giữ/bỏ 5D, D1 = like ma_nguon-mau).

Pictures sent with a question and pictures Eve drew live in the vault's
``attachments/YYYY-MM/``. As in ma_nguon-mau's media cleaner, that place is a cache, not
knowledge: a picture older than ``max_age_days`` goes, and when the pictures together pass
``max_mb`` the oldest go first. Only Eve's month folders are cleaned: a note's own images
elsewhere in ``attachments/`` are knowledge and are never touched. With GitHub sync of
pictures on, nothing is cleaned (the pictures are then something the owner wants to keep, and a
deletion would spread to every machine), as in the sample.

A chat whose picture was cleaned shows "the picture was cleaned" in its place; a Model asked
about it again is told the same. Runs at most every six hours, from a worker thread, when a
picture is added.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from eve.chat.attachments import ATTACHMENTS_DIR, image_rel_ok

EVERY_SECONDS = 6 * 3600


def plan(
    entries: list[tuple[str, int, float]], now: float, max_age_days: int, max_mb: int
) -> list[str]:
    """Which pictures go: too old first, then the oldest until the rest fits ``max_mb``.
    ``entries`` are (vault path, size, modified time). 0 turns a rule off."""
    gone: list[str] = []
    left: list[tuple[str, int, float]] = []
    if max_age_days > 0:
        cutoff = now - max_age_days * 86400.0
        for item in entries:
            if item[2] < cutoff:
                gone.append(item[0])
            else:
                left.append(item)
    else:
        left = list(entries)
    if max_mb > 0:
        total = sum(item[1] for item in left)
        cap = max_mb * 1024 * 1024
        for item in sorted(left, key=lambda x: x[2]):
            if total <= cap:
                break
            gone.append(item[0])
            total -= item[1]
    return gone


def scan(vault: Path) -> list[tuple[str, int, float]]:
    """Every picture in Eve's month folders: (vault path, size, modified time)."""
    found: list[tuple[str, int, float]] = []
    root = vault / ATTACHMENTS_DIR
    if root.is_symlink() or not root.is_dir():
        return found
    with os.scandir(root) as months:
        for month in months:
            if not month.is_dir(follow_symlinks=False):
                continue
            try:
                with os.scandir(month.path) as files:
                    for entry in files:
                        rel = f"{ATTACHMENTS_DIR}/{month.name}/{entry.name}"
                        if not image_rel_ok(rel) or not entry.is_file(follow_symlinks=False):
                            continue
                        stat = entry.stat(follow_symlinks=False)
                        found.append((rel, stat.st_size, stat.st_mtime))
            except OSError:
                continue
    return found


class PictureSweeper:
    """Cleans one Brain's chat pictures (see the module text)."""

    def __init__(
        self,
        vault: Path,
        *,
        max_age_days: int,
        max_mb: int,
        keep_all: Callable[[], bool],
    ) -> None:
        self.vault = vault
        self.max_age_days = max_age_days
        self.max_mb = max_mb
        self.keep_all = keep_all
        self._last = 0.0
        self._lock = threading.Lock()

    def maybe(self) -> int:
        """Clean if the last round was more than six hours ago; returns pictures removed."""
        if time.monotonic() - self._last < EVERY_SECONDS and self._last:
            return 0
        return self.sweep()

    def sweep(self, now: float | None = None) -> int:
        if not self._lock.acquire(blocking=False):
            return 0
        try:
            self._last = time.monotonic()
            if self.max_age_days <= 0 and self.max_mb <= 0:
                return 0
            try:
                if self.keep_all():
                    return 0
            except Exception:  # unreadable sync settings: keep everything
                return 0
            entries = scan(self.vault)
            removed: list[str] = []
            when = time.time() if now is None else now
            for rel in plan(entries, when, self.max_age_days, self.max_mb):
                try:
                    (self.vault / rel).unlink()
                except OSError:
                    continue
                removed.append(rel)
            return len(removed)
        finally:
            self._lock.release()
