# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Schedule parsing for reminders and recurring jobs (EVE-037).

Three kinds are supported:

* ``once``: a single moment (``run_at``, timezone-aware);
* ``cron``: a standard five-field crontab line evaluated in the job's timezone;
* ``interval``: every N minutes (at least 5, to protect paid engines from runaway loops).

Standard cron numbers Sunday as 0 (or 7). APScheduler's ``from_crontab`` numbers Monday as 0,
so ``0 8 * * 1`` would silently fire on Tuesdays. The day-of-week field is therefore rewritten
to day names before it reaches APScheduler.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from eve.core.errors import EveError

MIN_INTERVAL_MINUTES = 5
MAX_INTERVAL_MINUTES = 60 * 24 * 31
_DAY_NAMES = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")


class ScheduleKind(StrEnum):
    """How a job repeats."""

    ONCE = "once"
    CRON = "cron"
    INTERVAL = "interval"


class InvalidScheduleError(EveError):
    """The schedule cannot be understood.

    Subclasses carry a stable ``code`` per reason so the web UI can show a translated message
    instead of the English ``message`` (finding N-2 of the v0.0.0 acceptance test).
    """

    code = "invalid_schedule"


class UnknownTimezoneError(InvalidScheduleError):
    """The timezone name is not in the tz database."""

    code = "unknown_timezone"


class UnknownScheduleKindError(InvalidScheduleError):
    """The schedule kind is not once, cron or interval."""

    code = "unknown_schedule_kind"


class InvalidCronError(InvalidScheduleError):
    """The cron expression is missing or malformed."""

    code = "invalid_cron"


class RunAtRequiredError(InvalidScheduleError):
    """A one-off reminder has no time."""

    code = "run_at_required"


class RunAtInPastError(InvalidScheduleError):
    """A one-off reminder is not in the future."""

    code = "run_at_in_past"


class IntervalOutOfRangeError(InvalidScheduleError):
    """The interval is outside the allowed minutes; details carry ``min`` and ``max``."""

    code = "interval_out_of_range"


def zone(name: str) -> ZoneInfo:
    """Return a timezone or raise :class:`InvalidScheduleError`."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise UnknownTimezoneError(f"unknown timezone {name!r}") from exc


def _dow_number(token: str) -> int:
    token = token.strip().lower()
    if token in _DAY_NAMES:
        return _DAY_NAMES.index(token)
    if not token.isdigit() or not 0 <= int(token) <= 7:
        raise InvalidCronError(f"bad day of week {token!r}")
    return int(token) % 7


def standard_dow_to_names(field: str) -> str:
    """Rewrite a crontab day-of-week field (0/7 = Sunday) as APScheduler day names."""
    if field in {"*", "?"}:
        return "*"
    days: set[int] = set()
    for part in field.split(","):
        base, _, step_text = part.partition("/")
        step = int(step_text) if step_text.isdigit() and int(step_text) > 0 else None
        if step_text and step is None:
            raise InvalidCronError(f"bad step in {part!r}")
        if base == "*":
            start, end = 0, 6
        elif "-" in base:
            left, right = base.split("-", 1)
            start, end = _dow_number(left), _dow_number(right)
            if right.strip() == "7":
                end = 7
            if end < start:
                raise InvalidCronError(f"bad range {base!r}")
        else:
            start = end = _dow_number(base)
        days.update(d % 7 for d in range(start, end + 1, step or 1))
    if days == set(range(7)):
        return "*"
    return ",".join(_DAY_NAMES[d] for d in sorted(days))


def cron_trigger(expression: str, tz: ZoneInfo) -> CronTrigger:
    """Build a trigger from a standard five-field crontab line."""
    fields = expression.split()
    if len(fields) != 5:
        raise InvalidCronError("cron needs 5 fields: minute hour day month weekday")
    minute, hour, day, month, dow = fields
    try:
        return CronTrigger(
            minute=minute,
            hour=hour,
            day=day,
            month=month,
            day_of_week=standard_dow_to_names(dow),
            timezone=tz,
        )
    except ValueError as exc:
        raise InvalidCronError(f"invalid cron expression: {exc}") from exc


@dataclass(frozen=True)
class Schedule:
    """A validated schedule."""

    kind: ScheduleKind
    timezone: str
    cron: str | None = None
    run_at: datetime | None = None
    interval_minutes: int | None = None

    @classmethod
    def build(
        cls,
        kind: str,
        *,
        timezone: str,
        cron: str | None = None,
        run_at: datetime | None = None,
        interval_minutes: int | None = None,
        now: datetime | None = None,
    ) -> Schedule:
        """Validate the inputs for ``kind`` and drop the fields that do not apply."""
        try:
            parsed = ScheduleKind(kind)
        except ValueError as exc:
            raise UnknownScheduleKindError(f"unknown schedule kind {kind!r}") from exc
        tz = zone(timezone)
        if parsed is ScheduleKind.ONCE:
            if run_at is None:
                raise RunAtRequiredError("run_at is required for a one-off reminder")
            if run_at.tzinfo is None:
                run_at = run_at.replace(tzinfo=tz)
            run_at = run_at.astimezone(UTC)
            if run_at <= (now or datetime.now(UTC)):
                raise RunAtInPastError("run_at must be in the future")
            return cls(parsed, timezone, run_at=run_at)
        if parsed is ScheduleKind.CRON:
            if not cron:
                raise InvalidCronError("cron expression is required")
            expression = " ".join(cron.split())
            cron_trigger(expression, tz)
            return cls(parsed, timezone, cron=expression)
        if interval_minutes is None or not (
            MIN_INTERVAL_MINUTES <= interval_minutes <= MAX_INTERVAL_MINUTES
        ):
            raise IntervalOutOfRangeError(
                f"interval must be {MIN_INTERVAL_MINUTES}..{MAX_INTERVAL_MINUTES} minutes",
                min=MIN_INTERVAL_MINUTES,
                max=MAX_INTERVAL_MINUTES,
            )
        return cls(parsed, timezone, interval_minutes=interval_minutes)

    def trigger(self, *, start: datetime | None = None) -> BaseTrigger:
        """The APScheduler trigger for this schedule."""
        tz = zone(self.timezone)
        if self.kind is ScheduleKind.ONCE and self.run_at is not None:
            return DateTrigger(run_date=self.run_at, timezone=tz)
        if self.kind is ScheduleKind.CRON and self.cron is not None:
            return cron_trigger(self.cron, tz)
        if self.kind is ScheduleKind.INTERVAL and self.interval_minutes is not None:
            return IntervalTrigger(
                minutes=self.interval_minutes,
                start_date=start or datetime.now(UTC) + timedelta(minutes=self.interval_minutes),
                timezone=tz,
            )
        raise InvalidScheduleError("schedule is incomplete")

    def next_after(self, moment: datetime, *, start: datetime | None = None) -> datetime | None:
        """First fire time strictly after ``moment`` (UTC), or None when it is used up."""
        if self.kind is ScheduleKind.ONCE:
            return self.run_at if self.run_at and self.run_at > moment else None
        trigger = self.trigger(start=start)
        result = trigger.get_next_fire_time(None, moment + timedelta(microseconds=1))
        return result.astimezone(UTC) if result else None
