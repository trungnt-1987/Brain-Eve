# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chat turns that call tools through the Hub, with confirmation over the WebSocket."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth import totp
from eve.core.config import Settings
from eve.engines.base import Role, ToolCall
from eve.mcp.types import Level, Mode, Tool, ToolContext
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeEngine
from tests.test_chat import WS_URL, owner_id, reply, ws_headers

__all__ = ["owner_id"]


def register(state: AppState, name: str, level: Level, calls: list[dict[str, Any]]) -> None:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        calls.append(args)
        return f"{name} result for {args.get('q')}"

    state.tooling.hub.register(
        Tool(name, f"{name} tool", {"type": "object"}, level, "builtin", handler)
    )


def test_tool_round_trip(state: AppState, owner_id: int) -> None:
    calls: list[dict[str, Any]] = []
    register(state, "lookup", Level.SAFE, calls)
    engine = FakeEngine(chunks=["Đang tra. "], tool=ToolCall("t1", "lookup", {"q": "giá"}))
    state.chat.registry.override("fake", lambda: engine)
    events = reply(state, owner_id, "tra giá", engine="fake")
    kinds = [e["type"] for e in events]
    assert kinds.count("tool_call") == 1
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["status"] == "ok"
    assert result["preview"] == "lookup result for giá"
    assert calls == [{"q": "giá"}]
    second = engine.requests[1]
    assert second.messages[-1].role is Role.TOOL
    assert second.messages[-1].content == "lookup result for giá"
    assert second.messages[-2].tool_calls[0].name == "lookup"
    assert {t.name for t in second.tools} >= {"lookup", "web_fetch"}
    done = events[-1]
    assert done["usage"]["input_tokens"] == 20  # two engine calls
    messages = state.chat.messages(owner_id, done["conversation_id"])
    assert messages[-1].content == "Đang tra. \n\nĐang tra. "


def test_mode_off_offers_no_tools(state: AppState, owner_id: int) -> None:
    engine = FakeEngine(tool=ToolCall("t1", "web_fetch", {"url": "x"}))
    state.chat.registry.override("fake", lambda: engine)
    events = reply(state, owner_id, "hi", engine="fake", tool_mode=Mode.OFF)
    assert engine.requests[0].tools == ()
    assert not [e for e in events if e["type"] == "tool_result"]


def test_full_tool_is_hidden_in_safe_mode(state: AppState, owner_id: int) -> None:
    register(state, "danger", Level.FULL, [])
    engine = FakeEngine()
    state.chat.registry.override("fake", lambda: engine)
    reply(state, owner_id, "hi", engine="fake")
    assert "danger" not in {t.name for t in engine.requests[0].tools}


def test_rounds_are_capped(state: AppState, owner_id: int) -> None:
    class Looping(FakeEngine):
        async def _stream(self, request):  # type: ignore[no-untyped-def]
            self.requests.append(request)
            from eve.engines.base import Done, ToolCallEvent, Usage

            if request.tools:
                yield ToolCallEvent(ToolCall(f"c{len(self.requests)}", "lookup", {}))
            yield Done("tool_use", Usage(1, 1), "fake-1")

    register(state, "lookup", Level.SAFE, [])
    state.settings.tool_max_rounds = 2
    engine = Looping()
    state.chat.registry.override("fake", lambda: engine)
    events = reply(state, owner_id, "loop", engine="fake")
    assert len(engine.requests) == 3
    assert engine.requests[-1].tools == ()
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize(("approve", "status"), [(True, "ok"), (False, "denied")])
def test_ws_confirmation(
    client: TestClient, state: AppState, owner_secret: str, approve: bool, status: str
) -> None:
    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.FULL, calls)
    engine = FakeEngine(
        chunks=["x"], tool=ToolCall("t1", "danger", {"q": "rm", "api_key": "sk-" + "123"})
    )
    state.chat.registry.override("fake", lambda: engine)
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "send", "text": "go", "engine": "fake", "tool_mode": "full"})
        while True:
            event = ws.receive_json()
            if event["type"] == "tool_confirm":
                break
        assert event["tool"] == "danger"
        assert event["level"] == "full"
        assert "sk-123" not in event["arguments"]
        ws.send_json({"type": "confirm", "id": "wrong", "approve": True})
        ws.send_json({"type": "confirm", "id": event["id"], "approve": approve, "minutes": "x"})
        while True:
            event = ws.receive_json()
            if event["type"] == "tool_result":
                assert event["status"] == status
            if event["type"] == "done":
                break
    assert len(calls) == (1 if approve else 0)


