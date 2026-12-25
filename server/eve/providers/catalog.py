# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The cards of the Models page (EVE-100): which providers Eve can use and how each connects.

Thirteen cards, in the order the page shows them. A card is one provider; it holds one or more
accounts (API keys, Claude plan tokens or ChatGPT sign-ins) or, for Ollama and the two
gateways, an address.

Secret names: the first account of a card keeps the name it had before EVE-100
(``models.<card>.api_key``, and ``models.claude_code.oauth_token``), so ``eve secret set`` still
works as a rescue; any further account is ``models.<card>.key.<id>`` (Claude Code:
``models.claude_code.token.<id>``; ChatGPT: ``models.chatgpt.oauth_token`` and
``models.chatgpt.token.<id>``). All of them live in the core store (ADR 0012).
"""

from __future__ import annotations

from dataclasses import dataclass

from eve.core.config import Settings

PLAN = "plan"
API = "api"
LOCAL = "local"
GATEWAY = "gateway"

MAIN_ACCOUNT = "main"


@dataclass(frozen=True)
class CardSpec:
    """One card of the Models page."""

    id: str
    label: str
    kind: str
    context_window: int
    default_model: str = ""
    models: tuple[str, ...] = ()
    supports_tools: bool = True
    #: Takes a thinking level (the Effort chip).
    effort: bool = True
    #: More than one account or key on this card (ma_nguon-mau: not for gateways or Ollama).
    multi: bool = True
    #: Needs an address (Ollama, the gateways).
    endpoint: bool = False
    #: The key may be left empty (an OpenAI-compatible gateway on the LAN).
    key_optional: bool = False
    #: Asks the owner to acknowledge where the data goes before the first key is saved.
    notice: str | None = None
    #: Can list its models live (Claude Code cannot: it has a built-in list).
    live_list: bool = True
    #: Signs in with the owner's account in a browser (ChatGPT, M12 D2-11): the stored value
    #: is a set of OAuth tokens Eve refreshes itself, never a key typed or pasted.
    oauth: bool = False

    @property
    def plan(self) -> bool:
        """A subscription card (its quota belongs to the account)."""
        return self.kind == PLAN

    @property
    def secret_main(self) -> str:
        """Secret name of the first account."""
        if self.kind == PLAN:
            return f"models.{self.id}.oauth_token"
        return f"models.{self.id}.api_key"

    def secret_for(self, account: str) -> str:
        """Secret name of an account of this card."""
        if account == MAIN_ACCOUNT:
            return self.secret_main
        if self.kind == PLAN:
            return f"models.{self.id}.token.{account}"
        return f"models.{self.id}.key.{account}"

    @property
    def secret_prefix(self) -> str:
        """Every secret of this card starts with this."""
        return f"models.{self.id}."


_DEEPSEEK_NOTICE = (
    "DeepSeek runs its API on servers in China. What you send through this card (questions, "
    "documents, memories in the prompt) is processed and stored there under Chinese law."
)

CARDS: tuple[CardSpec, ...] = (
    # Eve's tools reach Claude Code through an in-process MCP server (v0.0.3 B2).
    CardSpec("claude_code", "Claude Code", PLAN, 1_000_000, live_list=False),
    # Signed in with a ChatGPT account through Codex's sign-in (M12 D2-11; not yet official).
    CardSpec(
        "chatgpt",
        "ChatGPT",
        PLAN,
        272_000,
        default_model="gpt-5.5",
        # Shown only when OpenAI's live list cannot be read (D2-39: the list is live now).
        models=("gpt-5.4", "gpt-5.5-codex", "gpt-5.5"),
        # Eve's tools through Codex and the MCP Hub, or as function calls for bots (5C).
        oauth=True,
    ),
    CardSpec("anthropic", "Anthropic API", API, 1_000_000),
    CardSpec("openai", "OpenAI", API, 128_000),
    CardSpec("openrouter", "OpenRouter", API, 128_000),
    CardSpec("gemini", "Google Gemini", API, 1_000_000),
    CardSpec(
        "groq",
        "Groq",
        API,
        131_072,
        default_model="openai/gpt-oss-120b",
        models=("openai/gpt-oss-20b", "qwen/qwen3-32b", "openai/gpt-oss-120b"),
    ),
    CardSpec(
        "deepseek",
        "DeepSeek",
        API,
        128_000,
        default_model="deepseek-flash",
        models=("deepseek-flash", "deepseek-v4-pro"),
        notice=_DEEPSEEK_NOTICE,
    ),
    # Ollama's own servers (ollama.com), with a key from the owner's account (v0.1.18).
    CardSpec("ollama_cloud", "Ollama Cloud", API, 128_000, effort=False),
    # Meta's Muse through its official API (key from dev.meta.ai), v0.1.18.
    CardSpec(
        "muse",
        "Muse",
        API,
        128_000,
        default_model="muse-spark-1.3",
        models=("muse-spark-1.3",),
        effort=False,
    ),
    CardSpec("ollama", "Ollama (Local)", LOCAL, 8192, multi=False, endpoint=True),
    CardSpec(
        "openai_compat",
        "OpenAI Compatible",
        GATEWAY,
        128_000,
        effort=False,
        multi=False,
        endpoint=True,
        key_optional=True,
    ),
    CardSpec(
        "anthropic_compat",
        "Anthropic Compatible",
        GATEWAY,
        200_000,
        effort=False,
        multi=False,
        endpoint=True,
    ),
)
BY_ID: dict[str, CardSpec] = {c.id: c for c in CARDS}
#: Cards whose quota belongs to the account, not to a model: a background chain tries such a
#: card once, because another model of the same plan would hit the same limit.
PLAN_CARDS = frozenset(c.id for c in CARDS if c.kind == PLAN)


def card(provider_id: str) -> CardSpec | None:
    """The card of a provider id, or None."""
    return BY_ID.get(provider_id)


def default_model(settings: Settings, provider_id: str) -> str:
    """The model a card uses before the owner picks one."""
    from_settings = {
        "anthropic": settings.anthropic_model,
        "claude_code": settings.claude_code_model,
        "openai": settings.openai_model,
        "openrouter": settings.openrouter_model,
        "gemini": settings.gemini_model,
        "ollama": settings.ollama_model,
    }
    if provider_id in from_settings:
        return from_settings[provider_id]
    spec = BY_ID.get(provider_id)
    return spec.default_model if spec else ""


def builtin_models(settings: Settings, provider_id: str) -> tuple[str, ...]:
    """The list a card offers when it cannot ask the provider, fastest first."""
    from_settings = {
        "anthropic": settings.anthropic_models,
        "claude_code": settings.claude_code_models,
        "openai": settings.openai_models,
        "openrouter": settings.openrouter_models,
        "gemini": settings.gemini_models,
        "ollama": settings.ollama_models,
    }
    spec = BY_ID.get(provider_id)
    listed = list(from_settings.get(provider_id, spec.models if spec else ()))
    default = default_model(settings, provider_id)
    if default and default not in listed:
        listed.append(default)
    return tuple(dict.fromkeys(listed))
