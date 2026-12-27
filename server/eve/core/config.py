# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Application settings loaded from ``EVE_*`` environment variables (ISO 27001 A.8.9)."""

from __future__ import annotations

import ipaddress
import re
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}$")


class Environment(StrEnum):
    """Where Eve runs. Production enables the strictest defaults."""

    DEV = "dev"
    TEST = "test"
    PROD = "prod"


class LogFormat(StrEnum):
    """Log output format."""

    JSON = "json"
    TEXT = "text"


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


def _check_remote(remote: str) -> None:
    valid = re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*:[^\s]*", remote)
    if not valid or ".." in remote:
        raise ValueError(f"backup remote must look like 'name:path': {remote}")


#: The models of a Claude card (Claude Code and the Anthropic API), as ma_nguon-mau 0.758 lists
#: them: the current family first, fastest to strongest, then the older ones (v0.1.18).
CLAUDE_MODELS: tuple[str, ...] = (
    "claude-haiku-5-5",
    "claude-sonnet-5-5",
    "claude-opus-5-5",
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5",
    "claude-sonnet-5",
    "claude-opus-4-8",
    "claude-sonnet-4-6",
    "claude-haiku-4-5",
)


class Settings(BaseSettings):
    """All runtime configuration. Secrets never live here; see ``eve.security.vault``."""

    model_config = SettingsConfigDict(
        env_prefix="EVE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Environment = Environment.DEV
    data_dir: Path = Path("./data")
    database_url: str | None = Field(
        default=None,
        description="SQLAlchemy URL of the shared core database. Defaults to data_dir/core.db.",
    )
    max_brains: int = Field(
        default=10,
        ge=1,
        le=100,
        description="How many Brains the owner may create (round 7 B7).",
    )
    brain_min_free_mb: int = Field(
        default=1024,
        ge=0,
        description="Free space the data disk must keep when a Brain is made (round 7 B5).",
    )
    brain_import_max_mb: int = Field(
        default=2048,
        ge=1,
        le=100 * 1024,
        description="Largest Brain file (.zip or .eve-brain) the owner may upload (round 7 B5).",
    )
    brain_open_roots: Annotated[list[Path], NoDecode] = Field(
        default_factory=list,
        description=(
            "Server folders whose subfolders may be opened as a Brain's notes (round 8 M2). "
            'Empty turns "Mở thư mục" off.'
        ),
    )
    github_client_id: str = Field(
        default="Iv23ctDE5sjhK6sclwkb",
        description=(
            "Public client id of Eve's GitHub App, for the sign-in with a short code (device "
            "flow, v0.1.0). Not a secret. Empty hides the button; a fork with its own App sets "
            "its own."
        ),
    )
    github_app_slug: str = Field(
        default="eve-brain-app",
        description=(
            "The App's name in github.com/apps/<slug>, for the link that picks the repositories "
            "it may see. Empty hides the link."
        ),
    )
    work_roots: Annotated[list[Path], NoDecode] = Field(
        default_factory=lambda: [Path("/var/lib/eve/work")],
        description=(
            "Server folders whose subfolders a chat may be pinned to as its working folder "
            '(v0.1.0, "+" menu). Eve reads and writes text files there on the owner\'s word. '
            "The default is the folder the installer mounts into the container "
            "(deploy/volumes/work); a folder that does not exist is ignored, and an empty "
            "EVE_WORK_ROOTS turns the feature off."
        ),
    )
    master_key_file: Path | None = Field(
        default=None,
        description="Fernet master key file. Keep it outside data_dir backups.",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)

    #: Folder of the built web pages, served by Eve itself (the Windows app has no nginx).
    #: Unset (the default, every Docker install): Eve answers the API only.
    web_dir: Path | None = None

    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.JSON

    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "::1"],
        description="Host header allow-list against DNS rebinding.",
    )
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        description="Origins allowed to send state-changing requests.",
    )
    strict_hosts: bool = Field(
        default=False,
        description=(
            "Off (default, outside prod): Eve also accepts a Host that is an IP address, a one-word"
            " name or a .local name, and an Origin equal to that Host, on top of allowed_hosts and"
            " allowed_origins. None of these can be set by a web page on another site, so DNS"
            " rebinding and CSRF stay shut. True: only the two lists. Prod is always strict."
        ),
    )
    trusted_proxy_header: str | None = Field(
        default=None,
        description="Header holding the real client IP, e.g. CF-Connecting-IP. Off by default.",
    )
    trusted_proxy_cidrs: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Peers allowed to set trusted_proxy_header (e.g. the reverse proxy's Docker subnet)."
            " Empty: any peer (only safe when nothing but the proxy can reach Eve)."
        ),
    )

    cookie_secure: bool | None = Field(
        default=None, description="Secure cookies. Defaults to true in prod."
    )
    api_docs: bool = Field(
        default=False,
        description=(
            "Serve the interactive API reference (/api/docs) and the OpenAPI schema"
            " (/api/openapi.json). Off by default in every environment (SEC1-001)."
        ),
    )
    session_idle_minutes: int = Field(
        default=60,
        ge=5,
        le=24 * 60,
        description=(
            "Longest idle time before a session locks, whatever lock time the owner picks."
            " Switching auto-lock off (lock time 0) is not capped by it."
        ),
    )
    session_absolute_hours: int = Field(
        default=12,
        ge=1,
        le=24 * 30,
        description="Session lifetime when quick unlock is off (session_quick_unlock_days=0).",
    )
    session_lock_minutes_default: int = Field(
        default=15, ge=1, le=24 * 60, description="Idle minutes before a session locks."
    )
    session_quick_unlock_days: int = Field(
        default=7,
        ge=0,
        le=30,
        description=(
            "Days after a full sign-in during which a locked session opens with the PIN."
            " 0 turns PIN unlock off and limits sessions to session_absolute_hours."
        ),
    )
    session_max_per_user: int = Field(
        default=5,
        ge=1,
        le=20,
        description=(
            "Devices signed in at the same time. Signing in on one more ends the session"
            " that was signed in longest ago (locked sessions count too)."
        ),
    )
    pin_max_failures: int = Field(
        default=5, ge=3, le=10, description="Wrong PINs before the session ends."
    )
    pin_account_max_failures: int = Field(
        default=10,
        ge=5,
        le=50,
        description="Wrong PINs across all sessions before the PIN is switched off.",
    )

    login_max_failures: int = Field(
        default=5, ge=3, le=20, description="Failures before a client IP is locked out."
    )
    login_account_max_failures: int = Field(
        default=50,
        ge=10,
        le=10_000,
        description="Failures from all clients before the account itself is locked.",
    )
    login_lockout_minutes: int = Field(default=15, ge=1, le=24 * 60)

    rate_limit_per_minute: int = Field(default=600, ge=10)
    login_rate_limit_per_minute: int = Field(default=10, ge=3)

    # Models (EVE-017..021, EVE-100). Each card is a provider; API keys live in the secret
    # store, not here. The names before 29/11/2026 (EVE_ENGINE_*) are no longer read.
    models_default: str = Field(
        default="anthropic",
        description="Provider used for new chats.",
    )
    models_timeout_seconds: float = Field(
        default=300.0,
        ge=10,
        le=3600,
        description="Longest silence of a Model, before its first word or between two.",
    )
    anthropic_model: str = "claude-opus-5-5"
    anthropic_fallbacks: bool = Field(
        default=True, description="Server-side refusal fallback for models that support it."
    )
    claude_code_model: str = "claude-opus-5-5"
    #: The Codex version the ChatGPT card says it is when it asks for the account's models
    #: (``client_version``, required by OpenAI; newer models are only listed for newer
    #: versions). Raise it when OpenAI's Codex moves on (M12, as Codex CLI 0.173.0 does).
    chatgpt_client_version: str = Field(default="0.173.0", pattern=r"^\d{1,3}\.\d{1,4}\.\d{1,4}$")
    # Codex (v0.0.3 Đợt 5, 5C): the ChatGPT card answers the owner through OpenAI's own Codex
    # runtime, pinned in the server image; Eve's tools reach it only through Eve's MCP Hub.
    #: The Codex program. Missing: the card answers in text only, as before.
    codex_bin: Path = Path("/usr/local/bin/codex")
    #: ``on``: owner chats, assistants, teams and scheduled work go through Codex when the
    #: program is there; ``off``: never (text only).
    codex_mode: str = Field(default="on", pattern=r"^(on|off)$")
    #: ``auto``: WebSocket like Codex, HTTPS for 3 days after it broke here; ``http``; ``ws``.
    codex_transport: str = Field(default="auto", pattern=r"^(auto|http|ws)$")
    #: A Codex process left idle this long is stopped (it is kept warm for the next turn).
    codex_idle_seconds: int = Field(default=300, ge=0, le=3600)
    #: Most memory warm Codex processes may hold together (MB); also at most 25% of free RAM.
    codex_pool_mb: int = Field(default=1200, ge=0, le=16384)
    # Voice (v0.0.3 Đợt 5, 5E). Piper reads answers aloud inside the server, no account.
    #: The Piper program. Missing: Piper is not offered in Cài đặt > Giọng nói.
    piper_bin: Path = Path("/opt/piper/bin/piper")
    #: Folder of Piper voices (``<name>.onnx`` with its ``<name>.onnx.json``).
    piper_voices_dir: Path = Path("/opt/piper/voices")
    #: Speech-to-text and read-aloud calls per minute for the account.
    voice_per_minute: int = Field(default=20, ge=1, le=600)
    #: Models used to turn a recording into words (OpenAI and Groq keys).
    voice_openai_model: str = Field(default="gpt-4o-mini-transcribe", max_length=100)
    voice_groq_model: str = Field(default="whisper-large-v3-turbo", max_length=100)
    # Pictures of the chats (v0.0.3 Đợt 5, 5D; bảng giữ/bỏ 5D, D1 = like ma_nguon-mau): the
    # vault's attachments/YYYY-MM/ is cleaned like a cache. 0 turns a rule off.
    #: Pictures older than this many days are removed.
    media_max_age_days: int = Field(default=30, ge=0, le=3650)
    #: When the pictures of one Brain pass this size (MB), the oldest are removed.
    media_max_mb: int = Field(default=300, ge=0, le=1_000_000)
    openai_model: str = "gpt-5"
    openrouter_model: str = "openrouter/auto"
    gemini_model: str = "gemini-3.5-flash-lite"
    ollama_base_url: str | None = Field(
        default=None, description="e.g. http://192.168.1.20:11434. Unset disables Ollama."
    )
    ollama_model: str = "qwen3:4b"
    ollama_context_tokens: int = Field(default=8192, ge=2048, le=262144)
    # Models offered by the level menu under the chat box (M9 PR4), fastest first. The
    # provider's default model is added when missing. Comma-separated in the environment.
    anthropic_models: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(CLAUDE_MODELS)
    )
    claude_code_models: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(CLAUDE_MODELS)
    )
    openai_models: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["gpt-5-mini", "gpt-5"]
    )
    openrouter_models: Annotated[list[str], NoDecode] = Field(default_factory=list)
    gemini_models: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro"]
    )
    ollama_models: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Chat (EVE-022..024)
    chat_max_message_chars: int = Field(default=32000, ge=1000, le=200000)
    chat_max_output_tokens: int = Field(default=8192, ge=256, le=128000)
    chat_context_budget_tokens: int = Field(
        default=100_000,
        ge=4000,
        description="Upper bound for history sent per turn, even if the model allows more.",
    )
    chat_compaction_ratio: float = Field(
        default=0.75, gt=0.2, lt=1.0, description="Compact when history passes this share."
    )
    chat_sends_per_minute: int = Field(default=20, ge=1)
    chat_system_prompt: str = Field(
        default=(
            "You are Eve, a personal assistant for your owner. Answer in the language the "
            "owner uses (usually Vietnamese). Be concise and accurate. Say when you are not sure."
        )
    )

    # MCP Hub, plugins and tools (EVE-025..030)
    chat_tools_enabled: bool = Field(
        default=True,
        description=(
            "Let the model call tools during a chat (MCP, plugins, web, files, Second Brain). "
            "On by default again since v0.0.3 (B1, owner's call 05/12/2026); false switches "
            "every chat, Trợ lý and background job to no tools."
        ),
    )
    tools_default_mode: str = Field(
        default="full",
        pattern="^(off|readonly|safe|full)$",
        description="Tool permission mode for a new chat turn (owner's call 16/12/2026: full).",
    )
    tool_timeout_seconds: float = Field(default=60.0, ge=1, le=600)
    tool_confirm_timeout_seconds: float = Field(default=120.0, ge=10, le=900)
    #: 0 since v0.0.3 (B1): every ``full`` call asks, no "allow for N minutes" offer.
    tool_grant_max_minutes: int = Field(default=0, ge=0, le=60)
    tool_max_rounds: int = Field(default=8, ge=1, le=32)
    tool_result_max_chars: int = Field(default=8000, ge=1000, le=200_000)
    tool_result_ttl_hours: int = Field(default=24, ge=1, le=24 * 7)
    tools_file_roots: Annotated[list[Path], NoDecode] = Field(
        default_factory=list,
        description="Folders the files_* tools may read. Empty disables them.",
    )
    plugins_dir: Path | None = Field(default=None, description="Defaults to <data_dir>/plugins.")
    plugin_timeout_seconds: float = Field(default=30.0, ge=1, le=300)
    plugin_memory_mb: int = Field(default=512, ge=64, le=8192)
    web_search_provider: str = Field(
        default="duckduckgo",
        pattern="^(none|duckduckgo|brave|searxng)$",
        description="duckduckgo needs no key (as in the reference project); none switches it off.",
    )
    web_searxng_url: str | None = Field(
        default=None, description="Owner-run SearXNG, e.g. http://192.168.1.30:8888"
    )
    web_fetch_max_bytes: int = Field(default=2_000_000, ge=10_000, le=20_000_000)
    web_fetch_ports: Annotated[list[int], NoDecode] = Field(
        default_factory=lambda: [80, 443, 8080, 8443]
    )
    mcp_oauth_redirect_url: str | None = Field(
        default=None,
        description="Public URL of /api/mcp/oauth/callback, needed for MCP servers with OAuth.",
    )

    # Messaging channels (EVE-046..052)
    public_url: str | None = Field(
        default=None,
        description="Public HTTPS base URL (Cloudflare Tunnel), e.g. https://eve.example.com.",
    )
    #: Eve on a personal computer (ADR 0029): the address there. Google and MCP servers send the
    #: browser back to it after a sign-in; both allow this computer's own address over http.
    local_url: str | None = Field(default=None, pattern=r"^http://127\.0\.0\.1:\d{1,5}$")
    channel_polling: bool = Field(
        default=True,
        description=(
            "Telegram (always) and Zalo Bot (without public_url) ask the platform for new "
            "messages (long polling, outbound only) instead of waiting for a webhook."
        ),
    )
    channel_tool_mode: str = Field(
        default="readonly",
        pattern="^(off|readonly|safe)$",
        description="Tool mode for channel messages. 'full' is impossible: no confirm UI.",
    )
    channel_owner_rate_per_minute: int = Field(default=20, ge=1, le=600)
    channel_webhook_rate_per_minute: int = Field(default=120, ge=1)
    channel_max_body_bytes: int = Field(default=256 * 1024, ge=4096, le=4 * 1024 * 1024)
    channel_reply_timeout_seconds: float = Field(default=180.0, ge=10, le=900)
    channel_signature_tolerance_seconds: int = Field(default=600, ge=60, le=3600)
    zalo_personal_enabled: bool = Field(
        default=True,
        description=(
            "Zalo personal channel (not yet official API). On since v0.1.0, as in ma_nguon-mau: "
            "the owner still ticks 'I understand the risk' each time it is switched on. "
            "false = off for the whole server."
        ),
    )
    tunnel_dir: Path | None = Field(
        default=None,
        description=(
            "Folder shared with the tunnel container only (Docker volume eve-tunnel, v0.1.0). Eve "
            "writes config.json there when the owner turns Remote access on in Settings; the "
            "container runs cloudflared and writes status.json back. Empty: no Remote access "
            "section (use EVE_PUBLIC_URL and the cloudflared profile instead)."
        ),
    )
    zalo_link_dir: Path | None = Field(
        default=None,
        description=(
            "Folder shared with the Zalo sidecar only (Docker volume eve-zalo-link). Eve writes "
            "link.json there (secret and webhook path) when Zalo personal is switched on, so "
            "nothing has to be set up by hand. Empty: the secret must be set with the CLI."
        ),
    )
    zalo_personal_accept_risk: bool = Field(
        default=False,
        description="Owner accepts the account-lock risk (R02) once, instead of each time.",
    )
    zalo_personal_url: str = Field(
        default="http://zalo-personal:3000",
        pattern=r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$",
        description="Sidecar control URL on the private Docker network.",
    )
    messenger_graph_version: str = Field(default="v23.0", pattern=r"^v\d{1,2}\.\d$")
    sandbox_socket: Path = Field(
        default=Path("/run/eve-sandbox/agent.sock"),
        description=(
            "Unix socket of the shared eve-sandbox container (v0.0.3 2F, V5): runs skill "
            "scripts, audit checks and Team acceptance commands with no network."
        ),
    )
    audit_max_upload_mb: int = Field(
        default=95,
        ge=1,
        le=100,
        description=(
            "Largest .zip of code uploaded for the security-audit skill (2F). Kept under 100 MB "
            "so it passes a Cloudflare Tunnel; nginx allows 101 MB on that route."
        ),
    )
    sandbox_timeout_s: int = Field(
        default=300, ge=5, le=3600, description="Longest a sandbox command may run."
    )

    store_index_url: str = Field(
        default="https://raw.githubusercontent.com/trungnt-1987/eve-store/main/index.json",
        description="Eve Store catalog (a public https JSON file). Empty: only the copy in Eve.",
    )
    store_cache_hours: int = Field(default=6, ge=1, le=168)

    @field_validator("store_index_url")
    @classmethod
    def _store_index_url(cls, value: str) -> str:
        value = value.strip()
        if value and (not value.startswith("https://") or "@" in value):
            raise ValueError("EVE_STORE_INDEX_URL must be an https:// address without credentials")
        return value

    @field_validator("public_url")
    @classmethod
    def _public_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip().rstrip("/")
        if not value.startswith("https://") or "@" in value or value.count("/") > 2:
            raise ValueError("EVE_PUBLIC_URL must be https://host without path or credentials")
        return value

    @field_validator(
        "tools_file_roots", "web_fetch_ports", "brain_open_roots", "work_roots", mode="before"
    )
    @classmethod
    def _csv_lists(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator(
        "anthropic_models",
        "claude_code_models",
        "openai_models",
        "openrouter_models",
        "gemini_models",
        "ollama_models",
        mode="before",
    )
    @classmethod
    def _model_lists(cls, value: object) -> object:
        items = _split_csv(value)
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, str) or not _MODEL_ID.fullmatch(item):
                    raise ValueError(f"invalid model id {item!r}")
            if len(items) > 16:
                raise ValueError("at most 16 models per provider")
        return items

    # Self-learning and improvement (M6, EVE-042..045)
    learning_enabled: bool = Field(
        default=True, description="Level 1: extract memories from idle conversations."
    )
    learning_provider: str | None = Field(
        default=None,
        description="Provider for extraction. Unset = the conversation's own provider, so chat "
        "text goes nowhere it has not already gone. 'ollama' keeps it on the LAN.",
    )
    #: Quiet time before a batch: 15 minutes as in ma_nguon-mau (v0.0.3 Đợt 5, H20 (c)).
    learning_idle_minutes: int = Field(default=15, ge=1, le=1440)
    #: Owner messages a chat needs before a batch; the yield rule moves it between 1 and 4
    #: (H20 (d)). Greetings, "ok" and "cảm ơn" do not count.
    learning_min_user_messages: int = Field(default=1, ge=1, le=100)
    learning_min_confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    learning_max_per_run: int = Field(default=5, ge=1, le=20)
    learning_sweep_seconds: int = Field(default=60, ge=10, le=3600)
    #: Characters one batch reads (~48,000 as in ma_nguon-mau, H20 (e)); the rest is read by
    #: the next batch.
    learning_transcript_chars: int = Field(default=48000, ge=2000, le=200000)
    #: Characters kept of one message in a batch (H21); longer messages are cut.
    learning_message_chars: int = Field(default=3000, ge=500, le=20000)
    #: Seconds between two automatic batches (H20 (f)).
    learning_min_interval_seconds: int = Field(default=90, ge=0, le=3600)
    #: Cap of the memory index read every chat turn (v0.0.3 Đợt 5, H14, as in ma_nguon-mau).
    memory_index_max: int = Field(default=20000, ge=2000, le=200000)
    #: GitHub repository the "report" of eve_improve opens a prefilled issue on (v0.0.3 Đợt 5,
    #: H19). Empty = no report link.
    report_repo: str = Field(
        default="trungnt-1987/Brain-Eve",
        max_length=140,
        pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$",
    )

    # Background work (EVE-037..040)
    timezone: str = Field(default="Asia/Ho_Chi_Minh", description="Default zone for reminders.")
    jobs_scheduler_enabled: bool = Field(
        default=True, description="Run the scheduler here. Only one Eve process may do so."
    )
    jobs_prompt_max_tokens: int = Field(default=2048, ge=128, le=32000)
    push_subject: str | None = Field(
        default=None, description="VAPID contact, e.g. mailto:you@example.com (Safari needs it)."
    )
    push_allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "fcm.googleapis.com",
            "updates.push.services.mozilla.com",
            "web.push.apple.com",
            "*.notify.windows.com",
        ],
        description="Push services Eve may call. Stops SSRF through forged subscriptions.",
    )
    push_show_body: bool = Field(
        default=False, description="Put item text in notifications (visible on lock screens)."
    )
    long_turn_notify_s: int = Field(
        default=180,
        ge=0,
        le=86400,
        description=(
            "A chat answer that took at least this many seconds also goes to the bell and the "
            "phone (2E table N4, ma_nguon-mau turn_done_notice). 0 = never."
        ),
    )
    webhook_max_body_bytes: int = Field(default=64 * 1024, ge=1024, le=1024 * 1024)
    webhook_tolerance_seconds: int = Field(default=300, ge=30, le=3600)
    webhook_rate_per_minute: int = Field(default=60, ge=1)

    # -- projects (EVE-095) --
    project_max_file_mb: int = Field(
        default=20, ge=1, le=100, description="Largest file the owner may add to a project."
    )

    # -- Tệp tin page (v0.0.3 C6) --
    files_max_upload_mb: int = Field(
        default=100,
        ge=1,
        le=500,
        description="Largest file the owner may upload on the Tệp tin page.",
    )

    # -- Meetings (v0.1.30) --
    ffmpeg_bin: str = Field(
        default="ffmpeg", description="Program that reads recordings (in the image)."
    )
    meeting_max_minutes: int = Field(
        default=180, ge=5, le=600, description="Longest meeting, recorded or uploaded."
    )
    meeting_max_upload_mb: int = Field(
        default=600, ge=1, le=2000, description="Largest recording the owner may upload."
    )
    meeting_audio_days: int = Field(
        default=30, ge=1, le=365, description="Days a meeting's sound is kept."
    )
    meeting_min_free_mb: int = Field(
        default=300, ge=0, description="Free space the data disk must keep while recording."
    )

    meeting_listen_model: str = Field(
        default="gemini-transcribe-1",
        min_length=1,
        max_length=100,
        description="Gemini model that turns meetings into words, told apart by voice.",
    )

    # Second Brain and backup (M4)
    brain_dir: Path | None = Field(
        default=None, description="Obsidian-compatible vault (git). Defaults to data_dir/brain."
    )
    backup_dir: Path | None = Field(
        default=None,
        description="Local backup folder, e.g. a Synology NFS/SMB mount. Default ../backups.",
    )
    backup_keep: int = Field(default=10, ge=1, le=365, description="Local archives to keep.")
    backup_remotes: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description="rclone crypt remotes, e.g. 'nas-crypt:eve,gdrive-crypt:eve'.",
    )
    backup_primary_remote: str | None = Field(
        default=None,
        description="Main rclone crypt remote, e.g. 'gdrive-crypt:eve' (Google Drive or OneDrive).",
    )
    backup_standby_remote: str | None = Field(
        default=None,
        description="Standby crypt remote on the other cloud; needs a primary and must differ.",
    )
    backup_remote_keep_days: int = Field(default=90, ge=7, le=3650)
    backup_schedule: str = Field(
        default="02:30",
        pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$",
        description="Time of the daily eve-backup.timer (HH:MM), shown on the Backup screen.",
    )
    rclone_config: Path | None = Field(
        default=None, description="rclone.conf (secret). Defaults to keys dir/rclone.conf."
    )
    rclone_bin: str = "rclone"
    # One-click cloud backup (v0.0.3 A5): the Google Cloud and Microsoft Entra apps of Eve. A
    # device-flow app cannot keep a secret, so these ship with Eve (Google calls its value a
    # "client secret" but treats it as public for this kind of app). Empty: the button says the
    # server has no app for that cloud yet.
    cloud_google_client_id: str = Field(default="", max_length=200)
    cloud_google_client_secret: str = Field(default="", max_length=200)
    cloud_microsoft_client_id: str = Field(default="", max_length=200)

    # Hệ thống > Cập nhật (M9 PR11a, ADR 0013): folders shared with the updater on the host.
    updater_state_dir: Path | None = Field(
        default=None,
        description=(
            "Folder (mounted read-only) where the host updater writes status.json. Empty: the "
            "Update page says the updater is not installed."
        ),
    )
    updater_requests_dir: Path | None = Field(
        default=None,
        description='Folder where Eve leaves "check again" requests for the host updater.',
    )

    @field_validator(
        "allowed_hosts",
        "allowed_origins",
        "push_allowed_hosts",
        "backup_remotes",
        "trusted_proxy_cidrs",
        mode="before",
    )
    @classmethod
    def _csv(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("backup_remotes")
    @classmethod
    def _remotes(cls, value: list[str]) -> list[str]:
        for remote in value:
            _check_remote(remote)
        return value

    @field_validator("backup_primary_remote", "backup_standby_remote", mode="before")
    @classmethod
    def _one_remote(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip() or None
            if value is not None:
                _check_remote(value)
        return value

    @model_validator(mode="after")
    def _standby_needs_primary(self) -> Settings:
        standby = self.backup_standby_remote
        if standby and not self.backup_primary_remote:
            raise ValueError("EVE_BACKUP_STANDBY_REMOTE needs EVE_BACKUP_PRIMARY_REMOTE")
        if standby and standby == self.backup_primary_remote:
            raise ValueError("the standby backup remote must differ from the primary one")
        return self

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def _cidrs(cls, value: list[str]) -> list[str]:
        for cidr in value:
            ipaddress.ip_network(cidr, strict=False)  # ValueError names the bad entry
        return value

    @field_validator("log_level")
    @classmethod
    def _level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid log level: {value}")
        return level

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, value: list[str]) -> list[str]:
        for origin in value:
            if not origin.startswith(("http://", "https://")) or origin.endswith("/"):
                raise ValueError(f"origin must be scheme://host[:port] without slash: {origin}")
        return value

    @model_validator(mode="after")
    def _prod_rules(self) -> Settings:
        if self.env is Environment.PROD:
            if "*" in self.allowed_hosts:
                raise ValueError("EVE_ALLOWED_HOSTS must not contain '*' in prod")
            if self.cookie_secure is False:
                raise ValueError("EVE_COOKIE_SECURE cannot be false in prod")
            plain = [o for o in self.allowed_origins if not o.startswith("https://")]
            if plain:
                raise ValueError(f"EVE_ALLOWED_ORIGINS must be https in prod: {plain}")
        return self

    @property
    def auto_hosts(self) -> bool:
        """Eve derives safe Host and Origin values itself (see ``strict_hosts``)."""
        return not self.strict_hosts and self.env is not Environment.PROD

    @property
    def secure_cookies(self) -> bool:
        """Whether cookies carry the Secure flag."""
        if self.cookie_secure is None:
            return self.env is Environment.PROD
        return self.cookie_secure

    @property
    def resolved_database_url(self) -> str:
        """Core database URL (accounts, sessions, audit, Brain list): ``<data_dir>/core.db``."""
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'core.db').as_posix()}"

    @property
    def legacy_database_path(self) -> Path:
        """The single database of v0.0.x, read once by the split on first start (ADR 0012)."""
        return self.data_dir / "eve.db"

    @property
    def brains_dir(self) -> Path:
        """Parent folder of every Brain: ``<data_dir>/brains/<id>/``."""
        return self.data_dir / "brains"

    @property
    def brain_keys_dir(self) -> Path:
        """One Fernet key per Brain, next to the master key and outside the data folder."""
        return self.resolved_master_key_file.parent / "brains"

    @property
    def resolved_push_subject(self) -> str | None:
        """VAPID contact: EVE_PUSH_SUBJECT, else the public address (Safari needs one; since
        v0.1.0 nothing to set, as push only works over HTTPS anyway)."""
        return self.push_subject or self.public_url

    @property
    def resolved_mcp_oauth_redirect_url(self) -> str | None:
        """OAuth callback of MCP servers: EVE_MCP_OAUTH_REDIRECT_URL, else made from
        EVE_PUBLIC_URL (since v0.1.0: nothing more to set)."""
        if self.mcp_oauth_redirect_url:
            return self.mcp_oauth_redirect_url
        return f"{self.public_url}/api/mcp/oauth/callback" if self.public_url else None

    @property
    def resolved_plugins_dir(self) -> Path:
        """Plugin folder, defaulting to ``<data_dir>/plugins``."""
        return self.plugins_dir or self.data_dir / "plugins"

    @property
    def resolved_master_key_file(self) -> Path:
        """Master key path, defaulting to ``<data_dir>/../keys/master.key``."""
        if self.master_key_file:
            return self.master_key_file
        return self.data_dir.parent / "keys" / "master.key"

    @property
    def resolved_brain_dir(self) -> Path:
        """Vault folder of v0.0.x, defaulting to ``<data_dir>/brain``; moved by the split."""
        return self.brain_dir or self.data_dir / "brain"

    @property
    def resolved_backup_dir(self) -> Path:
        """Backup folder, defaulting to ``<data_dir>/../backups`` (outside data)."""
        return self.backup_dir or self.data_dir.parent / "backups"

    @property
    def backup_targets(self) -> list[tuple[str, str]]:
        """``(role, remote)`` in push order: primary, standby, then legacy EVE_BACKUP_REMOTES."""
        targets: list[tuple[str, str]] = []
        if self.backup_primary_remote:
            targets.append(("primary", self.backup_primary_remote))
        if self.backup_standby_remote:
            targets.append(("standby", self.backup_standby_remote))
        seen = {remote for _, remote in targets}
        for remote in self.backup_remotes:
            if remote not in seen:
                targets.append(("extra", remote))
                seen.add(remote)
        return targets

    @property
    def resolved_rclone_config(self) -> Path:
        """rclone config next to the master key: secret, never inside a backup."""
        return self.rclone_config or self.resolved_master_key_file.parent / "rclone.conf"


#: Environment names from before "Engine" became "Models" (29/11/2026). They are not read any
#: more (Trung, table (a) C2); the server only logs which ones to rename in ``.env``.
LEGACY_ENV_NAMES: dict[str, str] = {
    "EVE_ENGINE_DEFAULT": "EVE_MODELS_DEFAULT",
    "EVE_ENGINE_TIMEOUT_SECONDS": "EVE_MODELS_TIMEOUT_SECONDS",
    "EVE_LEARNING_ENGINE": "EVE_LEARNING_PROVIDER",
}


def legacy_env_in_use(environ: dict[str, str]) -> list[tuple[str, str]]:
    """(old, new) for each old environment name that is set, so the owner can rename it."""
    upper = {k.upper() for k in environ}
    return [(old, new) for old, new in LEGACY_ENV_NAMES.items() if old in upper]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (cached)."""
    return Settings()
