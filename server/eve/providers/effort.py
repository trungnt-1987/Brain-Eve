# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Thinking level (the Effort slider under the chat box, M9 PR4) for Claude models.

Eve's six levels follow ma_nguon-mau's slider. Claude takes ``output_config.effort`` with
``low``, ``medium``, ``high``, ``xhigh`` and ``max``. Current Claude models cannot switch
thinking off (Opus 5.5 rejects ``thinking: disabled``), so "off" asks for the lightest level.
Models older than Opus 4.6 / Sonnet 4.6 either reject the field or take fewer levels; for those
nothing is sent and the model keeps its own default.
"""

from __future__ import annotations

import re

from eve.providers.base import EFFORT_LEVELS

_CLAUDE = {
    "off": "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "xhigh",
    "ultra": "max",
}
#: Models that take every level, ``xhigh`` included.
_ALL_LEVELS = re.compile(r"^(claude-)?((fable|mythos|opus|sonnet|haiku)-5|opus-4-[78])(\b|[-.])")
#: Models that take ``low``..``max`` but not ``xhigh``.
_NO_XHIGH = re.compile(r"^(claude-)?(opus|sonnet)-4-6(\b|[-.])")


def claude_effort(model: str | None, level: str | None) -> str | None:
    """The ``effort`` value for ``model`` at Eve's ``level``, or None to send nothing."""
    if not level or level not in EFFORT_LEVELS or not model:
        return None
    name = model.strip().lower()
    if _ALL_LEVELS.match(name):
        return _CLAUDE[level]
    if _NO_XHIGH.match(name):
        value = _CLAUDE[level]
        return "high" if value == "xhigh" else value
    return None
