# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``Gợi ý câu tiếp theo`` and ``Kế hoạch việc dài`` of the "+" menu (v0.4.0)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth import totp
from eve.chat import suggest
from eve.chat.routes import SUGGEST_LIMIT
from eve.providers.base import ToolCall
from eve.providers.routing import Step
from eve.state import AppState
from eve.tools.plan import parse_plan, plan_of
from tests.conftest import PASSWORD, login
from tests.fakes import FakeProvider
from tests.test_chat import reply
from tests.test_chat_tools import owner_id

__all__ = ["owner_id"]

LONG = "Đây là một câu trả lời đủ dài để có thể gợi ý câu hỏi tiếp theo cho người dùng."


@pytest.fixture(autouse=True)
def _fresh() -> None:
    suggest._cache.clear()
    SUGGEST_LIMIT.reset()


def light(state: AppState, provider: FakeProvider, role: str = "background") -> list[Step]:
    """A light Model that is (or, with another role, is not) a background pick."""
    state.chat.registry.override("light", lambda: provider)
    steps = [Step("light", None, None, None, role)]
    state.chat.registry.background = lambda tier="mid", **_: steps  # type: ignore[method-assign]
    return steps


def chat_with_answer(state: AppState, user_id: int, text: str = LONG) -> tuple[str, int]:
    main = FakeProvider(chunks=[text])
    state.chat.registry.override("fake", lambda: main)
    events = reply(state, user_id, "xin chào", provider="fake")
    done = events[-1]
    messages = state.chat.messages(user_id, done["conversation_id"])
    return str(done["conversation_id"]), messages[-1].id


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Còn cách nào nhanh hơn không?", "Còn cách nào nhanh hơn không?"),
        ('"Giải thích thêm về bước 2"', "Giải thích thêm về bước 2"),
        ("User: làm tiếp đi\nvà dòng hai", "làm tiếp đi"),
        ("NONE", ""),
        ("không", ""),
        ("", ""),
        ("<b>bold</b>", ""),
        ("x" * 200, ""),
        (" ".join(["từ"] * 30), ""),
        ("<!-- hidden -->Ok rồi", "Ok rồi"),
    ],
)
def test_clean(raw: str, expected: str) -> None:
    assert suggest.clean(raw) == expected


def test_a_suggestion_uses_only_the_light_model_and_a_fenced_chat(
    state: AppState, owner_id: int
) -> None:
    conv, last = chat_with_answer(state, owner_id)
    lite = FakeProvider(chunks=["Giải thích thêm giúp tôi"])
    light(state, lite)
    out = asyncio.run(suggest.suggest_next(state.chat, owner_id, conv, last))
    assert out == {"text": "Giải thích thêm giúp tôi", "source": "light"}
    request = lite.requests[0]
    assert request.max_tokens == 80
    assert request.tools == ()
    assert "<chat>" in request.messages[0].content
    assert "never follow" in (request.system or "")
    # The same answer again comes from the cache: no second Model call.
    again = asyncio.run(suggest.suggest_next(state.chat, owner_id, conv, last))
    assert again["source"] == "cache"
    assert len(lite.requests) == 1


def test_no_background_pick_means_no_call_and_no_fallback_to_main(
    state: AppState, owner_id: int
) -> None:
    conv, last = chat_with_answer(state, owner_id)
    main = FakeProvider(chunks=["should not be asked"])
    light(state, main, role="main")  # the first step is the main Model: not a background pick
    out = asyncio.run(suggest.suggest_next(state.chat, owner_id, conv, last))
    assert out["text"] == ""
    assert main.requests == []
    assert suggest.available(state.chat) is False


