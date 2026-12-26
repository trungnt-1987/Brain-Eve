# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Channel layer shared by every platform (EVE-046, ISO 27001 A.8.20, A.5.15, risk R12).

Rules every channel follows:

1. **Two checks on every webhook call**: the random path token in the URL and the platform's
   own signature or secret header. Failures all get the same 401, so nothing can be probed.
2. **Owner only**: each channel is bound to exactly one platform account, the owner's. The
   binding is made by *pairing*: the owner asks for a one-time code in the web UI or CLI
   (signed in with password + TOTP) and sends ``/pair <code>`` to the bot within 10 minutes.
   Messages from anyone else are dropped without an answer and counted.
3. **Rate limits**: per IP and channel on the webhook route, and per channel on the owner's
   messages (a stolen owner account cannot run up AI costs quickly).
4. **Replay and retry protection**: message ids are remembered for 24 hours.
5. **Limited tools**: channel turns use ``EVE_CHANNEL_TOOL_MODE`` (default ``readonly``).
   ``full`` is impossible because a chat app has no confirmation dialog.

Message text is never logged; only channel ids, counts and outcomes are.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from eve.auth.models import User
from eve.channels.base import (
    ChannelAdapter,
    ChannelError,
    ChannelSendError,
    Inbound,
    SeenCache,
    split_text,
)
from eve.channels.models import ChannelState
from eve.channels.oauth import ChannelOAuth
from eve.channels.telegram import TelegramAdapter
from eve.channels.whatsapp import WhatsAppAdapter
from eve.channels.zalo_bot import ZaloBotAdapter
from eve.channels.zalo_oa import ZaloOaAdapter
from eve.channels.zalo_personal import (
    ZaloAccountError,
    ZaloPersonalAdapter,
    is_wake_up,
    read_link,
    write_link,
)
from eve.chat.service import ChatService
from eve.core import load, secrets_registry
from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import (
    AuthenticationError,
    BrainPausedError,
    EveError,
    NotFoundError,
    RateLimitedError,
)
from eve.mcp.types import RANK, Mode
from eve.providers.base import CancelToken
from eve.providers.models import ModelsSettingRecord
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.web import RateLimiter

logger = logging.getLogger("eve.channels")

# Tab order on Kênh nhắn tin (Trung 03/12): Telegram, Zalo cá nhân, Zalo OA, Zalo Bot, WhatsApp.
# Messenger is not here since v0.1.14: its Pages work for the customer Chatbots only.
CHANNELS: tuple[type[ChannelAdapter], ...] = (
    TelegramAdapter,
    ZaloPersonalAdapter,
    ZaloOaAdapter,
    ZaloBotAdapter,
    WhatsAppAdapter,
)


def _register_secrets() -> None:
    """Let the owner set every channel token from the Channels screen (round 6, D1).

    Changing a bot token also forgets the webhook secret Eve generated for the old bot, so the
    old bot's deliveries stop being accepted until the webhook is registered again.
    """
    for cls in CHANNELS:
        for key in cls.required_secrets + cls.extra_secrets:
            clears = (cls.secret_name("webhook_secret"),) if cls.auto_webhook else ()
            shape = cls.secret_formats.get(key)
            secrets_registry.register(
                cls.secret_name(key),
                cls.secret_labels.get(key, key),
                f"channel_{cls.id}",
                clears=clears if key == "bot_token" else (),
                pattern=shape[0] if shape else None,
                pattern_message=shape[1] if shape else "",
            )


_register_secrets()

PAIR_TTL = timedelta(minutes=10)
PAIR_MAX_ATTEMPTS = 5  # wrong codes per sender; then that sender is ignored
PAIR_MAX_SENDERS = 1_000
MAX_PENDING = 20  # queued messages per channel; more are dropped (stranger floods)
POLL_IDLE_SECONDS = 5.0  # how often a switched-off polling channel looks again
#: While a channel stays off and nothing was written to the database, that look asks the database
#: only this often. Switching it on, here or with ``eve channel enable``, is seen at the next look.
POLL_OFF_RECHECK = 60.0
POLL_MAX_BACKOFF = 60.0  # longest wait after the platform keeps failing
POLL_MIN_SECONDS = 1.0  # shortest gap between two empty polls
POLL_RESTART_AFTER = 3  # failures in a row before the webhook is removed again
#: After a restart, older messages than this get one note instead of an answer each.
POLL_LATE_SECONDS = 6 * 3600.0
#: A saved position older than this is not used: Telegram may number its updates anew after a
#: week without any.
POLL_OFFSET_KEEP = 5 * 86400.0
PAIR_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
PAIR_LENGTH = 8
#: Right after Eve links the Zalo sidecar, how long an account command waits for it (v0.1.0).
ZALO_LINK_WAIT_S = 20.0
_PAIR = re.compile(r"^/?(?:pair|ghep|ghép)\s+([A-Za-z0-9]{4,32})\s*$", re.IGNORECASE)
GENERIC_ERROR = "invalid channel request"
#: Seconds a platform is asked to wait when the Brain is paused (Retry-After).
PAUSE_RETRY = 300

HELP_TEXT = (
    "Eve đang nghe. Gửi tin nhắn để hỏi Eve.\n/new: bắt đầu hội thoại mới\n/help: xem hướng dẫn này"
)
UNSUPPORTED_TEXT = "Eve hiện chỉ đọc tin nhắn chữ trên kênh này."
SLOW_DOWN_TEXT = "Bạn gửi hơi nhanh, Eve tạm dừng {wait} giây rồi nhận tiếp."
LATE_TEXT = (
    "Eve vừa chạy lại. Có {count} tin gửi khi Eve chưa chạy, đã quá 6 giờ nên Eve không làm theo. "
    "Việc nào còn cần thì gửi lại."
)
TEST_TEXT = "Eve: tin thử từ màn Kênh nhắn tin. Kênh này gửi và nhận tin được."

PAIRED_TEXT = "Đã ghép tài khoản này với Eve. Từ giờ Eve chỉ trả lời tài khoản này trên kênh."
# Kept for callers; a wrong code gets no reply so strangers cannot tell pairing is open.
PAIR_FAILED_TEXT = "Mã ghép không đúng hoặc đã hết hạn."
NEW_CONVERSATION_TEXT = "Đã bắt đầu hội thoại mới."
TIMEOUT_TEXT = "Eve trả lời quá lâu nên đã dừng. Bạn thử hỏi ngắn hơn nhé."
NO_OWNER_TEXT = "Eve chưa có tài khoản chủ."
AGENT_GONE_TEXT = "Trợ lý trả lời kênh này không còn nữa, từ giờ Eve trả lời."


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


#: One for every Brain of this server: "no other Brain has it on" and the write that follows are
#: one step, so two Brains cannot both pass the check and switch the same channel on.
_SWITCH_LOCK = threading.RLock()


class RiskNotAcceptedError(ChannelError):
    """Zalo personal is switched on only after "I understand the risk" (round 6, D3)."""

    code = "risk_not_accepted"


class Decision(StrEnum):
    """What to do with one verified inbound message."""

    OWNER = "owner"
    PAIRED = "paired"
    PAIR_FAILED = "pair_failed"
    IGNORE = "ignore"


