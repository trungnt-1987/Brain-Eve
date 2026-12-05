# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Anthropic API and Claude Code providers, without network or the Claude Code CLI."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from eve.providers.anthropic_api import REFUSAL_NOTICE, AnthropicProvider, to_anthropic_messages
from eve.providers.base import (
    Done,
    Message,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolSpec,
)
from eve.providers.claude_code import ClaudeCodeProvider, render_transcript
from eve.providers.effort import claude_effort


def anthropic_sse(text_parts: list[str], *, stop: str = "end_turn", tool: bool = False) -> str:
    events: list[tuple[str, dict[str, Any]]] = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-opus-5-5",
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 12, "output_tokens": 1},
                },
            },
        ),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
    ]
    for part in text_parts:
        events.append(
            (
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": part},
                },
            )
        )
    events.append(("content_block_stop", {"type": "content_block_stop", "index": 0}))
    if tool:
        events += [
            (
                "content_block_start",
                {
                    "type": "content_block_start",
                    "index": 1,
                    "content_block": {
                        "type": "tool_use",
                        "id": "tu_1",
                        "name": "lookup",
                        "input": {},
                    },
                },
            ),
            (
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": 1,
                    "delta": {"type": "input_json_delta", "partial_json": '{"w": "x"}'},
                },
            ),
            ("content_block_stop", {"type": "content_block_stop", "index": 1}),
        ]
    events += [
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 5},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)


def anthropic_provider(body: str, captured: dict[str, Any], status: int = 200) -> AnthropicProvider:
    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["json"] = json.loads(request.content)
        captured["headers"] = dict(request.headers)
        return httpx2.Response(status, text=body, headers={"content-type": "text/event-stream"})

    client = anthropic.AsyncAnthropic(
        api_key="test-key",
        max_retries=0,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return AnthropicProvider(
        api_key="unused",
        default_model="claude-opus-5-5",
        context_window=1_000_000,
        timeout=10,
        client=client,
    )


async def _collect(provider: Provider, request: ProviderRequest) -> list[ProviderEvent]:
    return [e async for e in provider.run(request)]


REQ = ProviderRequest(
    messages=[Message(Role.USER, "Xin chào")], system="sys", tools=[ToolSpec("lookup", "Look up")]
)


def test_anthropic_streams_text_and_tool() -> None:
    captured: dict[str, Any] = {}
    events = asyncio.run(
        _collect(anthropic_provider(anthropic_sse(["Chào ", "anh"], tool=True), captured), REQ)
    )
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Chào anh"
    assert ToolCallEvent(ToolCall("tu_1", "lookup", {"w": "x"})) in events
    done = events[-1]
    assert isinstance(done, Done)
    assert (done.usage.input_tokens, done.usage.output_tokens) == (12, 5)
    sent = captured["json"]
    assert sent["model"] == "claude-opus-5-5"
    assert sent["system"] == "sys"
    assert sent["fallbacks"] == "default"
    assert "server-side-fallback" in captured["headers"]["anthropic-beta"]
    assert sent["tools"][0]["input_schema"] == {"type": "object"}
    assert "thinking" not in sent  # adaptive by default on this model


def test_anthropic_refusal_notice_and_no_fallback_for_other_models() -> None:
    captured: dict[str, Any] = {}
    provider = anthropic_provider(anthropic_sse(["x"], stop="refusal"), captured)
    request = ProviderRequest(messages=REQ.messages, model="claude-haiku-5-5")
    events = asyncio.run(_collect(provider, request))
    assert REFUSAL_NOTICE in [e.text for e in events if isinstance(e, TextDelta)]
    assert "fallbacks" not in captured["json"]


@pytest.mark.parametrize(
    ("model", "level", "sent"),
    [
        ("claude-opus-5-5", "ultra", "max"),
        ("claude-opus-5-5", "off", "low"),
        ("claude-sonnet-5-5", "xhigh", "xhigh"),
        ("claude-haiku-5-5", "medium", "medium"),
        ("claude-opus-4-6", "xhigh", "high"),
        ("claude-haiku-4-5", "high", None),
        ("claude-opus-5-5", None, None),
    ],
)
def test_anthropic_effort(model: str, level: str | None, sent: str | None) -> None:
    captured: dict[str, Any] = {}
    provider = anthropic_provider(anthropic_sse(["x"]), captured)
    request = ProviderRequest(messages=REQ.messages, model=model, effort=level)
    asyncio.run(_collect(provider, request))
    if sent is None:
        assert "output_config" not in captured["json"]
    else:
        assert captured["json"]["output_config"] == {"effort": sent}
    assert "thinking" not in captured["json"]


def test_claude_effort_names() -> None:
    assert claude_effort("opus-5-5", "high") == "high"
    assert claude_effort("claude-mythos-5-2", "ultra") == "max"
    assert claude_effort("claude-opus-4-8", "xhigh") == "xhigh"
    assert claude_effort("claude-opus-4-5", "high") is None
    assert claude_effort("claude-opus-5-5", "extreme") is None
    assert claude_effort(None, "high") is None


@pytest.mark.parametrize(
    ("status", "phrase"),
    [(401, "rejected"), (403, "not allowed"), (404, "not found"), (429, "rate"), (500, "HTTP 500")],
)
def test_anthropic_errors(status: int, phrase: str) -> None:
    body = json.dumps({"type": "error", "error": {"type": "x", "message": "m"}})
    provider = anthropic_provider(body, {}, status)
    with pytest.raises(ProviderError, match=phrase):
        asyncio.run(_collect(provider, REQ))


def test_to_anthropic_messages_tool_round_trip() -> None:
    out = to_anthropic_messages(
        [
            Message(
                Role.ASSISTANT, "let me check", tool_calls=(ToolCall("t", "lookup", {"a": 1}),)
            ),
            Message(Role.TOOL, "42", tool_call_id="t"),
        ]
    )
    assert out[0]["content"][1] == {
        "type": "tool_use",
        "id": "t",
        "name": "lookup",
        "input": {"a": 1},
    }
    assert out[1] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "t", "content": "42"}],
    }


