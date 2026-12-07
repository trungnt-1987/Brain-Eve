# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Anthropic API provider (EVE-019) using the official ``anthropic`` SDK.

Defaults follow current API guidance: model ``claude-opus-5-5``, adaptive thinking (the model
default, so nothing is sent), streaming, and the server-side refusal fallback for models that
support it. A refusal is shown to the owner as a short notice, not as an error.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Sequence
from typing import Any

import anthropic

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
    Usage,
    UsageEvent,
)
from eve.providers.effort import claude_effort
from eve.providers.failover import kind_from_status, kind_from_text, reason_from_body

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
#: Models that accept ``fallbacks: "default"``.
FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-fable-5", "claude-sonnet-5-5")
REFUSAL_NOTICE = "\n\n[Eve: the model declined to answer this request.]"


def to_anthropic_messages(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Neutral messages to Messages API params. Tool results go back as user content."""
    out: list[dict[str, Any]] = []
    for message in messages:
        if message.role is Role.TOOL:
            out.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": message.tool_call_id,
                            "content": message.content,
                        }
                    ],
                }
            )
            continue
        if message.tool_calls:
            blocks: list[dict[str, Any]] = []
            if message.content:
                blocks.append({"type": "text", "text": message.content})
            blocks.extend(
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                for c in message.tool_calls
            )
            out.append({"role": message.role.value, "content": blocks})
            continue
        if message.images and message.role is Role.USER:
            content: list[dict[str, Any]] = [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": i.mime, "data": i.data},
                }
                for i in message.images
            ]
            content.append({"type": "text", "text": message.content})
            out.append({"role": "user", "content": content})
            continue
        out.append({"role": message.role.value, "content": message.content})
    return out


class AnthropicProvider(Provider):
    """Claude through the Messages API with an API key from the Claude Console."""

    id = "anthropic"
    supports_images = True
    label = "Anthropic API"
    supports_effort = True

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        context_window: int,
        timeout: float,
        use_fallbacks: bool = True,
        base_url: str | None = None,
        client: anthropic.AsyncAnthropic | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        # Retries stay low: another key or card is tried next (EVE-100). Redirects are not
        # followed, so a gateway cannot send Eve to an address the Models page refused.
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key,
            timeout=timeout,
            max_retries=1,
            base_url=base_url,
            http_client=anthropic.DefaultAsyncHttpxClient(follow_redirects=False),
        )
        self._use_fallbacks = use_fallbacks

    def _params(self, request: ProviderRequest) -> dict[str, Any]:
        model = str(request.model)
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": request.max_tokens,
            "messages": to_anthropic_messages(request.messages),
        }
        if request.system:
            params["system"] = request.system
        if request.tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in request.tools
            ]
        effort = claude_effort(model, request.effort) if self.supports_effort else None
        if effort:
            params["output_config"] = {"effort": effort}
        if self._use_fallbacks and model.startswith(FALLBACK_MODELS):
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        params = self._params(request)
        try:
            if "betas" in params:
                manager: Any = self._client.beta.messages.stream(**params)
            else:
                manager = self._client.messages.stream(**params)
            async with manager as stream:
                async for event in stream:
                    if event.type == "text" and event.text:
                        yield TextDelta(event.text)
                final = await stream.get_final_message()
        except anthropic.APIStatusError as exc:
            raise _status_error(exc, self.id) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(
                f"could not reach {self.label}", provider=self.id, kind="down"
            ) from exc

        for block in final.content:
            if block.type == "tool_use":
                yield ToolCallEvent(
                    ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {}))
                )
        stop = final.stop_reason or "end_turn"
        if stop == "refusal":
            yield TextDelta(REFUSAL_NOTICE)
        usage = Usage(
            input_tokens=int(final.usage.input_tokens or 0)
            + int(getattr(final.usage, "cache_read_input_tokens", 0) or 0)
            + int(getattr(final.usage, "cache_creation_input_tokens", 0) or 0),
            output_tokens=int(final.usage.output_tokens or 0),
        )
        yield UsageEvent(usage)
        yield Done(stop_reason=stop, usage=usage, model=str(final.model or request.model))

    async def list_models(self) -> list[dict[str, str]]:
        """Models this key may use (``GET /v1/models``), newest first, as Anthropic lists them."""
        out: list[dict[str, str]] = []
        try:
            async for model in self._client.models.list(limit=100):
                out.append({"id": model.id, "description": str(model.display_name or "")})
        except anthropic.APIStatusError as exc:
            raise _status_error(exc, self.id) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(
                f"could not reach {self.label}", provider=self.id, kind="down"
            ) from exc
        return out


def _status_error(exc: anthropic.APIStatusError, provider: str) -> ProviderError:
    """A safe error with its kind from an SDK error. The body stays in the log only."""
    status = exc.status_code
    kind = kind_from_status(status)
    text = str(exc.message or "")
    if kind in {"request", "other"} and kind_from_text(text) == "limit":
        kind = "limit"  # "credit balance is too low" is a 400
    reason = {
        401: "the API key was rejected",
        403: "the API key is not allowed to use this model",
        404: "the model was not found",
        429: "the provider rate limit was reached; try again later",
        529: "the provider is overloaded; try again later",
    }.get(status, f"the provider returned HTTP {status}")
    if kind == "limit" and status != 429:
        reason = "the account has no credit left"
    retry: float | None = None
    header = exc.response.headers.get("retry-after") if exc.response is not None else None
    if header:
        try:
            retry = max(1.0, float(header))
        except ValueError:
            retry = None
    error = ProviderError(reason, provider=provider, status=status, kind=kind, retry_after=retry)
    error.body = text[:2000]
    raw = exc.body
    error.detail = reason_from_body(json.dumps(raw) if isinstance(raw, dict) else text)
    return error


class AnthropicCompatProvider(AnthropicProvider):
    """A gateway that speaks the Messages API (Claude resellers, other vendors' "anthropic"
    endpoints). Effort and Anthropic's own refusal fallback are not sent: gateways reject
    fields they do not know."""

    id = "anthropic_compat"
    label = "Anthropic Compatible"
    supports_effort = False

    def __init__(self, **kwargs: Any) -> None:
        kwargs["use_fallbacks"] = False
        super().__init__(**kwargs)
