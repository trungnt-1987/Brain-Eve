# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo personal account through the Node.js sidecar (EVE-051, decision N5, risk R02).

The sidecar (``sidecars/zalo-personal``) runs the unofficial Zalo client on the private Docker
network. It is the only part that talks to Zalo; Eve never holds the Zalo cookies.

* Sidecar → Eve: signed events on the normal channel webhook
  ``/webhooks/ch/zalo_personal/<path token>``: ``{"type": "message", ...}`` for a private text
  and ``{"type": "status", "state": ...}`` for login progress (including the QR image).
* Eve → sidecar: signed ``POST /send``, ``/login``, ``/logout`` to ``EVE_ZALO_PERSONAL_URL``.

Both directions use the ``eve`` HMAC scheme of M5 webhooks (``X-Eve-Timestamp`` and
``X-Eve-Signature: v1=HMAC(secret, "<ts>." + body)``) with secret
``channel.zalo_personal.sidecar_secret``, a 5-minute window and replay rejection. Every body
carries a random nonce, so equal bodies never share a signature.

Safeguards agreed in N5: off unless ``EVE_ZALO_PERSONAL_ENABLED`` is true (the sidecar is
deployed) and the owner accepts the account-lock risk, either by ticking "I understand the risk"
each time the channel is switched on in the web UI (round 6, D3) or once with
``EVE_ZALO_PERSONAL_ACCEPT_RISK=true``; use a secondary account; the sidecar paces and caps
outgoing messages and replies only to accounts that wrote in the last 24 hours; only private
text is read; login data is stored encrypted.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Mapping
from typing import Any, ClassVar

from eve.channels.base import (
    ChannelAdapter,
    ChannelSendError,
    Inbound,
    SeenCache,
    ascii_int,
)
from eve.core.db import utcnow
from eve.core.errors import EveError

TOLERANCE_SECONDS = 300
STATES = frozenset({"logged_out", "qr", "scanned", "logged_in", "unknown"})
_QR = re.compile(r"^data:image/png;base64,[A-Za-z0-9+/=]{16,200000}$")
_REASON = re.compile(r"^[a-z0-9_]{1,40}$")

DISABLED = (
    "Zalo personal is off: deploy the zalo-personal sidecar and set "
    "EVE_ZALO_PERSONAL_ENABLED=true (unofficial API, the account can be locked; "
    "use a secondary account)"
)


def sign_eve(secret: str, timestamp: int, body: bytes) -> str:
    """``v1=HMAC-SHA256(secret, "<timestamp>." + body)`` (same as the M5 webhook scheme)."""
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"v1={digest.hexdigest()}"


class ZaloPersonalAdapter(ChannelAdapter):
    """Zalo personal account via the sidecar."""

    id = "zalo_personal"
    label = "Zalo cá nhân"
    max_text = 2000
    required_secrets = ("sidecar_secret",)
    one_brain_only = True
    secret_labels: ClassVar[dict[str, str]] = {
        "sidecar_secret": "Sidecar secret",  # nosec B105 - display label, not a secret
    }
    needs_risk_ack = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        settings = self._settings
        self.available = settings.zalo_personal_enabled
        self.unavailable_reason = "" if self.available else DISABLED
        self._replay = SeenCache(ttl=2 * TOLERANCE_SECONDS)
        self._session: dict[str, Any] = {"state": "unknown", "updated_at": None}

    # -- inbound ----------------------------------------------------------------------------

    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        secret = self.secret("sidecar_secret")
        stamp = headers.get("x-eve-timestamp", "")
        presented = headers.get("x-eve-signature", "")
        if not secret:
            return False
        epoch = ascii_int(stamp)
        expected = sign_eve(secret, epoch or 0, body)
        valid = hmac.compare_digest(expected.encode(), presented.encode())
        fresh = epoch is not None and abs(now - epoch) <= TOLERANCE_SECONDS
        return valid and fresh and self._replay.add(presented)

    def parse(self, body: bytes) -> list[Inbound]:
        data: Any = json.loads(body)
        if not isinstance(data, dict) or "op" in data:
            return []  # "op" marks Eve's own commands to the sidecar: never accept them back
        if data.get("type") == "status":
            self._update_session(data)
            return []
        if data.get("type") != "message":
            return []
        text = data.get("text")
        return [
            Inbound(
                sender_id=str(data.get("sender_id", ""))[:128],
                chat_id=str(data.get("thread_id", ""))[:128],
                message_id=str(data.get("msg_id", ""))[:128],
                text=text if isinstance(text, str) else None,
                sender_name=str(data.get("sender_name") or "")[:100] or None,
            )
        ]

    def _update_session(self, data: Mapping[str, Any]) -> None:
        state = str(data.get("state", "unknown"))
        qr = data.get("qr")
        reason = data.get("reason")
        name = data.get("display_name")
        self._session = {
            "state": state if state in STATES else "unknown",
            "qr": qr if state == "qr" and isinstance(qr, str) and _QR.match(qr) else None,
            "reason": reason if isinstance(reason, str) and _REASON.match(reason) else None,
            "display_name": str(name)[:100] if isinstance(name, str) else None,
            "updated_at": utcnow().isoformat(),
        }

    def session(self) -> dict[str, Any]:
        return dict(self._session)

    # -- outbound ---------------------------------------------------------------------------

    async def _call(self, path: str, payload: dict[str, Any], action: str) -> dict[str, Any]:
        secret = self.require("sidecar_secret")
        # "op" binds the signed body to one endpoint, so a captured event or command cannot be
        # replayed to another endpoint (the sidecar checks op == path).
        body = json.dumps({**payload, "op": path, "nonce": secrets.token_hex(8)}).encode()
        stamp = int(time.time())
        return await self.request_json(
            "POST",
            f"{self._settings.zalo_personal_url}{path}",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Eve-Timestamp": str(stamp),
                "X-Eve-Signature": sign_eve(secret, stamp, body),
            },
            action=action,
        )

    async def send(self, chat_id: str, text: str) -> None:
        result = await self._call("/send", {"thread_id": chat_id, "text": text}, "send")
        if result.get("status") != "sent":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not send the message")

    async def refresh_session(self) -> dict[str, Any]:
        """Ask the sidecar when the state is unknown (it reports only changes, e.g. after an
        Eve restart). A login in progress is left alone: its QR arrives by webhook."""
        if self._session.get("state") != "unknown" or not self.available:
            return self.session()
        try:
            result = await self._call("/status", {}, "status")
        except EveError:
            return self.session()  # sidecar not reachable: keep "unknown"
        state = result.get("state")
        settled = state in {"logged_in", "logged_out"} and not result.get("login_running")
        if settled and self._session.get("state") == "unknown":
            self._session = {"state": state, "updated_at": utcnow().isoformat()}
        return self.session()

    async def login(self) -> None:
        # Reset first: the sidecar may post the QR to the webhook before /login returns.
        self._session = {"state": "unknown", "updated_at": utcnow().isoformat()}
        await self._call("/login", {}, "login")

    async def logout(self) -> None:
        await self._call("/logout", {}, "logout")
