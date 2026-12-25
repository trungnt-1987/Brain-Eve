# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""ChatGPT provider (M12 D2-11): a ChatGPT plan through the backend OpenAI's Codex apps use.

The card signs in with the owner's ChatGPT account (see :mod:`eve.providers.chatgpt_auth`) and
answers through ``chatgpt.com/backend-api/codex/responses``, a Responses-style stream, as
ma_nguon-mau does. **Not yet an official API**: OpenAI may change or close it at any time, and the
plan's own limits apply.

Since v0.0.3 Đợt 5 (5C), as in ma_nguon-mau, the owner's work (chats, assistants, teams,
scheduled work) runs through OpenAI's own Codex runtime pinned in the server image
(:mod:`eve.providers.codex_run`), with Eve's tools through Eve's MCP Hub only; chatbots answer
customers here, with Eve's tools as function calls. When Codex cannot run, the owner's answer
comes from here in text only.

The access token is refreshed before it runs out, and once more after a 401; the new tokens are
saved through the account's :class:`~eve.providers.chatgpt_auth.TokenStore`. Written for Eve, no
code copied.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from typing import Any

import httpx

from eve.core.log import redact_text
from eve.providers.base import (
    Done,
    ImagePart,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolDoneEvent,
    Usage,
    UsageEvent,
    parse_arguments,
)
from eve.providers.chatgpt_auth import ChatGPTTokens, TokenStore, valid_tokens
from eve.providers.codex_app import CodexStartError
from eve.providers.codex_run import CodexConfig, CodexRunner
from eve.providers.effort import chatgpt_effort
from eve.providers.failover import (
    kind_from_status,
    kind_from_text,
    reason_from_body,
    retry_after_from,
)
from eve.providers.http import make_client

logger = logging.getLogger("eve.providers")

RESPONSES_URL = "https://chatgpt.com/backend-api/codex/responses"
#: A Codex turn starts on a token good for at least this long (Codex cannot refresh it).
CODEX_TOKEN_MARGIN_S = 1800.0
#: The models this ChatGPT account may use through Codex (M12 D2-39, as in ma_nguon-mau 0.692.0:
#: only this list, never the general ChatGPT one, whose models a Codex account refuses).
MODELS_URL = "https://chatgpt.com/backend-api/codex/models"
#: A model id from the list: letters, digits, dot, dash, underscore (it reaches the page and
#: the next request, so nothing else).
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
#: ``client_version`` of the model list (required: without it OpenAI answers 400). The models a
#: version may see depend on it, as for Codex itself (M12; Settings.chatgpt_client_version).
CLIENT_VERSION = "0.173.0"
#: Words of a 400 that mean "this account may not use this model" (OpenAI: model_not_found,
#: "not supported when using Codex with a ChatGPT account").
_NOT_THIS_MODEL = (
    "model_not_found",
    "model_not_in_accessible_catalog",
    "model is not supported when using Codex",
)
#: Sent when the conversation has no system prompt (the backend wants instructions).
DEFAULT_INSTRUCTIONS = "You are a helpful assistant."
#: Private-use markers the backend puts around citations; never shown.
_MARKERS = re.compile("[^]{0,200}|[-]")
_REASONS = {
    401: "the ChatGPT sign-in was refused: sign in again on the Models page",
    403: "this ChatGPT account may not use this model",
    404: "ChatGPT does not offer this model to this account",
    429: "the ChatGPT plan has reached its usage limit; try again later",
}


def _content(role: Role, text: str, images: tuple[ImagePart, ...] = ()) -> list[dict[str, str]]:
    kind = "output_text" if role == Role.ASSISTANT else "input_text"
    parts = [{"type": kind, "text": text}]
    if role == Role.USER:
        parts.extend({"type": "input_image", "image_url": i.data_url} for i in images)
    return parts


def message_items(request: ProviderRequest) -> list[dict[str, Any]]:
    """The turns as Responses input items (tool calls and results as function items)."""
    items: list[dict[str, Any]] = []
    for message in request.messages:
        if message.role == Role.TOOL:
            if message.tool_call_id:
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": message.tool_call_id,
                        "output": message.content,
                    }
                )
            continue
        role = "assistant" if message.role == Role.ASSISTANT else "user"
        if message.content or message.images:
            items.append(
                {
                    "type": "message",
                    "role": role,
                    "content": _content(message.role, message.content, message.images),
                }
            )
        for call in message.tool_calls:
            items.append(_call_item(call))
    return items


def _call_item(call: ToolCall) -> dict[str, Any]:
    return {
        "type": "function_call",
        "call_id": call.id,
        "name": call.name,
        "arguments": json.dumps(call.arguments, ensure_ascii=False),
    }


