# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Common provider interface (EVE-017): streaming, tool calls, cancellation and token counts.

Every provider implements :meth:`Provider._stream`. Callers use :meth:`Provider.run`, which adds
cancellation, an overall timeout and token estimation when the provider reports no usage.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

import httpx

from eve.core.errors import EveError
from eve.providers.tokens import estimate_messages_tokens, estimate_tokens

logger = logging.getLogger("eve.providers")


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
    #: Opaque token some providers attach to a call (Gemini's ``thoughtSignature``) and want
    #: back, unchanged, with the call when its result is sent. Never shown or stored.
    signature: str | None = None


@dataclass(frozen=True)
class ImagePart:
    """A picture sent with a question (v0.0.3 Đợt 5, 5D): ``data`` is base64."""

    mime: str
    data: str

    @property
    def data_url(self) -> str:
        return f"data:{self.mime};base64,{self.data}"


@dataclass(frozen=True)
class Message:
    """One turn in provider-neutral form."""

    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None
    #: The model's own reasoning for this turn, sent back only where the API asks for it
    #: (DeepSeek in thinking mode wants it on assistant messages that called tools).
    reasoning: str | None = None
    #: Pictures of a question; only the question being answered carries them (5D, as in
    #: ma_nguon-mau: history keeps plain text, so nothing heavy is resent).
    images: tuple[ImagePart, ...] = ()


@dataclass(frozen=True)
class Usage:
    """Token counts for one call. ``estimated`` is true when Eve had to guess."""

    input_tokens: int = 0
    output_tokens: int = 0
    estimated: bool = False


#: Thinking levels offered under the chat box (M9 PR4), from fastest to most thorough. The
#: names follow ma_nguon-mau's Effort slider; each provider maps them onto what its API takes.
#: Eve's tool pipeline for a provider that runs its own loop: (call) -> (text, status).
ToolRunner = Callable[["ToolCall"], Awaitable[tuple[str, str]]]

EFFORT_LEVELS = ("off", "low", "medium", "high", "xhigh", "ultra")


