# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Build one provider from a card, a credential and an address (EVE-100).

Providers are built per call, so a key changed on the Models page takes effect at once.
Building is cheap; HTTP clients live for one call only.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from eve.core.config import Settings
from eve.core.errors import NotFoundError
from eve.providers import catalog
from eve.providers.base import Provider, ProviderUnavailableError
from eve.providers.http import check_base_url

if TYPE_CHECKING:
    from eve.providers.chatgpt_auth import TokenStore
    from eve.providers.codex_run import CodexConfig


def context_window(settings: Settings, provider_id: str) -> int:
    """Context window of a card (Ollama's is a setting)."""
    if provider_id == "ollama":
        return settings.ollama_context_tokens
    spec = catalog.card(provider_id)
    return spec.context_window if spec else 0


def codex_config(settings: Settings) -> CodexConfig:
    """Codex for the ChatGPT card (v0.0.3 Đợt 5, 5C)."""
    from eve.providers.codex_run import CodexConfig

    return CodexConfig(
        binary=settings.codex_bin,
        root=settings.data_dir / "codex",
        transport=settings.codex_transport,
        idle_seconds=settings.codex_idle_seconds,
        pool_mb=settings.codex_pool_mb,
        enabled=settings.codex_mode == "on",
    )


def build_provider(
    settings: Settings,
    provider_id: str,
    *,
    credential: str | None,
    endpoint: str | None,
    workspace: Path,
    model: str | None = None,
    token_store: TokenStore | None = None,
    session_dir: Path | None = None,
) -> Provider:
    """A ready provider. ``credential`` is the key or plan token (None for keyless cards);
    ``endpoint`` the address of Ollama or a gateway. ``token_store`` is where a ChatGPT
    sign-in saves its refreshed tokens (None while a sign-in is only being tested).
    ``session_dir``: the claude.ai session of a Claude Code account (M12 D2-17), used before
    its token."""
    spec = catalog.card(provider_id)
    if spec is None:
        raise NotFoundError(f"unknown provider {provider_id!r}")
    default = model or catalog.default_model(settings, provider_id)
    context = context_window(settings, provider_id)
    timeout = settings.models_timeout_seconds
    if spec.endpoint and not endpoint:
        raise ProviderUnavailableError(f"{spec.label} has no address yet")
    if not spec.endpoint and not credential and session_dir is None:
        raise ProviderUnavailableError(f"{spec.label} is not connected")
    key = credential or ""
    if provider_id in {"anthropic", "anthropic_compat"}:
        from eve.providers.anthropic_api import AnthropicCompatProvider, AnthropicProvider

        if provider_id == "anthropic":
            return AnthropicProvider(
                api_key=key,
                default_model=default,
                context_window=context,
                timeout=timeout,
                use_fallbacks=settings.anthropic_fallbacks,
            )
        if not key:
            raise ProviderUnavailableError(f"{spec.label} needs a key")
        return AnthropicCompatProvider(
            api_key=key,
            default_model=default,
            context_window=context,
            timeout=timeout,
            base_url=check_base_url(str(endpoint), allow_http=True),
        )
    if provider_id == "claude_code":
        from eve.providers.claude_code import ClaudeCodeProvider

        return ClaudeCodeProvider(
            credential_env={"CLAUDE_CODE_OAUTH_TOKEN": key},
            workspace=workspace,
            session_dir=session_dir,
            default_model=default,
            context_window=context,
            timeout=timeout,
        )
    if provider_id == "chatgpt":
        from eve.providers.chatgpt import ChatGPTProvider
        from eve.providers.chatgpt_auth import ChatGPTTokens

        try:
            tokens = ChatGPTTokens.loads(key)
        except ValueError as exc:
            raise ProviderUnavailableError(
                "the ChatGPT sign-in is broken: sign in again on the Models page"
            ) from exc
        return ChatGPTProvider(
            tokens=tokens,
            store=token_store,
            client_version=settings.chatgpt_client_version,
            default_model=default,
            context_window=context,
            timeout=timeout,
            codex=codex_config(settings),
        )
    if provider_id == "gemini":
        from eve.providers.gemini import GeminiProvider

        return GeminiProvider(
            api_key=key, default_model=default, context_window=context, timeout=timeout
        )
    if provider_id == "ollama":
        from eve.providers.ollama import OllamaProvider

        return OllamaProvider(
            base_url=check_base_url(str(endpoint), allow_http=True),
            default_model=default,
            context_window=context,
            timeout=timeout,
        )
    from eve.providers import openai_compat

    classes: dict[str, type[openai_compat.OpenAICompatibleProvider]] = {
        "openai": openai_compat.OpenAIProvider,
        "openrouter": openai_compat.OpenRouterProvider,
        "groq": openai_compat.GroqProvider,
        "deepseek": openai_compat.DeepSeekProvider,
        "ollama_cloud": openai_compat.OllamaCloudProvider,
        "muse": openai_compat.MuseProvider,
        "openai_compat": openai_compat.OpenAICompatProvider,
    }
    return classes[provider_id](
        api_key=key,
        default_model=default,
        context_window=context,
        timeout=timeout,
        base_url=check_base_url(str(endpoint), allow_http=True) if spec.endpoint else None,
    )
