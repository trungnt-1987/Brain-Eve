# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from eve.core.errors import ConfigurationError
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
    ToolSpec,
)
from eve.providers.gemini import GeminiProvider
from eve.providers.http import check_base_url
from eve.providers.ollama import OllamaProvider, _ram_gb, recommend_hardware
from eve.providers.openai_compat import OllamaCloudProvider, OpenAIProvider, OpenRouterProvider

TOOL = ToolSpec("lookup", "Look up a word", {"type": "object", "properties": {}})
HISTORY = [
    Message(Role.USER, "hi"),
    Message(Role.ASSISTANT, "", tool_calls=(ToolCall("c1", "lookup", {"w": "a"}),)),
    Message(Role.TOOL, "result", tool_call_id="c1"),
]
REQ = ProviderRequest(messages=HISTORY, system="sys", tools=[TOOL], max_tokens=100)

Captured = dict[str, Any]


def transport(body: str, captured: Captured, status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["json"] = json.loads(request.content) if request.content else None
        return httpx.Response(status, text=body)

    return httpx.MockTransport(handler)


def sse(*objects: object) -> str:
    return "".join(f"data: {json.dumps(o)}\n\n" for o in objects) + "data: [DONE]\n\n"


async def _collect(provider: Provider, request: ProviderRequest = REQ) -> list[ProviderEvent]:
    return [e async for e in provider.run(request)]


def run(provider: Provider, request: ProviderRequest = REQ) -> list[ProviderEvent]:
    return asyncio.run(_collect(provider, request))


def texts(events: list[ProviderEvent]) -> str:
    return "".join(e.text for e in events if isinstance(e, TextDelta))


Factory = Callable[[httpx.MockTransport], Provider]


def openai(t: httpx.MockTransport) -> Provider:
    return OpenAIProvider(
        api_key="k-1", default_model="gpt-x", context_window=1000, timeout=5, transport=t
    )


def test_openai_stream_text_tools_usage() -> None:
    captured: Captured = {}
    body = sse(
        {"choices": [{"delta": {"content": "Xin "}}]},
        {"choices": [{"delta": {"content": "chào"}}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "t1",
                                "function": {"name": "lookup", "arguments": '{"w"'},
                            }
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": ': "b"}'}}]}}
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
    )
    events = run(openai(transport(body, captured)))
    assert texts(events) == "Xin chào"
    assert ToolCallEvent(ToolCall("t1", "lookup", {"w": "b"})) in events
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "tool_use"
    assert (done.usage.input_tokens, done.usage.output_tokens) == (7, 3)
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer k-1"
    sent = captured["json"]
    assert sent["model"] == "gpt-x"
    assert sent["messages"][0] == {"role": "system", "content": "sys"}
    assert sent["messages"][2]["tool_calls"][0]["function"]["name"] == "lookup"
    assert sent["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "result"}
    assert sent["tools"][0]["function"]["name"] == "lookup"


def test_openrouter_base_and_title() -> None:
    captured: Captured = {}
    provider = OpenRouterProvider(
        api_key="k",
        default_model="openrouter/auto",
        context_window=1000,
        timeout=5,
        transport=transport(
            sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}), captured
        ),
    )
    events = run(provider, ProviderRequest(messages=[Message(Role.USER, "hi")]))
    assert texts(events) == "ok"
    assert captured["url"].startswith("https://openrouter.ai/api/v1/")
    assert captured["headers"]["x-title"] == "Eve"
    done = events[-1]
    assert isinstance(done, Done)
    assert done.usage.estimated


@pytest.mark.parametrize(
    ("status", "phrase"), [(401, "rejected"), (429, "rate limit"), (500, "HTTP 500")]
)
def test_http_errors_are_safe(status: int, phrase: str) -> None:
    leaked = "sk-" + "z" * 24  # built at runtime so secret scanners do not flag the test
    provider = openai(transport(json.dumps({"error": leaked}), {}, status))
    with pytest.raises(ProviderError, match=phrase) as info:
        run(provider)
    assert "sk-" not in info.value.message


def test_gemini_stream() -> None:
    captured: Captured = {}
    body = (
        "data: "
        + json.dumps({"candidates": [{"content": {"parts": [{"text": "Một "}]}}]})
        + "\n\n"
        + "data: "
        + json.dumps(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "hai"},
                                {"functionCall": {"name": "lookup", "args": {"w": 1}}},
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2},
            }
        )
        + "\n\n"
    )
    provider = GeminiProvider(
        api_key="g-key",
        default_model="gemini-x",
        context_window=1000,
        timeout=5,
        transport=transport(body, captured),
    )
    events = run(provider)
    assert texts(events) == "Một hai"
    assert any(isinstance(e, ToolCallEvent) and e.call.name == "lookup" for e in events)
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "tool_use"
    assert done.usage.input_tokens == 5
    assert "models/gemini-x:streamGenerateContent" in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == "g-key"
    sent = captured["json"]
    assert sent["systemInstruction"]["parts"][0]["text"] == "sys"
    roles = [c["role"] for c in sent["contents"]]
    assert roles == ["user", "model", "user"]
    assert sent["contents"][2]["parts"][0]["functionResponse"]["name"] == "lookup"
    assert sent["tools"][0]["functionDeclarations"][0]["name"] == "lookup"


