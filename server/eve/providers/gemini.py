# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Google Gemini provider (EVE-020) over the ``streamGenerateContent`` SSE endpoint."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import quote

import httpx

from eve.providers.base import (
    Done,
    Provider,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
    UsageEvent,
)
from eve.providers.effort import gemini_thinking
from eve.providers.http import make_client, raise_for_status, sse_json
from eve.providers.openai_compat import chat_model

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"


def to_gemini_contents(request: ProviderRequest) -> list[dict[str, Any]]:
    """Gemini uses roles ``user``/``model`` and ``parts``."""
    contents: list[dict[str, Any]] = []
    names = {call.id: call.name for m in request.messages for call in m.tool_calls}
    for message in request.messages:
        if message.role is Role.TOOL:
            name = message.name or names.get(message.tool_call_id or "", "tool")
            part: dict[str, Any] = {
                "functionResponse": {"name": name, "response": {"content": message.content}}
            }
            contents.append({"role": "user", "parts": [part]})
            continue
        parts: list[dict[str, Any]] = []
        if message.role is Role.USER:
            parts.extend(
                {"inlineData": {"mimeType": i.mime, "data": i.data}} for i in message.images
            )
        if message.content:
            parts.append({"text": message.content})
        for call in message.tool_calls:
            parts.append({"functionCall": {"name": call.name, "args": call.arguments}})
        role = "model" if message.role is Role.ASSISTANT else "user"
        contents.append({"role": role, "parts": parts or [{"text": ""}]})
    return contents


class GeminiProvider(Provider):
    """Gemini API with an API key from Google AI Studio."""

    id = "gemini"
    label = "Google Gemini"
    supports_effort = True
    supports_images = True

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        context_window: int,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self._api_key = api_key
        self._transport = transport

    def _body(self, request: ProviderRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "contents": to_gemini_contents(request),
            "generationConfig": {"maxOutputTokens": request.max_tokens},
        }
        thinking = gemini_thinking(request.model, request.effort)
        if thinking is not None:
            body["generationConfig"]["thinkingConfig"] = thinking
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        if request.tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": t.name, "description": t.description, "parameters": t.parameters}
                        for t in request.tools
                    ]
                }
            ]
        return body

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        model = quote(str(request.model), safe="-._")
        url = f"{GEMINI_URL}/models/{model}:streamGenerateContent?alt=sse"
        usage: Usage | None = None
        finish = "end_turn"
        calls = 0
        async with (
            make_client(self.timeout, self._transport) as client,
            client.stream(
                "POST", url, json=self._body(request), headers={"x-goog-api-key": self._api_key}
            ) as response,
        ):
            await raise_for_status(response, self.id)
            async for chunk in sse_json(response):
                meta = chunk.get("usageMetadata")
                if meta:
                    usage = Usage(
                        input_tokens=int(meta.get("promptTokenCount") or 0),
                        output_tokens=int(meta.get("candidatesTokenCount") or 0),
                    )
                for candidate in chunk.get("candidates") or []:
                    for part in (candidate.get("content") or {}).get("parts") or []:
                        if part.get("text"):
                            yield TextDelta(part["text"])
                        if part.get("functionCall"):
                            call = part["functionCall"]
                            calls += 1
                            yield ToolCallEvent(
                                ToolCall(
                                    id=f"gemini_{calls}",
                                    name=str(call.get("name", "")),
                                    arguments=dict(call.get("args") or {}),
                                )
                            )
                    reason = candidate.get("finishReason")
                    if reason:
                        finish = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens"}.get(
                            reason, reason.lower()
                        )
        if calls:
            finish = "tool_use"
        if usage:
            yield UsageEvent(usage)
        yield Done(stop_reason=finish, usage=usage or Usage(), model=str(request.model))

    async def list_models(self) -> list[dict[str, str]]:
        """Models of this key that can chat (``generateContent``), with Google's description."""
        async with make_client(min(self.timeout, 20.0), self._transport) as client:
            response = await client.get(
                f"{GEMINI_URL}/models",
                params={"pageSize": 1000},
                headers={"x-goog-api-key": self._api_key},
            )
            await raise_for_status(response, self.id)
            data = response.json()
        out: list[dict[str, str]] = []
        for row in data.get("models") or []:
            name = str(row.get("name") or "").removeprefix("models/")
            methods = row.get("supportedGenerationMethods") or []
            if not name or "generateContent" not in methods or not chat_model(name):
                continue
            text = str(row.get("description") or row.get("displayName") or "")
            out.append({"id": name, "description": " ".join(text.split())[:200]})
        return out
