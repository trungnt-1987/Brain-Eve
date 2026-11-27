# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Engine registry: which engines exist, which are configured, and building one on demand.

Engines are built per request so that a key changed with ``eve secret set`` takes effect
without a restart. Building is cheap; HTTP clients live only for one call.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from eve.core.config import Settings
from eve.core.errors import NotFoundError
from eve.engines.base import Engine, EngineInfo, EngineUnavailableError
from eve.engines.http import check_base_url
from eve.security.secrets import SecretStore

ANTHROPIC_KEY = "engine.anthropic.api_key"
# A secret *name* in the store, not a credential value.
CLAUDE_CODE_TOKEN = "engine.claude_code.oauth_token"  # noqa: S105  # nosec B105
OPENAI_KEY = "engine.openai.api_key"
OPENROUTER_KEY = "engine.openrouter.api_key"
GEMINI_KEY = "engine.gemini.api_key"

ENGINE_SECRETS = (ANTHROPIC_KEY, CLAUDE_CODE_TOKEN, OPENAI_KEY, OPENROUTER_KEY, GEMINI_KEY)


@dataclass(frozen=True)
class _Spec:
    label: str
    secret: str | None
    context_window: int
    supports_tools: bool = True
    offline: bool = False
    note: str | None = None
    #: Takes a thinking level from the Effort slider (Claude engines for now).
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


class EngineRegistry:
    """Look up and build engines from settings and the secret store."""

    def __init__(
        self, settings: Settings, secrets: SecretStore, *, workspace: Path | None = None
    ) -> None:
        self._settings = settings
        self._secrets = secrets
        #: Working folder of the Claude Code engine; one per Brain (ADR 0012).
        self.workspace = workspace or settings.data_dir / "engine-workspace"
        self._overrides: dict[str, Callable[[], Engine]] = {}

    def available(self) -> list[EngineInfo]:
        """All engines in a stable order, with a ``configured`` flag. Never reveals keys."""
        names = set(self._secrets.names())
        out: list[EngineInfo] = []
        for engine_id, spec in SPECS.items():
            if engine_id in self._overrides:
                out.append(self._overrides[engine_id]().info())
                continue
            out.append(
                EngineInfo(
                    id=engine_id,
                    label=spec.label,
                    default_model=self.default_model(engine_id),
                    context_window=self._context(engine_id),
                    supports_tools=spec.supports_tools,
                    offline=spec.offline,
                    configured=self._configured(engine_id, names),
                    note=spec.note,
                    models=self.models(engine_id),
                    effort=spec.effort,
                )
            )
        out.extend(f().info() for k, f in self._overrides.items() if k not in SPECS)
        return out

    def get(self, engine_id: str | None = None) -> Engine:
        """Build an engine ready to run, or raise if unknown or not configured."""
        engine_id = engine_id or self._settings.engine_default
        if engine_id in self._overrides:
            return self._overrides[engine_id]()
        spec = SPECS.get(engine_id)
        if spec is None:
            raise NotFoundError(f"unknown engine {engine_id!r}")
        names = set(self._secrets.names())
        if not self._configured(engine_id, names):
            raise EngineUnavailableError(f"{spec.label} is not configured", hint=spec.note)
        return self._build(engine_id, names)

    def override(self, engine_id: str, factory: Callable[[], Engine]) -> None:
        """Register a custom engine factory (tests now, plugins in M6)."""
        self._overrides[engine_id] = factory

    def default_model(self, engine_id: str) -> str:
        """Configured default model of an engine."""
        s = self._settings
        return {
            "anthropic": s.anthropic_model,
            "claude_code": s.claude_code_model,
            "openai": s.openai_model,
            "openrouter": s.openrouter_model,
            "gemini": s.gemini_model,
            "ollama": s.ollama_model,
        }[engine_id]

    def models(self, engine_id: str) -> tuple[str, ...]:
        """Models offered for ``engine_id``, fastest first; the default is always included."""
        s = self._settings
        listed = {
            "anthropic": s.anthropic_models,
            "claude_code": s.claude_code_models,
            "openai": s.openai_models,
            "openrouter": s.openrouter_models,
            "gemini": s.gemini_models,
            "ollama": s.ollama_models,
        }[engine_id]
        default = self.default_model(engine_id)
        out = list(dict.fromkeys(listed))
        if default not in out:
            out.append(default)
        return tuple(out)

    def _context(self, engine_id: str) -> int:
        if engine_id == "ollama":
            return self._settings.ollama_context_tokens
        return SPECS[engine_id].context_window

    def _configured(self, engine_id: str, names: set[str]) -> bool:
        if engine_id == "ollama":
            return bool(self._settings.ollama_base_url)
        if engine_id == "claude_code":
            return CLAUDE_CODE_TOKEN in names or ANTHROPIC_KEY in names
        return SPECS[engine_id].secret in names

    def _build(self, engine_id: str, names: set[str]) -> Engine:
        s = self._settings
        model = self.default_model(engine_id)
        context = self._context(engine_id)
        timeout = s.engine_timeout_seconds
        if engine_id == "anthropic":
            from eve.engines.anthropic_api import AnthropicEngine

            return AnthropicEngine(
                api_key=self._secrets.get(ANTHROPIC_KEY),
                default_model=model,
                context_window=context,
                timeout=timeout,
                use_fallbacks=s.anthropic_fallbacks,
            )
        if engine_id == "claude_code":
            from eve.engines.claude_code import ClaudeCodeEngine

            env = (
                {"CLAUDE_CODE_OAUTH_TOKEN": self._secrets.get(CLAUDE_CODE_TOKEN)}
                if CLAUDE_CODE_TOKEN in names
                else {"ANTHROPIC_API_KEY": self._secrets.get(ANTHROPIC_KEY)}
            )
            return ClaudeCodeEngine(
                credential_env=env,
                workspace=self.workspace,
                default_model=model,
                context_window=context,
                timeout=timeout,
            )
        if engine_id in {"openai", "openrouter"}:
            from eve.engines.openai_compat import OpenAIEngine, OpenRouterEngine

            cls = OpenAIEngine if engine_id == "openai" else OpenRouterEngine
            return cls(
                api_key=self._secrets.get(str(SPECS[engine_id].secret)),
                default_model=model,
                context_window=context,
                timeout=timeout,
            )
        if engine_id == "gemini":
            from eve.engines.gemini import GeminiEngine

            return GeminiEngine(
                api_key=self._secrets.get(GEMINI_KEY),
                default_model=model,
                context_window=context,
                timeout=timeout,
            )
        from eve.engines.ollama import OllamaEngine

        return OllamaEngine(
            base_url=check_base_url(str(s.ollama_base_url), allow_http=True),
            default_model=model,
            context_window=context,
            timeout=timeout,
        )
