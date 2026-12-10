# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Display choices kept on the server, shared by every device (M9.2, Settings > Display).

Round 1 of the UI questions put the language and the date format on the server, and the
M9.2 questions (27/11/2026) added the time zone and the colour palette. Light/dark, the
switch times of "by schedule" and the font size stay in each browser, so they are not here.

Only a fixed shape is accepted: known values, no extra fields, a time zone that this
server's tz database lists. A change names only the fields it sets and the rest are kept
(``merge``). A stored field that no longer fits, such as a zone a later tzdata dropped,
reads as "default" on its own; the other fields keep their values.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

Language = Literal["vi", "en"]
#: dmy 27/11/2026, ymd 2026-11-27, mdy 11/27/2026, dmy_dot 27.11.2026
DateFormat = Literal["dmy", "ymd", "mdy", "dmy_dot"]
#: Colour palettes with light and dark variants, all checked for WCAG 2.1 AA contrast.
Palette = Literal["eve", "forest", "amber", "violet", "ocean", "dusk"]

_ZONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,2}$")
#: Files in the tz database that are not places: browsers do not know them.
_NOT_PLACES = frozenset({"localtime", "posixrules", "Factory"})


@lru_cache(maxsize=1)
def _listed_zones() -> frozenset[str]:
    return frozenset(available_timezones()) - _NOT_PLACES


def valid_zone(name: str) -> bool:
    """Whether ``name`` is an IANA zone this server lists (no paths, no POSIX strings)."""
    if not _ZONE_NAME.fullmatch(name) or name not in _listed_zones():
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
    #: The Second Brain graph (v0.0.3 2D, as ma_nguon-mau's "Đồ thị não"): False = list only.
    graph: bool | None = None

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        if value is not None and not valid_zone(value):
            raise ValueError("unknown time zone")
        return value


_FIELDS = ("language", "date_format", "hour12", "timezone", "palette", "graph")


def load(raw: str | None) -> DisplayPrefs:
    """The stored choices; each field that is missing or no longer fits reads as its default."""
    if not raw:
        return DisplayPrefs()
    try:
        data: Any = json.loads(raw)
    except ValueError:
        return DisplayPrefs()
    if not isinstance(data, dict):
        return DisplayPrefs()
    kept: dict[str, Any] = {}
    for name in _FIELDS:
        if name not in data:
            continue
        try:
            DisplayPrefs.model_validate({name: data[name]})
        except ValidationError:
            continue
        kept[name] = data[name]
    return DisplayPrefs.model_validate(kept)


def merge(current: DisplayPrefs, change: DisplayPrefs) -> DisplayPrefs:
    """``current`` with the fields that ``change`` names; an explicit null resets one field."""
    updates = {name: getattr(change, name) for name in change.model_fields_set if name in _FIELDS}
    return DisplayPrefs.model_validate({**current.model_dump(), **updates})


def dump(prefs: DisplayPrefs) -> str:
    """Compact JSON for the ``users.ui_prefs`` column."""
    return prefs.model_dump_json(exclude_none=True)