# -- Claude Code -----------------------------------------------------------------------------


class StreamEvent:
    def __init__(self, event: dict[str, Any]) -> None:
        self.event = event


class TextBlock:
    def __init__(self, text: str) -> None:
        self.text = text


class AssistantMessage:
    def __init__(self, text: str) -> None:
        self.content = [TextBlock(text)]


class ResultMessage:
    def __init__(self, *, is_error: bool = False) -> None:
        self.is_error = is_error
        self.usage = {"input_tokens": 3, "cache_read_input_tokens": 2, "output_tokens": 4}
        self.stop_reason = "end_turn"


def fake_query(messages: list[object], seen: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def query(*, prompt: str, options: Any) -> AsyncIterator[object]:
        seen["prompt"] = prompt
        seen["options"] = options
        for message in messages:
            yield message

    return query


def claude_code(tmp_path: Path, messages: list[object], seen: dict[str, Any]) -> ClaudeCodeProvider:
    return ClaudeCodeProvider(
        credential_env={"ANTHROPIC_API_KEY": "k"},
        default_model="claude-opus-5-5",
        context_window=1_000_000,
        timeout=10,
        workspace=tmp_path / "ws",
        query_fn=fake_query(messages, seen),
    )


def delta(text: str) -> StreamEvent:
    return StreamEvent(
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}
    )


