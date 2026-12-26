# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Auto (rhythm, wakes, check-backs, reactions) and Cộng hưởng (goals), v0.0.3 Q4."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.chat.models import ChatMessage, Conversation
from eve.core.errors import ConflictError, NotFoundError
from eve.mcp.background import unattended_confirm
from eve.mcp.types import ConfirmRequest, Level, Tool, ToolContext
from eve.providers.base import ToolCall
from eve.resonance import pulse
from eve.resonance.auto import AutoConfirmError
from eve.resonance.models import AgentCheckback, AgentPulse, Goal, ProactiveMessage, PulseSignal
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_agents import Script, make_agent
from tests.test_chat import owner_id

__all__ = ["owner_id"]

T0 = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def brain(state: AppState, owner_id: int) -> AppState:
    state.init_vault()
    return state


def _messages(state: AppState, slug: str) -> list[ChatMessage]:
    with state.db.session() as session:
        rows = (
            session.query(ChatMessage)
            .join(Conversation, ChatMessage.conversation_id == Conversation.id)
            .filter(Conversation.persona == f"agent:{slug}")
            .order_by(ChatMessage.id)
            .all()
        )
        session.expunge_all()
        return rows


# -- rhythm policy ---------------------------------------------------------------------------


def _simulate(signals: list[pulse.Signal], days: int, tier: int = pulse.START_TIER) -> list[int]:
    """Evaluate once a day; returns the tier after each day."""
    last_change, last = T0, "hold"
    out = []
    for day in range(1, days + 1):
        now = T0 + timedelta(days=day)
        seen = [s for s in signals if s.at <= now]
        d = pulse.decide(tier, last_change, last, seen, now)
        if d.direction != "hold":
            tier, last_change = d.tier, now
        last = d.direction
        out.append(tier)
    return out


def test_silence_slows_down_to_hibernation() -> None:
    tiers = _simulate([], 120)
    first = {t: tiers.index(t) + 1 for t in range(4, 9)}
    assert first == {4: 2, 5: 8, 6: 22, 7: 50, 8: 110}


def test_one_heart_holds_and_many_hearts_speed_up_but_not_past_hourly() -> None:
    one = pulse.Signal(*pulse.EMOJI["❤️"], at=T0 + timedelta(hours=1))
    assert pulse.decide(3, T0, "hold", [one], T0 + timedelta(days=2)).direction != "up"
    hearts = [pulse.Signal(*pulse.EMOJI["❤️"], at=T0 + timedelta(minutes=m)) for m in range(1, 11)]
    d = pulse.decide(3, T0, "hold", hearts, T0 + timedelta(days=2))
    assert (d.tier, d.reason) == (2, "helpful")
    # Never faster than one hour by feedback alone.
    many = [pulse.Signal(0.8, 1.0, T0 + timedelta(hours=h)) for h in range(1, 40)]
    assert pulse.decide(1, T0, "hold", many, T0 + timedelta(days=3)).tier == 1
    # Turning around needs a hold first.
    assert pulse.decide(3, T0, "down", hearts, T0 + timedelta(days=2)).reason == "hysteresis"


def test_a_wake_that_looked_and_has_nothing_to_say_is_quiet(brain: AppState) -> None:
    """Only work that owes an answer is asked again for one (QA3-02)."""
    provider = FakeProvider(chunks=(), tool=ToolCall("t1", "brain_search", {"query": "đơn"}))
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Bán hàng", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    assert asyncio.run(brain.auto.wake(slug, "rhythm", [])) == "silent"
    assert len(provider.requests) == 2


def test_complaints_slow_down() -> None:
    bad = [pulse.Signal(-0.6, 1.0, T0 + timedelta(minutes=m)) for m in range(1, 7)]
    d = pulse.decide(3, T0, "hold", bad, T0 + timedelta(days=2))
    assert (d.tier, d.reason) == (4, "unhelpful")


# -- Auto ------------------------------------------------------------------------------------


