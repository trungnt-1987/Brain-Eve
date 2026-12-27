# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Usage statistics: Settings > "Mức dùng" (v0.1.0, F12)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from eve.core.db import utcnow
from eve.providers.base import Message, ProviderRequest, Role
from eve.providers.routing import Step
from eve.state import AppState
from eve.teams.models import Team, TeamTurn
from eve.usage.ledger import KEEP, UsageLedger
from eve.usage.models import UsageEvent
from eve.usage.service import UsageError, UsageService, period_range, zone
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import owner_id, reply

__all__ = ["owner_id"]

VN = zone("Asia/Ho_Chi_Minh")
#: Friday 11 December 2026, 00:30 in Ho Chi Minh City: still the 10th in UTC.
NOW = datetime(2026, 12, 10, 17, 30, tzinfo=UTC)


def utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=UTC)


@pytest.mark.parametrize(
    ("period", "since", "until"),
    [
        ("today", utc(2026, 12, 10, 17), utc(2026, 12, 11, 17)),
        ("yesterday", utc(2026, 12, 9, 17), utc(2026, 12, 10, 17)),
        ("this_week", utc(2026, 12, 6, 17), utc(2026, 12, 13, 17)),
        ("last_week", utc(2026, 11, 29, 17), utc(2026, 12, 6, 17)),
        ("this_month", utc(2026, 11, 30, 17), utc(2026, 12, 31, 17)),
        ("last_month", utc(2026, 10, 31, 17), utc(2026, 11, 30, 17)),
        ("last_3_months", utc(2026, 9, 30, 17), utc(2026, 12, 31, 17)),
        ("this_year", utc(2025, 12, 31, 17), utc(2026, 12, 31, 17)),
    ],
)
def test_periods_follow_the_owners_calendar(period: str, since: datetime, until: datetime) -> None:
    assert period_range(period, VN, NOW) == (since, until)


def test_the_same_moment_is_another_day_in_utc() -> None:
    assert period_range("today", zone("UTC"), NOW) == (utc(2026, 12, 10), utc(2026, 12, 11))


def test_january_and_a_new_year() -> None:
    now = utc(2027, 1, 5, 12)
    assert period_range("last_month", zone("UTC"), now) == (utc(2026, 12, 1), utc(2027, 1, 1))
    assert period_range("last_3_months", zone("UTC"), now)[0] == utc(2026, 11, 1)


def test_bad_input_is_refused() -> None:
    with pytest.raises(UsageError):
        period_range("forever", VN, NOW)
    with pytest.raises(UsageError):
        zone("Mars/Base")
    with pytest.raises(UsageError):
        zone("../../etc/passwd")


def seed_team(state: AppState) -> None:
    with state.db.session() as session:
        session.add(Team(id="t1", name="Nhóm A"))
        session.add(
            TeamTurn(
                team_id="t1",
                agent="ke-toan",
                role="work",
                status="done",
                engine_at=utcnow(),
                requests=2,
                tokens_in=300,
                tokens_out=40,
                estimated=True,
                provider="gemini",
                model="gemini-x",
            )
        )
        # From before v0.1.34: the Model was not kept.
        session.add(
            TeamTurn(
                team_id="t1",
                agent="ke-toan",
                role="work",
                status="done",
                engine_at=utcnow(),
                requests=1,
                tokens_in=7,
                tokens_out=1,
            )
        )
        # Nothing was spent yet: not counted.
        session.add(TeamTurn(team_id="t1", agent="ke-toan", role="work", status="queued"))


def test_chats_and_teams_are_added_up(state: AppState, owner_id: int) -> None:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "một", provider="fake")
    reply(state, owner_id, "hai", provider="fake")
    seed_team(state)
    service = UsageService(state.db)
    out = service.report(owner_id, period="today", group="model")
    assert out["totals"] == {"input": 327, "output": 45, "turns": 4, "estimated": True}
    by_key = {row["key"]: row for row in out["rows"]}
    assert by_key["fake-1"]["input"] == 20
    assert by_key["gemini-x"]["input"] == 300
    assert by_key[""]["input"] == 7
    assert out["sources"]["chat"]["turns"] == 2
    assert out["sources"]["team"]["output"] == 41
    assert out["sources"]["learning"]["total"] == 0
    assert sum(point["turns"] for point in out["series"]) == 4
    assert out["missing"] == ["unreported"]
    teams = service.report(owner_id, period="today", group="assistant")
    assert {row["key"] for row in teams["rows"]} == {"eve", "ke-toan"}
    chats = service.report(owner_id, period="today", group="chat")
    assert {row["label"] for row in chats["rows"]} >= {"một", "hai", "Nhóm A"}
    assert [r["key"] for r in service.report(owner_id, period="today", group="source")["rows"]] == [
        "team",
        "chat",
    ]


