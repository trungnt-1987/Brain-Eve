# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Anthropic API provider (EVE-019) using the official ``anthropic`` SDK.

Defaults follow current API guidance: model ``claude-opus-5-5``, adaptive thinking (the model
default, so nothing is sent), streaming, and the server-side refusal fallback for models that
support it. A refusal is shown to the owner as a short notice, not as an error.
"""

from __future__ import annotations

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

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
#: Models that accept ``fallbacks: "default"``.
FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-fable-5", "claude-sonnet-5-5")
REFUSAL_NOTICE = "\n\n[Eve One: the model declined to answer this request.]"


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
        out.append({"role": message.role.value, "content": message.content})
    return out


class AnthropicProvider(Provider):
    """Claude through the Messages API with an API key from the Claude Console."""

    id = "anthropic"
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
        client: anthropic.AsyncAnthropic | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout, max_retries=2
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
        effort = claude_effort(model, request.effort)
        if effort:
            params["output_config"] = {"effort": effort}
        if self._use_fallbacks and model.startswith(FALLBACK_MODELS):
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        try:
            async with self._client.beta.messages.stream(**self._params(request)) as stream:
                async for event in stream:
                    if event.type == "text" and event.text:
                        yield TextDelta(event.text)
                final = await stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise ProviderError("the API key was rejected", provider=self.id) from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(
                "the API key is not allowed to use this model", provider=self.id
            ) from exc
        except anthropic.NotFoundError as exc:
            raise ProviderError("the model was not found", provider=self.id) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("the provider rate limit was reached; try again later") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(
                f"the provider returned HTTP {exc.status_code}", provider=self.id
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("could not reach the Anthropic API", provider=self.id) from exc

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
