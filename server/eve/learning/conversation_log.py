# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The daily conversation log of a Brain (v0.0.3 Đợt 5, 5G, table 5G G1, like ma_nguon-mau).

Every finished owner turn is appended to ``memory/conversations/<YYYY-MM-DD>.md`` (the Brain's
time zone): the time, the owner's message and Eve's answer. It is the raw material the Wiki
cites as ``[[conversations/<day>]]``.

Like ma_nguon-mau's ``log_conversation``:

* secrets are masked first (``redact_text``), and a long message keeps its first 2800 and last
  1000 characters with a line saying how much was cut;
* the folder is in the vault's ``.gitignore``: never committed, never pushed to GitHub; it is
  in the Brain backups like the rest of the vault;
* the files are not notes: memory readers, the memory index and the Second Brain lists skip
  the folder (:data:`eve.brain.store.CONVERSATIONS_IGNORE`).

Files are created with mode 600 and kept until the owner deletes them.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path

from eve.core import hostos
from eve.core.log import redact_text

logger = logging.getLogger("eve.learning")

FOLDER = "memory/conversations"
#: The link the Wiki writes for a day ("[[conversations/2026-12-07]]").
LINK_PREFIX = "conversations/"
MESSAGE_MAX = 4000
HEAD_CHARS = 2800
TAIL_CHARS = 1000
ASSISTANT = "Eve"


def link(day: str) -> str:
    return f"[[{LINK_PREFIX}{day}]]"


def clip(text: str, limit: int = MESSAGE_MAX) -> str:
    """Head and tail of a long message, with how much was cut in between."""
    if len(text) <= limit:
        return text
    omitted = len(text) - HEAD_CHARS - TAIL_CHARS
    marker = (
        f"\n\n[… cắt {omitted} ký tự giữa, giữ {HEAD_CHARS} đầu và {TAIL_CHARS} cuối, "
        f"tổng {len(text)} …]\n\n"
    )
    return text[:HEAD_CHARS] + marker + text[-TAIL_CHARS:]


def append(root: Path, when: datetime, request: str, answer: str) -> Path | None:
    """Add one turn to the day's log. Never raises: a log line never costs the answer."""
    request, answer = (request or "").strip(), (answer or "").strip()
    if not request and not answer:
        return None
    try:
        folder = root / FOLDER
        for part in (root / "memory", folder):
            if part.is_symlink():
                return None
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{when:%Y-%m-%d}.md"
        if path.is_symlink():
            return None
        entry = (
            f"\n## {when:%H:%M}\n**Bạn:** {clip(redact_text(request))}\n\n"
            f"**{ASSISTANT}:** {clip(redact_text(answer))}\n"
        )
        fd = hostos.open_fd(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | hostos.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(entry)
        return path
    except OSError:
        logger.warning("conversation log not written", exc_info=True)
        return None
