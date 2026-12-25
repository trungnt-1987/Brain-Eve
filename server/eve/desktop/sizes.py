# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""How much disk a folder takes, without keeping the disk busy."""

from __future__ import annotations

import os
import time
from pathlib import Path

#: A folder is not counted again within this time, nor for longer than ``MAX_S``.
KEEP_S = 300.0
MAX_S = 3.0
_known: dict[Path, tuple[float, int]] = {}


def folder_mb(folder: Path) -> int:
    """Size of everything in ``folder`` in MB; a very large one is counted in part."""
    now = time.monotonic()
    known = _known.get(folder)
    if known is not None and now - known[0] < KEEP_S:
        return known[1]
    total = 0
    waiting = [str(folder)]
    while waiting and time.monotonic() - now < MAX_S:
        try:
            with os.scandir(waiting.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        waiting.append(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    size = total // 1_048_576
    _known[folder] = (now, size)
    return size