def test_chatbot_background_and_picture_calls_are_counted(state: AppState, owner_id: int) -> None:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    step = Step(provider="fake", model=None, effort=None, account=None, role="main")
    request = ProviderRequest(messages=[Message(Role.USER, "chào")], system="", max_tokens=100)
    registry = state.chat.registry
    # A plain registry (a chat, which counts in its own message) writes nothing.
    asyncio.run(registry.complete(request, [step]))
    asyncio.run(registry.metered("chatbot").complete(request, [step]))
    asyncio.run(registry.metered("chatbot").complete(request, [step]))
    asyncio.run(registry.metered("background").complete(request, [step]))
    assert registry.ledger is not None
    registry.ledger.record("image", "chatgpt", "")
    registry.ledger.record("nonsense", "x", "y", 5, 5)  # not a source: ignored
    out = UsageService(state.db).report(owner_id, period="today", group="source")
    rows = {row["key"]: row for row in out["rows"]}
    assert set(rows) == {"chatbot", "background", "image"}
    assert rows["chatbot"]["turns"] == 2
    assert rows["chatbot"]["input"] == 20
    assert rows["image"]["turns"] == 1
    assert rows["image"]["input"] == rows["image"]["output"] == 0
    assert out["sources"]["background"]["turns"] == 1
    by_model = UsageService(state.db).report(owner_id, period="today", group="model")
    assert {row["key"] for row in by_model["rows"]} == {"fake-1", ""}
    by_work = UsageService(state.db).report(owner_id, period="today", group="assistant")
    # QA1-13: the empty key was shown as a second "Eve"; the page names "@background" and so on.
    assert {(row["key"], row["label"]) for row in by_work["rows"]} == {
        ("@chatbot", None),
        ("@background", None),
        ("@image", None),
    }


def test_a_ledger_that_fails_never_breaks_the_answer(state: AppState, owner_id: int) -> None:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    step = Step(provider="fake", model=None, effort=None, account=None, role="main")
    request = ProviderRequest(messages=[Message(Role.USER, "chào")], system="", max_tokens=100)
    registry = state.chat.registry
    assert registry.ledger is not None

    def boom() -> None:
        raise RuntimeError("db gone")

    registry.ledger._db = SimpleNamespace(session=boom)  # type: ignore[assignment]
    done, _ = asyncio.run(registry.metered("chatbot").complete(request, [step]))
    assert done.text


def test_another_owner_sees_nothing_of_the_chats(state: AppState, owner_id: int) -> None:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "một", provider="fake")
    other = UsageService(state.db).report(owner_id + 1, period="today")
    assert other["totals"]["turns"] == 0
    assert other["rows"] == []


def test_the_change_against_the_span_before(state: AppState, owner_id: int) -> None:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "một", provider="fake")
    service = UsageService(state.db)
    assert service.report(owner_id, period="today")["delta_pct"] is None  # nothing before
    tomorrow = utcnow() + timedelta(days=1)
    out = service.report(owner_id, period="yesterday", now=tomorrow)
    assert out["totals"]["turns"] == 1


def test_api_needs_a_session_and_checks_its_input(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    assert client.get("/api/usage").status_code == 401
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    ok = client.get("/api/usage", params={"period": "today", "tz": "Asia/Ho_Chi_Minh"})
    assert ok.status_code == 200
    assert ok.json()["totals"]["turns"] == 0
    for bad in ({"period": "x"}, {"group": "x"}, {"tz": "Mars/Base"}):
        assert client.get("/api/usage", params=bad).status_code == 422


def test_old_counts_go_also_where_eve_restarts_often(state: AppState) -> None:
    """DEV1-11: they went at every 500th call of one run, which a small install never reaches."""
    with state.db.session() as session:
        old = UsageEvent(source="background", provider="p", model="cu", at=utcnow() - KEEP * 1.1)
        session.add(old)
    UsageLedger(state.db).record("background", "p", "moi")
    with state.db.session() as session:
        assert session.scalars(select(UsageEvent.model)).all() == ["moi"]
