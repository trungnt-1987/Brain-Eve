# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Where each kind of notice goes, and how long old notices are kept (M9 PR8, round 11).

Every inbox item falls in one category (T4): Nhắc hẹn, Kết quả việc, Việc lỗi, Webhook, Hệ
thống, Tự học. For each one the owner turns three ways on or off:

- ``bell``: the item counts on the bell and may pop up a toast. Off, it is still stored, but
  as read, so it never rings and the page still lists it under "Tất cả".
- ``push``: Web Push to the owner's devices.
- ``channel``: a message to the owner on every paired messaging channel of the Brain.

Old items are removed after a number of days (T8): read items after ``read_days`` (90) and
archived ones after ``archived_days`` (30); unread items are never removed by age. ``0``
means "keep".

The choices belong to the account (one owner in v0) and are stored as JSON on the user row,
next to the display choices of M9.2. Only a fixed shape is accepted; a stored field that no
longer fits reads as its default on its own.
"""

from __future__ import annotations

import json
from typing import Any, Literal, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

Category = Literal["reminder", "job", "job_error", "webhook", "system", "learning"]
CATEGORIES: tuple[str, ...] = get_args(Category)


def category_of(kind: str, level: str) -> str:
    """The category of an inbox item, from its kind and level.

    A job that failed is its own category ("Việc lỗi") so that failures can reach the phone
    while ordinary results stay on the bell. Webhook items and the older Kanban kind count as
    webhooks; anything unknown is a system notice.
    """
    if kind == "reminder":
        return "reminder"
    if kind == "job":
        return "job_error" if level == "error" else "job"
    if kind in ("webhook", "kanban"):
        return "webhook"
    if kind == "learning":
        return "learning"
    return "system"


class Route(BaseModel):
    """The three ways a category can reach the owner (true or false only, never "yes")."""

    model_config = ConfigDict(extra="forbid", strict=True)

    bell: bool = True
    push: bool = False
    channel: bool = False


#: Defaults from round 11 (T4, H8): reminders and failures reach everywhere, results stay on
#: the bell, webhooks, system notices and learning proposals also reach the phone.
DEFAULT_ROUTES: dict[str, Route] = {
    "reminder": Route(bell=True, push=True, channel=True),
    "job": Route(bell=True, push=False, channel=False),
    "job_error": Route(bell=True, push=True, channel=True),
    "webhook": Route(bell=True, push=True, channel=False),
    "system": Route(bell=True, push=True, channel=False),
    "learning": Route(bell=True, push=True, channel=False),
}
DEFAULT_READ_DAYS = 90
DEFAULT_ARCHIVED_DAYS = 30
MAX_DAYS = 3650


class NotifyChange(BaseModel):
    """A change from Settings > Thông báo: only the fields it names are changed."""

    model_config = ConfigDict(extra="forbid", strict=True)

    routes: dict[Category, Route] | None = None
    read_days: int | None = Field(default=None, ge=0, le=MAX_DAYS)
    archived_days: int | None = Field(default=None, ge=0, le=MAX_DAYS)


class NotifyPrefs(BaseModel):
    """Every notification choice, with the defaults filled in."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    routes: dict[Category, Route] = Field(
        default_factory=lambda: cast("dict[Category, Route]", dict(DEFAULT_ROUTES))
    )
    read_days: int = Field(default=DEFAULT_READ_DAYS, ge=0, le=MAX_DAYS)
    archived_days: int = Field(default=DEFAULT_ARCHIVED_DAYS, ge=0, le=MAX_DAYS)

    def route(self, category: str) -> Route:
        """How one category reaches the owner (an unknown one reads as a system notice)."""
        for name, route in self.routes.items():
            if name == category:
                return route
        return DEFAULT_ROUTES.get(category, DEFAULT_ROUTES["system"])


def _defaults() -> dict[str, Any]:
    return {
        "routes": {name: route.model_dump() for name, route in DEFAULT_ROUTES.items()},
        "read_days": DEFAULT_READ_DAYS,
        "archived_days": DEFAULT_ARCHIVED_DAYS,
    }


def load(raw: str | None) -> NotifyPrefs:
    """The stored choices; each part that is missing or no longer fits reads as its default."""
    data = _defaults()
    stored: Any = None
    if raw:
        try:
            stored = json.loads(raw)
        except ValueError:
            stored = None
    if isinstance(stored, dict):
        routes = stored.get("routes")
        if isinstance(routes, dict):
            for name in CATEGORIES:
                if name not in routes:
                    continue
                try:
                    data["routes"][name] = Route.model_validate(routes[name]).model_dump()
                except ValidationError:
                    continue
        for field in ("read_days", "archived_days"):
            value = stored.get(field)
            if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_DAYS:
                data[field] = value
    return NotifyPrefs.model_validate(data)


def merge(current: NotifyPrefs, change: NotifyChange) -> NotifyPrefs:
    """``current`` with what ``change`` names. Routes merge per category."""
    data = current.model_dump()
    if change.routes is not None:
        for name, route in change.routes.items():
            data["routes"][name] = route.model_dump()
    if change.read_days is not None:
        data["read_days"] = change.read_days
    if change.archived_days is not None:
        data["archived_days"] = change.archived_days
    return NotifyPrefs.model_validate(data)


def dump(prefs: NotifyPrefs) -> str:
    """Compact JSON for the ``users.notify_prefs`` column."""
    return prefs.model_dump_json()
