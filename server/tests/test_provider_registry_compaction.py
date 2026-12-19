# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import asyncio

import pytest

from eve.core.config import Settings
from eve.core.errors import ConfigurationError, NotFoundError
from eve.providers import compaction
from eve.providers.anthropic_api import AnthropicProvider
from eve.providers.base import Message, ProviderUnavailableError, Role
from eve.providers.claude_code import ClaudeCodeProvider
from eve.providers.gemini import GeminiProvider
from eve.providers.ollama import OllamaProvider
from eve.providers.openai_compat import OpenAIProvider, OpenRouterProvider
from eve.providers.registry import (
    ANTHROPIC_KEY,
    CLAUDE_CODE_TOKEN,
    GEMINI_KEY,
    OPENAI_KEY,
    OPENROUTER_KEY,
    ProviderRegistry,
)
from eve.state import AppState
from tests.fakes import FakeProvider


def test_nothing_configured(state: AppState) -> None:
    registry = state.chat.registry
    infos = {i.id: i for i in registry.available()}
    assert list(infos) == [
        "claude_code",
        "chatgpt",
        "anthropic",
        "openai",
        "openrouter",
        "gemini",
        "groq",
        "deepseek",
        "ollama_cloud",
        "muse",
        "ollama",
        "openai_compat",
        "anthropic_compat",
    ]
    assert not any(i.configured for i in infos.values())
    assert infos["ollama"].offline
    assert infos["claude_code"].supports_tools  # Eve's tools through MCP (v0.0.3 B2)
    assert infos["chatgpt"].supports_tools  # through Codex and the MCP Hub (5C)
    with pytest.raises(ProviderUnavailableError):
        registry.get("anthropic")
    with pytest.raises(NotFoundError):
        registry.get("nope")


def test_builds_each_provider(state: AppState) -> None:
    for name in (ANTHROPIC_KEY, OPENAI_KEY, OPENROUTER_KEY, GEMINI_KEY):
        state.secrets.set(name, "value-123")
    registry = state.chat.registry
    assert isinstance(registry.get(), AnthropicProvider)
    assert isinstance(registry.get("openai"), OpenAIProvider)
    assert isinstance(registry.get("openrouter"), OpenRouterProvider)
    assert isinstance(registry.get("gemini"), GeminiProvider)
    # Claude Code no longer borrows the Anthropic key: it needs its own sign-in (EVE-100).
    with pytest.raises(ProviderUnavailableError):
        registry.get("claude_code")
    state.secrets.set(CLAUDE_CODE_TOKEN, "oauth-1")
    code = registry.get("claude_code")
    assert isinstance(code, ClaudeCodeProvider)
    assert code._env == {"CLAUDE_CODE_OAUTH_TOKEN": "oauth-1"}
    assert {i.id for i in registry.available() if i.configured} >= {"anthropic", "gemini"}


def test_ollama_from_settings(state: AppState) -> None:
    settings = Settings(
        env="test", ollama_base_url="http://192.168.1.20:11434/", ollama_model="qwen3:8b"
    )
    registry = ProviderRegistry(settings, state.secrets)
    provider = registry.get("ollama")
    assert isinstance(provider, OllamaProvider)
    assert provider.base_url == "http://192.168.1.20:11434"
    assert provider.default_model == "qwen3:8b"
    bad = ProviderRegistry(Settings(env="test", ollama_base_url="ftp://x"), state.secrets)
    with pytest.raises(ConfigurationError):
        bad.get("ollama")


def test_override_adds_custom_provider(state: AppState) -> None:
    registry = state.chat.registry
    registry.override("fake", FakeProvider)
    assert registry.get("fake").id == "fake"
    assert registry.available()[-1].id == "fake"


# -- compaction ------------------------------------------------------------------------------


def turns(n: int, size: int = 300) -> list[Message]:
    return [
        Message(Role.USER if i % 2 == 0 else Role.ASSISTANT, f"{i} " + "x" * size) for i in range(n)
    ]


def test_budget() -> None:
    budget = compaction.make_budget(8192, 2048, 100_000, 0.75)
    assert budget.limit == 6144
    assert budget.trigger == 4608
    assert compaction.make_budget(1_000_000, 8192, 100_000, 0.75).limit == 100_000


def test_needs_and_split() -> None:
    budget = compaction.Budget(limit=2000, ratio=0.75)
    small = turns(2)
    assert not compaction.needs_compaction(small, "sys", None, budget)
    big = turns(40)
    assert compaction.needs_compaction(big, "sys", None, budget)
    split = compaction.split_recent(big, budget)
    assert 0 < split < len(big)
    assert big[split].role is Role.USER


def test_split_keeps_tool_pairs() -> None:
    msgs = [
        *turns(10),
        Message(Role.ASSISTANT, "call"),
        Message(Role.TOOL, "r" * 900, tool_call_id="1"),
        Message(Role.USER, "u" * 900),
    ]
    split = compaction.split_recent(msgs, compaction.Budget(limit=1000, ratio=0.75))
    assert msgs[split].role is not Role.TOOL


def test_summarize_with_provider_and_fallback() -> None:
    provider = FakeProvider(chunks=["- tóm tắt"])
    summary = asyncio.run(compaction.summarize(provider, "old", turns(4)))
    assert summary == "- tóm tắt"
    prompt = provider.requests[0].messages[0].content
    assert "<previous_summary>" in prompt
    assert provider.requests[0].system == compaction.SUMMARY_SYSTEM

    failing = FakeProvider(chunks=[], fail=True)
    fallback = asyncio.run(compaction.summarize(failing, None, turns(2, size=500)))
    assert fallback.startswith("- user: 0")
    assert "…" in fallback

    empty = FakeProvider(chunks=["  "])
    assert asyncio.run(compaction.summarize(empty, None, turns(1))).startswith("- user")
    assert "earlier_conversation_summary" in compaction.summary_preamble("s")
