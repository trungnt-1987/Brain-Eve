# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Schedule parsing: crontab weekday numbering, timezones, limits."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from eve.jobs.schedule import (
    InvalidScheduleError,
    Schedule,
    ScheduleKind,
    standard_dow_to_names,
)

TZ = "Asia/Ho_Chi_Minh"
NOW = datetime(2026, 11, 18, 0, 0, tzinfo=UTC)  # Wednesday 07:00 in Vietnam


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("*", "*"),
        ("0", "sun"),
        ("7", "sun"),
        ("1-5", "mon,tue,wed,thu,fri"),
        ("0,6", "sun,sat"),
        ("5-7", "sun,fri,sat"),
        ("*/2", "sun,tue,thu,sat"),
        ("0-6", "*"),
        ("MON", "mon"),
    ],
)
def test_weekday_field_uses_standard_numbering(field: str, expected: str) -> None:
    assert standard_dow_to_names(field) == expected


@pytest.mark.parametrize("field", ["8", "5-1", "1/x", "abc"])
def test_bad_weekday_rejected(field: str) -> None:
    with pytest.raises(InvalidScheduleError):
        standard_dow_to_names(field)


def test_cron_monday_fires_on_monday_in_vietnam_time() -> None:
    schedule = Schedule.build("cron", timezone=TZ, cron="0 8 * * 1")
    fire = schedule.next_after(NOW)
    assert fire is not None
    local = fire.astimezone(__import__("zoneinfo").ZoneInfo(TZ))
    assert (local.strftime("%a"), local.hour, local.minute) == ("Mon", 8, 0)
    assert fire.tzinfo is UTC


def test_cron_needs_five_fields_and_valid_values() -> None:
    with pytest.raises(InvalidScheduleError):
        Schedule.build("cron", timezone=TZ, cron="0 8 * *")
    with pytest.raises(InvalidScheduleError):
        Schedule.build("cron", timezone=TZ, cron="61 8 * * *")
    with pytest.raises(InvalidScheduleError):
        Schedule.build("cron", timezone=TZ, cron=None)


def test_once_naive_time_is_local_and_must_be_future() -> None:
    schedule = Schedule.build("once", timezone=TZ, run_at=datetime(2026, 11, 18, 9, 30), now=NOW)
    assert schedule.run_at == datetime(2026, 11, 18, 2, 30, tzinfo=UTC)
    assert schedule.next_after(NOW) == schedule.run_at
    assert schedule.next_after(schedule.run_at) is None
    with pytest.raises(InvalidScheduleError):
        Schedule.build("once", timezone=TZ, run_at=NOW - timedelta(minutes=1), now=NOW)
    with pytest.raises(InvalidScheduleError):
        Schedule.build("once", timezone=TZ, now=NOW)


def test_interval_limits_and_next_time() -> None:
    with pytest.raises(InvalidScheduleError):
        Schedule.build("interval", timezone=TZ, interval_minutes=1)
    schedule = Schedule.build("interval", timezone=TZ, interval_minutes=30)
    assert schedule.kind is ScheduleKind.INTERVAL
    start = NOW + timedelta(minutes=30)
    assert schedule.next_after(NOW, start=start) == start
    assert schedule.next_after(start, start=start) == start + timedelta(minutes=30)


def test_unknown_kind_and_timezone() -> None:
    with pytest.raises(InvalidScheduleError):
        Schedule.build("weekly", timezone=TZ)
    with pytest.raises(InvalidScheduleError):
        Schedule.build("cron", timezone="Mars/Olympus", cron="* * * * *")


def test_incomplete_schedule_has_no_trigger() -> None:
    with pytest.raises(InvalidScheduleError):
        Schedule(ScheduleKind.CRON, TZ).trigger()
