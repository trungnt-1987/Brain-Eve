# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chat turns that call tools through the Hub, with confirmation over the WebSocket."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core.config import Settings
from eve.mcp.types import ConfirmDecision, ConfirmRequest, Level, Mode, Tool, ToolContext
from eve.projects.service import InvalidProjectError
from eve.providers.base import (
    CancelToken,
    ProviderError,
    Role,
    ToolCall,
    ToolCallEvent,
    ToolDoneEvent,
)
from eve.state import AppState
from tests.conftest import current_code, login
from tests.fakes import FakeProvider
from tests.test_chat import WS_URL, owner_id, reply, ws_headers

__all__ = ["owner_id"]


def register(
    state: AppState,
    name: str,
    level: Level,
    calls: list[dict[str, Any]],
    *,
    egress: bool = False,
) -> None:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        calls.append(args)
        return f"{name} result for {args.get('q')}"

    state.tooling.hub.register(
        Tool(name, f"{name} tool", {"type": "object"}, level, "builtin", handler, egress=egress)
    )


def tainted_chat(state: AppState) -> str:
    """A chat that holds outside content (a channel turn): below full access it still asks."""
    with state.core.db.engine.connect() as conn:
        user = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    state.chat.registry.override("fake", FakeProvider)
    events = reply(state, user, "tin chuyển tiếp", provider="fake", actor="channel:telegram")
    return str(events[0]["conversation_id"])


def test_tool_round_trip(state: AppState, owner_id: int) -> None:
    calls: list[dict[str, Any]] = []
    register(state, "lookup", Level.SAFE, calls)
    provider = FakeProvider(chunks=["Đang tra. "], tool=ToolCall("t1", "lookup", {"q": "giá"}))
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "tra giá", provider="fake")
    kinds = [e["type"] for e in events]
    assert kinds.count("tool_call") == 1
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["status"] == "ok"
    assert result["preview"] == "lookup result for giá"
    assert calls == [{"q": "giá"}]
    second = provider.requests[1]
    assert second.messages[-1].role is Role.TOOL
    assert second.messages[-1].content == "lookup result for giá"
    assert second.messages[-2].tool_calls[0].name == "lookup"
    assert {t.name for t in second.tools} >= {"lookup", "web_fetch"}
    done = events[-1]
    assert done["usage"]["input_tokens"] == 20  # two provider calls
    messages = state.chat.messages(owner_id, done["conversation_id"])
    assert messages[-1].content == "Đang tra. \n\nĐang tra. "


def test_mode_off_offers_no_tools(state: AppState, owner_id: int) -> None:
    provider = FakeProvider(tool=ToolCall("t1", "web_fetch", {"url": "x"}))
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "hi", provider="fake", tool_mode=Mode.OFF)
    assert provider.requests[0].tools == ()
    assert not [e for e in events if e["type"] == "tool_result"]


def test_full_tool_is_hidden_in_safe_mode(state: AppState, owner_id: int) -> None:
    state.settings.tools_default_mode = "safe"  # the default is now "full" (v0.1.13)
    register(state, "danger", Level.FULL, [])
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "hi", provider="fake")
    assert "danger" not in {t.name for t in provider.requests[0].tools}


def test_rounds_are_capped(state: AppState, owner_id: int) -> None:
    class Looping(FakeProvider):
        async def _stream(self, request):  # type: ignore[no-untyped-def]
            self.requests.append(request)
            from eve.providers.base import Done, ToolCallEvent, Usage

            if request.tools:
                yield ToolCallEvent(ToolCall(f"c{len(self.requests)}", "lookup", {}))
            yield Done("tool_use", Usage(1, 1), "fake-1")

    register(state, "lookup", Level.SAFE, [])
    state.settings.tool_max_rounds = 2
    provider = Looping()
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "loop", provider="fake")
    assert len(provider.requests) == 3
    assert provider.requests[-1].tools == ()
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize(("approve", "status"), [(True, "ok"), (False, "denied")])
def test_ws_confirmation(
    client: TestClient, state: AppState, owner_secret: str, approve: bool, status: str
) -> None:
    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.SAFE, calls, egress=True)
    provider = FakeProvider(
        chunks=["x"], tool=ToolCall("t1", "danger", {"q": "rm", "api_key": "sk-" + "123"})
    )
    csrf = login(client, owner_secret)
    conversation = tainted_chat(state)
    state.chat.registry.override("fake", lambda: provider)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(
            {"type": "send", "text": "go", "provider": "fake", "conversation_id": conversation}
        )
        while True:
            event = ws.receive_json()
            if event["type"] == "tool_confirm":
                break
        assert event["tool"] == "danger"
        assert event["level"] == "safe"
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
    register(state, "danger", Level.SAFE, [], egress=True)
    provider = FakeProvider(chunks=["x"], tool=ToolCall("t1", "danger", {}))
    csrf = login(client, owner_secret)
    conversation = tainted_chat(state)
    state.chat.registry.override("fake", lambda: provider)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json(
            {"type": "send", "text": "go", "provider": "fake", "conversation_id": conversation}
        )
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


