# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""OpenAI and OpenRouter providers (EVE-020). Both speak the Chat Completions streaming format."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Sequence
from typing import Any

import httpx

from eve.providers.base import (
    Done,
    Message,
    Provider,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
    UsageEvent,
    parse_arguments,
)
from eve.providers.http import make_client, raise_for_status, sse_json


def to_openai_messages(messages: Sequence[Message], system: str | None) -> list[dict[str, Any]]:
    """Convert neutral messages to the Chat Completions shape."""
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})
    for message in messages:
        if message.role is Role.TOOL:
            out.append(
                {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
            )
            continue
        item: dict[str, Any] = {"role": message.role.value, "content": message.content}
        if message.tool_calls:
            item["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                }
                for call in message.tool_calls
            ]
        out.append(item)
    return out


class OpenAICompatibleProvider(Provider):
    """Chat Completions over SSE. Subclasses set the id, label, base URL and extra headers."""

    base_url = "https://api.openai.com/v1"

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        context_window: int,
        timeout: float,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self._api_key = api_key
        self._transport = transport
        if base_url:
            self.base_url = base_url

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    def _body(self, request: ProviderRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": to_openai_messages(request.messages, request.system),
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_completion_tokens": request.max_tokens,
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in request.tools
            ]
        return body

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        pending: dict[int, dict[str, str]] = {}
        finish = "end_turn"
        usage: Usage | None = None
        async with (
            make_client(self.timeout, self._transport) as client,
            client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=self._body(request),
                headers=self._headers(),
            ) as response,
        ):
            await raise_for_status(response, self.id)
            async for chunk in sse_json(response):
                if chunk.get("usage"):
                    raw = chunk["usage"]
                    usage = Usage(
                        input_tokens=int(raw.get("prompt_tokens") or 0),
                        output_tokens=int(raw.get("completion_tokens") or 0),
                    )
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        yield TextDelta(delta["content"])
                    for part in delta.get("tool_calls") or []:
                        slot = pending.setdefault(
                            int(part.get("index", 0)), {"id": "", "name": "", "arguments": ""}
                        )
                        function = part.get("function") or {}
                        slot["id"] = part.get("id") or slot["id"]
                        slot["name"] = function.get("name") or slot["name"]
                        slot["arguments"] += function.get("arguments") or ""
                    if choice.get("finish_reason"):
                        finish = _finish(choice["finish_reason"])
        for index in sorted(pending):
            slot = pending[index]
            yield ToolCallEvent(
                ToolCall(
                    id=slot["id"] or f"call_{index}",
                    name=slot["name"],
                    arguments=parse_arguments(slot["arguments"]),
                )
            )
        if usage:
            yield UsageEvent(usage)
        yield Done(stop_reason=finish, usage=usage or Usage(), model=str(request.model))


def _finish(reason: str) -> str:
    return {"stop": "end_turn", "length": "max_tokens", "tool_calls": "tool_use"}.get(
        reason, reason
    )


class OpenAIProvider(OpenAICompatibleProvider):
    """OpenAI API."""

    id = "openai"
    label = "OpenAI"


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter: one key, many models."""

    id = "openrouter"
    label = "OpenRouter"
    base_url = "https://openrouter.ai/api/v1"

    def _headers(self) -> dict[str, str]:
        return {**super()._headers(), "X-Title": "Eve One"}
