# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""WhatsApp (official WhatsApp Business Cloud API, Meta) adapter (M12 D2-19).

The owner asked for WhatsApp "as ma_nguon-mau does": the reference project talks to the official
Cloud API, and so does this adapter (no WhatsApp Web library that is not yet official). Written for Eve, no
code copied.

* Meta POSTs every message to the webhook; nothing is polled.
* ``GET`` verification as Messenger: ``hub.mode=subscribe``, ``hub.verify_token`` and
  ``hub.challenge``; the challenge is echoed only when the token matches.
* ``POST`` events are signed with ``X-Hub-Signature-256: sha256=<HMAC-SHA256(app_secret, body)>``.
  Meta signs no timestamp, so replays are stopped by remembering message ids (``wamid``).
* Only private text messages are read; status updates (sent, delivered, read), group messages
  and messages to another phone number of the same Meta app are skipped. Nothing is read until
  the phone number ID is set, and messages with no id or older than 24 hours are dropped, so a
  captured request cannot be replayed after a restart. Other message types reach Eve as
  "not text", so the owner hears that only text is read.
* A business may write free-form text only within 24 hours of the person's last message: Eve
  only ever answers, so this holds unless an answer takes longer than that.

Secrets: ``channel.whatsapp.phone_number_id`` (the id of the number, not the number itself),
``channel.whatsapp.access_token`` (a permanent System User token), ``channel.whatsapp.app_secret``
and ``channel.whatsapp.verify_token`` (any random string the owner also types in the Meta App).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from collections.abc import Mapping
from typing import Any, ClassVar

from eve.channels.base import ChannelAdapter, ChannelError, ChannelSendError, Inbound

GRAPH = "https://graph.facebook.com"
HEADER = "x-hub-signature-256"
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_PHONE_ID = re.compile(r"^\d{5,32}$")
MAX_AGE_S = 24 * 3600  # same window as the replay cache: older messages are dropped


def _items(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def whatsapp_signature(app_secret: str, body: bytes) -> str:
    """Header value Meta sends (also used by tests)."""
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


class WhatsAppAdapter(ChannelAdapter):
    """One WhatsApp Business phone number through the Cloud API."""

    id = "whatsapp"
    label = "WhatsApp"
    max_text = 4096
    required_secrets = ("phone_number_id", "access_token", "app_secret", "verify_token")
    identity_key = "phone_number_id"  # one number, one Brain
    can_check = True
    secret_labels: ClassVar[dict[str, str]] = {
        "phone_number_id": "Phone number ID",
        "access_token": "Access token",  # nosec B105 - display label, not a secret
        "app_secret": "App secret",  # nosec B105 - display label, not a secret
        "verify_token": "Verify token",  # nosec B105 - display label, not a secret
    }

    def _phone_id(self) -> str:
        value = self.require("phone_number_id").strip()
        if not _PHONE_ID.match(value):
            raise ChannelError(
                "WhatsApp: the phone number ID is the long number Meta shows under API Setup, "
                "not the phone number"
            )
        return value

    def _url(self, path: str) -> str:
        return f"{GRAPH}/{self._settings.messenger_graph_version}/{self._phone_id()}{path}"

    def _auth(self) -> dict[str, str]:
        # Token in a header, never in the URL, so it cannot end up in a proxy log.
        return {"Authorization": f"Bearer {self.require('access_token')}"}

    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        secret = self.secret("app_secret")
        if not secret:
            return False
        return hmac.compare_digest(
            whatsapp_signature(secret, body).encode(), headers.get(HEADER, "").encode()
        )

    def handshake(self, query: Mapping[str, str]) -> str | None:
        expected = self.secret("verify_token")
        challenge = query.get("hub.challenge", "")
        if (
            not expected
            or query.get("hub.mode") != "subscribe"
            or not hmac.compare_digest(
                expected.encode(), query.get("hub.verify_token", "").encode()
            )
            or not _CHALLENGE.match(challenge)
        ):
            return None
        return challenge

    def parse(self, body: bytes) -> list[Inbound]:
        data: Any = json.loads(body)
        if not isinstance(data, dict) or data.get("object") != "whatsapp_business_account":
            return []
        own = (self.secret("phone_number_id") or "").strip()
        if not own:
            return []  # fail closed: without our number we cannot tell whose messages these are
        oldest = time.time() - MAX_AGE_S
        found: list[Inbound] = []
        for entry in _items(data.get("entry")):
            if not isinstance(entry, dict):
                continue
            for change in _items(entry.get("changes")):
                value = change.get("value") if isinstance(change, dict) else None
                if not isinstance(value, dict) or change.get("field") != "messages":
                    continue
                meta = value.get("metadata")
                number = str(meta.get("phone_number_id", "")) if isinstance(meta, dict) else ""
                if number != own:
                    continue  # another number of the same Meta app
                for message in _items(value.get("messages")):
                    if not isinstance(message, dict) or message.get("group_id"):
                        continue  # private chats only
                    sender = str(message.get("from", ""))
                    message_id = str(message.get("id", ""))
                    if not sender or not message_id:
                        continue
                    try:
                        sent_at = float(message.get("timestamp", ""))
                    except (TypeError, ValueError):
                        continue
                    if sent_at < oldest:
                        continue  # older than the replay window
                    text = None
                    if message.get("type") == "text" and isinstance(message.get("text"), dict):
                        body_text = message["text"].get("body")
                        text = body_text if isinstance(body_text, str) else None
                    found.append(
                        Inbound(sender_id=sender, chat_id=sender, message_id=message_id, text=text)
                    )
        return found

    async def send(self, chat_id: str, text: str) -> None:
        await self.request_json(
            "POST",
            self._url("/messages"),
            json_body={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": chat_id,
                "type": "text",
                "text": {"preview_url": False, "body": text},
            },
            headers=self._auth(),
            action="send",
        )

    async def check(self) -> str:
        result = await self.request_json(
            "GET",
            self._url("?fields=display_phone_number,verified_name"),
            headers=self._auth(),
            action="check",
        )
        number = str(result.get("display_phone_number") or "")[:32]
        name = str(result.get("verified_name") or "")[:100]
        if not number and not name:
            raise ChannelSendError("WhatsApp: the token was not accepted")
        return f"{name} ({number})" if name and number else name or number