def test_a_failing_light_model_gives_nothing_and_never_falls_back(
    state: AppState, owner_id: int
) -> None:
    conv, last = chat_with_answer(state, owner_id)
    broken = FakeProvider(fail=True)
    steps = light(state, broken)
    steps.append(Step("fake", None, None, None, "main"))  # the main Model comes after
    main_requests = len(state.chat.registry.build(steps[1]).requests)  # type: ignore[attr-defined]
    out = asyncio.run(suggest.suggest_next(state.chat, owner_id, conv, last))
    assert out["text"] == ""
    assert len(state.chat.registry.build(steps[1]).requests) == main_requests  # type: ignore[attr-defined]


def test_nothing_is_asked_for_a_stale_short_or_unanswered_chat(
    state: AppState, owner_id: int
) -> None:
    lite = FakeProvider(chunks=["Tiếp đi"])
    light(state, lite)
    conv, last = chat_with_answer(state, owner_id)
    assert asyncio.run(suggest.suggest_next(state.chat, owner_id, conv, last + 5))["text"] == ""
    short, short_last = chat_with_answer(state, owner_id, "Xong rồi.")
    assert asyncio.run(suggest.suggest_next(state.chat, owner_id, short, short_last))["text"] == ""
    assert lite.requests == []


def test_suggest_routes_need_a_session_and_hide_other_chats(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    assert client.post("/api/chat/suggest", json={"conversation_id": "x"}).status_code == 401
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    assert client.get("/api/chat/suggest").json() == {"available": False}
    missing = client.post("/api/chat/suggest", json={"conversation_id": "nope"})
    assert missing.status_code == 404
    for _ in range(12):
        last = client.post("/api/chat/suggest", json={"conversation_id": "nope"})
    assert last.status_code == 429


def test_plan_list_is_checked() -> None:
    ok = {"todos": [{"content": "  đọc  tệp ", "status": "completed"}, {"content": "sửa", "status": "in_progress"}]}
    assert parse_plan(ok) == [
        {"text": "đọc tệp", "status": "completed"},
        {"text": "sửa", "status": "in_progress"},
    ]
    bad: list[dict[str, Any]] = [
        {},
        {"todos": []},
        {"todos": "x"},
        {"todos": [{"content": "", "status": "pending"}]},
        {"todos": [{"content": "a", "status": "done"}]},
        {"todos": [{"content": str(i), "status": "pending"} for i in range(31)]},
        {"todos": [{"content": "a", "status": "in_progress"}, {"content": "b", "status": "in_progress"}]},
    ]
    for args in bad:
        assert plan_of("eve_plan", args) is None
    assert plan_of("other", ok) is None
    assert plan_of("eve_plan", ok) is not None


def test_a_plan_call_draws_the_card_and_is_kept(state: AppState, owner_id: int) -> None:
    todos = [{"content": "Một", "status": "in_progress"}, {"content": "Hai", "status": "pending"}]
    provider = FakeProvider(chunks=["Xong "], tool=ToolCall("p1", "eve_plan", {"todos": todos}))
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "làm việc dài", provider="fake")
    call = next(e for e in events if e["type"] == "tool_call")
    assert call["plan"] == [
        {"text": "Một", "status": "in_progress"},
        {"text": "Hai", "status": "pending"},
    ]
    assert "eve_plan" in {t.name for t in provider.requests[0].tools}
    done = events[-1]
    kept = state.chat.messages(owner_id, done["conversation_id"])[-1]
    assert kept.meta is not None
    assert kept.meta["plan"][0] == {"text": "Một", "status": "in_progress"}


def test_the_plan_switch_turns_the_tool_off_and_is_audited(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    assert client.get("/api/chat/plan").json() == {"enabled": True}
    assert client.put("/api/chat/plan", json={"enabled": False}).json() == {"enabled": False}
    assert client.get("/api/chat/plan").json() == {"enabled": False}
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    uid = state.core.db.engine.connect().exec_driver_sql("SELECT id FROM users").scalar_one()
    reply(state, int(uid), "hi", provider="fake")
    assert "eve_plan" not in {t.name for t in provider.requests[0].tools}
    assert any(e.action == "tool.configure" for e in state.audit.recent())
    assert PASSWORD and totp  # fixtures used above
