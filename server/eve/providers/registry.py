# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Provider registry: which providers exist, which are configured, and building one on demand.

Providers are built per request so that a key changed with ``eve secret set`` takes effect
without a restart. Building is cheap; HTTP clients live only for one call.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from eve.core.config import Settings
from eve.core.errors import NotFoundError
from eve.providers.base import Provider, ProviderInfo, ProviderUnavailableError
from eve.providers.http import check_base_url
from eve.security.secrets import SecretStore

ANTHROPIC_KEY = "models.anthropic.api_key"
# A secret *name* in the store, not a credential value.
CLAUDE_CODE_TOKEN = "models.claude_code.oauth_token"  # noqa: S105  # nosec B105
OPENAI_KEY = "models.openai.api_key"
OPENROUTER_KEY = "models.openrouter.api_key"
GEMINI_KEY = "models.gemini.api_key"

PROVIDER_SECRETS = (ANTHROPIC_KEY, CLAUDE_CODE_TOKEN, OPENAI_KEY, OPENROUTER_KEY, GEMINI_KEY)


@dataclass(frozen=True)
class _Spec:
    label: str
    secret: str | None
    context_window: int
    supports_tools: bool = True
    offline: bool = False
    note: str | None = None
    #: Takes a thinking level from the Effort slider (Claude providers for now).
    effort: bool = False


SPECS: dict[str, _Spec] = {
    "anthropic": _Spec(
        "Anthropic API",
        ANTHROPIC_KEY,
        1_000_000,
        note=f"eve secret set {ANTHROPIC_KEY}",
        effort=True,
    ),
    "claude_code": _Spec(
        "Claude Code",
        CLAUDE_CODE_TOKEN,
        1_000_000,
        supports_tools=False,
        note=f"eve secret set {CLAUDE_CODE_TOKEN} (or the Anthropic API key)",
        effort=True,
    ),
    "openai": _Spec("OpenAI", OPENAI_KEY, 128_000, note=f"eve secret set {OPENAI_KEY}"),
    "openrouter": _Spec(
        "OpenRouter", OPENROUTER_KEY, 128_000, note=f"eve secret set {OPENROUTER_KEY}"
    ),
    "gemini": _Spec("Google Gemini", GEMINI_KEY, 1_000_000, note=f"eve secret set {GEMINI_KEY}"),
    "ollama": _Spec("Ollama (offline)", None, 0, offline=True, note="set EVE_OLLAMA_BASE_URL"),
}