def build_body(
    request: ProviderRequest, items: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """The Responses body: the system prompt as instructions, the turns as message items and
    Eve's tools as functions (chatbots, 5C)."""
    body: dict[str, Any] = {
        "model": request.model,
        "instructions": request.system or DEFAULT_INSTRUCTIONS,
        "input": items if items is not None else message_items(request),
        "stream": True,
        "store": False,
    }
    if request.tools:
        body["tools"] = [
            {
                "type": "function",
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters or {"type": "object", "properties": {}},
                "strict": False,
            }
            for spec in request.tools
        ]
        body["tool_choice"] = "auto"
        body["parallel_tool_calls"] = False
    effort = chatgpt_effort(request.effort)
    if effort:
        body["reasoning"] = {"effort": effort}
    return body


class ChatGPTProvider(Provider):
    """A ChatGPT plan (signed in with the account, not an API key)."""

    id = "chatgpt"
    label = "ChatGPT"
    #: Eve's tools: through Codex and Eve's MCP Hub for the owner, as function calls for
    #: chatbots (5C); the card runs them itself through :attr:`ProviderRequest.tool_runner`.
    supports_tools = True
    runs_tools = True
    supports_effort = True
    supports_images = True  # input_image, through Codex as well

    def __init__(
        self,
        *,
        tokens: ChatGPTTokens,
        store: TokenStore | None,
        default_model: str,
        client_version: str = CLIENT_VERSION,
        context_window: int,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] | None = None,
        codex: CodexConfig | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self._codex = codex
        self._tokens = tokens
        self._store = store
        self._client_version = client_version
        self._transport = transport
        self._clock = clock

    async def _valid(self, *, force: bool = False) -> ChatGPTTokens:
        extra: dict[str, Any] = {"transport": self._transport}
        if self._clock is not None:
            extra["clock"] = self._clock
        self._tokens = await valid_tokens(self._tokens, self._store, force=force, **extra)
        return self._tokens

    def _headers(self, tokens: ChatGPTTokens) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {tokens.access}",
            "OpenAI-Beta": "responses=experimental",
            "originator": "codex_cli_rs",
            "session_id": str(uuid.uuid4()),
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
        }
        if tokens.account_id:
            headers["chatgpt-account-id"] = tokens.account_id
        return headers

    async def _failure(self, response: httpx.Response) -> ProviderError:
        body = (await response.aread())[:2000].decode("utf-8", "replace")
        status = response.status_code
        kind = kind_from_status(status)
        if kind in {"request", "other"} and kind_from_text(body) == "limit":
            kind = "limit"
        elif status == 400 and any(word in body for word in _NOT_THIS_MODEL):
            kind = "model"  # another model of this account (or another card) may answer
        header = response.headers.get("retry-after")
        retry: float | None = None
        if header:
            try:
                retry = max(1.0, float(header))
            except ValueError:
                retry = None
        logger.warning(
            "provider http error",
            extra={"provider": self.id, "status": status, "body": redact_text(body[:300])},
        )
        error = ProviderError(
            _REASONS.get(status if kind != "model" else 404, f"ChatGPT returned HTTP {status}"),
            provider=self.id,
            status=status,
            kind=kind,
            retry_after=retry or retry_after_from(body),
        )
        error.body = body
        error.detail = reason_from_body(body)
        return error

    async def draw(self, body: dict[str, Any]) -> str:
        """One picture through the Responses ``image_generation`` tool (5D, G5, as in
        ma_nguon-mau): the base64 PNG of the last image the stream carried."""
        tokens = await self._valid()
        found = ""
        # A picture takes longer than an answer: allow two minutes at least.
        async with make_client(max(self.timeout, 120.0), self._transport) as client:
            for attempt in range(2):
                async with client.stream(
                    "POST", RESPONSES_URL, headers=self._headers(tokens), json=body
                ) as response:
                    if response.status_code == 401 and attempt == 0:
                        await response.aread()
                        tokens = await self._valid(force=True)
                        continue
                    if response.status_code != 200:
                        raise await self._failure(response)
                    async for event in _events(response):
                        kind = event.get("type")
                        if kind in {"response.failed", "response.error", "error"}:
                            raise _stream_error(event)
                        picture = image_b64(event)
                        if picture:
                            found = picture
                break
        if not found:
            raise ProviderError("ChatGPT returned no picture", provider=self.id, kind="other")
        return found

    async def list_models(self) -> list[dict[str, str]]:
        """The account's models, live from OpenAI: ``[{id, description}]``, the account's own
        default first. As Codex's picker: only models listed for the picker (``visibility``
        "list"), by ``priority``; "-pro" models are left out, as in ma_nguon-mau."""
        tokens = await self._valid()
        async with make_client(min(self.timeout, 20.0), self._transport) as client:
            for attempt in range(2):
                headers = self._headers(tokens)
                headers["Accept"] = "application/json"
                headers.pop("Content-Type", None)
                response = await client.get(
                    MODELS_URL, params={"client_version": self._client_version}, headers=headers
                )
                if response.status_code == 401 and attempt == 0:
                    tokens = await self._valid(force=True)
                    continue
                if response.status_code != 200:
                    raise await self._failure(response)
                break
            data = response.json()
        rows: object = data
        if isinstance(data, dict):
            rows = data.get("models") if data.get("models") is not None else data.get("data")
        out: list[dict[str, str]] = []
        seen: set[str] = set()
        for row in _picker_order(rows if isinstance(rows, list) else []):
            if isinstance(row, str):
                model_id, about = row, ""
            elif isinstance(row, dict):
                model_id = str(
                    row.get("slug") or row.get("id") or row.get("model") or row.get("name") or ""
                )
                about = str(row.get("description") or row.get("display_name") or "")
            else:
                continue
            model_id = model_id.strip()
            if not model_id or model_id.endswith("-pro") or model_id in seen:
                continue
            if not _MODEL_ID.fullmatch(model_id):
                continue
            seen.add(model_id)
            out.append({"id": model_id, "description": " ".join(about.split())[:200]})
        if not out:
            raise ValueError("ChatGPT returned no models")
        return out

    def uses_codex(self, request: ProviderRequest | None = None) -> bool:
        """Whether this answer goes through Codex (the owner's work, Codex in the image)."""
        if self._codex is None or not self._codex.available():
            return False
        return request is None or request.purpose != "bot"

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        if self.uses_codex(request):
            try:
                async with contextlib.aclosing(self._via_codex(request)) as events:
                    async for event in events:
                        yield event
                return
            except CodexStartError as exc:
                # Codex is there but does not run (5C): the answer comes in text only.
                logger.warning(
                    "codex unavailable, answering in text only", extra={"error": str(exc)[:200]}
                )
                request = replace(request, tools=(), tool_runner=None)
        elif request.purpose != "bot" and request.tools:
            # Codex switched off (EVE_CODEX_MODE=off) or not in the image: the owner's work is
            # answered in text only, as the setting says; only bots call function tools.
            request = replace(request, tools=(), tool_runner=None)
        async with contextlib.aclosing(self._via_http(request)) as events:
            async for event in events:
                yield event

    async def _via_codex(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        if self._codex is None:  # checked by uses_codex
            raise CodexStartError("Codex is not set up")
        runner = CodexRunner(self._codex)
        tokens = await self._valid()
        if self._now() > tokens.expires - CODEX_TOKEN_MARGIN_S:
            # A Codex turn may run long (tools, the owner's confirmations): start it on a
            # token that outlives it, since Codex cannot refresh it (see codex_setup).
            tokens = await self._valid(force=True)
        for attempt in range(2):
            sent = False
            try:
                async with contextlib.aclosing(runner.stream(tokens, request)) as events:
                    async for event in events:
                        if isinstance(event, (TextDelta, ToolCallEvent)):
                            sent = True
                        yield event
                return
            except ProviderError as exc:
                if sent or attempt or exc.kind != "auth":
                    raise
                tokens = await self._valid(force=True)

    def _now(self) -> float:
        return self._clock() if self._clock is not None else time.time()

    async def _via_http(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        tokens = await self._valid()
        items = message_items(request)
        usage_in = usage_out = 0
        got_usage = False
        got_text = False
        ran_tool = False
        rounds = request.max_tool_rounds if request.tools else 0
        async with make_client(self.timeout, self._transport) as client:
            for round_no in range(rounds + 1):
                offer = request if round_no < rounds else replace(request, tools=())
                body = build_body(offer, items)
                calls: list[ToolCall] = []
                for attempt in range(2):
                    async with client.stream(
                        "POST", RESPONSES_URL, headers=self._headers(tokens), json=body
                    ) as response:
                        if response.status_code == 401 and attempt == 0:
                            await response.aread()
                            tokens = await self._valid(force=True)
                            continue
                        if response.status_code != 200:
                            raise await self._failure(response)
                        async for event in _events(response):
                            kind = event.get("type")
                            if kind == "response.output_text.delta":
                                text = _MARKERS.sub("", str(event.get("delta") or ""))
                                if text:
                                    got_text = True
                                    yield TextDelta(text)
                            elif kind == "response.output_item.done":
                                call = _function_call(event.get("item"))
                                if call is not None:
                                    calls.append(call)
                            elif kind == "response.completed":
                                found = _usage(event)
                                if found is not None:
                                    got_usage = True
                                    usage_in += found.input_tokens
                                    usage_out += found.output_tokens
                            elif kind in {"response.failed", "response.error", "error"}:
                                raise _stream_error(event)
                        break
                if not calls:
                    break
                if request.tool_runner is None:
                    for call in calls:
                        yield ToolCallEvent(call)  # the caller runs them
                    ran_tool = True
                    break
                for call in calls:
                    yield ToolCallEvent(call)
                    try:
                        text, status = await request.tool_runner(call)
                    except Exception:  # the hub never raises for tool problems; be safe anyway
                        text, status = f"Tool {call.name!r} failed unexpectedly.", "error"
                    yield ToolDoneEvent(call, status, text)
                    ran_tool = True
                    items.append(_call_item(call))
                    items.append(
                        {"type": "function_call_output", "call_id": call.id, "output": text}
                    )
        if not got_text and not ran_tool:
            raise ProviderError("ChatGPT returned an empty answer", provider=self.id, kind="other")
        usage = Usage(input_tokens=usage_in, output_tokens=usage_out) if got_usage else None
        if usage:
            yield UsageEvent(usage)
        yield Done(stop_reason="end_turn", usage=usage or Usage(), model=str(request.model))


def _picker_order(rows: list[object]) -> list[object]:
    """The rows Codex's own picker shows, in its order: a row marked ``visibility`` other than
    "list" (hidden, internal) is left out, then rows are sorted by ``priority`` (lowest
    first; a row without one keeps its place after those that have one)."""
    shown: list[object] = []
    for row in rows:
        if isinstance(row, dict):
            visibility = row.get("visibility")
            if isinstance(visibility, str) and visibility.lower() != "list":
                continue
        shown.append(row)

    def rank(item: tuple[int, object]) -> tuple[int, int, int]:
        index, row = item
        priority = row.get("priority") if isinstance(row, dict) else None
        if isinstance(priority, int) and not isinstance(priority, bool):
            return (0, priority, index)
        return (1, 0, index)

    return [row for _, row in sorted(enumerate(shown), key=rank)]


async def _events(response: httpx.Response) -> AsyncGenerator[dict[str, Any], None]:
    async for line in response.aiter_lines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data:
            continue
        if data == "[DONE]":
            return
        try:
            value = json.loads(data)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def _function_call(item: object) -> ToolCall | None:
    """A ``function_call`` output item as a :class:`ToolCall`; anything else is None."""
    if not isinstance(item, dict) or item.get("type") != "function_call":
        return None
    name = str(item.get("name") or "")
    call_id = str(item.get("call_id") or item.get("id") or "")
    if not name or not call_id:
        return None
    return ToolCall(
        id=call_id[:64], name=name[:64], arguments=parse_arguments(item.get("arguments"))
    )


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _count(value: object) -> int:
    return value if isinstance(value, int) and 0 <= value < 10**9 else 0


def _usage(event: dict[str, Any]) -> Usage | None:
    """Token counts of ``response.completed``; anything odd in it counts as nothing."""
    raw = _dict(_dict(event.get("response")).get("usage"))
    if not raw:
        return None
    return Usage(
        input_tokens=_count(raw.get("input_tokens")), output_tokens=_count(raw.get("output_tokens"))
    )


def _stream_error(event: dict[str, Any]) -> ProviderError:
    """An error event inside the stream: its kind, and its words for the owner (masked)."""
    error = _dict(event.get("response")).get("error") or event.get("error") or {}
    if isinstance(error, dict):
        text = str(error.get("message") or error.get("code") or "")
    else:
        text = str(error)
    kind = kind_from_text(text)
    if kind == "other" and any(word in text for word in _NOT_THIS_MODEL):
        kind = "model"
    reason = {
        "limit": "the ChatGPT plan has reached its usage limit; try again later",
        "auth": "the ChatGPT sign-in was refused: sign in again on the Models page",
        "model": "ChatGPT does not offer this model to this account",
    }.get(kind, "ChatGPT stopped with an error")
    logger.warning(
        "provider stream error", extra={"provider": "chatgpt", "error": redact_text(text[:500])}
    )
    failure = ProviderError(
        reason, provider="chatgpt", kind=kind, retry_after=retry_after_from(text)
    )
    failure.detail = reason_from_body(json.dumps({"error": text}))
    return failure


def image_b64(value: object) -> str:
    """The newest picture in a stream event: an ``image_generation_call`` result, else a
    partial image (searched through the whole event, whose shape may change)."""
    found = ""
    if isinstance(value, dict):
        if value.get("type") == "image_generation_call" and isinstance(value.get("result"), str):
            found = value["result"]
        partial = value.get("partial_image_b64")
        if isinstance(partial, str) and partial:
            found = partial
        for item in value.values():
            found = image_b64(item) or found
    elif isinstance(value, list):
        for item in value:
            found = image_b64(item) or found
    return found
