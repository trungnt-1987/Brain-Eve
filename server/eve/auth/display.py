# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Display choices kept on the server, shared by every device (M9.2, Settings > Display).

Round 1 of the UI questions put the language and the date format on the server, and the
M9.2 questions (27/11/2026) added the time zone and the colour palette. Light/dark, the
switch times of "by schedule" and the font size stay in each browser, so they are not here.

Only a fixed shape is accepted: known values, no extra fields, a time zone that this
server's tz database knows. A stored value that no longer fits reads as "default".
"""

from __future__ import annotations

import json
import re
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

Language = Literal["vi", "en"]
#: dmy 27/11/2026, ymd 2026-11-27, mdy 11/27/2026, dmy_dot 27.11.2026
DateFormat = Literal["dmy", "ymd", "mdy", "dmy_dot"]
#: Colour palettes with light and dark variants, all checked for WCAG 2.1 AA contrast.
Palette = Literal["eve", "forest", "amber", "violet"]

_ZONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,2}$")


def valid_zone(name: str) -> bool:
    """Whether ``name`` is an IANA zone this server knows (no paths, no POSIX strings)."""
    if not _ZONE_NAME.fullmatch(name):
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


class DisplayPrefs(BaseModel):
    """Every display choice saved on the server. ``None`` means "use the default"."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    language: Language | None = None
    date_format: DateFormat | None = None
    hour12: bool | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    palette: Palette | None = None

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        if value is not None and not valid_zone(value):
            raise ValueError("unknown time zone")
        return value


def load(raw: str | None) -> DisplayPrefs:
    """The stored choices, or the defaults when none are stored or they no longer fit."""
    if not raw:
        return DisplayPrefs()
    try:
        return DisplayPrefs.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return DisplayPrefs()


def dump(prefs: DisplayPrefs) -> str:
    """Compact JSON for the ``users.ui_prefs`` column."""
    return prefs.model_dump_json(exclude_none=True)