def test_ws_cancel_denies_pending(client: TestClient, state: AppState, owner_secret: str) -> None:
    register(state, "danger", Level.FULL, [])
    engine = FakeEngine(chunks=["x"], tool=ToolCall("t1", "danger", {}))
    state.chat.registry.override("fake", lambda: engine)
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json({"type": "send", "text": "go", "engine": "fake", "tool_mode": "full"})
        while ws.receive_json()["type"] != "tool_confirm":
            pass
        ws.send_json({"type": "cancel"})
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "done":
                break
    assert events[-1]["status"] == "cancelled"


def test_ws_bad_tool_mode(client: TestClient, state: AppState, owner_secret: str) -> None:
    state.chat.registry.override("fake", FakeEngine)
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json({"type": "send", "text": "go", "engine": "fake", "tool_mode": "root"})
        assert ws.receive_json()["code"] == "bad_frame"


def test_plugins_api(client: TestClient, state: AppState, owner_secret: str) -> None:
    from tests.test_plugins import write_plugin

    write_plugin(state.settings.resolved_plugins_dir)
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    listed = client.post("/api/plugins/rescan", headers=headers).json()
    assert listed[0]["status"] == "off"
    assert listed[0]["tools"][0]["name"] == "greet"
    refused = client.post("/api/plugins/hello/enable", json={}, headers=headers)
    assert refused.status_code == 400
    code = totp.current_code(owner_secret, time.time() + 30)
    on = client.post(
        "/api/plugins/hello/enable", json={"acknowledge_code": True, "code": code}, headers=headers
    )
    assert on.json()["status"] == "on"
    assert client.get("/api/plugins").json()[0]["status"] == "on"
    off = client.post("/api/plugins/hello/disable", headers=headers)
    assert off.json()["status"] == "off"
    assert client.post("/api/plugins/nope/disable", headers=headers).status_code == 404


def test_channel_turn_marks_the_chat_untrusted(state: AppState, owner_id: int) -> None:
    """SR-01 re-test 3b: a channel turn with no tool call still marks the conversation."""
    from eve.chat.models import Conversation

    state.chat.registry.override("fake", lambda: FakeEngine())
    web = reply(state, owner_id, "xin chào", engine="fake")
    channel = reply(state, owner_id, "tin chuyển tiếp", engine="fake", actor="channel:telegram")
    with state.db.session() as session:
        assert not session.get(Conversation, web[0]["conversation_id"]).untrusted  # type: ignore[union-attr]
        assert session.get(Conversation, channel[0]["conversation_id"]).untrusted  # type: ignore[union-attr]
    ctx = ToolContext(
        actor="trung", user_id=owner_id, conversation_id=channel[0]["conversation_id"]
    )
    assert state.tooling.hub.tainted(ctx)


def test_server_switch_turns_every_tool_off(state: AppState, owner_id: int) -> None:
    """EVE_CHAT_TOOLS_ENABLED=false (the default since 26/11) beats any mode a chat asks for."""
    assert Settings().chat_tools_enabled is False
    state.settings = state.settings.model_copy(update={"chat_tools_enabled": False})
    state.chat._settings = state.settings
    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.FULL, calls)
    engine = FakeEngine(tool=ToolCall("t1", "danger", {}))
    state.chat.registry.override("fake", lambda: engine)
    reply(state, owner_id, "hi", engine="fake", tool_mode=Mode.FULL)
    assert engine.requests[0].tools == ()
    assert calls == []


def test_engines_say_whether_tools_are_on(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    assert client.get("/api/engines").json()["tools_enabled"] is True
    state.settings = state.settings.model_copy(update={"chat_tools_enabled": False})
    assert client.get("/api/engines").json()["tools_enabled"] is False
