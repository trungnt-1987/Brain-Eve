# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

import pytest

from eve.providers.base import (
    CancelToken,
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
    parse_arguments,
)
from eve.providers.tokens import estimate_messages_tokens, estimate_tokens
from tests.fakes import FakeProvider

REQ = ProviderRequest(messages=[Message(Role.USER, "hello")], system="be brief")


async def collect(provider: Provider, cancel: CancelToken | None = None) -> list[ProviderEvent]:
    return [event async for event in provider.run(REQ, cancel)]


def test_run_streams_and_ends_with_done() -> None:
    events = asyncio.run(collect(FakeProvider()))
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Xin ", "chào"]
    done = events[-1]
    assert isinstance(done, Done)
    assert done.model == "fake-1"
    assert done.usage.input_tokens == 10
    assert not done.usage.estimated


def test_usage_is_estimated_when_missing() -> None:
    done = asyncio.run(collect(FakeProvider(usage=None)))[-1]
    assert isinstance(done, Done)
    assert done.usage.estimated
    assert done.usage.output_tokens == estimate_tokens("Xin chào")
    assert done.usage.input_tokens == estimate_messages_tokens(REQ.messages, REQ.system)


def test_tool_call_is_forwarded() -> None:
    call = ToolCall("1", "search", {"q": "x"})
    request = ProviderRequest(messages=REQ.messages, tools=(ToolSpec("search", "find"),))

    async def run() -> list[ProviderEvent]:
        return [event async for event in FakeProvider(tool=call).run(request)]

    assert ToolCallEvent(call) in asyncio.run(run())


def test_cancel_stops_stream() -> None:
    async def scenario() -> list[ProviderEvent]:
        cancel = CancelToken()
        provider = FakeProvider(chunks=["a"] * 50, delay=0.02)
        out: list[ProviderEvent] = []
        async for event in provider.run(REQ, cancel):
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
    provider = FakeProvider(chunks=["a", "b"], delay=0.3, timeout=0.1)
    with pytest.raises(ProviderError, match="too long"):
        asyncio.run(collect(provider))


def test_an_answer_that_keeps_coming_is_not_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """DEV1-06: a slow local Model was cut once the whole answer took longer than the wait."""
    provider = FakeProvider(chunks=["a"] * 8, delay=0.1, timeout=0.4)
    events = asyncio.run(collect(provider))
    assert sum(isinstance(e, TextDelta) for e in events) == 8
    assert isinstance(events[-1], Done)
    # Words without end still meet the ceiling.
    monkeypatch.setattr("eve.providers.base.ANSWER_MAX_SECONDS", 0.5)
    with pytest.raises(ProviderError, match="too long"):
        asyncio.run(collect(provider))


def test_provider_error_passes_through() -> None:
    with pytest.raises(ProviderError, match="fake failure"):
        asyncio.run(collect(FakeProvider(fail=True)))


class Broken(Provider):
    id = "broken"
    label = "Broken"

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        raise ValueError("secret detail")
        yield TextDelta("never")  # pragma: no cover


def test_unexpected_error_is_wrapped() -> None:
    provider = Broken(default_model="m", context_window=10, timeout=5)
    with pytest.raises(ProviderError) as info:
        asyncio.run(collect(provider))
    assert "secret detail" not in info.value.message
    assert isinstance(info.value.__cause__, ValueError)


def test_complete_aggregates() -> None:
    result = asyncio.run(FakeProvider().complete(REQ))
    assert result.text == "Xin chào"
    assert result.stop_reason == "end_turn"


def test_info_and_model_override() -> None:
    provider = FakeProvider()
    info = provider.info(configured=False, note="n")
    assert info.id == "fake"
    assert not info.configured
    request = ProviderRequest(messages=REQ.messages, model="other")
    events = asyncio.run(_run(provider, request))
    assert provider.requests[0].model == "other"
    assert isinstance(events[-1], Done)


async def _run(provider: Provider, request: ProviderRequest) -> list[ProviderEvent]:
    return [e async for e in provider.run(request)]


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
