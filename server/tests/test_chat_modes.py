# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/plan`` (a read-only turn) and ``/goal`` (rounds decided by code), v0.4.0 B4."""

from __future__ import annotations

from typing import Any

from eve.chat.modes import (
    MAX_ROUNDS,
    GoalTurn,
    clean_goal,
    decide,
    parse_goal,
    split_goal,
)
from eve.mcp.types import Level
from eve.state import AppState
from tests.fakes import FakeProvider
from tests.test_chat import owner_id, reply
from tests.test_chat_tools import register

__all__ = ["owner_id"]


def test_split_goal_takes_the_last_line_and_cleans_the_answer() -> None:
    text = "Đã làm xong.\n\nEVE_GOAL: continue: còn 3 đơn\n"
    clean, said = split_goal(text)
    assert clean == "Đã làm xong."
    assert said == ("continue", "còn 3 đơn")
    assert split_goal("EVE_GOAL: done")[1] == ("done", "")
    assert split_goal("không có dòng nào")[1] is None
    # a state that is not one of the four is not a verdict
    assert split_goal("x\nEVE_GOAL: maybe: ?")[1] is None


def test_goal_frame_is_checked() -> None:
    assert parse_goal({"text": "  xong  đơn \n hôm nay", "round": 2}) == GoalTurn(
        "xong đơn hôm nay", 2
    )
    assert parse_goal({"text": "x"}) == GoalTurn("x", 1)
    for bad in (None, "x", {"text": ""}, {"text": "x", "round": 0}, {"text": "x", "round": 99}):
        assert parse_goal(bad) is None
    assert "«" not in clean_goal("a «b» c")
    assert len(clean_goal("a" * 5000)) == 800


def test_the_code_decides_whether_another_round_starts() -> None:
    turn = GoalTurn("g", 1)
    assert decide(turn, ("continue", "còn A"), None)["next"] is True
    assert decide(turn, ("done", ""), None) == {
        "round": 1,
        "state": "done",
        "note": "",
        "next": False,
        "reason": "done",
    }
    for state in ("blocked", "ask"):
        out = decide(turn, (state, "cần gì đó"), None)
        assert out["next"] is False
        assert out["reason"] == state
    # nothing said, or "continue" with nothing missing: unclear, never a loop
    assert decide(turn, None, None)["reason"] == "unclear"
    assert decide(turn, ("continue", ""), None)["reason"] == "unclear"
    # the same missing part twice in a row (accents and case ignored): no progress
    assert decide(GoalTurn("g", 2), ("continue", "Còn  A"), "con a")["reason"] == "no_progress"
    # the round limit
    last = decide(GoalTurn("g", MAX_ROUNDS), ("continue", "còn B"), None)
    assert last["next"] is False
    assert last["reason"] == "max_rounds"


def test_plan_turn_offers_no_write_tool_and_asks_for_a_plan(state: AppState, owner_id: int) -> None:
    register(state, "reader", Level.READONLY, [])
    register(state, "writer", Level.SAFE, [])
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "dọn kho", provider="fake", plan=True)
    request = provider.requests[0]
    names = {t.name for t in request.tools}
    assert "reader" in names
    assert "writer" not in names
    assert request.system
    assert "/plan" in request.system
    done = events[-1]
    messages = state.chat.messages(owner_id, done["conversation_id"])
    assert messages[0].meta
    assert messages[0].meta["chat_plan"] is True
    # the next ordinary turn is not a plan any more
    reply(state, owner_id, "ok", provider="fake", conversation_id=done["conversation_id"])
    assert "writer" in {t.name for t in provider.requests[1].tools}
    assert "/plan" not in (provider.requests[1].system or "")


def _goal_round(
    state: AppState, owner_id: int, answer: str, number: int, **kw: Any
) -> tuple[dict[str, Any], FakeProvider]:
    provider = FakeProvider(chunks=[answer])
    state.chat.registry.override("fake", lambda: provider)
    events = reply(
        state, owner_id, "mục tiêu", provider="fake", goal=GoalTurn("đối soát đơn", number), **kw
    )
    return events[-1], provider


def test_goal_rounds_follow_the_verdict_and_stop_on_no_progress(
    state: AppState, owner_id: int
) -> None:
    done, provider = _goal_round(state, owner_id, "Làm vòng 1.\nEVE_GOAL: continue: còn đơn 7", 1)
    assert done["goal"]["next"] is True
    assert "đối soát đơn" in (provider.requests[0].system or "")
    conv = done["conversation_id"]
    stored = state.chat.messages(owner_id, conv)
    assert stored[-1].content == "Làm vòng 1."  # the EVE_GOAL line never shows
    assert stored[-1].meta
    assert stored[-1].meta["chat_goal"]["round"] == 1
    assert stored[0].meta
    assert stored[0].meta["chat_goal"] == {"round": 1, "auto": False}

    done, _ = _goal_round(
        state, owner_id, "Vòng 2.\nEVE_GOAL: continue: Còn đơn 7", 2, conversation_id=conv
    )
    assert done["goal"]["next"] is False
    assert done["goal"]["reason"] == "no_progress"
    stored = state.chat.messages(owner_id, conv)
    assert stored[-2].meta
    assert stored[-2].meta["chat_goal"] == {"round": 2, "auto": True}

    done, _ = _goal_round(state, owner_id, "Xong.\nEVE_GOAL: done", 1)
    assert done["goal"]["state"] == "done"
    assert done["goal"]["next"] is False


def test_goal_without_a_verdict_stops(state: AppState, owner_id: int) -> None:
    done, _ = _goal_round(state, owner_id, "Tôi đã làm một chút.", 1)
    assert done["goal"]["reason"] == "unclear"
    assert done["goal"]["next"] is False
