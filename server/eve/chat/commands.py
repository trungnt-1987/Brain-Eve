# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Commands typed with "/" in the chat box (v0.0.3 S3, as in ma_nguon-mau).

Session and system commands (``/new``, ``/stop``, ``/help``...) are handled by the page and
never reach the server. What reaches it is a skill command: ``/<slug>`` at the start of the
message, or in the middle of it after a space, when a skill of that name exists. The rest of
the message is the request. Several in one message: the one at the start wins, else the last
one (the newest intent). ``https://x/notes`` or ``3/4`` are never commands: the ``/`` must start
the message or follow a space.
"""

from __future__ import annotations

import re
from collections.abc import Callable

CORE_PERSONA = "core"
_HEAD = re.compile(r"^/([a-z0-9][a-z0-9-]{0,63})(?=\s|$)")
_ANY = re.compile(r"(?:(?<=\s)|^)/([a-z0-9][a-z0-9-]{0,63})(?=\s|$)")


def find_command(text: str, known: Callable[[str], bool]) -> tuple[str, str] | None:
    """``(slug, request)`` for a skill command in ``text``, or None."""
    head = _HEAD.match(text)
    if head and known(head.group(1)):
        return head.group(1), text[head.end() :].strip()
    found = [m for m in _ANY.finditer(text) if known(m.group(1))]
    if not found:
        return None
    last = found[-1]
    rest = re.sub(r"\s+", " ", (text[: last.start()] + " " + text[last.end() :])).strip()
    return last.group(1), rest