@dataclass(frozen=True)
class ChannelView:
    """A channel as the API and CLI show it. Contains no secret values."""

    id: str
    label: str
    available: bool
    unavailable_reason: str
    enabled: bool
    auto_webhook: bool
    #: Eve fetches messages itself (no public address): no webhook to register or paste.
    polling: bool
    can_check: bool
    needs_risk_ack: bool
    secrets: list[str]
    missing_secrets: list[str]
    webhook_set: bool | None
    owner_bound: bool
    owner_label: str | None
    pairing_active: bool
    webhook_path: str
    webhook_url: str | None
    received_count: int
    rejected_count: int
    last_received_at: datetime | None
    #: Long polls that failed in a row (0 when polling works or is not used), M9 PR3.
    poll_failures: int = 0
    #: Why the last poll failed, short and without secrets; None when polling works (v0.1.24).
    poll_error: str | None = None
    #: The Trợ lý that answers the owner here (v0.1.2); None: Eve herself.
    agent_slug: str | None = None
    #: Secret name -> pattern its value must match, so the web can check before asking for
    #: the password (v0.1.24).
    formats: dict[str, str] = field(default_factory=dict)


def _pair_reason(exc: Exception) -> str:
    """Why no pairing code was given, in words for the owner (no English platform text)."""
    text = str(exc)
    if "cannot reach" in text:
        return (
            "chưa kết nối được tới máy chủ của nền tảng (mạng của máy chạy Eve), "
            "chưa cấp mã ghép. Thử lại sau ít phút."
        )
    if "not accepted" in text or re.search(r"HTTP 40[134]\b", text):
        return "nền tảng từ chối mã bot. Kiểm tra lại mã bot rồi thử lại, chưa cấp mã ghép."
    if re.search(r"HTTP (429|5\d\d)\b", text):
        return "nền tảng đang lỗi hoặc quá tải, chưa cấp mã ghép. Thử lại sau ít phút."
    return "bot chưa kết nối được. Kiểm tra lại mã bot rồi thử lại, chưa cấp mã ghép."


@dataclass
class PollState:
    """Per-channel polling state: which token the webhook was removed for, failure streak."""

    mark: str | None = None
    #: Mark before an outage reset it: the same token coming back is not a fresh start.
    resume: str | None = None
    failures: int = 0
    #: Message of the last failure (adapter messages never carry tokens or URLs).
    error: str | None = None
    #: The first polls after a restart: what the owner sent meanwhile is coming in.
    catching_up: bool = False
    #: A place to go on from may be saved (see ``_save_place``).
    kept: bool = True
    #: The channel is off: no look at the database before this moment (monotonic clock), unless
    #: ``written`` is no longer what :meth:`ChannelService._written` says.
    off_until: float = 0.0
    written: tuple[int, ...] = ()


@dataclass(frozen=True)
class PairingCode:
    """Shown once to the signed-in owner."""

    channel: str
    code: str
    expires_at: datetime


