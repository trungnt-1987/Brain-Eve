# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Providers that speak the Chat Completions streaming format (EVE-020, EVE-100).

OpenAI, OpenRouter, Groq, DeepSeek and any gateway the owner points at ("OpenAI Compatible").
They differ in the base URL, the thinking setting and a few body fields.

DeepSeek thinks unless told not to, and in thinking mode it wants the reasoning of an
assistant message that called tools sent back with it inside the same turn. Eve keeps that
reasoning only for the turn (never stored, never shown). A 400 about thinking itself is
retried once with thinking off, as ma_nguon-mau does.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Sequence
from typing import Any

import httpx

from eve.providers.base import (
    Done,
    Message,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    ReasoningEvent,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
    UsageEvent,
    parse_arguments,
)
from eve.providers.effort import (
    DEEPSEEK_THINKING_OFF,
    deepseek_thinking,
    groq_effort,
    openai_effort,
    openrouter_effort,
)
from eve.providers.http import make_client, raise_for_status, sse_json

#: Model ids in a ``/models`` list that are not for chat.
_NOT_CHAT = (
    "embed",
    "tts",
    "whisper",
    "dall-e",
    "moderation",
    "image",
    "audio",
    "realtime",
    "transcribe",
    "davinci",
    "babbage",
    "search",
    "guard",
    "computer-use",
    "sora",
)


def chat_model(model_id: str) -> bool:
    """Whether a listed model looks like a chat model (no embeddings, speech or images)."""
    low = model_id.lower()
    return not any(word in low for word in _NOT_CHAT)


def to_openai_messages(
    messages: Sequence[Message], system: str | None, *, reasoning: bool = False
) -> list[dict[str, Any]]:
    """Convert neutral messages to the Chat Completions shape.

    ``reasoning`` sends an assistant tool-call message's reasoning back as
    ``reasoning_content`` (DeepSeek in thinking mode).
    """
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
        if message.images and message.role is Role.USER:
            item["content"] = [
                {"type": "text", "text": message.content},
                *({"type": "image_url", "image_url": {"url": i.data_url}} for i in message.images),
            ]
        if message.tool_calls:
            item["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                }
                for call in message.tool_calls
            ]
            if reasoning and message.reasoning:
                item["reasoning_content"] = message.reasoning
        out.append(item)
    return out


class OpenAICompatibleProvider(Provider):
    """Chat Completions over SSE. Subclasses set the id, label, base URL and extra fields."""

    base_url = "https://api.openai.com/v1"
    #: Name of the output limit field: OpenAI renamed it, most others kept ``max_tokens``.
    max_tokens_field = "max_completion_tokens"
    #: Send ``reasoning_content`` back on tool-call messages (DeepSeek).
    echo_reasoning = False
    #: Pictures go as ``image_url`` parts, as in ma_nguon-mau; a model without vision answers
    #: with its own error, which the chat shows.
    supports_images = True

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
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

    def _effort(self, request: ProviderRequest) -> dict[str, Any]:
        """Thinking fields for this request; none by default."""
        return {}

    def _body(
        self, request: ProviderRequest, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": to_openai_messages(
                request.messages, request.system, reasoning=self.echo_reasoning
            ),
            "stream": True,
            "stream_options": {"include_usage": True},
            self.max_tokens_field: request.max_tokens,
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
        body.update(self._effort(request) if extra is None else extra)
        return body

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        async for event in self._chat(request, None):
            yield event

    async def _chat(
        self, request: ProviderRequest, extra: dict[str, Any] | None
    ) -> AsyncGenerator[ProviderEvent, None]:
        pending: dict[int, dict[str, str]] = {}
        thinking: list[str] = []
        finish = "end_turn"
        usage: Usage | None = None
        async with (
            make_client(self.timeout, self._transport) as client,
            client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=self._body(request, extra),
                headers=self._headers(),
            ) as response,
        ):
            await raise_for_status(response, self.id)
            async for chunk in sse_json(response):
                if chunk.get("error"):
                    raise ProviderError(f"{self.label} reported an error", provider=self.id)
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
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                    if isinstance(reasoning, str) and reasoning:
                        thinking.append(reasoning)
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
        if thinking:
            yield ReasoningEvent("".join(thinking))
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

    async def list_models(self) -> list[dict[str, str]]:
        """Chat models the key may use: ``[{id, description}]`` from ``GET /models``."""
        async with make_client(min(self.timeout, 20.0), self._transport) as client:
            response = await client.get(f"{self.base_url}/models", headers=self._headers())
            await raise_for_status(response, self.id)
            data = response.json()
        rows = data.get("data") if isinstance(data, dict) else data
        out: list[dict[str, str]] = []
        for row in rows or []:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            model_id = str(row["id"])
            if self._listable(model_id, row):
                out.append({"id": model_id, "description": _describe(row)})
        return out

    def _listable(self, model_id: str, row: dict[str, Any]) -> bool:
        return chat_model(model_id)


