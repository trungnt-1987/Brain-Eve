# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

import pytest

from eve.engines.base import (
    CancelToken,
    Done,
    Engine,
    EngineError,
    EngineEvent,
    EngineRequest,
    Message,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolSpec,
    parse_arguments,
)
from eve.engines.tokens import estimate_messages_tokens, estimate_tokens
from tests.fakes import FakeEngine

REQ = EngineRequest(messages=[Message(Role.USER, "hello")], system="be brief")


async def collect(engine: Engine, cancel: CancelToken | None = None) -> list[EngineEvent]:
    return [event async for event in engine.run(REQ, cancel)]


def test_run_streams_and_ends_with_done() -> None:
    events = asyncio.run(collect(FakeEngine()))
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Xin ", "chào"]
    done = events[-1]
    assert isinstance(done, Done)
    assert done.model == "fake-1"
    assert done.usage.input_tokens == 10
    assert not done.usage.estimated


def test_usage_is_estimated_when_missing() -> None:
    done = asyncio.run(collect(FakeEngine(usage=None)))[-1]
    assert isinstance(done, Done)
    assert done.usage.estimated
    assert done.usage.output_tokens == estimate_tokens("Xin chào")
    assert done.usage.input_tokens == estimate_messages_tokens(REQ.messages, REQ.system)


def test_tool_call_is_forwarded() -> None:
    call = ToolCall("1", "search", {"q": "x"})
    request = EngineRequest(messages=REQ.messages, tools=(ToolSpec("search", "find"),))

    async def run() -> list[EngineEvent]:
        return [event async for event in FakeEngine(tool=call).run(request)]

    assert ToolCallEvent(call) in asyncio.run(run())


def test_cancel_stops_stream() -> None:
    async def scenario() -> list[EngineEvent]:
        cancel = CancelToken()
        engine = FakeEngine(chunks=["a"] * 50, delay=0.02)
        out: list[EngineEvent] = []
        async for event in engine.run(REQ, cancel):
            out.append(event)
            if len(out) == 2:
                cancel.cancel()
        return out

    events = asyncio.run(scenario())
    assert len(events) < 10
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "cancelled"


def test_timeout_raises() -> None:
    engine = FakeEngine(chunks=["a", "b"], delay=0.3, timeout=0.1)
    with pytest.raises(EngineError, match="too long"):
        asyncio.run(collect(engine))


def test_engine_error_passes_through() -> None:
    with pytest.raises(EngineError, match="fake failure"):
        asyncio.run(collect(FakeEngine(fail=True)))


class Broken(Engine):
    id = "broken"
    label = "Broken"

    async def _stream(self, request: EngineRequest) -> AsyncGenerator[EngineEvent, None]:
        raise ValueError("secret detail")
        yield TextDelta("never")  # pragma: no cover


def test_unexpected_error_is_wrapped() -> None:
    engine = Broken(default_model="m", context_window=10, timeout=5)
    with pytest.raises(EngineError) as info:
        asyncio.run(collect(engine))
    assert "secret detail" not in info.value.message
    assert isinstance(info.value.__cause__, ValueError)


def test_complete_aggregates() -> None:
    result = asyncio.run(FakeEngine().complete(REQ))
    assert result.text == "Xin chào"
    assert result.stop_reason == "end_turn"


def test_info_and_model_override() -> None:
    engine = FakeEngine()
    info = engine.info(configured=False, note="n")
    assert info.id == "fake"
    assert not info.configured
    request = EngineRequest(messages=REQ.messages, model="other")
    events = asyncio.run(_run(engine, request))
    assert engine.requests[0].model == "other"
    assert isinstance(events[-1], Done)


async def _run(engine: Engine, request: EngineRequest) -> list[EngineEvent]:
    return [e async for e in engine.run(request)]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, {}),
        ("", {}),
        ('{"a": 1}', {"a": 1}),
        ({"b": 2}, {"b": 2}),
        ("not json", {"_raw": "not json"}),
        ("[1]", {"_value": [1]}),
    ],
)
def test_parse_arguments(raw: object, expected: dict[str, object]) -> None:
    assert parse_arguments(raw) == expected  # type: ignore[arg-type]


def test_estimate_tokens() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abc") == 1
    assert estimate_tokens("Tiếng Việt có dấu") >= 5
