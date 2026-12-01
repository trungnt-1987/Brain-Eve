# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Test doubles for providers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Sequence

from eve.providers.base import (
    Done,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
    UsageEvent,
)

DEFAULT_USAGE = Usage(10, 2)


class FakeProvider(Provider):
    """Replays scripted chunks. Records every request it receives."""

    id = "fake"
    label = "Fake"

    def __init__(
        self,
        chunks: Sequence[str] = ("Xin ", "chào"),
        *,
        usage: Usage | None = DEFAULT_USAGE,
        delay: float = 0.0,
        fail: bool = False,
        tool: ToolCall | None = None,
        context_window: int = 100_000,
        timeout: float = 5.0,
        kind: str = "other",
        name: str | None = None,
    ) -> None:
        super().__init__(default_model="fake-1", context_window=context_window, timeout=timeout)
        if name:
            self.id = name
        #: Kind of the failure when ``fail`` is set (``limit`` lets the next card take over).
        self.kind = kind
        self.chunks = list(chunks)
        self.usage = usage
        self.delay = delay
        self.fail = fail
        self.tool = tool
        self.requests: list[ProviderRequest] = []

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        self.requests.append(request)
        for chunk in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield TextDelta(chunk)
        if self.fail:
            raise ProviderError("fake failure", kind=self.kind)
        first_round = not any(m.role is Role.TOOL for m in request.messages)
        if self.tool and request.tools and first_round:
            yield ToolCallEvent(self.tool)
        if self.usage:
            yield UsageEvent(self.usage)
        yield Done(stop_reason="end_turn", usage=Usage(), model=str(request.model))