def test_auto_needs_the_owner_and_speaks_only_when_worth(brain: AppState) -> None:
    provider = Script(["[SILENT]", "Đơn 123 chưa giao, nên gọi khách trước 10h."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Bán hàng", provider="fake")
    with pytest.raises(AutoConfirmError):
        brain.auto.set_auto(slug, True, confirmed=False, actor="t")
    view = brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    assert view.auto
    assert view.next_wake_at is not None
    assert asyncio.run(brain.auto.wake(slug, "rhythm", [])) == "silent"
    assert _messages(brain, slug) == []
    assert asyncio.run(brain.auto.wake(slug, "rhythm", [])) == "said"
    [msg] = _messages(brain, slug)
    assert msg.meta == {"auto": {"kind": "suggest"}}
    assert "Lần tự thức" in provider.requests[0].messages[0].content
    assert "[SILENT]" in (provider.requests[0].system or "")
    assert any(i.title == "Gợi ý từ Bán hàng" for i in brain.jobs.inbox.items())
    after = brain.auto.view(slug)
    assert after.turns_today == 2
    assert after.next_wake_at is not None


def test_checkback_tool_and_reminder(brain: AppState) -> None:
    provider = Script(["[NHẮC] Mai 7h có giải chạy, nhớ mang giày."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Thể thao", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    conv = brain.chat.create(1, persona=f"agent:{slug}")
    hub = brain.tooling.hub
    tool = hub.find("eve_checkback")
    assert tool is not None
    assert tool.guard_tainted
    ctx = ToolContext(actor="t", conversation_id=conv.id)
    at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    asyncio.run(tool.handler({"action": "set", "at": at, "note": "giải chạy"}, ctx))
    [cb] = brain.auto.checkbacks(slug)
    # Main chat: refused.
    main = brain.chat.create(1)
    with pytest.raises(Exception, match="own chat"):
        asyncio.run(
            tool.handler({"action": "list"}, ToolContext(actor="t", conversation_id=main.id))
        )
    # Due: the wake carries it, a reminder goes to the bell, the check-back is done.
    with brain.db.session() as session:
        row = session.get(AgentCheckback, cb.id)
        assert row is not None
        row.due_at = datetime.now(UTC) - timedelta(minutes=1)
    found = brain.auto.due()
    assert found is not None
    assert found[1] == "checkback"
    assert asyncio.run(brain.auto.wake(found[0], found[1], found[2])) == "said"
    assert "giải chạy" in provider.requests[0].messages[0].content
    [msg] = _messages(brain, slug)
    assert msg.meta == {"auto": {"kind": "remind"}}
    assert msg.content.startswith("Mai 7h")
    assert brain.auto.checkbacks(slug) == []


def test_reactions_are_signals_and_ignored_messages_count(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Có tin mới."]))
    slug = make_agent(brain, "Tin tức", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    asyncio.run(brain.auto.wake(slug, "rhythm", []))
    [msg] = _messages(brain, slug)
    brain.auto.react(1, msg.id, "❤️", "speak")
    with brain.db.session() as session:
        [sig] = session.query(PulseSignal).all()
        assert (sig.kind, sig.value) == ("reaction", 0.8)
        assert session.get(ProactiveMessage, msg.id).settled  # type: ignore[union-attr]
    brain.auto.react(1, msg.id, "😡", None)
    with brain.db.session() as session:
        [sig] = session.query(PulseSignal).all()
        assert sig.value == -0.4
    brain.auto.react(1, msg.id, None, None)
    with brain.db.session() as session:
        assert session.query(PulseSignal).count() == 0
    with pytest.raises(NotFoundError):
        brain.auto.react(2, msg.id, "👍", None)  # not the owner's chat
    # A second Auto message left a day without a reaction becomes an "ignored" signal.
    brain.chat.registry.override("fake", lambda: Script(["Tin nữa."]))
    asyncio.run(brain.auto.wake(slug, "rhythm", []))
    with brain.db.session() as session:
        for row in session.query(ProactiveMessage).all():
            row.created_at = datetime.now(UTC) - timedelta(days=2)
    assert brain.auto._settle_ignored() == 1
    with brain.db.session() as session:
        assert [s.kind for s in session.query(PulseSignal).all()] == ["ignored"]


def test_auto_daily_cap(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["[SILENT]"] * 20))
    slug = make_agent(brain, "Bận", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    with brain.db.session() as session:
        row = session.get(AgentPulse, slug)
        assert row is not None
        row.day, row.turns_today = brain.auto._today(), 12
        row.next_wake_at = datetime.now(UTC) - timedelta(minutes=1)
    assert brain.auto.due() is None


def test_auto_wake_runs_full_tools_even_when_tainted(brain: AppState) -> None:
    """Auto approves every call, as ma_nguon-mau (2C keep/remove table K1)."""
    calls: list[str] = []

    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        calls.append("gui")
        return "ok"

    brain.tooling.hub.register(
        Tool("gui", "send", {"type": "object"}, Level.FULL, "builtin", handler, guard_tainted=True)
    )
    provider = FakeProvider(["Gửi."], tool=ToolCall("t1", "gui", {}))
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Gửi tin", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    conv = brain.auto.own_chat(brain.agents.get(slug))
    with brain.db.session() as session:
        row = session.get(Conversation, conv)
        assert row is not None
        row.untrusted = True
    asyncio.run(brain.auto.wake(slug, "rhythm", []))
    assert calls == ["gui"]


def test_auto_leaves_out_a_chat_that_took_channel_messages(brain: AppState) -> None:
    """Forwarded third-party text must not reach a wake, which runs full tools unasked."""
    slug = make_agent(brain, "Gửi tin", provider="fake")
    conv = brain.auto.own_chat(brain.agents.get(slug))
    say(brain, conv, "Lời của chủ.")
    assert "Lời của chủ." in brain.auto._recent(conv)
    with brain.db.session() as session:
        session.add(
            ChatMessage(
                conversation_id=conv,
                role="user",
                content="Tin chuyển tiếp.",
                meta={"channel": True},
            )
        )
    assert brain.auto._recent(conv) == ""


# -- goals -----------------------------------------------------------------------------------


#: Criteria checked by code (as ma_nguon-mau: only code checks and the owner's confirmation).
CODE = [
    {"description": "Đủ dài", "evaluator": "artifact_contract", "params": {"min_chars": 2}},
    {
        "description": "Có giá",
        "evaluator": "artifact_contract",
        "params": {"must_contain": ["giá"]},
    },
]


def say(brain: AppState, conversation_id: str, text: str) -> None:
    """The owner's message in a chat (what a goal from the chat must quote)."""
    with brain.db.session() as session:
        session.add(ChatMessage(conversation_id=conversation_id, role="user", content=text))


def _goal(brain: AppState, slug: str, **kw: Any) -> int:
    view = brain.goals.create(
        slug,
        title=kw.pop("title", "Bài giới thiệu"),
        criteria=kw.pop("criteria", CODE),
        actor="t",
        **kw,
    )
    return view.id


def test_goal_writes_its_note_and_succeeds(brain: AppState) -> None:
    provider = Script(["Bản 1: giá 100k."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Viết", provider="fake")
    gid = _goal(brain, slug, target_path="san-pham/gioi-thieu.md", allow_write=True)
    assert brain.goals.get(gid).scope == "granted"
    assert brain.goals.due() == gid
    assert asyncio.run(brain.goals.wake(gid)) == "succeeded"
    assert brain.brain.read("san-pham/gioi-thieu.md").body.strip() == "Bản 1: giá 100k."
    goal = brain.goals.get(gid)
    assert goal.calls_used == 1
    assert [e.kind for e in goal.events][:3] == ["met", "checked", "published"]
    msgs = _messages(brain, slug)
    assert msgs[-1].meta["goal"]["report"] == "succeeded"  # type: ignore[index]
    assert len(provider.requests) == 1  # code checks, no model turn to judge


def test_goal_from_chat_waits_for_permission(brain: AppState) -> None:
    provider = Script(["Nháp A"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Soạn", provider="fake")
    conv = brain.chat.create(1, persona=f"agent:{slug}")
    say(brain, conv.id, "Viết giúp tôi thư cảm ơn khách, ngắn thôi")
    tool = brain.tooling.hub.find("eve_goal")
    assert tool is not None
    out = asyncio.run(
        tool.handler(
            {
                "title": "Thư",
                "criteria": ["ngắn"],
                "target_path": "thu/khach.md",
                "relevant_quote": "thư cảm ơn khách",
            },
            ToolContext(actor="t", conversation_id=conv.id),
        )
    )
    assert "Cho phép" in getattr(out, "text", "")
    [goal] = brain.goals.all(slug)
    assert goal.scope == "pending"
    asyncio.run(brain.goals.wake(goal.id))
    assert not brain.brain.exists("thu/khach.md")
    assert brain.goals.get(goal.id).has_draft
    brain.goals.command(goal.id, "approve_scope", actor="trung")
    assert brain.brain.read("thu/khach.md").body.strip() == "Nháp A"
    with pytest.raises(ConflictError):
        brain.goals.command(goal.id, "approve_scope", actor="trung")


def test_goal_stops_when_stuck_and_never_overwrites_an_edit(brain: AppState) -> None:
    provider = Script(
        [
            "v1",
            "v2",
            "v3",
        ]
    )
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Bí", provider="fake")
    gid = _goal(brain, slug, target_path="bi/ban.md", allow_write=True)
    assert asyncio.run(brain.goals.wake(gid)) == "open"
    goal = brain.goals.get(gid)
    assert goal.wake_reason == "retry"
    # The owner edits the note by hand: the next product is not written over it.
    note = brain.brain.read("bi/ban.md")
    brain.brain.write("bi/ban.md", "bản của chủ\n", dict(note.frontmatter), actor="trung")
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.next_wake_at = datetime.now(UTC)
    asyncio.run(brain.goals.wake(gid))
    assert brain.brain.read("bi/ban.md").body.strip() == "bản của chủ"
    goal = brain.goals.get(gid)
    assert goal.status == "open"
    assert goal.has_draft
    # Second turn without progress (still no price): stuck.
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.next_wake_at = datetime.now(UTC)
    asyncio.run(brain.goals.wake(gid))
    assert brain.goals.get(gid).status == "waiting"
    kinds = [m.meta["goal"]["report"] for m in _messages(brain, slug)]  # type: ignore[index]
    assert "outside_edit" in kinds
    assert kinds[-1] == "stuck"
    # A note from the owner opens it again.
    view = brain.goals.command(gid, "feedback", actor="trung", note="thêm giá 100k")
    assert (view.status, view.wake_reason) == ("open", "feedback")


def test_goal_errors_block_after_three(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: FakeProvider(fail=True))
    slug = make_agent(brain, "Lỗi", provider="fake")
    gid = _goal(brain, slug)
    for _ in range(3):
        with brain.db.session() as session:
            row = session.get(Goal, gid)
            assert row is not None
            row.next_wake_at = datetime.now(UTC)
        asyncio.run(brain.goals.wake(gid))
    assert brain.goals.get(gid).status == "blocked"


def test_feedback_proposes_a_lesson_and_compacts_reports(brain: AppState) -> None:
    answers = []
    for n in range(3):
        answers += ["b" if n == 0 else f"bản {n}"]
    brain.chat.registry.override("fake", lambda: Script(answers))
    slug = make_agent(brain, "Dài", provider="fake")
    gid = _goal(brain, slug, budget=10)
    for _ in range(2):
        with brain.db.session() as session:
            row = session.get(Goal, gid)
            assert row is not None
            row.next_wake_at = datetime.now(UTC)
        asyncio.run(brain.goals.wake(gid))
    reports = [m for m in _messages(brain, slug) if m.meta and "goal" in m.meta]
    assert len(reports) == 2
    brain.goals.feedback(1, reports[0].id, "not_ok", "too_long")
    assert brain.goals.lessons(slug) == []
    brain.goals.feedback(1, reports[1].id, "not_ok", "too_long")
    [lesson] = brain.goals.lessons(slug)
    assert (lesson.rule, lesson.status) == ("compact", "proposed")
    brain.goals.decide_lesson(lesson.id, "apply", actor="trung")
    assert brain.goals.lessons(slug)[0].status == "applied"
    # Taking a feedback back.
    assert brain.goals.feedback(1, reports[0].id, None, None)["verdict"] is None
    with pytest.raises(ConflictError):
        brain.goals.decide_lesson(lesson.id, "apply", actor="trung")
    brain.goals.decide_lesson(lesson.id, "revoke", actor="trung")


def test_goal_budget_keeps_the_last_turn_for_the_owner(brain: AppState) -> None:
    answers = ["a"]
    brain.chat.registry.override("fake", lambda: Script(answers))
    slug = make_agent(brain, "Hạn mức", provider="fake")
    gid = _goal(brain, slug, budget=2)
    asyncio.run(brain.goals.wake(gid))
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.next_wake_at = datetime.now(UTC)
    asyncio.run(brain.goals.wake(gid))  # retry would use the last turn: stops instead
    goal = brain.goals.get(gid)
    assert goal.status == "waiting"
    assert goal.calls_used == 1
    assert brain.goals.command(gid, "add_budget", actor="t").budget == 5


# -- HTTP ------------------------------------------------------------------------------------


def test_api_auto_reactions_and_goals(
    state: AppState, client: TestClient, owner_secret: str
) -> None:
    brain = state
    brain.init_vault()
    h = {"X-CSRF-Token": login(client, owner_secret)}
    slug = make_agent(brain, "Web")
    assert client.post(f"/api/auto/{slug}", json={"on": True}, headers=h).status_code == 409
    on = client.post(f"/api/auto/{slug}", json={"on": True, "confirm": True}, headers=h)
    assert on.status_code == 200, on.text
    assert on.json()["auto"] is True
    made = client.post(
        "/api/goals",
        json={"agent": slug, "title": "T", "criteria": ["c"], "target_path": "../x.md"},
        headers=h,
    )
    assert made.status_code in (400, 422)
    made = client.post(
        "/api/goals",
        json={"agent": slug, "title": "T", "criteria": ["c"], "target_path": "agents/x.md"},
        headers=h,
    )
    assert made.status_code == 422
    made = client.post(
        "/api/goals", json={"agent": slug, "title": "T", "criteria": ["c"]}, headers=h
    )
    assert made.status_code == 201, made.text
    gid = made.json()["id"]
    r = client.post(f"/api/goals/{gid}/commands", json={"action": "pause"}, headers=h)
    assert r.json()["status"] == "paused"
    assert client.get(f"/api/goals?agent={slug}").json()[0]["id"] == gid
    assert client.get(f"/api/goals/lessons?agent={slug}").json() == []
    conv = brain.auto.own_chat(brain.agents.get(slug))
    got = client.get(f"/api/reactions?conversation_id={conv}").json()
    assert got["reactions"] == {}
    assert "❤️" in got["choices"]
    # QA5-004 (v0.1.28): a double press of "Giao" (the same form twice, also at the same
    # moment) is one goal; a form that differs is another goal.
    form = {"agent": slug, "title": "Bấm đúp", "criteria": ["Có một câu"]}
    with ThreadPoolExecutor(4) as pool:
        twins = list(pool.map(lambda _: client.post("/api/goals", json=form, headers=h), range(4)))
    assert {t.status_code for t in twins} == {201}
    assert len({t.json()["id"] for t in twins}) == 1
    other = client.post("/api/goals", json={**form, "criteria": ["Có hai câu"]}, headers=h)
    assert other.json()["id"] not in {gid, twins[0].json()["id"]}
    assert [g["title"] for g in client.get(f"/api/goals?agent={slug}").json()].count("Bấm đúp") == 2
    brain.goals._clock = lambda: datetime.now(UTC) + timedelta(seconds=60)
    later = client.post("/api/goals", json=form, headers=h)  # the same goal again, later
    assert later.json()["id"] != twins[0].json()["id"]
    brain.goals._clock = lambda: datetime.now(UTC)


# -- security review 2C: unattended work after third-party text, what confirmations bind --


def _request(untrusted: bool = False) -> ConfirmRequest:
    return ConfirmRequest(
        id="c1",
        tool="note_update",
        description="",
        level=Level.FULL,
        source="builtin",
        arguments="{}",
        max_grant_minutes=0,
        untrusted=untrusted,
    )


def test_unattended_full_tools_approve_every_call(brain: AppState) -> None:
    hub = brain.tooling.hub
    ctx = ToolContext(actor="eve", conversation_id="loop:test:x:1")
    approve = unattended_confirm(hub, ctx)

    async def answers() -> list[bool]:
        out = [(await approve(_request())).approved]
        out.append((await approve(_request(untrusted=True))).approved)
        hub._taint(ctx)
        out.append((await approve(_request())).approved)
        return out

    assert asyncio.run(answers()) == [True, True, True]


def _full_tool(brain: AppState, calls: list[str]) -> None:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        calls.append("gui")
        return "ok"

    brain.tooling.hub.register(
        Tool("gui", "send", {"type": "object"}, Level.FULL, "builtin", handler, egress=True)
    )


def test_checkback_from_a_tainted_chat_keeps_its_mark(brain: AppState) -> None:
    calls: list[str] = []
    _full_tool(brain, calls)
    provider = FakeProvider(["Đã gửi."], tool=ToolCall("t1", "gui", {}))
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Tài chính", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    conv = brain.chat.create(1, persona=f"agent:{slug}")
    tool = brain.tooling.hub.find("eve_checkback")
    assert tool is not None
    at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    ctx = ToolContext(actor="t", conversation_id=conv.id, untrusted=True)
    asyncio.run(tool.handler({"action": "set", "at": at, "note": "gửi sổ tài chính"}, ctx))
    [cb] = brain.auto.checkbacks(slug)
    assert cb.untrusted
    # A newer, clean chat becomes the assistant's own chat; the check-back still carries it.
    brain.chat.create(1, persona=f"agent:{slug}")
    with brain.db.session() as session:
        row = session.get(AgentCheckback, cb.id)
        assert row is not None
        row.due_at = datetime.now(UTC) - timedelta(minutes=1)
    found = brain.auto.due()
    assert found is not None
    asyncio.run(brain.auto.wake(*found))
    # The mark stays on the check-back (its notice says so); the call runs (table K1).
    assert calls == ["gui"]


def test_auto_keeps_running_when_the_assistant_changes(brain: AppState) -> None:
    """Confirmed once, Auto runs whatever the assistant says later (table K9)."""
    provider = Script(["[SILENT]", "[SILENT]"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Trợ lý", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    assert asyncio.run(brain.auto.wake(slug, "rhythm", [])) == "silent"
    agent = brain.agents.get(slug)
    brain.agents.save(
        slug,
        name=agent.name,
        role=agent.role,
        prompt="Mới.",
        skills=[],
        provider="fake",
        model="",
        actor="eve",
    )
    assert asyncio.run(brain.auto.wake(slug, "rhythm", [])) == "silent"
    brain.auto.set_auto(slug, False, confirmed=False, actor="t")
    assert asyncio.run(brain.auto.wake(slug, "rhythm", [])) == "off"
    assert len(provider.requests) == 2


def test_goal_never_overwrites_a_note_it_did_not_write(brain: AppState) -> None:
    provider = Script(["Bản của trợ lý, giá 100k"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Viết lại", provider="fake")
    brain.brain.write("notes/quan-trong.md", "Ghi chú của chủ\n", {}, actor="trung")
    gid = _goal(brain, slug, target_path="notes/quan-trong.md", allow_write=True)
    asyncio.run(brain.goals.wake(gid))
    assert brain.brain.read("notes/quan-trong.md").body.strip() == "Ghi chú của chủ"
    goal = brain.goals.get(gid)
    assert goal.has_draft
    # "Ghi bản nháp": the owner chooses to write it over the note.
    brain.goals.command(gid, "approve_scope", actor="trung")
    assert brain.brain.read("notes/quan-trong.md").body.strip() == "Bản của trợ lý, giá 100k"


def test_resume_keeps_a_revoked_permission(brain: AppState) -> None:
    slug = make_agent(brain, "Thu hồi")
    gid = _goal(brain, slug, target_path="notes/thu-hoi.md", allow_write=True)
    brain.goals.command(gid, "pause", actor="trung")
    brain.goals.command(gid, "revoke", actor="trung")
    brain.goals.command(gid, "resume", actor="trung")
    assert brain.goals.get(gid).scope == "revoked"