def ollama(t: httpx.MockTransport) -> OllamaProvider:
    return OllamaProvider(
        base_url="http://192.168.1.20:11434",
        default_model="qwen3:4b",
        context_window=8192,
        timeout=5,
        transport=t,
    )


def test_ollama_stream() -> None:
    captured: Captured = {}
    lines = [
        {"message": {"content": "Chào"}},
        {
            "message": {
                "content": "",
                "tool_calls": [{"function": {"name": "lookup", "arguments": {"w": "x"}}}],
            }
        },
        {"done": True, "done_reason": "length", "prompt_eval_count": 9, "eval_count": 4},
    ]
    body = "\n".join(json.dumps(line) for line in lines) + "\n"
    events = run(ollama(transport(body, captured)))
    assert texts(events) == "Chào"
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "tool_use"
    assert (done.usage.input_tokens, done.usage.output_tokens) == (9, 4)
    assert captured["url"] == "http://192.168.1.20:11434/api/chat"
    sent = captured["json"]
    assert sent["options"]["num_ctx"] == 8192
    assert sent["messages"][2]["tool_calls"][0]["function"]["name"] == "lookup"


def test_ollama_reports_error() -> None:
    with pytest.raises(ProviderError, match="Ollama"):
        run(ollama(transport(json.dumps({"error": "model not found"}) + "\n", {})))


def test_ollama_list_models() -> None:
    body = json.dumps({"models": [{"name": "qwen3:4b"}, {"name": "gemma3:4b"}, {}]})
    names = [m["id"] for m in asyncio.run(ollama(transport(body, {})).list_models())]
    assert names == ["gemma3:4b", "qwen3:4b"]


def test_check_base_url() -> None:
    assert check_base_url("http://10.0.0.5:11434/", allow_http=True) == "http://10.0.0.5:11434"
    with pytest.raises(ConfigurationError):
        check_base_url("http://x", allow_http=False)
    with pytest.raises(ConfigurationError):
        check_base_url("file:///etc/passwd", allow_http=True)
    with pytest.raises(ConfigurationError):
        check_base_url("http://user:pw@host", allow_http=True)


def test_recommend_hardware_tiers() -> None:
    cpu_only = recommend_hardware(ram_gb=12, cpu_count=4)
    assert cpu_only.tier.tier == "minimum"
    assert any("VMware" in w for w in cpu_only.warnings)
    assert recommend_hardware(gpu_vram_gb=12, ram_gb=32, cpu_count=8).tier.tier == "recommended"
    assert recommend_hardware(gpu_vram_gb=24, ram_gb=64, cpu_count=16).tier.tier == "high"
    assert recommend_hardware(ram_gb=64, cpu_count=10, unified_memory=True).tier.tier == "high"
    small = recommend_hardware(ram_gb=4, cpu_count=2)
    assert len(small.warnings) == 3


@pytest.mark.skipif(os.name != "posix", reason="/proc")
def test_ram_reader(tmp_path: Path) -> None:
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       12582912 kB\n")
    assert _ram_gb(meminfo) == 12.0
    assert _ram_gb(tmp_path / "missing") is None
    meminfo.write_text("Other: 1\n")
    assert _ram_gb(meminfo) is None


# -- Ollama Cloud and Muse (v0.1.18) -----------------------------------------------------------


def _cloud(t: httpx.MockTransport) -> OllamaCloudProvider:
    return OllamaCloudProvider(
        api_key="k-cloud", default_model="gpt-oss:120b", context_window=1000, timeout=5, transport=t
    )


def test_ollama_cloud_chats_on_ollama_com_with_the_key() -> None:
    captured: Captured = {}
    body = sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]})
    events = run(
        _cloud(transport(body, captured)), ProviderRequest(messages=[Message(Role.USER, "hi")])
    )
    assert texts(events) == "ok"
    assert captured["url"] == "https://ollama.com/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer k-cloud"
    assert "max_tokens" in captured["json"]


def test_ollama_cloud_lists_v1_models_then_falls_back_to_api_tags() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(
            200, json={"models": [{"name": "gpt-oss:120b-cloud"}, {"name": "nomic-embed-text"}]}
        )

    names = [m["id"] for m in asyncio.run(_cloud(httpx.MockTransport(handler)).list_models())]
    assert names == ["gpt-oss:120b-cloud"]  # the embedding model is not for chat
    assert seen == ["https://ollama.com/v1/models", "https://ollama.com/api/tags"]


def test_ollama_cloud_prefers_the_v1_list_when_it_has_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": "qwen3-coder:480b-cloud"}]})

    names = [m["id"] for m in asyncio.run(_cloud(httpx.MockTransport(handler)).list_models())]
    assert names == ["qwen3-coder:480b-cloud"]


def test_muse_uses_the_official_api_address() -> None:
    from eve.providers.openai_compat import MuseProvider

    captured: Captured = {}
    body = sse({"choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}]})
    provider = MuseProvider(
        api_key="k-m",
        default_model="muse-spark-1.3",
        context_window=1000,
        timeout=5,
        transport=transport(body, captured),
    )
    assert texts(run(provider, ProviderRequest(messages=[Message(Role.USER, "hi")]))) == "hi"
    assert captured["url"] == "https://api.meta.ai/v1/chat/completions"
    assert captured["json"]["model"] == "muse-spark-1.3"
