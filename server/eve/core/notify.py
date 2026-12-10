# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Where each kind of notice goes, and how long old notices are kept (M9 PR8, round 11).

Every inbox item falls in one category (T4): Nhắc hẹn, Kết quả việc, Việc lỗi, Webhook, Hệ
thống, Tự học, and the daily Tóm tắt Tự học (round 11 H8: "Eve đã nhớ N điều hôm nay", on the
bell only by default, while a proposal waiting for approval also reaches the phone). For each
one the owner turns three ways on or off:

- ``bell``: the item counts on the bell and may pop up a toast. Off, it is still stored, but
  as read, so it never rings and the page still lists it under "Tất cả".
- ``push``: Web Push to the owner's devices.
- ``channel``: a message to the owner on every paired messaging channel of the Brain.

Old items are removed after a number of days (T8): read items after ``read_days`` (90) and
archived ones after ``archived_days`` (30); unread items are never removed by age. ``0``
means "keep".

Since v0.0.3 Đợt 2 (2E) whether a notice rings the bell is decided by the notification filter
(``eve.core.notify_policy``: 13 groups, each with a mode). ``bell`` is kept so stored choices
still load, and is read once to carry a category the owner had silenced over to its group; it
no longer decides anything. The phone has a daily budget (``push_daily``, 0 = no limit) and a
digest at 11:30 and 17:30 of what did not buzz (``digest``, N12).

The choices belong to the account (one owner in v0) and are stored as JSON on the user row,
next to the display choices of M9.2. Only a fixed shape is accepted; a stored field that no
longer fits reads as its default on its own.
"""

from __future__ import annotations

import json
from typing import Any, Literal, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

Category = Literal[
    "reminder", "job", "job_error", "webhook", "system", "learning", "learning_digest", "loop"
]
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
    if kind == "learning_digest":
        return "learning_digest"
    if kind == "loop":
        return "loop"
    return "system"


class Route(BaseModel):
    """The three ways a category can reach the owner (true or false only, never "yes")."""

    model_config = ConfigDict(extra="forbid", strict=True)

    bell: bool = True
    push: bool = False
    channel: bool = False


#: Defaults from round 11 (T4, H8): reminders and failures reach everywhere, results stay on
#: the bell, webhooks, system notices and learning proposals also reach the phone; the daily
#: learning digest stays on the bell (H8).
DEFAULT_ROUTES: dict[str, Route] = {
    "reminder": Route(bell=True, push=True, channel=True),
    "job": Route(bell=True, push=False, channel=False),
    "job_error": Route(bell=True, push=True, channel=True),
    "webhook": Route(bell=True, push=True, channel=False),
    "system": Route(bell=True, push=True, channel=False),
    "learning": Route(bell=True, push=True, channel=False),
    "learning_digest": Route(bell=True, push=False, channel=False),
    # Every loop round reaches the paired channels, as ma_nguon-mau's Telegram (2C table K4).
    "loop": Route(bell=True, push=False, channel=True),
}
DEFAULT_READ_DAYS = 90
DEFAULT_PUSH_DAILY = 8
PUSH_DAILY_MAX = 50
DEFAULT_ARCHIVED_DAYS = 30
MAX_DAYS = 3650


class RouteChange(BaseModel):
    """A change to one category: only the switches it names change (``{"push": false}`` leaves
    the bell and the channel as they were)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    bell: bool | None = None
    push: bool | None = None
    channel: bool | None = None


class NotifyChange(BaseModel):
    """A change from Settings > Thông báo: only the fields it names are changed."""

    model_config = ConfigDict(extra="forbid", strict=True)

    routes: dict[Category, RouteChange] | None = None
    read_days: int | None = Field(default=None, ge=0, le=MAX_DAYS)
    archived_days: int | None = Field(default=None, ge=0, le=MAX_DAYS)
    push_daily: int | None = Field(default=None, ge=0, le=PUSH_DAILY_MAX)
    digest: bool | None = None
    turn_done: Literal["long", "all"] | None = None


class NotifyPrefs(BaseModel):
    """Every notification choice, with the defaults filled in."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    routes: dict[Category, Route] = Field(
        default_factory=lambda: cast("dict[Category, Route]", dict(DEFAULT_ROUTES))
    )
    read_days: int = Field(default=DEFAULT_READ_DAYS, ge=0, le=MAX_DAYS)
    archived_days: int = Field(default=DEFAULT_ARCHIVED_DAYS, ge=0, le=MAX_DAYS)
    #: Pushes a day before the rest wait for the digest (N12); urgent ones always go.
    push_daily: int = Field(default=DEFAULT_PUSH_DAILY, ge=0, le=PUSH_DAILY_MAX)
    #: A push at 11:30 and 17:30 counting the notices that did not buzz (N12).
    digest: bool = True
    #: Chat answers on the phone (2E table N4): ``long`` only answers that took a while (they
    #: also go to the bell), ``all`` every answer (push only) while the owner is not reading
    #: that chat.
    turn_done: Literal["long", "all"] = "long"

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
        "push_daily": DEFAULT_PUSH_DAILY,
        "digest": True,
        "turn_done": "long",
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
        daily = stored.get("push_daily")
        if isinstance(daily, int) and not isinstance(daily, bool) and 0 <= daily <= PUSH_DAILY_MAX:
            data["push_daily"] = daily
        if isinstance(stored.get("digest"), bool):
            data["digest"] = stored["digest"]
        if stored.get("turn_done") in ("long", "all"):
            data["turn_done"] = stored["turn_done"]
    return NotifyPrefs.model_validate(data)


def merge(current: NotifyPrefs, change: NotifyChange) -> NotifyPrefs:
    """``current`` with what ``change`` names. Routes merge per category."""
    data = current.model_dump()
    if change.routes is not None:
        for name, route in change.routes.items():
            data["routes"][name].update(route.model_dump(exclude_none=True))
    if change.read_days is not None:
        data["read_days"] = change.read_days
    if change.archived_days is not None:
        data["archived_days"] = change.archived_days
    if change.push_daily is not None:
        data["push_daily"] = change.push_daily
    if change.digest is not None:
        data["digest"] = change.digest
    if change.turn_done is not None:
        data["turn_done"] = change.turn_done
    return NotifyPrefs.model_validate(data)


def diff(before: NotifyPrefs, after: NotifyPrefs) -> dict[str, list[Any]]:
    """What a change did, as ``{"routes.job.channel": [false, true], "read_days": [90, 30]}``,
    for the audit trail: when a switch that lets notices leave the server went on is the
    question an investigation asks. No notice text is ever in it."""
    changes: dict[str, list[Any]] = {}
    for name in CATEGORIES:
        old, new = before.route(name), after.route(name)
        for way in ("bell", "push", "channel"):
            if getattr(old, way) != getattr(new, way):
                changes[f"routes.{name}.{way}"] = [getattr(old, way), getattr(new, way)]
    for field in ("read_days", "archived_days", "push_daily", "digest", "turn_done"):
        if getattr(before, field) != getattr(after, field):
            changes[field] = [getattr(before, field), getattr(after, field)]
    return changes


def bell_off(prefs: NotifyPrefs) -> set[str]:
    """Categories whose bell the owner turned off before 2E (carried over to the filter once)."""
    return {name for name in CATEGORIES if not prefs.route(name).bell}


def dump(prefs: NotifyPrefs) -> str:
    """Compact JSON for the ``users.notify_prefs`` column."""
    return prefs.model_dump_json()