class ProviderRegistry:
    """Look up and build providers from settings and the secret store."""

    def __init__(
        self, settings: Settings, secrets: SecretStore, *, workspace: Path | None = None
    ) -> None:
        self._settings = settings
        self._secrets = secrets
        #: Working folder of the Claude Code provider; one per Brain (ADR 0012).
        self.workspace = workspace or settings.data_dir / "provider-workspace"
        self._overrides: dict[str, Callable[[], Provider]] = {}

    def available(self) -> list[ProviderInfo]:
        """All providers in a stable order, with a ``configured`` flag. Never reveals keys."""
        names = set(self._secrets.names())
        out: list[ProviderInfo] = []
        for provider_id, spec in SPECS.items():
            if provider_id in self._overrides:
                out.append(self._overrides[provider_id]().info())
                continue
            out.append(
                ProviderInfo(
                    id=provider_id,
                    label=spec.label,
                    default_model=self.default_model(provider_id),
                    context_window=self._context(provider_id),
                    supports_tools=spec.supports_tools,
                    offline=spec.offline,
                    configured=self._configured(provider_id, names),
                    note=spec.note,
                    models=self.models(provider_id),
                    effort=spec.effort,
                )
            )
        out.extend(f().info() for k, f in self._overrides.items() if k not in SPECS)
        return out

    def get(self, provider_id: str | None = None) -> Provider:
        """Build a provider ready to run, or raise if unknown or not configured."""
        provider_id = provider_id or self._settings.models_default
        if provider_id in self._overrides:
            return self._overrides[provider_id]()
        spec = SPECS.get(provider_id)
        if spec is None:
            raise NotFoundError(f"unknown provider {provider_id!r}")
        names = set(self._secrets.names())
        if not self._configured(provider_id, names):
            raise ProviderUnavailableError(f"{spec.label} is not configured", hint=spec.note)
        return self._build(provider_id, names)

    def override(self, provider_id: str, factory: Callable[[], Provider]) -> None:
        """Register a custom provider factory (tests now, plugins in M6)."""
        self._overrides[provider_id] = factory

    def default_model(self, provider_id: str) -> str:
        """Configured default model of a provider."""
        s = self._settings
        return {
            "anthropic": s.anthropic_model,
            "claude_code": s.claude_code_model,
            "openai": s.openai_model,
            "openrouter": s.openrouter_model,
            "gemini": s.gemini_model,
            "ollama": s.ollama_model,
        }[provider_id]

    def models(self, provider_id: str) -> tuple[str, ...]:
        """Models offered for ``provider_id``, fastest first; the default is always included."""
        s = self._settings
        listed = {
            "anthropic": s.anthropic_models,
            "claude_code": s.claude_code_models,
            "openai": s.openai_models,
            "openrouter": s.openrouter_models,
            "gemini": s.gemini_models,
            "ollama": s.ollama_models,
        }[provider_id]
        default = self.default_model(provider_id)
        out = list(dict.fromkeys(listed))
        if default not in out:
            out.append(default)
        return tuple(out)

    def _context(self, provider_id: str) -> int:
        if provider_id == "ollama":
            return self._settings.ollama_context_tokens
        return SPECS[provider_id].context_window

    def _configured(self, provider_id: str, names: set[str]) -> bool:
        if provider_id == "ollama":
            return bool(self._settings.ollama_base_url)
        if provider_id == "claude_code":
            return CLAUDE_CODE_TOKEN in names or ANTHROPIC_KEY in names
        return SPECS[provider_id].secret in names

    def _build(self, provider_id: str, names: set[str]) -> Provider:
        s = self._settings
        model = self.default_model(provider_id)
        context = self._context(provider_id)
        timeout = s.models_timeout_seconds
        if provider_id == "anthropic":
            from eve.providers.anthropic_api import AnthropicProvider

            return AnthropicProvider(
                api_key=self._secrets.get(ANTHROPIC_KEY),
                default_model=model,
                context_window=context,
                timeout=timeout,
                use_fallbacks=s.anthropic_fallbacks,
            )
        if provider_id == "claude_code":
            from eve.providers.claude_code import ClaudeCodeProvider

            env = (
                {"CLAUDE_CODE_OAUTH_TOKEN": self._secrets.get(CLAUDE_CODE_TOKEN)}
                if CLAUDE_CODE_TOKEN in names
                else {"ANTHROPIC_API_KEY": self._secrets.get(ANTHROPIC_KEY)}
            )
            return ClaudeCodeProvider(
                credential_env=env,
                workspace=self.workspace,
                default_model=model,
                context_window=context,
                timeout=timeout,
            )
        if provider_id in {"openai", "openrouter"}:
            from eve.providers.openai_compat import OpenAIProvider, OpenRouterProvider

            cls = OpenAIProvider if provider_id == "openai" else OpenRouterProvider
            return cls(
                api_key=self._secrets.get(str(SPECS[provider_id].secret)),
                default_model=model,
                context_window=context,
                timeout=timeout,
            )
        if provider_id == "gemini":
            from eve.providers.gemini import GeminiProvider

            return GeminiProvider(
                api_key=self._secrets.get(GEMINI_KEY),
                default_model=model,
                context_window=context,
                timeout=timeout,
            )
        from eve.providers.ollama import OllamaProvider

        return OllamaProvider(
            base_url=check_base_url(str(s.ollama_base_url), allow_http=True),
            default_model=model,
            context_window=context,
            timeout=timeout,
        )