def test_claude_code_streams_with_tools_disabled(tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    provider = claude_code(
        tmp_path, [delta("A"), delta("B"), AssistantMessage("AB"), ResultMessage()], seen
    )
    request = ProviderRequest(
        messages=[Message(Role.USER, "q1"), Message(Role.ASSISTANT, "a1"), Message(Role.USER, "q2")]
    )
    events = asyncio.run(_collect(provider, request))
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "AB"
    done = events[-1]
    assert isinstance(done, Done)
    assert (done.usage.input_tokens, done.usage.output_tokens) == (5, 4)
    options = seen["options"]
    assert options.tools == []
    assert options.setting_sources == []
    assert options.max_turns == 1
    assert options.env["ANTHROPIC_API_KEY"] == "k"
    assert options.env["CLAUDE_CONFIG_DIR"].startswith(str(tmp_path / "ws"))
    assert (tmp_path / "ws").is_dir()
    assert seen["prompt"].endswith("q2")
    assert "User: q1" in seen["prompt"]


def test_claude_code_passes_effort(tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    provider = claude_code(tmp_path, [AssistantMessage("ok"), ResultMessage()], seen)
    request = ProviderRequest(
        messages=[Message(Role.USER, "q")], model="claude-opus-5-5", effort="ultra"
    )
    asyncio.run(_collect(provider, request))
    assert seen["options"].effort == "max"
    asyncio.run(_collect(provider, ProviderRequest(messages=[Message(Role.USER, "q")])))
    assert seen["options"].effort is None


def test_claude_code_falls_back_to_full_message(tmp_path: Path) -> None:
    provider = claude_code(tmp_path, [AssistantMessage("whole"), ResultMessage()], {})
    events = asyncio.run(_collect(provider, ProviderRequest(messages=[Message(Role.USER, "q")])))
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["whole"]


def test_claude_code_error(tmp_path: Path) -> None:
    provider = claude_code(tmp_path, [ResultMessage(is_error=True)], {})
    with pytest.raises(ProviderError, match="Claude Code"):
        asyncio.run(_collect(provider, ProviderRequest(messages=[Message(Role.USER, "q")])))


def test_render_transcript() -> None:
    assert render_transcript(ProviderRequest(messages=[])) == ""
    assert render_transcript(ProviderRequest(messages=[Message(Role.USER, "only")])) == "only"


# -- Claude Code with Eve's tools (v0.0.3 B2) ---------------------------------------------


class FakeSdkTool:
    def __init__(self, *, name: str, description: str, input_schema: Any, handler: Any) -> None:
        self.name = name
        self.description = description
        self.input_schema = input_schema
        self.handler = handler


class MaxTurns(ResultMessage):
    def __init__(self) -> None:
        super().__init__(is_error=True)
        self.subtype = "error_max_turns"


def tool_query(seen: dict[str, Any], tail: list[object]):  # type: ignore[no-untyped-def]
    async def query(*, prompt: str, options: Any) -> AsyncIterator[object]:
        seen["options"] = options
        yield delta("Tìm ")
        tools = options.mcp_servers["eve"]
        seen["result"] = await tools[0].handler({"q": "x"})
        yield delta("xong")
        for message in tail:
            yield message

    return query


def test_claude_code_runs_eve_tools_through_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    provider = claude_code(tmp_path, [], seen)
    provider._query = tool_query(seen, [AssistantMessage("Tìm xong"), ResultMessage()])
    monkeypatch.setattr(
        ClaudeCodeProvider,
        "_mcp_parts",
        staticmethod(lambda: (FakeSdkTool, lambda name, tools: tools)),
    )
    calls: list[ToolCall] = []

    async def runner(call: ToolCall) -> tuple[str, str]:
        calls.append(call)
        return "kết quả", "ok"

    request = ProviderRequest(
        messages=[Message(Role.USER, "q")],
        tools=(ToolSpec("brain_search", "Search", {"type": "object"}),),
        tool_runner=runner,
        max_tool_rounds=4,
    )
    events = asyncio.run(_collect(provider, request))
    options = seen["options"]
    assert options.tools == []  # Claude Code's own tools stay off
    assert options.allowed_tools == ["mcp__eve__brain_search"]
    assert options.max_turns == 5
    assert calls[0].name == "brain_search"
    assert calls[0].arguments == {"q": "x"}
    assert seen["result"] == {"content": [{"type": "text", "text": "kết quả"}], "is_error": False}
    kinds = [type(e).__name__ for e in events]
    assert kinds.index("ToolCallEvent") < kinds.index("ToolDoneEvent")
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Tìm xong"


def test_claude_code_tool_error_and_max_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    provider = claude_code(tmp_path, [], seen)
    provider._query = tool_query(seen, [MaxTurns()])
    monkeypatch.setattr(
        ClaudeCodeProvider,
        "_mcp_parts",
        staticmethod(lambda: (FakeSdkTool, lambda name, tools: tools)),
    )

    async def runner(call: ToolCall) -> tuple[str, str]:
        raise RuntimeError("boom")

    request = ProviderRequest(
        messages=[Message(Role.USER, "q")],
        tools=(ToolSpec("brain_search", "Search", {}),),
        tool_runner=runner,
    )
    events = asyncio.run(_collect(provider, request))
    assert seen["result"]["is_error"] is True
    assert isinstance(events[-1], Done)  # out of rounds: the answer so far stands


def test_claude_code_without_runner_keeps_tools_off(tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    provider = claude_code(tmp_path, [AssistantMessage("ok"), ResultMessage()], seen)
    request = ProviderRequest(
        messages=[Message(Role.USER, "q")], tools=(ToolSpec("brain_search", "Search", {}),)
    )
    asyncio.run(_collect(provider, request))
    assert seen["options"].allowed_tools == []
    assert seen["options"].max_turns == 1
