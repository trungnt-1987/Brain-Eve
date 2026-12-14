# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Facebook Messenger (Meta Graph API) adapter (EVE-050).

* ``GET`` verification: Meta calls the webhook with ``hub.mode=subscribe``,
  ``hub.verify_token`` and ``hub.challenge``; Eve echoes the challenge only if the token
  matches ``channel.messenger.verify_token``.
* ``POST`` events are signed with ``X-Hub-Signature-256: sha256=<HMAC-SHA256(app_secret, body)>``.
  Meta signs no timestamp, so replays are stopped by remembering message ids (``mid``).
* Replies use ``messaging_type: RESPONSE`` (inside the 24-hour window after the owner writes).

Secrets: ``channel.messenger.page_token``, ``channel.messenger.app_secret`` and
``channel.messenger.verify_token``. Since v0.1.0 the sign-in button (:mod:`eve.channels.oauth`)
sets them all, with ``app_id`` and ``page_id``, makes the verify token itself and registers the
webhook; typing them by hand still works.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from typing import Any, ClassVar

from eve.channels.base import ChannelAdapter, Inbound

GRAPH = "https://graph.facebook.com"
HEADER = "x-hub-signature-256"
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def messenger_signature(app_secret: str, body: bytes) -> str:
    """Header value Meta sends (also used by tests)."""
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


class MessengerAdapter(ChannelAdapter):
    """Facebook Messenger via a Facebook Page."""

    id = "messenger"
    label = "Messenger"
    max_text = 2000
    required_secrets = ("page_token", "app_secret", "verify_token")
    extra_secrets = ("app_id", "page_id")
    identity_key = "app_secret"  # one Meta app has one webhook callback URL
    secret_labels: ClassVar[dict[str, str]] = {
        "page_token": "Page access token",  # nosec B105 - display label, not a secret
        "app_secret": "App secret",  # nosec B105 - display label, not a secret
        "verify_token": "Verify token",  # nosec B105 - display label, not a secret
        "app_id": "App ID",
        "page_id": "Page ID",
    }

    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        secret = self.secret("app_secret")
        if not secret:
            return False
        return hmac.compare_digest(
            messenger_signature(secret, body).encode(), headers.get(HEADER, "").encode()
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
        if not isinstance(data, dict) or data.get("object") != "page":
            return []
        found: list[Inbound] = []
        mine = self.secret("page_id")
        for entry in data.get("entry") or []:
            if not isinstance(entry, dict):
                continue
            if mine and str(entry.get("id", "")) != mine:
                continue  # a customer Page of the same app (v0.1.3: one webhook for all)
            for event in entry.get("messaging") or []:
                message = event.get("message") if isinstance(event, dict) else None
                if not isinstance(message, dict) or message.get("is_echo"):
                    continue
                sender_id = str((event.get("sender") or {}).get("id", ""))
                text = message.get("text")
                found.append(
                    Inbound(
                        sender_id=sender_id,
                        chat_id=sender_id,
                        message_id=str(message.get("mid", "")),
                        text=text if isinstance(text, str) else None,
                    )
                )
        return found

    async def send(self, chat_id: str, text: str) -> None:
        version = self._settings.messenger_graph_version
        await self.request_json(
            "POST",
            f"{GRAPH}/{version}/me/messages",
            json_body={
                "recipient": {"id": chat_id},
                "messaging_type": "RESPONSE",
                "message": {"text": text},
            },
            # Token in a header, not in the URL, so it cannot end up in any proxy log.
            headers={"Authorization": f"Bearer {self.require('page_token')}"},
            action="send",
        )
