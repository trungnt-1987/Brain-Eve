# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Common engine interface (EVE-017): streaming, tool calls, cancellation and token counts.

Every provider implements :meth:`Engine._stream`. Callers use :meth:`Engine.run`, which adds
cancellation, an overall timeout and token estimation when the provider reports no usage.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

from eve.core.errors import EveError
from eve.engines.tokens import estimate_messages_tokens, estimate_tokens


class Role(StrEnum):
    """Who wrote a message."""

    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call. ``parameters`` is a JSON Schema object."""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=lambda: {"type": "object"})


@dataclass(frozen=True)
class ToolCall:
    """A tool call requested by the model. Eve never runs it here: the MCP Hub (M3) does."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    """One turn in provider-neutral form."""

    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class Usage:
    """Token counts for one call. ``estimated`` is true when Eve had to guess."""

    input_tokens: int = 0
    output_tokens: int = 0
    estimated: bool = False


#: Thinking levels offered under the chat box (M9 PR4), from fastest to most thorough. The
#: names follow ma_nguon-mau's Effort slider; each engine maps them onto what its API takes.
EFFORT_LEVELS = ("off", "low", "medium", "high", "xhigh", "ultra")


@dataclass(frozen=True)
class EngineRequest:
    """Everything an engine needs for one completion."""

    messages: Sequence[Message]
    system: str | None = None
    model: str | None = None
    tools: Sequence[ToolSpec] = ()
    max_tokens: int = 8192
    #: Thinking level chosen under the chat box (one of :data:`EFFORT_LEVELS`), or None for
    #: the engine's own default. Engines that cannot set it ignore it.
    effort: str | None = None


@dataclass(frozen=True)
class TextDelta:
    """A piece of the answer."""

    text: str
    type: str = "text"


@dataclass(frozen=True)
class ToolCallEvent:
    """The model asked for a tool."""

    call: ToolCall
    type: str = "tool_call"


@dataclass(frozen=True)
class UsageEvent:
    """Provider-reported usage (may arrive more than once; the last one wins)."""

    usage: Usage
    type: str = "usage"


@dataclass(frozen=True)
class Done:
    """Always the last event of :meth:`Engine.run`."""

    stop_reason: str
    usage: Usage
    model: str
    type: str = "done"


EngineEvent = TextDelta | ToolCallEvent | UsageEvent | Done


@dataclass(frozen=True)
class EngineInfo:
    """What the UI shows in the engine picker."""

    id: str
    label: str
    default_model: str
    context_window: int
    supports_tools: bool
    offline: bool
    configured: bool
    note: str | None = None
    #: Models for the model menu, fastest first (M9 PR4); empty means the default only.
    models: tuple[str, ...] = ()
    #: Whether the engine takes a thinking level (the Effort slider under the chat box).
    effort: bool = False


@dataclass(frozen=True)
class Completion:
    """Result of :meth:`Engine.complete`."""

    text: str
    tool_calls: tuple[ToolCall, ...]
    stop_reason: str
    usage: Usage
    model: str


class EngineError(EveError):
    """The provider failed. The message is safe to show; details stay in the log."""

    status_code = 502
    code = "engine_error"


class EngineUnavailableError(EveError):
    """The engine is unknown or not configured (missing key, URL or package)."""

    status_code = 503
    code = "engine_unavailable"


class CancelToken:
    """Cooperative cancellation shared between the chat socket and a running engine."""

    def __init__(self) -> None:
        self._event = asyncio.Event()

    def cancel(self) -> None:
        """Ask the running generation to stop."""
        self._event.set()

    @property
    def cancelled(self) -> bool:
        """Whether :meth:`cancel` was called."""
        return self._event.is_set()

    async def wait(self) -> None:
        """Block until cancelled."""
        await self._event.wait()


def parse_arguments(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """Tool arguments arrive as JSON text from most providers. Bad JSON becomes ``_raw``."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}
    return value if isinstance(value, dict) else {"_value": value}


