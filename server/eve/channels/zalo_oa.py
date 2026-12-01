# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo Official Account adapter, official Open API v3 (EVE-049).

Webhook authentication: Zalo signs every event with
``X-ZEvent-Signature: mac=<sha256(app_id + raw_body + timestamp + oa_secret_key)>``, where
``app_id`` and ``timestamp`` come from the body. Eve also checks that ``app_id`` is its own
app and that the timestamp is recent (stops replays of captured events).

Access tokens are short-lived (about 25 hours) and the refresh token can be used only once,
so Eve refreshes on demand and stores both new tokens immediately.

Secrets (all set by the owner except the rotated tokens):

* ``channel.zalo_oa.app_id`` and ``channel.zalo_oa.app_secret`` (Zalo app, for token refresh)
* ``channel.zalo_oa.oa_secret_key`` (OA webhook secret, for signatures)
* ``channel.zalo_oa.access_token`` and ``channel.zalo_oa.refresh_token`` (OAuth, rotated)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from collections.abc import Mapping
from typing import Any, ClassVar

from eve.channels.base import (
    ChannelAdapter,
    ChannelError,
    ChannelSendError,
    Inbound,
    ascii_int,
)

SEND_URL = "https://openapi.zalo.me/v3.0/oa/message/cs"
TOKEN_URL = "https://oauth.zaloapp.com/v4/oa/access_token"  # noqa: S105  # nosec B105 - endpoint URL
HEADER = "x-zevent-signature"
#: Zalo error codes meaning the access token is invalid or expired.
TOKEN_ERRORS = frozenset({-216, -124, -204})


def zalo_oa_signature(app_id: str, body: bytes, timestamp: str, oa_secret_key: str) -> str:
    """Header value Zalo sends (also used by tests)."""
    raw = app_id.encode() + body + timestamp.encode() + oa_secret_key.encode()
    return "mac=" + hashlib.sha256(raw).hexdigest()


class ZaloOaAdapter(ChannelAdapter):
    """Zalo Official Account (official)."""

    id = "zalo_oa"
    label = "Zalo OA"
    max_text = 2000
    required_secrets = ("app_id", "app_secret", "oa_secret_key", "access_token", "refresh_token")
    identity_key = "app_id"  # one Zalo app has one webhook URL
    secret_labels: ClassVar[dict[str, str]] = {
        "app_id": "App ID",
        "app_secret": "App secret",  # nosec B105 - display label, not a secret
        "oa_secret_key": "OA secret key",  # nosec B105 - display label, not a secret
        "access_token": "Access token",  # nosec B105 - display label, not a secret
        "refresh_token": "Refresh token",  # nosec B105 - display label, not a secret
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._refresh_lock = asyncio.Lock()

    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        app_id = self.secret("app_id")
        key = self.secret("oa_secret_key")
        presented = headers.get(HEADER, "")
        try:
            data: Any = json.loads(body)
        except ValueError:
            return False
        if not app_id or not key or not isinstance(data, dict):
            return False
        stamp = str(data.get("timestamp", ""))
        expected = zalo_oa_signature(app_id, body, stamp, key)
        valid = hmac.compare_digest(expected.encode(), presented.encode())
        own_app = str(data.get("app_id", "")) == app_id
        tolerance = self._settings.channel_signature_tolerance_seconds
        millis = ascii_int(stamp)
        fresh = millis is not None and abs(now - millis / 1000) <= tolerance
        return valid and own_app and fresh

    def parse(self, body: bytes) -> list[Inbound]:
        data: Any = json.loads(body)
        if not isinstance(data, dict):
            return []
        event = str(data.get("event_name", ""))
        if not event.startswith("user_send_"):
            return []  # follow, seen, OA's own messages...: nothing to answer
        sender = data.get("sender") or {}
        message = data.get("message") or {}
        text = message.get("text") if event == "user_send_text" else None
        sender_id = str(sender.get("id", ""))
        return [
            Inbound(
                sender_id=sender_id,
                chat_id=sender_id,
                message_id=str(message.get("msg_id", "")),
                text=text if isinstance(text, str) else None,
            )
        ]

    async def _post_message(self, token: str, chat_id: str, text: str) -> dict[str, Any]:
        return await self.request_json(
            "POST",
            SEND_URL,
            json_body={"recipient": {"user_id": chat_id}, "message": {"text": text}},
            headers={"access_token": token},
            action="send",
        )

    async def send(self, chat_id: str, text: str) -> None:
        token = self.require("access_token")
        result = await self._post_message(token, chat_id, text)
        if result.get("error") in TOKEN_ERRORS:
            token = await self.refresh_tokens(stale=token)
            result = await self._post_message(token, chat_id, text)
        if result.get("error", 0) != 0:
            raise ChannelSendError(f"Zalo OA: the message was refused (error {result['error']})")

    async def refresh_tokens(self, *, stale: str | None = None) -> str:
        """Get a new access token. Concurrent callers share one refresh."""
        async with self._refresh_lock:
            current = self.require("access_token")
            if stale is not None and current != stale:
                return current  # another task refreshed while we waited
            result = await self.request_json(
                "POST",
                TOKEN_URL,
                data={
                    "app_id": self.require("app_id"),
                    "refresh_token": self.require("refresh_token"),
                    "grant_type": "refresh_token",
                },
                headers={"secret_key": self.require("app_secret")},
                action="token refresh",
            )
            access = result.get("access_token")
            refresh = result.get("refresh_token")
            if not isinstance(access, str) or not isinstance(refresh, str):
                raise ChannelError(
                    "Zalo OA: token refresh failed; authorize the OA again and set "
                    "channel.zalo_oa.access_token and channel.zalo_oa.refresh_token"
                )
            self._secrets.set(self.secret_name("refresh_token"), refresh, actor="channels")
            self._secrets.set(self.secret_name("access_token"), access, actor="channels")
            return access