def _describe(row: dict[str, Any]) -> str:
    text = str(row.get("description") or row.get("name") or "")
    return " ".join(text.split())[:200]


def _finish(reason: str) -> str:
    return {"stop": "end_turn", "length": "max_tokens", "tool_calls": "tool_use"}.get(
        reason, reason
    )


class OpenAIProvider(OpenAICompatibleProvider):
    """OpenAI API."""

    id = "openai"
    label = "OpenAI"
    supports_effort = True

    def _effort(self, request: ProviderRequest) -> dict[str, Any]:
        return openai_effort(request.model, request.effort)


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter: one key, many models."""

    id = "openrouter"
    label = "OpenRouter"
    base_url = "https://openrouter.ai/api/v1"
    supports_effort = True

    def _headers(self) -> dict[str, str]:
        return {**super()._headers(), "X-Title": "Eve"}

    def _effort(self, request: ProviderRequest) -> dict[str, Any]:
        return openrouter_effort(request.effort)

    def _listable(self, model_id: str, row: dict[str, Any]) -> bool:
        arch = row.get("architecture")
        if isinstance(arch, dict) and isinstance(arch.get("output_modalities"), list):
            return "text" in arch["output_modalities"]
        return chat_model(model_id)


class GroqProvider(OpenAICompatibleProvider):
    """Groq: fast open models behind an OpenAI-compatible API."""

    id = "groq"
    label = "Groq"
    base_url = "https://api.groq.com/openai/v1"
    supports_effort = True

    def _effort(self, request: ProviderRequest) -> dict[str, Any]:
        return groq_effort(request.model, request.effort)


class DeepSeekProvider(OpenAICompatibleProvider):
    """DeepSeek API (servers in China: the Models page asks the owner to acknowledge that)."""

    id = "deepseek"
    label = "DeepSeek"
    base_url = "https://api.deepseek.com"
    max_tokens_field = "max_tokens"
    echo_reasoning = True
    supports_effort = True

    def _effort(self, request: ProviderRequest) -> dict[str, Any]:
        return deepseek_thinking(request.effort)

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        extra = self._effort(request)
        produced = False
        try:
            async for event in self._chat(request, extra):
                produced = True
                yield event
        except ProviderError as exc:
            if produced or extra == DEEPSEEK_THINKING_OFF or not _about_thinking(exc):
                raise
            # Older turns hold no reasoning, or the request forced a tool: think no more.
            async for event in self._chat(request, dict(DEEPSEEK_THINKING_OFF)):
                yield event


def _about_thinking(exc: ProviderError) -> bool:
    if exc.details.get("status") != 400:
        return False
    low = exc.body.lower()
    return "reasoning_content" in low or "thinking" in low


class OllamaCloudProvider(OpenAICompatibleProvider):
    """Ollama Cloud: open models on Ollama's own servers, with a key from ollama.com (v0.1.18).

    Chat goes through the OpenAI-compatible ``/v1/chat/completions``. The model list asks
    ``/v1/models`` first and, when that gives nothing, Ollama's own ``/api/tags`` (ma_nguon-mau
    asks both, because Ollama's documents do not say which one is the main road for the Cloud).
    A model name carries its tag (``gpt-oss:120b-cloud``): that is what is sent back to chat.
    """

    id = "ollama_cloud"
    label = "Ollama Cloud"
    base_url = "https://ollama.com/v1"
    max_tokens_field = "max_tokens"

    async def list_models(self) -> list[dict[str, str]]:
        try:
            listed = await super().list_models()
        except (ProviderError, httpx.HTTPError, ValueError):
            listed = []
        if listed:
            return listed
        root = self.base_url.removesuffix("/v1")
        async with make_client(min(self.timeout, 20.0), self._transport) as client:
            response = await client.get(f"{root}/api/tags", headers=self._headers())
            await raise_for_status(response, self.id)
            data = response.json()
        rows = data.get("models") if isinstance(data, dict) else None
        out: list[dict[str, str]] = []
        for row in rows or []:
            name = str(row.get("name") or row.get("model") or "") if isinstance(row, dict) else ""
            if name and chat_model(name):
                out.append({"id": name, "description": ""})
        return out


class MuseProvider(OpenAICompatibleProvider):
    """Meta's Muse through its official API (key from dev.meta.ai), v0.1.18.

    Chat Completions on ``https://api.meta.ai/v1``; the list of models comes from ``/models``
    (the names change over time, so the built-in one is only the fallback).
    """

    id = "muse"
    label = "Muse"
    base_url = "https://api.meta.ai/v1"
    max_tokens_field = "max_tokens"


class OpenAICompatProvider(OpenAICompatibleProvider):
    """Any gateway that speaks Chat Completions (LiteLLM, vLLM, a key-rotating proxy...).

    The address is the owner's; the key may be empty.
    """

    id = "openai_compat"
    label = "OpenAI Compatible"
    max_tokens_field = "max_tokens"