class SteerBox:
    """Words the owner adds while an answer is still running (v0.0.3 Đợt 5, 5C).

    The chat puts them in; a card that can take them mid-answer (ChatGPT through Codex) hands
    them to the model right away and says so with :class:`SteeredEvent`. ``open`` is true only
    while such a card is running a turn, so the chat knows whether to offer it."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self.open = False

    def put(self, text: str) -> bool:
        """Queue ``text``; False when no running turn takes it."""
        if not self.open:
            return False
        self._queue.put_nowait(text)
        return True

    async def get(self) -> str:
        return await self._queue.get()

    def put_back(self, text: str) -> None:
        """Keep ``text`` for :meth:`drain` (the turn could not take it any more)."""
        self._queue.put_nowait(text)

    def drain(self) -> list[str]:
        """What was queued and not taken (the turn ended first)."""
        out: list[str] = []
        while not self._queue.empty():
            out.append(self._queue.get_nowait())
        return out


@dataclass(frozen=True)
class ProviderRequest:
    """Everything a provider needs for one completion."""

    messages: Sequence[Message]
    system: str | None = None
    model: str | None = None
    tools: Sequence[ToolSpec] = ()
    max_tokens: int = 8192
    #: Thinking level chosen under the chat box (one of :data:`EFFORT_LEVELS`), or None for
    #: the provider's own default. Providers that cannot set it ignore it.
    effort: str | None = None
    #: The form of a JSON answer (Gemini's ``responseSchema``), for work whose answer Eve reads
    #: herself. Gemini keeps to it; the others only have the words of the prompt, so the answer
    #: is checked either way.
    answer_schema: dict[str, Any] | None = field(default=None, compare=False, repr=False)
    #: For a provider that runs its own tool loop (:attr:`Provider.runs_tools`, Claude Code,
    #: v0.0.3 B2): Eve's tool pipeline, called for each tool the model uses. It returns the
    #: text the model sees and the outcome status. None: the provider offers no tools.
    tool_runner: ToolRunner | None = field(default=None, compare=False, repr=False)
    #: Most tool rounds the provider's own loop may take (with :attr:`tool_runner`).
    max_tool_rounds: int = 8
    #: Who the answer is for (5C): ``owner`` (the owner, an assistant, a team, scheduled work)
    #: or ``bot`` (a chatbot answering customers). The ChatGPT card runs owner work through
    #: Codex and bots through its own function calls, as in ma_nguon-mau.
    purpose: str = "owner"
    #: The owner's words added mid-answer (5C); None where the caller cannot take any.
    steer: SteerBox | None = field(default=None, compare=False, repr=False)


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
class ToolDoneEvent:
    """A tool the provider ran itself through :attr:`ProviderRequest.tool_runner` finished.

    Comes after the :class:`ToolCallEvent` of the same call; the chat shows it and does not
    run the call again.
    """

    call: ToolCall
    status: str
    text: str
    type: str = "tool_done"


@dataclass(frozen=True)
class ReasoningEvent:
    """The model's reasoning for this round, once, before :class:`Done`. Never shown or stored:
    the chat only hands it back to the same provider inside the same turn."""

    text: str
    type: str = "reasoning"


@dataclass(frozen=True)
class UsageEvent:
    """Provider-reported usage (may arrive more than once; the last one wins)."""

    usage: Usage
    type: str = "usage"


@dataclass(frozen=True)
class Done:
    """Always the last event of :meth:`Provider.run`."""

    stop_reason: str
    usage: Usage
    model: str
    type: str = "done"


@dataclass(frozen=True)
class SteeredEvent:
    """Words from :attr:`ProviderRequest.steer` reached the model mid-answer (5C)."""

    text: str
    type: str = "steered"


@dataclass(frozen=True)
class NoticeEvent:
    """A passing note for the chat, by code (``reconnecting``: Codex lost its connection to
    ChatGPT and tries again; ``https``: it switched to HTTPS). Never stored."""

    code: str
    type: str = "notice"


ProviderEvent = (
    TextDelta
    | ToolCallEvent
    | ToolDoneEvent
    | ReasoningEvent
    | UsageEvent
    | SteeredEvent
    | NoticeEvent
    | Done
)


@dataclass(frozen=True)
class ProviderInfo:
    """What the UI shows in the provider picker."""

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
    #: Whether the provider takes a thinking level (the Effort slider under the chat box).
    effort: bool = False
    #: ``api`` (keys), ``plan`` (a subscription token), ``local`` (an address) or ``gateway``
    #: (an address and maybe a key), as on the Models page (EVE-100).
    kind: str = "api"
    #: Effort the owner set on the card on the Models page; None: the provider's own.
    card_effort: str | None = None
    #: A local card a chat failed on that has not answered again yet (table (a) B2).
    down: bool = False


@dataclass(frozen=True)
class Completion:
    """Result of :meth:`Provider.complete`."""

    text: str
    tool_calls: tuple[ToolCall, ...]
    stop_reason: str
    usage: Usage
    model: str


#: What went wrong with a provider, for switching to the next card (EVE-100):
#: ``limit`` (quota or rate limit), ``auth`` (key or token refused, no access to the model),
#: ``down`` (the provider did not answer or is overloaded), ``request`` (the request itself
#: was refused) and ``other``. Only the first three say anything about the card itself.
ERROR_KINDS = ("limit", "auth", "down", "model", "request", "other")


class ProviderError(EveError):
    """The provider failed. The message is safe to show; details stay in the log.

    ``kind`` is one of :data:`ERROR_KINDS`; ``retry_after`` is the wait in seconds when the
    provider said how long (``Retry-After``, "try again in 20s").
    """

    status_code = 502
    code = "provider_error"
    #: The start of the provider's error body, for code that must read it. Never shown.
    body: str = ""
    #: The provider's own reason in a few words (``reason_from_body``: masked, capped), shown
    #: to the owner under the failed answer so "lỗi" says why (M12). Empty when unknown.
    detail: str = ""
    #: The model that was really asked (set by :meth:`Provider.run`): only this one may rest.
    model: str = ""

    def __init__(
        self,
        message: str | None = None,
        *,
        kind: str = "other",
        retry_after: float | None = None,
        **details: Any,
    ) -> None:
        super().__init__(message, **details)
        self.kind = kind if kind in ERROR_KINDS else "other"
        self.retry_after = retry_after


class ProviderUnavailableError(EveError):
    """The provider is unknown or not configured (missing key, URL or package)."""

    status_code = 503
    code = "provider_unavailable"


class ProgramMissingError(ProviderUnavailableError):
    """The program a card runs has not been downloaded yet (Eve for Windows). The next card
    answers meanwhile, and this one is asked again at once when it is there."""

    code = "program_missing"


#: The longest one answer may take while words keep coming (seconds; tools not counted).
ANSWER_MAX_SECONDS = 3600.0


class CancelToken:
    """Cooperative cancellation shared between the chat socket and a running provider."""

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


class Provider(ABC):
    """Base class for every AI provider."""

    #: Stable id used in settings, the API and the database.
    id: str = ""
    label: str = ""
    supports_tools: bool = True
    #: The provider runs the tool loop itself and calls :attr:`ProviderRequest.tool_runner`
    #: for each tool (Claude Code through its in-process MCP server, v0.0.3 B2). The chat then
    #: hands it the runner instead of running :class:`ToolCallEvent` calls itself.
    runs_tools: bool = False
    offline: bool = False
    #: Whether :attr:`ProviderRequest.effort` changes anything for this provider.
    supports_effort: bool = False
    #: Whether pictures of a question reach the model (5D). A provider without it gets a
    #: plain line saying a picture was sent that it cannot see.
    supports_images: bool = False

    def __init__(self, *, default_model: str, context_window: int, timeout: float) -> None:
        self.default_model = default_model
        self.context_window = context_window
        self.timeout = timeout

    def info(self, *, configured: bool = True, note: str | None = None) -> ProviderInfo:
        """Describe this provider for the UI."""
        return ProviderInfo(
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
    def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        """Provider-specific streaming. ``request.model`` is always set here."""

    async def run(
        self, request: ProviderRequest, cancel: CancelToken | None = None
    ) -> AsyncIterator[ProviderEvent]:
        """Stream events, ending with exactly one :class:`Done`.

        Cancellation closes the provider stream (and its HTTP connection) right away. Errors
        become :class:`ProviderError`; the original exception is chained for the log.
        """
        model = request.model or self.default_model
        request = replace(request, model=model)
        cancel = cancel or CancelToken()
        usage: Usage | None = None
        output: list[str] = []
        stop_reason = "end_turn"
        loop = asyncio.get_running_loop()
        # ``timeout`` is how long a card may stay silent, before its first word as between two:
        # an answer that is still coming is not cut (DEV1-06), up to a ceiling far above it.
        ceiling = loop.time() + max(self.timeout, ANSWER_MAX_SECONDS)
        stream = self._stream(request)
        cancel_task = asyncio.ensure_future(cancel.wait())
        # A card that runs Eve's tools itself (B2) waits for them, sometimes for the owner's
        # confirmation: that time does not count against the card (the Hub has its own limits).
        in_flight: dict[str, float] = {}
        try:
            while True:
                remaining = min(self.timeout, ceiling - loop.time())
                if remaining <= 0 and not in_flight:
                    raise ProviderError("the provider took too long to answer", kind="down")
                next_task = asyncio.ensure_future(anext(stream))
                done, _ = await asyncio.wait(
                    {next_task, cancel_task},
                    timeout=None if in_flight else remaining,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if next_task not in done:
                    next_task.cancel()
                    with contextlib.suppress(BaseException):
                        await next_task
                    if cancel_task in done:
                        stop_reason = "cancelled"
                        break
                    raise ProviderError("the provider took too long to answer", kind="down")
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
                elif isinstance(event, ToolCallEvent) and request.tool_runner is not None:
                    in_flight[event.call.id] = loop.time()
                elif isinstance(event, ToolDoneEvent):
                    started = in_flight.pop(event.call.id, None)
                    if started is not None:
                        ceiling += loop.time() - started
                yield event
        except EveError as exc:
            if isinstance(exc, ProviderError) and not exc.model:
                exc.model = model
            raise
        except (httpx.TransportError, OSError, TimeoutError) as exc:
            failure = ProviderError(f"could not reach {self.label}", provider=self.id, kind="down")
            failure.model = model
            failure.detail = f"{self.label}: {type(exc).__name__}"
            raise failure from exc
        except Exception as exc:
            # A bug or an answer Eve did not expect: the log keeps the trace, the owner sees
            # the kind of failure instead of a bare "lỗi" (M12).
            logger.warning(
                "provider failed unexpectedly", extra={"provider": self.id}, exc_info=True
            )
            failure = ProviderError(f"{self.label} request failed", provider=self.id)
            failure.model = model
            failure.detail = f"{self.label}: {type(exc).__name__}"
            raise failure from exc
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
        self, request: ProviderRequest, cancel: CancelToken | None = None
    ) -> Completion:
        """Run to the end and return the whole answer (used by compaction and jobs)."""
        parts: list[str] = []
        calls: list[ToolCall] = []
        ran: set[str] = set()
        async for event in self.run(request, cancel):
            if isinstance(event, TextDelta):
                parts.append(event.text)
            elif isinstance(event, ToolCallEvent):
                calls.append(event.call)
            elif isinstance(event, ToolDoneEvent):
                ran.add(event.call.id)  # the card ran it through the runner (B2)
            elif isinstance(event, Done):
                return Completion(
                    text="".join(parts),
                    tool_calls=tuple(c for c in calls if c.id not in ran),
                    stop_reason=event.stop_reason,
                    usage=event.usage,
                    model=event.model,
                )
        raise ProviderError("provider stream ended without a result")  # pragma: no cover