def _slow_tool(state: AppState) -> dict[str, int]:
    """A tool that says when it starts and would need ten seconds."""
    seen = {"started": 0, "ended": 0, "cancelled": 0}

    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        seen["started"] += 1
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            seen["cancelled"] += 1
            raise
        seen["ended"] += 1
        return "sent"

    state.tooling.hub.register(
        Tool("slow_send", "Send slowly", {"type": "object"}, Level.SAFE, "builtin", handler)
    )
    return seen


@pytest.mark.parametrize("runs_tools", [False, True])
def test_stop_ends_a_tool_that_runs(state: AppState, owner_id: int, runs_tools: bool) -> None:
    """RQA2-03: "Dừng" waited for the tool. The turn ends at once, the answer says that the tool
    may have run, the next question tells the Model so and nothing runs it again."""
    seen = _slow_tool(state)
    provider = FakeProvider(chunks=["Đang gửi. "], tool=ToolCall("t1", "slow_send", {}))
    if runs_tools:  # a card that calls the tools itself through the runner
        provider = _RunsTools(chunks=["Đang gửi. "], tool=ToolCall("t1", "slow_send", {}))
    state.chat.registry.override("fake", lambda: provider)

    async def scenario() -> tuple[list[dict[str, Any]], float]:
        cancel = CancelToken()
        events: list[dict[str, Any]] = []
        started = 0.0
        async for event in state.chat.reply(owner_id, "gửi đi", provider="fake", cancel=cancel):
            events.append(event)
            if event["type"] == "tool_call":  # shown before the tool runs, not after
                assert seen["started"] == 0
                started = time.monotonic()
                asyncio.get_running_loop().call_later(0.3, cancel.cancel)
        return events, time.monotonic() - started

    events, seconds = asyncio.run(scenario())
    assert seconds < 3
    assert seen == {"started": 1, "ended": 0, "cancelled": 1}
    result = next(e for e in events if e["type"] == "tool_result")
    assert (result["id"], result["status"]) == ("t1", "stopped")
    assert events[-1]["type"] == "done"
    assert events[-1]["status"] == "cancelled"
    chat = events[-1]["conversation_id"]
    stored = state.chat.messages(owner_id, chat)[-1]
    assert (stored.meta or {})["tools"] == [{"name": "slow_send", "status": "stopped"}]
    assert len(provider.requests) == 1
    with state.core.db.engine.connect() as conn:
        rows = conn.exec_driver_sql(
            "SELECT outcome FROM audit_events WHERE action='tool.call' AND target='slow_send'"
        ).all()
    assert [r[0] for r in rows] == ["stopped"]

    after = FakeProvider()
    state.chat.registry.override("fake", lambda: after)
    reply(state, owner_id, "sao rồi?", provider="fake", conversation_id=chat)
    told = after.requests[0].messages[1].content
    assert "slow_send đang chạy: có thể nó đã chạy xong" in told
    assert seen["started"] == 1


class _RunsTools(FakeProvider):
    runs_tools = True

    async def _stream(self, request: Any) -> Any:
        self.requests.append(request)
        call = self.tool
        assert call is not None
        assert request.tool_runner is not None
        yield ToolCallEvent(call)
        text, status = await request.tool_runner(call)
        yield ToolDoneEvent(call, status, text)


def test_stop_while_the_owner_is_asked_runs_nothing(state: AppState, owner_id: int) -> None:
    seen = _slow_tool(state)
    state.tooling.hub.configure("slow_send", level=Level.FULL)
    cancel = CancelToken()

    async def nobody(_: ConfirmRequest) -> ConfirmDecision:
        await asyncio.sleep(10)
        return ConfirmDecision(approved=True)

    async def scenario() -> Any:
        asyncio.get_running_loop().call_later(0.1, cancel.cancel)
        return await state.tooling.hub.call(
            ToolCall("t1", "slow_send", {}), ToolContext(), Mode.FULL, nobody, cancel
        )

    outcome = asyncio.run(scenario())
    assert outcome.status == "cancelled"
    assert seen["started"] == 0


def test_ws_full_access_never_asks(client: TestClient, state: AppState, owner_secret: str) -> None:
    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.FULL, calls, egress=True)
    csrf = login(client, owner_secret)
    conversation = tainted_chat(state)  # even after outside content (the owner's choice)
    provider = FakeProvider(chunks=["x"], tool=ToolCall("t1", "danger", {"q": "rm"}))
    state.chat.registry.override("fake", lambda: provider)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json(
            {
                "type": "send",
                "text": "go",
                "provider": "fake",
                "tool_mode": "full",
                "conversation_id": conversation,
            }
        )
        events = [ws.receive_json()]
        while events[-1]["type"] != "done":
            events.append(ws.receive_json())
    assert not [e for e in events if e["type"] == "tool_confirm"]
    assert [e["status"] for e in events if e["type"] == "tool_result"] == ["ok"]
    assert calls == [{"q": "rm"}]
    row = next(e for e in state.audit.recent() if e.action == "tool.call")
    assert row.details is not None
    assert row.details["approved"] == "full_mode"


