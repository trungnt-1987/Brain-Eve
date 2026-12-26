# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Common pieces of every messaging channel adapter (EVE-046).

An adapter knows one platform: how to verify that a webhook call really comes from it, how
to read the owner's text out of the payload and how to send a reply. Everything else
(owner binding, pairing, rate limits, replay protection, the chat turn) lives in
:mod:`eve.channels.service` so every channel follows the same rules.

Platform tokens live in the encrypted secret store under ``channel.<id>.<key>`` and are set by
the owner with ``eve secret set``. They never appear in logs or error messages: HTTP errors
are turned into :class:`ChannelSendError` without the request URL (Telegram and Zalo Bot put
the bot token in the URL path).
"""

from __future__ import annotations

import logging
import re
import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

import httpx

from eve.core.config import Settings
from eve.core.errors import EveError, NotFoundError
from eve.core.tls import shared_tls
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.channels")

USER_AGENT = "Eve-One (self-hosted assistant)"
HTTP_TIMEOUT = 20.0
#: Long-polling wait the platform may hold a getUpdates call open for, in seconds.
POLL_SECONDS = 25


class ChannelError(EveError):
    """Channel misconfigured or unavailable."""

    code = "channel_error"


class ChannelSendError(EveError):
    """The platform refused or did not answer. Never carries tokens or URLs."""

    status_code = 502
    code = "channel_send_failed"


@dataclass(frozen=True)
class Inbound:
    """One message from a platform user, already verified as coming from the platform.

    ``text`` is None for content Eve does not read yet (photos, stickers, voice).
    """

    sender_id: str
    chat_id: str
    message_id: str
    text: str | None
    sender_name: str | None = None
    #: When the platform took the message (Unix seconds), if it says so.
    sent_at: float | None = None
    #: Where polling goes on after this message, for a platform that keeps a read position.
    place: int | None = None


_DIGITS = re.compile(r"[0-9]{1,16}")


def ascii_int(value: object) -> int | None:
    """Parse a timestamp or size made of ASCII digits only; anything else gives ``None``.

    ``str.isdigit`` also accepts characters such as ``"²"`` that ``int`` rejects, which would
    turn a forged header into an HTTP 500 instead of the uniform 401.
    """
    text = str(value)
    return int(text) if _DIGITS.fullmatch(text) else None


def text_units(text: str) -> int:
    """Length as the platforms count it: UTF-16 code units (an emoji counts as 2)."""
    return len(text.encode("utf-16-le")) // 2


def _fit(text: str, limit: int) -> int:
    """Largest index ``i`` with ``text_units(text[:i]) <= limit``."""
    units = 0
    for index, char in enumerate(text):
        units += 2 if ord(char) > 0xFFFF else 1
        if units > limit:
            return index
    return len(text)


def split_text(text: str, limit: int) -> list[str]:
    """Split a reply into chunks of at most ``limit`` UTF-16 units, preferring line breaks."""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    while text_units(text) > limit:
        room = max(_fit(text, limit), 1)
        cut = text.rfind("\n", 0, room)
        if cut < room // 2:
            cut = text.rfind(" ", 0, room)
        if cut < room // 2:
            cut = room
        chunks.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        chunks.append(text)
    return chunks


class SeenCache:
    """Remembers recently seen message ids for ``ttl`` seconds (bounded, thread-safe).

    Platforms retry a webhook when Eve answers slowly; this stops the same message from
    producing two replies, and stops a captured request from being replayed.
    """

    def __init__(self, ttl: float = 24 * 3600, size: int = 20_000) -> None:
        self.ttl = ttl
        self.size = size
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, key: str, now: float | None = None) -> bool:
        """True if ``key`` is new (and remember it); False if already seen."""
        now = time.monotonic() if now is None else now
        with self._lock:
            while self._seen:
                oldest, seen_at = next(iter(self._seen.items()))
                if seen_at > now - self.ttl and len(self._seen) < self.size:
                    break
                del self._seen[oldest]
            if key in self._seen:
                return False
            self._seen[key] = now
            return True


class ChannelAdapter(ABC):
    """One messaging platform."""

    id: ClassVar[str]
    label: ClassVar[str]
    #: Longest text the platform accepts in one message.
    max_text: ClassVar[int] = 2000
    #: Secret keys (after ``channel.<id>.``) the owner must set before enabling.
    required_secrets: ClassVar[tuple[str, ...]] = ()
    #: Optional secret keys the owner may also set (stored by the sign-in button, v0.1.0).
    extra_secrets: ClassVar[tuple[str, ...]] = ()
    #: Display names of the required secrets (shown in the web UI, round 6 D1).
    secret_labels: ClassVar[dict[str, str]] = {}
    #: Secret key -> (``fullmatch`` pattern, message) for a value with a known shape (v0.1.24).
    secret_formats: ClassVar[dict[str, tuple[str, str]]] = {}
    #: Whether Eve can register its webhook URL with the platform by API.
    auto_webhook: ClassVar[bool] = False
    #: Whether :meth:`check` can ask the platform which account the token belongs to.
    can_check: ClassVar[bool] = False
    #: "Lấy mã ghép" first asks the platform whether the bot answers (v0.1.24, Telegram only).
    pair_needs_check: ClassVar[bool] = False
    #: Whether Eve can fetch messages itself (long polling) when it has no public address.
    can_poll: ClassVar[bool] = False
    #: Poll even when Eve has a public address, like ma_nguon-mau's Telegram bot (v0.1.22): no
    #: webhook to register and nothing has to reach Eve from outside (Cloudflare Access, tunnel),
    #: so the owner's "/pair" always arrives. Only with ``can_poll`` and EVE_CHANNEL_POLLING on.
    poll_always: ClassVar[bool] = False
    #: The next update to ask for while polling, for a platform that numbers them (kept across
    #: a restart); None until the first answer.
    poll_offset: int | None = None
    #: Whether switching the channel on needs the owner's "I understand the risk" (round 6 D3).
    needs_risk_ack: ClassVar[bool] = False
    #: The secret that names the bot or app on the platform. Two Brains may not switch on the
    #: same one: the platform delivers to one webhook and lets one client poll (ADR 0012).
    identity_key: ClassVar[str | None] = None
    #: Only one Brain may have this channel on at all (Zalo personal: one sidecar, one account).
    one_brain_only: ClassVar[bool] = False
    #: False when the channel is switched off by configuration (Zalo personal by default).
    available: bool = True
    #: Why the channel is unavailable, shown to the owner.
    unavailable_reason: str = ""

    def __init__(
        self,
        secrets: SecretStore,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._secrets = secrets
        self._settings = settings
        self._transport = transport

    # -- secrets --------------------------------------------------------------------------

    @classmethod
    def secret_name(cls, key: str) -> str:
        """Full secret store name of one of this channel's secrets."""
        return f"channel.{cls.id}.{key}"

    def secret(self, key: str) -> str | None:
        """A secret value, or None if not set."""
        try:
            return self._secrets.get(self.secret_name(key))
        except NotFoundError:
            return None

    def missing_secrets(self) -> list[str]:
        """Required secret names that are not set yet."""
        have = set(self._secrets.names())
        return [
            self.secret_name(k) for k in self.required_secrets if self.secret_name(k) not in have
        ]

    def require(self, key: str) -> str:
        """A secret that must exist for the current operation."""
        value = self.secret(key)
        if not value:
            raise ChannelError(f"{self.secret_name(key)} is not set; set it on the Channels screen")
        return value

    # -- platform behaviour ---------------------------------------------------------------

    @abstractmethod
    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        """True only if the request is signed or authenticated by the platform."""

    @abstractmethod
    def parse(self, body: bytes) -> list[Inbound]:
        """Owner-relevant messages in a verified payload (may be empty)."""

    @abstractmethod
    async def send(self, chat_id: str, text: str) -> None:
        """Send one text message (already within ``max_text``)."""

    def handshake(self, query: Mapping[str, str]) -> str | None:
        """Answer a platform's GET verification request, or None to refuse."""
        return None

    def session(self) -> dict[str, Any]:
        """Login state of channels that hold their own session (Zalo personal)."""
        raise ChannelError(f"{self.label} has no login session")

    async def refresh_session(self) -> dict[str, Any]:
        """Like :meth:`session`, but may ask the platform when the state is not known."""
        return self.session()

    async def login(self) -> None:
        """Start an interactive login (Zalo personal QR)."""
        raise ChannelError(f"{self.label} has no login session")

    async def logout(self) -> None:
        """End the channel's own login session."""
        raise ChannelError(f"{self.label} has no login session")

    async def register_webhook(self, url: str) -> None:
        """Tell the platform where to send updates (only if ``auto_webhook``)."""
        raise ChannelError(f"{self.label}: set the webhook URL in the platform's console")

    async def check(self) -> str:
        """Ask the platform which account the stored token belongs to (only if ``can_check``)."""
        raise ChannelError(f"{self.label}: the token cannot be checked from Eve")

    async def start_polling(self, *, fresh: bool = True) -> None:
        """Remove the platform webhook so long polling works (only if ``can_poll``).

        ``fresh``: the channel just came on or got a new token, so messages sent before are
        skipped. ``False`` after a network outage or a restart of Eve: messages sent meanwhile
        are still answered.
        """
        raise ChannelError(f"{self.label}: polling is not supported")

    async def poll(self) -> list[Inbound]:
        """Wait up to :data:`POLL_SECONDS` for new private messages (only if ``can_poll``)."""
        raise ChannelError(f"{self.label}: polling is not supported")

    # -- HTTP -----------------------------------------------------------------------------

    def client(self, read_timeout: float = HTTP_TIMEOUT) -> httpx.AsyncClient:
        """HTTP client: fixed timeouts, no redirects (a redirect could leak the token)."""
        return httpx.AsyncClient(
            timeout=httpx.Timeout(read_timeout, connect=10.0),
            headers={"User-Agent": USER_AGENT},
            transport=self._transport,
            follow_redirects=False,
            verify=shared_tls(),
        )

    async def request_json(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        content: bytes | None = None,
        data: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        action: str = "request",
        read_timeout: float = HTTP_TIMEOUT,
        empty_on: frozenset[int] = frozenset(),
    ) -> dict[str, Any]:
        """Call the platform and return its JSON object. Errors never include the URL.

        ``empty_on``: HTTP statuses that mean "nothing new" (a long poll that timed out) and
        give ``{}`` instead of an error.
        """
        try:
            async with self.client(read_timeout) as client:
                response = await client.request(
                    method, url, json=json_body, content=content, data=data, headers=headers
                )
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
            # InvalidURL is not an HTTPError (e.g. a token pasted with a newline); a non-ASCII
            # value in a header raises UnicodeEncodeError.
            logger.warning(
                "channel http failure",
                extra={"channel": self.id, "action": action, "error": type(exc).__name__},
            )
            raise ChannelSendError(f"{self.label}: cannot reach the platform") from None
        if response.status_code in empty_on:
            return {}
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if response.status_code >= 400 or not isinstance(payload, dict):
            logger.warning(
                "channel http error",
                extra={"channel": self.id, "action": action, "status": response.status_code},
            )
            raise ChannelSendError(
                f"{self.label}: the platform refused the {action} (HTTP {response.status_code})"
            )
        return payload
