# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo Bot Platform adapter, official API (EVE-048).

The Zalo Bot API is shaped like Telegram's: ``/bot<token>/<method>``, a ``setWebhook`` with a
``secret_token`` that Zalo returns in ``X-Bot-Api-Secret-Token``. Payload field names follow
the public documentation at the time of writing; parsing is defensive and the adapter must be
checked against a real bot (owner task EVE-069) before release.

Secrets: ``channel.zalo_bot.bot_token`` (owner) and ``channel.zalo_bot.webhook_secret`` (Eve).

Without a public address Eve uses long polling (``getUpdates``, outbound only) after deleting
the webhook. Zalo's ``getUpdates`` has no offset: it hands each message out once, may answer
with one update, a list or nothing, and HTTP 408 when the wait ends empty. The service drops
repeats by ``message_id``.
"""

from __future__ import annotations

import hmac
import json
import secrets
import time
from collections.abc import Mapping
from typing import Any, ClassVar

from eve.channels.base import (
    POLL_SECONDS,
    ChannelAdapter,
    ChannelError,
    ChannelSendError,
    Inbound,
)

API = "https://bot-api.zaloplatforms.com"
HEADER = "x-bot-api-secret-token"


class ZaloBotAdapter(ChannelAdapter):
    """Zalo Bot (official)."""

    id = "zalo_bot"
    label = "Zalo Bot"
    max_text = 2000
    required_secrets = ("bot_token",)
    identity_key = "bot_token"
    secret_labels: ClassVar[dict[str, str]] = {
        "bot_token": "Bot token",  # nosec B105 - display label, not a secret
    }
    auto_webhook = True
    can_check = True
    can_poll = True
    #: Polling start, in Zalo's milliseconds: older queued messages are skipped.
    _since_ms: int = 0

    def _url(self, method: str) -> str:
        return f"{API}/bot{self.require('bot_token')}/{method}"

    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        expected = self.secret("webhook_secret")
        presented = headers.get(HEADER, "")
        if not expected:
            return False
        return hmac.compare_digest(expected.encode(), presented.encode())

    def parse(self, body: bytes) -> list[Inbound]:
        data: Any = json.loads(body)
        if not isinstance(data, dict):
            return []
        return self._parse_update(data.get("result", data))

    def _parse_update(self, result: Any) -> list[Inbound]:
        """One update (``event_name`` + ``message``), from a webhook call or ``getUpdates``."""
        if not isinstance(result, dict):
            return []
        event = str(result.get("event_name", ""))
        message = result.get("message")
        if not isinstance(message, dict) or not event.startswith("message."):
            return []
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        if not isinstance(chat, dict) or not isinstance(sender, dict) or sender.get("is_bot"):
            return []
        kind = chat.get("chat_type")
        if kind is None:
            # Unknown shape: accept only a 1:1 chat (chat id == sender id), never a group.
            private = chat.get("id") is None or str(chat.get("id")) == str(sender.get("id"))
        else:
            private = str(kind).upper() == "PRIVATE"
        if not private:
            return []
        text = message.get("text") if event == "message.text.received" else None
        return [
            Inbound(
                sender_id=str(sender.get("id", "")),
                chat_id=str(chat.get("id") or sender.get("id", "")),
                message_id=str(message.get("message_id", "")),
                text=text if isinstance(text, str) else None,
                sender_name=str(sender.get("display_name") or "")[:100] or None,
            )
        ]

    async def send(self, chat_id: str, text: str) -> None:
        result = await self.request_json(
            "POST",
            self._url("sendMessage"),
            json_body={"chat_id": chat_id, "text": text},
            action="sendMessage",
        )
        if not result.get("ok"):
            raise ChannelSendError("Zalo Bot: the message was not accepted")

    async def register_webhook(self, url: str) -> None:
        token = self.require("bot_token")
        secret = secrets.token_urlsafe(32)
        result = await self.request_json(
            "POST",
            f"{API}/bot{token}/setWebhook",
            json_body={"url": url, "secret_token": secret},
            action="setWebhook",
        )
        if not result.get("ok"):
            raise ChannelSendError("Zalo Bot: setWebhook was refused")
        if self.secret("bot_token") != token:
            # The owner changed the token meanwhile; that change already dropped the old
            # webhook secret, so storing this one would let the old bot back in.
            raise ChannelError(f"{self.label}: the token changed, register the webhook again")
        self._secrets.set(self.secret_name("webhook_secret"), secret, actor="channels")

    async def start_polling(self, *, fresh: bool = True) -> None:
        result = await self.request_json(
            "POST", self._url("deleteWebhook"), json_body={}, action="deleteWebhook"
        )
        if not result.get("ok"):
            raise ChannelSendError("Zalo Bot: deleteWebhook was refused")
        # Zalo keeps no "drop pending" option: skip what was sent while the channel was off,
        # but not what was sent during a network outage.
        if fresh or not self._since_ms:
            self._since_ms = int(time.time() * 1000)

    async def poll(self) -> list[Inbound]:
        result = await self.request_json(
            "POST",
            self._url("getUpdates"),
            json_body={"timeout": POLL_SECONDS},
            action="getUpdates",
            read_timeout=POLL_SECONDS + 10,
            empty_on=frozenset({408}),
        )
        if not result:
            return []
        if not result.get("ok"):
            if result.get("error_code") == 408:  # the wait ended with no message
                return []
            raise ChannelSendError("Zalo Bot: getUpdates was refused")
        updates = result.get("result")
        if isinstance(updates, dict):
            updates = [updates]
        if not isinstance(updates, list):
            return []
        messages: list[Inbound] = []
        for update in updates:
            message = update.get("message") if isinstance(update, dict) else None
            sent = message.get("date") if isinstance(message, dict) else None
            if isinstance(sent, int) and not isinstance(sent, bool):
                # Milliseconds per the docs; a value in seconds is scaled, not taken as old.
                sent = sent * 1000 if sent < 10**11 else sent
            if isinstance(sent, int) and sent < self._since_ms:
                continue
            messages.extend(self._parse_update(update))
        return messages

    async def check(self) -> str:
        result = await self.request_json("GET", self._url("getMe"), action="getMe")
        info = result.get("result")
        if not result.get("ok") or not isinstance(info, dict):
            raise ChannelSendError("Zalo Bot: the token was not accepted")
        name = info.get("account_name") or info.get("display_name") or info.get("id") or ""
        return str(name)[:100]