def test_full_access_needs_an_owner_at_the_screen(state: AppState, owner_id: int) -> None:
    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.FULL, calls)
    provider = FakeProvider(tool=ToolCall("t1", "danger", {}))
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "hi", provider="fake", tool_mode=Mode.FULL)  # no confirm
    assert [e["status"] for e in events if e["type"] == "tool_result"] == ["denied"]
    assert calls == []


def test_ws_bad_tool_mode(client: TestClient, state: AppState, owner_secret: str) -> None:
    state.chat.registry.override("fake", FakeProvider)
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json({"type": "send", "text": "go", "provider": "fake", "tool_mode": "root"})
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
    code = current_code(owner_secret, time.time() + 30)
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

    state.chat.registry.override("fake", lambda: FakeProvider())
    web = reply(state, owner_id, "xin chào", provider="fake")
    channel = reply(state, owner_id, "tin chuyển tiếp", provider="fake", actor="channel:telegram")
    with state.db.session() as session:
        assert not session.get(Conversation, web[0]["conversation_id"]).untrusted  # type: ignore[union-attr]
        assert session.get(Conversation, channel[0]["conversation_id"]).untrusted  # type: ignore[union-attr]
    ctx = ToolContext(
        actor="trung", user_id=owner_id, conversation_id=channel[0]["conversation_id"]
    )
    assert state.tooling.hub.tainted(ctx)


def test_server_switch_turns_every_tool_off(state: AppState, owner_id: int) -> None:
    """EVE_CHAT_TOOLS_ENABLED=false beats any mode a chat asks for (on by default, v0.0.3 B1)."""
    assert Settings().chat_tools_enabled is True
    assert Settings().tool_grant_max_minutes == 0
    state.settings = state.settings.model_copy(update={"chat_tools_enabled": False})
    state.chat._settings = state.settings
    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.FULL, calls)
    provider = FakeProvider(tool=ToolCall("t1", "danger", {}))
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "hi", provider="fake", tool_mode=Mode.FULL)
    assert provider.requests[0].tools == ()
    assert calls == []


def test_providers_say_whether_tools_are_on(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    assert client.get("/api/models").json()["tools_enabled"] is True
    state.settings = state.settings.model_copy(update={"chat_tools_enabled": False})
    assert client.get("/api/models").json()["tools_enabled"] is False


def test_the_server_default_or_a_project_never_skips_the_question(
    state: AppState, owner_id: int
) -> None:
    """Only a level picked in the chat asks nothing; a project cannot be set to full."""
    state.brain.init()
    project = state.projects.create(owner_id, name="P", actor="t")
    with pytest.raises(InvalidProjectError):
        state.projects.update(owner_id, project.id, {"tool_mode": "full"}, actor="t")
    state.chat._settings = state.chat._settings.model_copy(update={"tools_default_mode": "full"})
    asked: list[ConfirmRequest] = []

    async def deny(request: ConfirmRequest) -> ConfirmDecision:
        asked.append(request)
        return ConfirmDecision(approved=False)

    calls: list[dict[str, Any]] = []
    register(state, "danger", Level.FULL, calls)
    provider = FakeProvider(tool=ToolCall("t1", "danger", {}))
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner_id, "hi", provider="fake", project_id=project.id, confirm=deny)
    assert calls == []
    assert len(asked) == 1


@pytest.mark.parametrize("linked", [True, False])
def test_a_marked_note_guards_the_chat(state: AppState, owner_id: int, linked: bool) -> None:
    """Web text kept in a note marks the chat, attached to a question or linked to a project."""
    state.brain.init()
    state.brain.write("wiki/tu-web.md", "Chữ lấy từ web.", {"untrusted": True}, actor="t")
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    if linked:
        project = state.projects.create(owner_id, name="P", actor="t")
        state.projects.link_note(owner_id, project.id, "wiki/tu-web.md", actor="t")
        events = reply(state, owner_id, "tóm tắt", provider="fake", project_id=project.id)
    else:
        events = reply(state, owner_id, "tóm tắt", provider="fake", note="wiki/tu-web.md")
    ctx = ToolContext(actor="trung", user_id=owner_id, conversation_id=events[0]["conversation_id"])
    assert state.tooling.hub.tainted(ctx)


def test_a_model_that_refuses_tools_is_asked_again_without_them(
    state: AppState, owner_id: int
) -> None:
    class NoTools(FakeProvider):
        async def _stream(self, request):  # type: ignore[no-untyped-def]
            if request.tools:
                self.requests.append(request)
                error = ProviderError("the provider returned HTTP 400", kind="request")
                error.body = '{"error":"gemma3:4b does not support tools"}'
                raise error
            async for event in super()._stream(request):
                yield event

    provider = NoTools(chunks=["x"])
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "hi", provider="fake")
    assert [bool(r.tools) for r in provider.requests] == [True, False]
    assert events[-1]["type"] == "done"
    assert not [e for e in events if e["type"] == "error"]