class ChannelService:
    """Manage channels and run inbound messages through the chat."""

    def __init__(
        self,
        db: Database,
        secrets_store: SecretStore,
        audit: AuditLog,
        chat: ChatService,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        accounts: Database | None = None,
        public_url: Callable[[], str | None] | None = None,
    ) -> None:
        self._db = db
        #: The public address: EVE_PUBLIC_URL or, since v0.1.0, the Remote access tunnel's.
        self._public_url = public_url
        # The owner's account lives in the core database (ADR 0012); ``db`` is the Brain's.
        self._accounts = accounts or db
        self._secrets = secrets_store
        self._audit = audit
        self._chat = chat
        self._settings = settings
        self.adapters: dict[str, ChannelAdapter] = {
            cls.id: cls(secrets_store, settings, transport) for cls in CHANNELS
        }
        self._seen = SeenCache()
        self._owner_limiter = RateLimiter(settings.channel_owner_rate_per_minute)
        self.webhook_limiter = RateLimiter(settings.channel_webhook_rate_per_minute)
        self._reject_audit = RateLimiter(20)
        #: Whether a chatbot uses a Zalo cá nhân account (set by the state).
        self.wake_ups_wanted: Callable[[], bool] = lambda: False
        self._check_limiter = RateLimiter(6)
        self._test_limiter = RateLimiter(6)
        self._locks: dict[str, asyncio.Lock] = {}
        self._pending: dict[str, int] = {}
        self._pair_fails: dict[str, dict[str, int]] = {name: {} for name in self.adapters}
        self._dummy_token = secrets.token_urlsafe(24)
        self._tasks: set[asyncio.Task[None]] = set()
        #: Live polling state per channel, so the Overview can show a channel that keeps failing.
        self._poll_states: dict[str, PollState] = {}
        #: Grows whenever a channel is switched on or off here.
        self._switches = 0
        file = make_url(db.url).database or ""
        #: The database file and its log: another process (the ``eve`` command) writes there too.
        self._db_files = [file, f"{file}-wal"] if file not in ("", ":memory:") else []
        #: When the Zalo link was last written (monotonic clock).
        self._zalo_linked_at = float("-inf")
        #: ``/b/<Brain id>`` in the webhook URLs shown (set by :class:`eve.state.AppState`).
        self.path_prefix = ""
        #: (label, channel service) of every other open Brain, set by :class:`eve.state.AppState`.
        self.peers: Callable[[], list[tuple[str, ChannelService]]] | None = None
        #: (channel id, bot token) -> which customer Chatbot account already uses that bot, in
        #: any Brain, or None. Set by :class:`eve.state.AppState` (v0.1.1).
        self.bot_in_use: Callable[[str, str], str | None] | None = None
        #: "Kết nối bằng nút đăng nhập" of Zalo OA and Messenger (v0.1.0).
        self.oauth = ChannelOAuth(self, transport)

    @property
    def settings(self) -> Settings:
        """Server settings (read by the sign-in helper)."""
        return self._settings

    @property
    def secrets(self) -> SecretStore:
        """This Brain's secret store."""
        return self._secrets

    @property
    def audit(self) -> AuditLog:
        """This Brain's audit log."""
        return self._audit

    def public_url(self) -> str | None:
        """The public HTTPS address of Eve, None when there is none."""
        if self._public_url is not None:
            return self._public_url()
        return self._settings.public_url

    # -- management ---------------------------------------------------------------------------

    def adapter(self, channel_id: str) -> ChannelAdapter:
        """The adapter for a channel id, or 404."""
        found = self.adapters.get(channel_id)
        if found is None:
            raise NotFoundError("channel not found")
        return found

    def webhook_path(self, channel_id: str, token: str) -> str:
        """URL path of a channel's webhook (with the Brain id, ADR 0012 section 4)."""
        return f"/webhooks{self.path_prefix}/ch/{channel_id}/{token}"

    def _row(self, session: Session, channel_id: str) -> ChannelState:
        self.adapter(channel_id)
        row = session.get(ChannelState, channel_id)
        if row is None:
            row = ChannelState(
                id=channel_id,
                enabled=False,
                path_token=secrets.token_urlsafe(24),
                pair_attempts=0,
                received_count=0,
                rejected_count=0,
            )
            session.add(row)
            session.flush()
        return row

    def _view(self, row: ChannelState) -> ChannelView:
        adapter = self.adapter(row.id)
        path = self.webhook_path(row.id, row.path_token)
        now = utcnow()
        return ChannelView(
            id=row.id,
            label=adapter.label,
            available=adapter.available,
            unavailable_reason=adapter.unavailable_reason,
            enabled=row.enabled,
            auto_webhook=adapter.auto_webhook,
            polling=self.polling_mode(adapter),
            can_check=adapter.can_check,
            needs_risk_ack=adapter.needs_risk_ack and not self._settings.zalo_personal_accept_risk,
            secrets=[adapter.secret_name(k) for k in adapter.required_secrets],
            missing_secrets=adapter.missing_secrets() if adapter.available else [],
            webhook_set=(
                adapter.secret_name("webhook_secret") in self._secrets.names()
                if adapter.auto_webhook
                else None
            ),
            owner_bound=row.owner_ref is not None,
            owner_label=row.owner_label,
            pairing_active=bool(
                row.pair_code_hash and row.pair_expires_at and row.pair_expires_at > now
            ),
            webhook_path=path,
            webhook_url=f"{base}{path}" if (base := self.public_url()) else None,
            received_count=row.received_count,
            rejected_count=row.rejected_count,
            last_received_at=row.last_received_at,
            poll_failures=state.failures if (state := self._poll_states.get(row.id)) else 0,
            poll_error=state.error if (state := self._poll_states.get(row.id)) else None,
            agent_slug=row.agent_slug,
            formats={
                adapter.secret_name(key): shape[0] for key, shape in adapter.secret_formats.items()
            },
        )

    def all(self) -> list[ChannelView]:
        """Every known channel, in plan order."""
        with self._db.session() as session:
            return [self._view(self._row(session, cls.id)) for cls in CHANNELS]

    def get(self, channel_id: str) -> ChannelView:
        """One channel."""
        with self._db.session() as session:
            return self._view(self._row(session, channel_id))

    def set_enabled(
        self, channel_id: str, enabled: bool, *, actor: str | None, accept_risk: bool = False
    ) -> ChannelView:
        """Switch a channel on or off. On needs every required secret.

        Zalo personal also needs ``accept_risk``, unless ``EVE_ZALO_PERSONAL_ACCEPT_RISK``
        already says so. The web sends it itself when the owner switches the channel on: there
        is no separate "I understand the risk" box (v0.1.1, owner 12/12/2026).
        """
        adapter = self.adapter(channel_id)
        risk = adapter.needs_risk_ack and enabled
        with _SWITCH_LOCK:
            view = self._switch(adapter, channel_id, enabled, accept_risk=accept_risk)
        self._audit.record(
            "channel.enable" if enabled else "channel.disable",
            "success",
            actor=actor,
            target=channel_id,
            details={"accept_risk": "request" if accept_risk else "config"} if risk else None,
        )
        return view

    def _switch(
        self, adapter: ChannelAdapter, channel_id: str, enabled: bool, *, accept_risk: bool
    ) -> ChannelView:
        """The checks and the write of :meth:`set_enabled`; the caller holds the switch lock."""
        risk = adapter.needs_risk_ack and enabled
        if enabled:
            if not adapter.available:
                raise ChannelError(adapter.unavailable_reason)
            if risk and (accept_risk or self._settings.zalo_personal_accept_risk):
                self._check_peers(adapter, None)  # before a link would point at this Brain
                self.zalo_link(force=True)
            missing = adapter.missing_secrets()
            if missing:
                raise ChannelError("set these secrets first: " + ", ".join(missing))
            if risk and not accept_risk and not self._settings.zalo_personal_accept_risk:
                raise RiskNotAcceptedError(
                    f"{adapter.label}: confirm that you understand the account-lock risk"
                )
            self._check_peers(adapter, self._identity(adapter))
            self._check_bots(adapter, self._identity(adapter))
        with self._db.session() as session:
            row = self._row(session, channel_id)
            row.enabled = enabled
            view = self._view(row)
        self._switches += 1
        return view

    @staticmethod
    def _identity(adapter: ChannelAdapter) -> str | None:
        return adapter.secret(adapter.identity_key) if adapter.identity_key else None

    def _check_peers(self, adapter: ChannelAdapter, identity: str | None) -> None:
        """Refuse a second Brain on the same bot or app, or a second Zalo personal (ADR 0012).

        The message names the other Brain but never the token.
        """
        if self.peers is None:
            return
        for label, other in self.peers():
            if not other.get(adapter.id).enabled:
                continue
            if adapter.one_brain_only:
                raise ChannelError(
                    f'{adapter.label} đang bật ở Bộ não "{label}"; hãy tắt ở đó trước'
                )
            theirs = self._identity(other.adapter(adapter.id))
            if identity and theirs and hmac.compare_digest(identity, theirs):
                raise ChannelError(
                    f'Bộ não "{label}" đang dùng bot {adapter.label} này; '
                    "mỗi bot hoặc ứng dụng chỉ phục vụ một Bộ não"
                )

    def _check_bots(self, adapter: ChannelAdapter, identity: str | None) -> None:
        """Refuse the owner's channel on a bot that a customer Chatbot already answers on.

        Both would read the same Telegram updates. The message never shows the token.
        """
        if self.bot_in_use is None or not identity or not identity.split(":", 1)[0]:
            return
        where = self.bot_in_use(adapter.id, identity)
        if where:
            raise ChannelError(
                f"Bot {adapter.label} này đang dùng cho Chatbot ({where}). Một bot chỉ phục vụ "
                "một việc: tạo bot khác cho kênh này, hoặc gỡ tài khoản đó khỏi Chatbot trước."
            )

    def check_secret(self, name: str, value: str) -> None:
        """Before a channel's bot token (or app id) changes.

        Another Brain on the same bot is checked while the channel is on; a customer Chatbot
        on the same bot is checked always (v0.1.1).
        """
        for adapter in self.adapters.values():
            key = adapter.identity_key
            if key and name == adapter.secret_name(key):
                if self.get(adapter.id).enabled:
                    self._check_peers(adapter, value)
                self._check_bots(adapter, value)

    async def begin_pairing(self, channel_id: str, *, actor: str | None) -> PairingCode:
        """A pairing code, but only while the bot answers the platform (v0.1.24).

        Without this check the owner got a code for a bot that was never connected (for example
        a token pasted without its bot id) and /pair went nowhere with no visible reason.
        """
        adapter = self.adapter(channel_id)
        if adapter.available and adapter.can_check and adapter.pair_needs_check:
            if adapter.missing_secrets():
                raise ChannelError(
                    f"{adapter.label}: chưa nhập mã bot nên chưa thể ghép tài khoản."
                )
            try:
                await adapter.check()
            except EveError as exc:
                await self._record("channel.pair_start", "failure", actor=actor, target=channel_id)
                raise ChannelError(f"{adapter.label}: {_pair_reason(exc)}") from None
        return self.start_pairing(channel_id, actor=actor)

    def start_pairing(self, channel_id: str, *, actor: str | None) -> PairingCode:
        """New one-time pairing code (replaces any earlier one)."""
        adapter = self.adapter(channel_id)
        if not adapter.available:
            raise ChannelError(adapter.unavailable_reason)
        code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(PAIR_LENGTH))
        expires = utcnow() + PAIR_TTL
        with self._db.session() as session:
            row = self._row(session, channel_id)
            row.pair_code_hash = _hash_code(code)
            row.pair_expires_at = expires
            row.pair_attempts = 0
        self._pair_fails[channel_id] = {}
        self._audit.record("channel.pair_start", "success", actor=actor, target=channel_id)
        return PairingCode(channel_id, code, expires)

    def unpair(self, channel_id: str, *, actor: str | None) -> ChannelView:
        """Forget the bound owner account. The channel then answers nobody."""
        with self._db.session() as session:
            row = self._row(session, channel_id)
            row.owner_ref = None
            row.owner_label = None
            row.conversation_id = None
            row.pair_code_hash = None
            row.pair_expires_at = None
            view = self._view(row)
        self._audit.record("channel.unpair", "success", actor=actor, target=channel_id)
        return view

    def rotate_path(self, channel_id: str, *, actor: str | None) -> ChannelView:
        """New random webhook path. The webhook must be registered again afterwards."""
        with self._db.session() as session:
            row = self._row(session, channel_id)
            row.path_token = secrets.token_urlsafe(24)
            view = self._view(row)
        if channel_id == "zalo_personal":
            self.zalo_link()  # the sidecar follows the new path within seconds
        self._audit.record("channel.rotate_path", "success", actor=actor, target=channel_id)
        return view

    async def session(self, channel_id: str) -> dict[str, object]:
        """Login state of a channel with its own session (Zalo personal).

        After a restart Eve asks the sidecar, which only reports changes on its own.
        """
        return await self.adapter(channel_id).refresh_session()

    async def _record(self, action: str, outcome: str, **kwargs: object) -> None:
        """Audit write off the event loop (SQLite commits block)."""
        await asyncio.to_thread(self._audit.record, action, outcome, **kwargs)  # type: ignore[arg-type]

    async def login(self, channel_id: str, *, actor: str | None) -> dict[str, object]:
        """Start the channel's interactive login (Zalo personal: QR shown in the web UI)."""
        adapter = self.adapter(channel_id)
        if not adapter.available:
            raise ChannelError(adapter.unavailable_reason)
        adapter.session()  # raises for channels without a login session
        if not (await asyncio.to_thread(self.get, channel_id)).enabled:
            # The sidecar reports the QR through the webhook, which refuses a disabled channel.
            raise ChannelError("turn the channel on before logging in")
        await adapter.login()
        await self._record("channel.login", "success", actor=actor, target=channel_id)
        return await adapter.refresh_session()

    async def logout(self, channel_id: str, *, actor: str | None) -> dict[str, object]:
        """End the channel's own login session and delete its stored login data."""
        adapter = self.adapter(channel_id)
        await adapter.logout()
        await self._record("channel.logout", "success", actor=actor, target=channel_id)
        return await adapter.refresh_session()

    async def register_webhook(self, channel_id: str, *, actor: str | None) -> ChannelView:
        """Ask the platform to send updates to ``EVE_PUBLIC_URL`` + the webhook path."""
        adapter = self.adapter(channel_id)
        if not adapter.available:
            raise ChannelError(adapter.unavailable_reason)
        view = await asyncio.to_thread(self.get, channel_id)
        if view.polling:
            # The channel fetches its own messages; setting a webhook would make Telegram refuse
            # the polls until the poll loop removed it again. Nothing to do (v0.1.22).
            return view
        if view.webhook_url is None:
            raise ChannelError("set EVE_PUBLIC_URL (the Cloudflare Tunnel address) first")
        try:
            await adapter.register_webhook(view.webhook_url)
        except EveError:
            await self._record("channel.webhook", "failure", actor=actor, target=channel_id)
            raise
        await self._record("channel.webhook", "success", actor=actor, target=channel_id)
        return view

    async def check(self, channel_id: str, *, actor: str | None) -> str:
        """Ask the platform which account the stored token belongs to (Telegram, Zalo Bot)."""
        adapter = self.adapter(channel_id)
        if not adapter.available:
            raise ChannelError(adapter.unavailable_reason)
        if not adapter.can_check:
            raise ChannelError(f"{adapter.label}: the token cannot be checked from Eve")
        wait = self._check_limiter.hit(channel_id)
        if wait:
            raise RateLimitedError("too many token checks", retry_after=wait)
        try:
            account = await adapter.check()
        except EveError:
            await self._record("channel.check", "failure", actor=actor, target=channel_id)
            raise
        await self._record("channel.check", "success", actor=actor, target=channel_id)
        return account

    async def send_test(self, channel_id: str, *, actor: str | None) -> None:
        """Send a short test message to the paired owner ("Gửi test").

        Only to the account bound by pairing, never to a chat ID typed in the UI, so the button
        cannot be used to message anyone else.
        """
        adapter = self.adapter(channel_id)
        if not adapter.available:
            raise ChannelError(adapter.unavailable_reason)
        with self._db.session() as session:
            row = self._row(session, channel_id)
            enabled, owner = row.enabled, row.owner_ref
        if not enabled:
            raise ChannelError(f"{adapter.label}: switch the channel on first")
        if owner is None:
            raise ChannelError(f"{adapter.label}: pair your account first")
        wait = self._test_limiter.hit(channel_id)
        if wait:
            raise RateLimitedError("too many test messages", retry_after=wait)
        if not await self.deliver(adapter, owner, TEST_TEXT):
            await self._record("channel.test", "failure", actor=actor, target=channel_id)
            raise ChannelError(f"{adapter.label}: the test message could not be sent")
        await self._record("channel.test", "success", actor=actor, target=channel_id)

    # -- Zalo personal accounts (M12a) --------------------------------------------------------

    def zalo(self) -> ZaloPersonalAdapter:
        """The Zalo personal adapter, or an error when the sidecar is not deployed."""
        adapter = self.adapters["zalo_personal"]
        if not isinstance(adapter, ZaloPersonalAdapter) or not adapter.available:
            raise ChannelError(adapter.unavailable_reason)
        return adapter

    async def zalo_accounts(self) -> list[dict[str, object]]:
        adapter = self.zalo()
        await asyncio.to_thread(self._require_zalo_free)
        return list(await self._zalo_when_up(adapter.accounts, fresh=self._zalo_just_linked()))

    async def zalo_account(self, account_id: str) -> dict[str, object]:
        return dict(await self.zalo().account_status(account_id))

    async def _zalo_audit(self, action: str, account_id: str | None, actor: str | None) -> None:
        target = f"zalo_personal:{account_id}" if account_id else "zalo_personal"
        await self._record(f"channel.zalo_account.{action}", "success", actor=actor, target=target)

    async def zalo_add(
        self, nickname: str, *, accept_risk: bool, actor: str | None
    ) -> dict[str, object]:
        """A new account and its QR login. The owner ticks "I understand the risk" every time,
        as in ma_nguon-mau (not yet official API: the account can be locked)."""
        if not accept_risk:
            raise ChannelError('Zalo cá nhân: tick "I understand the risk" first')
        adapter = self.zalo()
        await asyncio.to_thread(self._require_zalo_free)
        fresh = await asyncio.to_thread(self.zalo_link) or self._zalo_just_linked()
        view = await self._zalo_when_up(adapter.account_add, nickname, fresh=fresh)
        await self._zalo_audit("add", str(view["id"]), actor)
        return view

    # -- Zalo personal without setup (v0.1.0) ---------------------------------------------------

    def _zalo_elsewhere(self) -> str | None:
        """The label of another open Brain that has Zalo personal on (the link is that Brain's)."""
        if self.peers is None:
            return None
        return next(
            (label for label, other in self.peers() if other.get("zalo_personal").enabled), None
        )

    def _require_zalo_free(self) -> None:
        """Refuse account work while another Brain has Zalo personal on: the sidecar is linked to
        that Brain, so this one has no secret yet or a stale one. Says which Brain to go to."""
        if self.get("zalo_personal").enabled:
            return
        label = self._zalo_elsewhere()
        if label is not None:
            raise ZaloAccountError("other_brain", 409, brain=label)

    def zalo_link(self, *, force: bool = False) -> bool:
        """Link the Zalo sidecar to this Brain without any setup step (owner 10/12/2026, as in
        ma_nguon-mau): make the shared secret when the Brain has none (reusing the one already in
        the link, so the sidecar's encrypted logins stay readable) and write it, with this
        Brain's webhook path, to ``link.json`` in ``EVE_ZALO_LINK_DIR``.

        Only the Brain that has the channel on owns the link; another Brain may write it only
        while no Brain has the channel on, or with ``force`` (switching it on here, after the
        one-Brain check). True when the link changed: the sidecar starts using it within a few
        seconds. Never raises for the folder: without it the secret is set by hand, as before.
        """
        with _SWITCH_LOCK:
            return self._link_zalo(force)

    def _link_zalo(self, force: bool) -> bool:
        adapter = self.adapters.get("zalo_personal")
        folder = self._settings.zalo_link_dir
        if not isinstance(adapter, ZaloPersonalAdapter) or not adapter.available or folder is None:
            return False
        if not force and not self.get("zalo_personal").enabled and self._zalo_elsewhere():
            return False
        secret = adapter.secret("sidecar_secret")
        if not secret:
            secret = read_link(folder).get("secret") or secrets.token_hex(32)
            self._secrets.set(
                adapter.secret_name("sidecar_secret"),
                secret,
                description="Zalo cá nhân: internal key, made by Eve",
            )
        with self._db.session() as session:
            path = self.webhook_path(
                "zalo_personal", self._row(session, "zalo_personal").path_token
            )
        try:
            changed = write_link(folder, secret, path)
        except OSError as exc:
            logger.warning("zalo link not written: %s", type(exc).__name__)
            return False
        if changed:
            self._zalo_linked_at = time.monotonic()
            self._audit.record("channel.zalo_link", "success", target="zalo_personal")
        return changed

    def _zalo_just_linked(self) -> bool:
        """Whether the link was written a moment ago: the screen opens the QR code right after
        switching the channel on, before the sidecar has read the link."""
        return time.monotonic() - self._zalo_linked_at < ZALO_LINK_WAIT_S

    async def _zalo_when_up[T](
        self, call: Callable[..., Awaitable[T]], *args: Any, fresh: bool
    ) -> T:
        """Run an account command; right after a new link the sidecar needs a few seconds to
        read it (or restart), so a refusal for that reason is tried again for up to 20 s."""
        deadline = time.monotonic() + (ZALO_LINK_WAIT_S if fresh else 0)
        while True:
            try:
                return await call(*args)
            except ChannelSendError:
                if time.monotonic() >= deadline:
                    raise
            except ZaloAccountError as exc:
                if exc.details.get("reason") not in {"not_linked", "unauthenticated"}:
                    raise
                if time.monotonic() >= deadline:
                    raise
            await asyncio.sleep(1.0)

    async def zalo_login(self, account_id: str, *, actor: str | None) -> dict[str, object]:
        adapter = self.zalo()
        await asyncio.to_thread(self._require_zalo_free)
        view = await self._zalo_when_up(
            adapter.account_login, account_id, fresh=self._zalo_just_linked()
        )
        await self._zalo_audit("login", account_id, actor)
        return view

    async def zalo_cancel(self, account_id: str, *, actor: str | None) -> dict[str, object] | None:
        adapter = self.zalo()
        view = await adapter.account_cancel(account_id)
        await self._zalo_audit("cancel", account_id, actor)
        if view is None:  # a QR closed before any scan: the account is gone (v0.1.1 review)
            await self._zalo_off_when_empty(adapter, actor)
        return view

    async def zalo_rename(
        self, account_id: str, nickname: str, *, actor: str | None
    ) -> dict[str, object]:
        view = await self.zalo().account_rename(account_id, nickname)
        await self._zalo_audit("rename", account_id, actor)
        return view

    async def zalo_set_chat(self, account_id: str, *, actor: str | None) -> dict[str, object]:
        view = await self.zalo().account_chat(account_id)
        await self._zalo_audit("chat", account_id, actor)
        return view

    async def zalo_remove(self, account_id: str, *, actor: str | None) -> None:
        adapter = self.zalo()
        await adapter.account_remove(account_id)
        await self._zalo_audit("remove", account_id, actor)
        await self._zalo_off_when_empty(adapter, actor)

    async def _zalo_off_when_empty(self, adapter: ZaloPersonalAdapter, actor: str | None) -> None:
        """Switch the channel off once its last account is removed: it has nothing to talk
        through, and while it stays on no other Brain can use Zalo (owner 12/12/2026)."""
        if not (await asyncio.to_thread(self.get, "zalo_personal")).enabled:
            return
        try:
            left = await adapter.accounts()
        except EveError as exc:  # the removal is done; the switch stays as it is
            logger.warning("zalo accounts not listed: %s", type(exc).__name__)
            return
        if not left:
            await asyncio.to_thread(self.set_enabled, "zalo_personal", False, actor=actor)

    def owner_ref(self, channel_id: str) -> str | None:
        """The paired owner's sender id on a channel (None: not paired or channel off). Chatbots
        on the same Zalo nick leave this person to the owner channel (v0.0.3 Đợt 3 Q7)."""
        with self._db.session() as session:
            row = session.get(ChannelState, channel_id)
            return row.owner_ref if row is not None else None

    async def notify_owner(self, text: str) -> int:
        """Send a notice to the owner on every channel that is on and paired (M9 PR6 C5; every
        category the owner routes to channels since PR8, round 11 T4). Like "Gửi test", only
        to the account bound by pairing. Returns how many channels took it; a channel that
        fails is logged and audited by :meth:`deliver`."""
        with self._db.session() as session:
            rows = [
                (row.id, row.owner_ref)
                for row in session.scalars(select(ChannelState).where(ChannelState.enabled))
            ]
        sent = 0
        for channel_id, owner in rows:
            adapter = self.adapters.get(channel_id)
            if owner is None or adapter is None or not adapter.available:
                continue
            if await self.deliver(adapter, owner, text):
                sent += 1
        return sent

    async def send_owner(self, channel_id: str, text: str) -> bool:
        """Send ``text`` to the paired owner of ONE channel (a Team report back to the channel
        that gave the job, v0.0.3 Đợt 4 4B). Nothing when the channel is off or not paired."""
        with self._db.session() as session:
            row = session.get(ChannelState, channel_id)
            owner = row.owner_ref if row is not None and row.enabled else None
        adapter = self.adapters.get(channel_id)
        if owner is None or adapter is None or not adapter.available:
            return False
        return await self.deliver(adapter, owner, text)

    # -- inbound ------------------------------------------------------------------------------

    def _reject(self, channel_id: str, ip: str | None, reason: str) -> None:
        if channel_id not in self.adapters:
            return  # random ids in the URL must not fill the audit log or the limiter
        if not self._reject_audit.hit(f"{channel_id}:{reason}"):
            self._audit.record(
                "channel.receive",
                "failure",
                target=channel_id[:32],
                ip=ip,
                details={"reason": reason},
            )

    def _check_path(
        self, channel_id: str, token: str, *, in_use: bool = False
    ) -> tuple[ChannelAdapter | None, bool]:
        """Adapter and whether the token matches an enabled channel (constant-time compare).
        ``in_use``: the channel may be off, something else of Eve's lives on its account."""
        adapter = self.adapters.get(channel_id)
        expected, enabled = self._dummy_token, False
        if adapter is not None:
            with self._db.session() as session:
                row = session.get(ChannelState, channel_id)
                if row is not None:
                    expected, enabled = row.path_token, row.enabled
        token_ok = hmac.compare_digest(expected.encode(), token[:64].encode())
        on = enabled or in_use
        return adapter, token_ok and on and adapter is not None and adapter.available

    def handshake(
        self, channel_id: str, token: str, query: Mapping[str, str], *, ip: str | None = None
    ) -> str:
        """Platform GET verification (WhatsApp). Raises 401 when anything is wrong."""
        adapter, ok = self._check_path(channel_id, token)
        answer = adapter.handshake(query) if adapter is not None and ok else None
        if answer is None:
            self._reject(channel_id, ip, "handshake")
            raise AuthenticationError(GENERIC_ERROR)
        self._audit.record("channel.handshake", "success", target=channel_id, ip=ip)
        return answer

    def receive(
        self,
        channel_id: str,
        token: str,
        body: bytes,
        headers: Mapping[str, str],
        *,
        ip: str | None = None,
        now: float | None = None,
        hold: bool = False,
    ) -> list[Inbound]:
        """Verify one webhook call and return the new messages in it.

        ``hold`` (the Brain is paused): a genuine call gets 503 before its messages are marked
        as seen, so the platform's retry after the Brain runs again is handled.
        """
        wall = time.time() if now is None else now
        adapter = self.adapters.get(channel_id)
        try:
            verified = adapter is not None and adapter.verify(body, headers, wall)
        except Exception:  # a malformed request must get the same 401, never a 500
            verified = False
        # "New entries" of the Zalo sidecar carries no message; with the owner's channel off it is
        # still for the chatbots (RQA4-04). Everything else needs the channel to be on.
        wake_up = (
            verified
            and channel_id == "zalo_personal"
            and is_wake_up(body)
            and self.wake_ups_wanted()
        )
        adapter, ok = self._check_path(channel_id, token, in_use=wake_up)
        if adapter is not None and self.polling_mode(adapter):
            ok = False  # the platform no longer posts here: close the old webhook (review L1)
        if not (ok and verified) or adapter is None:
            if adapter is not None:
                with self._db.session() as session:
                    row = session.get(ChannelState, channel_id)
                    if row is not None:
                        row.rejected_count += 1
            self._reject(channel_id, ip, "signature")
            raise AuthenticationError(GENERIC_ERROR)
        if hold:
            raise BrainPausedError("Brain is paused; try again later", retry_after=PAUSE_RETRY)
        try:
            messages = adapter.parse(body)
        except ValueError:
            messages = []
        return self._accept(channel_id, messages)

    def _accept(self, channel_id: str, messages: list[Inbound]) -> list[Inbound]:
        """Drop repeats (by message id) and count what is new."""
        fresh = [
            m
            for m in messages
            if m.sender_id and (not m.message_id or self._seen.add(f"{channel_id}:{m.message_id}"))
        ]
        with self._db.session() as session:
            row = session.get(ChannelState, channel_id)
            if row is not None:
                row.received_count += len(fresh)
                row.last_received_at = utcnow()
        return fresh

    # -- long polling (no public address) ------------------------------------------------------

    def polling_mode(self, adapter: ChannelAdapter) -> bool:
        """Whether the channel fetches its messages itself instead of using a webhook.

        Telegram polls even with a public address (``poll_always``, v0.1.22): its webhook
        depended on the address being reachable from Telegram, and when it was not the owner's
        "/pair" never arrived."""
        return (
            adapter.can_poll
            and adapter.available
            and self._settings.channel_polling
            and (adapter.poll_always or not self.public_url())
        )

    def poll_candidates(self) -> list[str]:
        """Channels that may poll at some point: their loop idles while there is an address."""
        return [
            cid
            for cid, adapter in self.adapters.items()
            if adapter.can_poll and adapter.available and self._settings.channel_polling
        ]

    async def address_changed(self) -> None:
        """The public address changed: switched-on Telegram and Zalo Bot register their webhook
        at the new one (the platform would keep sending to the old address otherwise)."""
        for cid, adapter in self.adapters.items():
            if not adapter.auto_webhook or not adapter.available or adapter.missing_secrets():
                continue
            if self.polling_mode(adapter):
                continue  # it fetches its own messages: a webhook would only block the polls
            try:
                if not (await asyncio.to_thread(self.get, cid)).enabled:
                    continue
                await self.register_webhook(cid, actor=None)
            except EveError as exc:
                logger.warning(
                    "webhook not registered at the new address",
                    extra={"channel": cid, "code": exc.code},
                )

    def pollable(self) -> list[str]:
        """Channels that poll while they are switched on."""
        return [cid for cid, adapter in self.adapters.items() if self.polling_mode(adapter)]

    def _poll_token(self, channel_id: str) -> str | None:
        """The bot token when the channel should poll right now (on, set up), else None."""
        adapter = self.adapter(channel_id)
        if not self.polling_mode(adapter) or adapter.missing_secrets():
            return None
        return adapter.secret("bot_token") if self._is_on(channel_id) else None

    def _written(self) -> tuple[int, ...]:
        """Changes whenever a channel may have been switched, without asking the database."""
        marks = [self._switches]
        for file in self._db_files:
            with contextlib.suppress(OSError):
                info = os.stat(file)
                marks += [info.st_mtime_ns, info.st_size]
        return tuple(marks)

    def _is_on(self, channel_id: str) -> bool:
        with self._db.session() as session:
            row = session.get(ChannelState, channel_id)
            return row is not None and row.enabled

    def _place_name(self, channel_id: str) -> str:
        """The key of the saved polling place in the core database's settings documents."""
        return f"poll:{self.path_prefix.rsplit('/', 1)[-1]}:{channel_id}"[:32]

    def _poll_place(self, channel_id: str, mark: str) -> tuple[bool, int | None]:
        """Whether this channel polled with this token before Eve last stopped, and the next
        update it was to ask for."""
        with self._accounts.session() as session:
            row = session.get(ModelsSettingRecord, self._place_name(channel_id))
            data = row.data if row is not None else "{}"
        try:
            saved = json.loads(data)
            if saved.get("mark") != mark:
                return False, None
            offset, at = saved.get("offset"), float(saved.get("at") or 0)
        except (ValueError, TypeError, AttributeError):
            return False, None
        usable = isinstance(offset, int) and 0 <= time.time() - at < POLL_OFFSET_KEEP
        return True, offset if usable else None

    def _save_place(self, channel_id: str, mark: str | None, offset: int | None = None) -> None:
        """Remember where polling is, for the next start of Eve; ``mark`` None: the channel is
        off or no longer polls, so its next start is a fresh one."""
        name = self._place_name(channel_id)
        with self._accounts.session() as session:
            row = session.get(ModelsSettingRecord, name)
            if mark is None:
                if row is not None:
                    session.delete(row)
                return
            data = json.dumps({"mark": mark, "offset": offset, "at": int(time.time())})
            if row is None:
                session.add(ModelsSettingRecord(name=name, data=data, updated_by="channels"))
            else:
                row.data = data

    async def poll_once(self, channel_id: str, state: PollState) -> float:
        """One long poll. Returns how long to wait before the next one, in seconds."""
        adapter = self.adapter(channel_id)
        written = self._written()
        if written == state.written and time.monotonic() < state.off_until:
            return load.look_again(POLL_IDLE_SECONDS)
        try:
            token = await asyncio.to_thread(self._poll_token, channel_id)
            if token is None:
                state.mark = state.resume = None
                state.failures = 0
                state.error = None
                if state.kept:
                    await asyncio.to_thread(self._save_place, channel_id, None)
                    state.kept = False
                if not await asyncio.to_thread(self._is_on, channel_id):
                    state.written = written
                    state.off_until = time.monotonic() + POLL_OFF_RECHECK
                return load.look_again(POLL_IDLE_SECONDS)
            mark = hashlib.sha256(token.encode()).hexdigest()
            if state.mark != mark:
                # First poll since the channel came on or the token changed.
                # After an outage or a restart with the same token, keep what the owner sent
                # meanwhile.
                known, offset = await asyncio.to_thread(self._poll_place, channel_id, mark)
                resumed = state.resume == mark
                await adapter.start_polling(fresh=not (known or resumed))
                if known and not resumed:
                    state.catching_up = True
                    if adapter.poll_offset is None:
                        adapter.poll_offset = offset
                if not known:
                    await asyncio.to_thread(self._save_place, channel_id, mark)
                state.kept = True
                state.mark, state.resume = mark, None
                await self._record("channel.poll_start", "success", target=channel_id)
            started = time.monotonic()
            messages = await adapter.poll()
        except (ChannelError, ChannelSendError) as exc:
            state.failures += 1
            state.error = str(exc)[:200] or exc.code
            if state.failures == 1:
                logger.warning("channel poll failed", extra={"channel": channel_id})
                await self._record(
                    "channel.poll", "failure", target=channel_id, details={"code": exc.code}
                )
            if state.failures >= POLL_RESTART_AFTER:
                # Still failing: remove the webhook again (someone may have set one), keeping
                # the messages the owner sent meanwhile (independent review, 26/11).
                if state.mark is not None:
                    state.resume = state.mark
                state.mark = None
            return float(min(POLL_MAX_BACKOFF, 2 ** min(state.failures, 6)))
        state.failures = 0
        state.error = None
        if not messages:
            state.catching_up = False
        if not messages and time.monotonic() - started < POLL_MIN_SECONDS:
            # The platform answered at once instead of holding the call: do not spin (review L3).
            return POLL_MIN_SECONDS
        if messages and await asyncio.to_thread(self._poll_token, channel_id) is not None:
            # Checked again: the owner may have switched the channel off during the wait.
            fresh = await asyncio.to_thread(self._accept, channel_id, messages)
            if state.catching_up:
                fresh = await self._leave_late(adapter, fresh)
            await self._work_off(channel_id, fresh, state.mark)
            if adapter.poll_offset is not None:
                await asyncio.to_thread(
                    self._save_place, channel_id, state.mark, adapter.poll_offset
                )
        return 0.0

    async def _work_off(self, channel_id: str, messages: list[Inbound], mark: str | None) -> None:
        """Hand the messages of one poll over one by one; back when the last one has begun.

        The place moves past a message at the moment work on it begins (RQA4-01): it is never
        acted on twice after a restart, and those still waiting behind it are read again. The
        next poll, which makes the platform forget them, comes only after this."""
        for message in messages:
            begun = asyncio.Event()

            async def note(place: int | None = message.place, begun: asyncio.Event = begun) -> None:
                try:
                    if place is not None:
                        await asyncio.to_thread(self._save_place, channel_id, mark, place)
                except SQLAlchemyError:  # the message itself matters more than the note
                    logger.warning("channel place not saved", extra={"channel": channel_id})
                finally:
                    begun.set()

            def over(_: asyncio.Task[None], begun: asyncio.Event = begun) -> None:
                begun.set()  # it may have failed before its turn

            if self.reserve(channel_id):
                task = asyncio.create_task(self.handle(channel_id, message, note))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
                task.add_done_callback(over)
                await begun.wait()

    async def _leave_late(self, adapter: ChannelAdapter, messages: list[Inbound]) -> list[Inbound]:
        """After a restart: the messages still worth an answer. An Eve that was off for long does
        not act on old orders one by one; the owner is told once how many were left."""
        before = time.time() - POLL_LATE_SECONDS
        late = [m for m in messages if m.sent_at is not None and m.sent_at < before]
        if not late:
            return messages
        owner = await asyncio.to_thread(self.owner_ref, adapter.id)
        if count := sum(m.sender_id == owner for m in late):
            await self.deliver(adapter, late[-1].chat_id, LATE_TEXT.format(count=count))
        return [m for m in messages if m not in late]

    def cancel_pending(self) -> None:
        """Stop messages still being answered (shutdown)."""
        for task in list(self._tasks):
            task.cancel()

    async def poll_loop(self, channel_id: str) -> None:
        """Poll one channel until cancelled (started by the app for each pollable channel)."""
        state = PollState()
        self._poll_states[channel_id] = state
        while True:
            try:
                wait = await self.poll_once(channel_id, state)
            except asyncio.CancelledError:
                raise
            except Exception:  # never let one bad answer stop the channel for good
                logger.exception("channel poll loop error", extra={"channel": channel_id})
                wait = POLL_MAX_BACKOFF
            if wait:
                await asyncio.sleep(wait)

    def _decide(self, channel_id: str, message: Inbound) -> tuple[Decision, str | None]:
        """Owner, pairing attempt or stranger. Returns the decision and the conversation id."""
        with self._db.session() as session:
            row = self._row(session, channel_id)
            if row.owner_ref is not None and hmac.compare_digest(
                row.owner_ref.encode(), message.sender_id.encode()
            ):
                return Decision.OWNER, row.conversation_id
            match = _PAIR.match(message.text or "")
            active = row.pair_code_hash and row.pair_expires_at and row.pair_expires_at > utcnow()
            if match is None or not active or row.pair_code_hash is None:
                return Decision.IGNORE, None
            fails = self._pair_fails[channel_id]
            fails_key = message.sender_id[:128]
            if fails.get(fails_key, 0) >= PAIR_MAX_ATTEMPTS:
                return Decision.IGNORE, None
            if hmac.compare_digest(_hash_code(match.group(1)), row.pair_code_hash):
                row.owner_ref = message.sender_id[:128]
                row.owner_label = message.sender_name
                row.conversation_id = None
                row.pair_code_hash = None
                row.pair_expires_at = None
                row.pair_attempts = 0
                fails.clear()
                outcome = Decision.PAIRED
            else:
                # Counted per sender: a stranger cannot use up the owner's attempts.
                row.pair_attempts += 1
                if len(fails) >= PAIR_MAX_SENDERS and fails_key not in fails:
                    return Decision.IGNORE, None
                fails[fails_key] = fails.get(fails_key, 0) + 1
                outcome = Decision.PAIR_FAILED
        self._audit.record(
            "channel.pair",
            "success" if outcome is Decision.PAIRED else "failure",
            actor=f"channel:{channel_id}",
            target=channel_id,
        )
        return outcome, None

    def _set_conversation(self, channel_id: str, conversation_id: str | None) -> None:
        with self._db.session() as session:
            self._row(session, channel_id).conversation_id = conversation_id

    def _owner_user_id(self) -> int | None:
        with self._accounts.session() as session:
            return session.scalar(
                select(User.id)
                .where(User.role == "owner", User.is_active.is_(True))
                .order_by(User.id)
                .limit(1)
            )

    def reserve(self, channel_id: str) -> bool:
        """Claim a queue slot for one message; ``False`` when the channel queue is full."""
        pending = self._pending.get(channel_id, 0)
        if pending >= MAX_PENDING:
            logger.warning("channel queue full, message dropped", extra={"channel": channel_id})
            return False
        self._pending[channel_id] = pending + 1
        return True

    async def handle(
        self,
        channel_id: str,
        message: Inbound,
        begins: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Process one verified message. Messages of a channel run one at a time, in order.

        The caller must have claimed a slot with :meth:`reserve`. ``begins`` runs when it is this
        message's turn, before anything is done for it.
        """
        lock = self._locks.setdefault(channel_id, asyncio.Lock())
        try:
            async with lock:
                if begins is not None:
                    await begins()
                await self._handle(channel_id, message)
        except Exception:
            logger.exception("channel message failed", extra={"channel": channel_id})
        finally:
            self._pending[channel_id] = max(self._pending.get(channel_id, 1) - 1, 0)

    async def _handle(self, channel_id: str, message: Inbound) -> None:
        adapter = self.adapter(channel_id)
        decision, conversation_id = await asyncio.to_thread(self._decide, channel_id, message)
        if decision is Decision.IGNORE:
            await asyncio.to_thread(self._reject, channel_id, None, "not_owner")
            return
        if decision is Decision.PAIRED:
            await self.deliver(adapter, message.chat_id, PAIRED_TEXT)
            return
        if decision is Decision.PAIR_FAILED:
            return  # silent: a reply would tell strangers that pairing is open
        if message.text is None:
            await self.deliver(adapter, message.chat_id, UNSUPPORTED_TEXT)
            return
        wait = self._owner_limiter.hit(channel_id)
        if wait:
            await self.deliver(adapter, message.chat_id, SLOW_DOWN_TEXT.format(wait=wait))
            return
        command = message.text.strip().split(maxsplit=1)[0].lower() if message.text.strip() else ""
        if command in {"/start", "/help"}:
            await self.deliver(adapter, message.chat_id, HELP_TEXT)
            return
        if command == "/new":
            await asyncio.to_thread(self._set_conversation, channel_id, None)
            await self.deliver(adapter, message.chat_id, NEW_CONVERSATION_TEXT)
            return
        answer = await self.ask(channel_id, message.text, conversation_id)
        await self.deliver(adapter, message.chat_id, answer)

    # -- the Trợ lý that answers (v0.1.2) --------------------------------------------------------

    def set_agent(self, channel_id: str, slug: str | None, *, actor: str | None) -> ChannelView:
        """Which Trợ lý answers the owner on this channel; None: Eve herself. The next
        message starts a new chat, so the choice takes effect at once."""
        if slug:
            self._check_agent(slug)
        with self._db.session() as session:
            row = self._row(session, channel_id)
            if row.agent_slug != (slug or None):
                row.agent_slug = slug or None
                row.conversation_id = None
            view = self._view(row)
        self._audit.record(
            "channel.agent",
            "success",
            actor=actor,
            target=channel_id,
            details={"agent": slug or ""},
        )
        return view

    def _check_agent(self, slug: str) -> None:
        """:class:`NotFoundError` when this Brain has no such Trợ lý."""
        if self._chat.persona is None:
            raise NotFoundError("assistant not found", slug=slug)
        self._chat.persona.check(f"agent:{slug}")

    def _persona_for(self, channel_id: str) -> tuple[str | None, str | None]:
        """``(persona, notice)`` for the next message. A Trợ lý that was deleted hands the
        channel back to Eve, and the owner is told once."""
        with self._db.session() as session:
            slug = self._row(session, channel_id).agent_slug
        if not slug:
            return None, None
        try:
            self._check_agent(slug)
        except NotFoundError:
            self.set_agent(channel_id, None, actor="system")
            return None, AGENT_GONE_TEXT
        return f"agent:{slug}", None

    async def ask(self, channel_id: str, text: str, conversation_id: str | None) -> str:
        """Run one chat turn for the owner and return the final text."""
        user_id = await asyncio.to_thread(self._owner_user_id)
        if user_id is None:
            return NO_OWNER_TEXT
        notice = None
        try:
            persona, notice = await asyncio.to_thread(self._persona_for, channel_id)
            if notice:
                conversation_id = None
            if conversation_id and persona != await asyncio.to_thread(
                self._chat.persona_of, user_id, conversation_id
            ):
                conversation_id = None  # the choice changed while that chat was running
            answer = await self._ask(channel_id, user_id, text, conversation_id, persona)
        except NotFoundError:
            # The owner deleted the conversation in the web UI: start a new one.
            persona, notice = await asyncio.to_thread(self._persona_for, channel_id)
            answer = await self._ask(channel_id, user_id, text, None, persona)
        except EveError as exc:
            answer = f"Eve không xử lý được tin nhắn: {exc.message}"
        return f"{notice}\n\n{answer}" if notice else answer

    async def _ask(
        self,
        channel_id: str,
        user_id: int,
        text: str,
        conversation_id: str | None,
        persona: str | None = None,
    ) -> str:
        cancel = CancelToken()
        loop = asyncio.get_running_loop()
        timer = loop.call_later(self._settings.channel_reply_timeout_seconds, cancel.cancel)
        parts: list[str] = []
        try:
            async for event in self._chat.reply(
                user_id,
                text,
                conversation_id=conversation_id,
                cancel=cancel,
                actor=f"channel:{channel_id}",
                tool_mode=self._tool_mode(),
                persona=persona,
            ):
                kind = event.get("type")
                if kind == "start" and event.get("conversation_id") != conversation_id:
                    started = str(event["conversation_id"])
                    await asyncio.to_thread(self._set_conversation, channel_id, started)
                    if persona:
                        # The Trợ lý's history says which channel the chat came from.
                        label = self.adapter(channel_id).label
                        with contextlib.suppress(EveError):
                            await asyncio.to_thread(
                                self._chat.update,
                                user_id,
                                started,
                                title=f"{label} · {event.get('title', '')}",
                            )
                elif kind == "delta":
                    parts.append(str(event.get("text", "")))
                elif kind == "error":
                    return f"Eve gặp lỗi: {event.get('message', '')}"
        finally:
            timer.cancel()
        if cancel.cancelled:
            return TIMEOUT_TEXT
        return "".join(parts).strip() or "(Eve không có câu trả lời.)"

    def _tool_mode(self) -> Mode:
        """Channel tool mode, never above the global default (channels are less trusted)."""
        channel = Mode(self._settings.channel_tool_mode)
        default = Mode(self._settings.tools_default_mode)
        return min(channel, default, key=lambda mode: RANK[mode.value])

    async def deliver(self, adapter: ChannelAdapter, chat_id: str, text: str) -> bool:
        """Send a reply in chunks the platform accepts. Failures are logged and audited."""
        try:
            for chunk in split_text(text, adapter.max_text):
                await adapter.send(chat_id, chunk)
        except (ChannelSendError, ChannelError) as exc:
            logger.warning("channel send failed", extra={"channel": adapter.id, "code": exc.code})
            await self._record(
                "channel.send", "failure", target=adapter.id, details={"code": exc.code}
            )
            return False
        return True