class Engine(ABC):
    """Base class for every AI provider."""

    #: Stable id used in settings, the API and the database.
    id: str = ""
    label: str = ""
    supports_tools: bool = True
    offline: bool = False
    #: Whether :attr:`EngineRequest.effort` changes anything for this engine.
    supports_effort: bool = False

    def __init__(self, *, default_model: str, context_window: int, timeout: float) -> None:
        self.default_model = default_model
        self.context_window = context_window
        self.timeout = timeout

    def info(self, *, configured: bool = True, note: str | None = None) -> EngineInfo:
        """Describe this engine for the UI."""
        return EngineInfo(
            id=self.id,
            label=self.label,
            default_model=self.default_model,
            context_window=self.context_window,
            supports_tools=self.supports_tools,
            offline=self.offline,
            configured=configured,
            note=note,
            effort=self.supports_effort,
        )

    @abstractmethod
    def _stream(self, request: EngineRequest) -> AsyncGenerator[EngineEvent, None]:
        """Provider-specific streaming. ``request.model`` is always set here."""

    async def run(
        self, request: EngineRequest, cancel: CancelToken | None = None
    ) -> AsyncIterator[EngineEvent]:
        """Stream events, ending with exactly one :class:`Done`.

        Cancellation closes the provider stream (and its HTTP connection) right away. Errors
        become :class:`EngineError`; the original exception is chained for the log.
        """
        model = request.model or self.default_model
        request = replace(request, model=model)
        cancel = cancel or CancelToken()
        usage: Usage | None = None
        output: list[str] = []
        stop_reason = "end_turn"
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.timeout
        stream = self._stream(request)
        cancel_task = asyncio.ensure_future(cancel.wait())
        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise EngineError("the engine took too long to answer")
                next_task = asyncio.ensure_future(anext(stream))
                done, _ = await asyncio.wait(
                    {next_task, cancel_task},
                    timeout=remaining,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if next_task not in done:
                    next_task.cancel()
                    with contextlib.suppress(BaseException):
                        await next_task
                    if cancel_task in done:
                        stop_reason = "cancelled"
                        break
                    raise EngineError("the engine took too long to answer")
                try:
                    event = next_task.result()
                except StopAsyncIteration:
                    break
                if isinstance(event, Done):
                    stop_reason = event.stop_reason
                    usage = event.usage if event.usage != Usage() else usage
                    continue
                if isinstance(event, UsageEvent):
                    usage = event.usage
                    continue
                if isinstance(event, TextDelta):
                    if not event.text:
                        continue
                    output.append(event.text)
                yield event
        except EveError:
            raise
        except Exception as exc:
            raise EngineError(f"{self.label} request failed", engine=self.id) from exc
        finally:
            cancel_task.cancel()
            with contextlib.suppress(BaseException):
                await stream.aclose()
        if usage is None:
            usage = Usage(
                input_tokens=estimate_messages_tokens(request.messages, request.system),
                output_tokens=estimate_tokens("".join(output)),
                estimated=True,
            )
        yield Done(stop_reason=stop_reason, usage=usage, model=model)

    async def complete(
        self, request: EngineRequest, cancel: CancelToken | None = None
    ) -> Completion:
        """Run to the end and return the whole answer (used by compaction and jobs)."""
        parts: list[str] = []
        calls: list[ToolCall] = []
        async for event in self.run(request, cancel):
            if isinstance(event, TextDelta):
                parts.append(event.text)
            elif isinstance(event, ToolCallEvent):
                calls.append(event.call)
            elif isinstance(event, Done):
                return Completion(
                    text="".join(parts),
                    tool_calls=tuple(calls),
                    stop_reason=event.stop_reason,
                    usage=event.usage,
                    model=event.model,
                )
        raise EngineError("engine stream ended without a result")  # pragma: no cover
