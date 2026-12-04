# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo personal account through the Node.js sidecar (EVE-051, decision N5, risk R02).

The sidecar (``sidecars/zalo-personal``) runs the unofficial Zalo client on the private Docker
network. It is the only part that talks to Zalo; Eve never holds the Zalo cookies.

* Sidecar → Eve: signed events on the normal channel webhook
  ``/webhooks/ch/zalo_personal/<path token>``: ``{"type": "message", ...}`` for a private text
  and ``{"type": "status", "state": ...}`` for login progress (including the QR image).
* Eve → sidecar: signed ``POST /send``, ``/login``, ``/logout`` to ``EVE_ZALO_PERSONAL_URL``.
* Several accounts (M12a, like ma_nguon-mau's "Zalo Agent MCP"): signed ``POST /accounts/*``.
  Each account has a nickname the owner chooses and its own encrypted login in the sidecar.
  One of them is the *chat* account, the one this channel talks through; every logged-in
  account serves Eve's Zalo tools (:mod:`eve.tools.zalo`).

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

import httpx

from eve.channels.base import (
    HTTP_TIMEOUT,
    ChannelAdapter,
    ChannelError,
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
ACCOUNT_ID = re.compile(r"^[a-f0-9]{12}$")
ACCOUNT_STATES = STATES | {"error"}
_THREAD_ID = re.compile(r"^[0-9]{1,40}$")
_ISO = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.]+Z$")

DISABLED = (
    "Zalo personal is off: deploy the zalo-personal sidecar and set "
    "EVE_ZALO_PERSONAL_ENABLED=true (unofficial API, the account can be locked; "
    "use a secondary account)"
)


class ZaloAccountError(EveError):
    """The sidecar refused an account command; ``reason`` is its short error code."""

    code = "zalo_account"

    def __init__(self, reason: str, status: int) -> None:
        super().__init__(f"Zalo cá nhân: {reason.replace('_', ' ')}", reason=reason)
        self.status_code = status if status in {400, 403, 404, 409, 413, 429} else 502


def clean_nickname(value: object) -> str:
    """Same rule as the sidecar: no control or markup characters, at most 60 characters."""
    text = re.sub(r"[\x00-\x1f\x7f<>]", "", str(value or ""))
    return text.strip()[:60]


def account_view(raw: object) -> dict[str, Any] | None:
    """One account as the sidecar reports it, checked field by field (it is another process)."""
    if not isinstance(raw, dict) or not ACCOUNT_ID.match(str(raw.get("id", ""))):
        return None
    state = str(raw.get("state", "unknown"))
    qr = raw.get("qr")
    reason = raw.get("reason")
    name = raw.get("display_name") or raw.get("zalo_name")
    return {
        "id": raw["id"],
        "nickname": clean_nickname(raw.get("nickname")),
        "zalo_name": str(name)[:100] if isinstance(name, str) else "",
        "chat": raw.get("chat") is True,
        "state": state if state in ACCOUNT_STATES else "unknown",
        "login_running": raw.get("login_running") is True,
        "qr": qr if state == "qr" and isinstance(qr, str) and _QR.match(qr) else None,
        "reason": reason if isinstance(reason, str) and _REASON.match(reason) else None,
    }


def _stamp(value: object) -> str | None:
    """An ISO time from the sidecar, or None."""
    return value[:40] if isinstance(value, str) and _ISO.match(value) else None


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

    def _signed(self, path: str, payload: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
        secret = self.require("sidecar_secret")
        # "op" binds the signed body to one endpoint, so a captured event or command cannot be
        # replayed to another endpoint (the sidecar checks op == path).
        body = json.dumps({**payload, "op": path, "nonce": secrets.token_hex(8)}).encode()
        stamp = int(time.time())
        headers = {
            "Content-Type": "application/json",
            "X-Eve-Timestamp": str(stamp),
            "X-Eve-Signature": sign_eve(secret, stamp, body),
        }
        return body, headers

    async def _call(self, path: str, payload: dict[str, Any], action: str) -> dict[str, Any]:
        body, headers = self._signed(path, payload)
        return await self.request_json(
            "POST",
            f"{self._settings.zalo_personal_url}{path}",
            content=body,
            headers=headers,
            action=action,
        )

    async def _command(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """An account command. Unlike :meth:`_call`, the sidecar's error code reaches the
        owner (e.g. ``busy``, ``not_allowed``), so the web UI can say what went wrong."""
        if not self.available:
            raise ChannelError(self.unavailable_reason)
        body, headers = self._signed(path, payload)
        try:
            async with self.client(HTTP_TIMEOUT) as client:
                response = await client.post(
                    f"{self._settings.zalo_personal_url}{path}", content=body, headers=headers
                )
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            raise ChannelSendError("Zalo cá nhân: cannot reach the sidecar") from None
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code >= 400:
            reason = data.get("error") if isinstance(data, dict) else None
            if not isinstance(reason, str) or not _REASON.match(reason):
                reason = "sidecar_error"
            raise ZaloAccountError(reason, response.status_code)
        if not isinstance(data, dict):
            raise ChannelSendError("Zalo cá nhân: the sidecar gave no answer")
        return data

    # -- several accounts (M12a) --------------------------------------------------------------

    @staticmethod
    def _account_id(value: object) -> str:
        text = str(value or "")
        if not ACCOUNT_ID.match(text):
            raise ZaloAccountError("not_found", 404)
        return text

    async def accounts(self) -> list[dict[str, Any]]:
        data = await self._command("/accounts", {})
        raw = data.get("accounts")
        views = [account_view(item) for item in raw] if isinstance(raw, list) else []
        return [view for view in views if view is not None]

    async def _one(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        view = account_view(await self._command(path, payload))
        if view is None:
            raise ChannelSendError("Zalo cá nhân: the sidecar gave no answer")
        return view

    async def account_add(self, nickname: str) -> dict[str, Any]:
        return await self._one("/accounts/add", {"nickname": clean_nickname(nickname)})

    async def account_status(self, account_id: str) -> dict[str, Any]:
        return await self._one("/accounts/status", {"id": self._account_id(account_id)})

    async def account_login(self, account_id: str) -> dict[str, Any]:
        return await self._one("/accounts/login", {"id": self._account_id(account_id)})

    async def account_cancel(self, account_id: str) -> dict[str, Any] | None:
        data = await self._command("/accounts/cancel", {"id": self._account_id(account_id)})
        return account_view(data)  # None: an account that never logged in is gone

    async def account_rename(self, account_id: str, nickname: str) -> dict[str, Any]:
        payload = {"id": self._account_id(account_id), "nickname": clean_nickname(nickname)}
        return await self._one("/accounts/rename", payload)

    async def account_chat(self, account_id: str) -> dict[str, Any]:
        return await self._one("/accounts/chat", {"id": self._account_id(account_id)})

    async def account_remove(self, account_id: str) -> None:
        await self._command("/accounts/remove", {"id": self._account_id(account_id)})

    async def account_threads(self, account_id: str, query: str) -> list[dict[str, Any]]:
        payload = {"id": self._account_id(account_id), "query": query[:100]}
        raw = (await self._command("/accounts/threads", payload)).get("threads")
        out = []
        for item in raw if isinstance(raw, list) else []:
            if isinstance(item, dict) and _THREAD_ID.match(str(item.get("thread_id", ""))):
                out.append(
                    {
                        "thread_id": str(item["thread_id"]),
                        "type": "group" if item.get("thread_type") == "group" else "user",
                        "name": str(item.get("name") or "")[:100],
                        "last_at": _stamp(item.get("last_at")),
                    }
                )
        return out[:50]

    async def account_messages(
        self, account_id: str, thread_id: str | None, since: int, limit: int
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self._account_id(account_id),
            "since": since,
            "limit": limit,
        }
        if thread_id:
            payload["thread_id"] = thread_id
        data = await self._command("/accounts/messages", payload)
        raw = data.get("messages")
        messages = []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                continue
            messages.append(
                {
                    "thread_id": str(item.get("thread_id", ""))[:40],
                    "type": "group" if item.get("thread_type") == "group" else "user",
                    "sender_id": str(item.get("sender_id", ""))[:40],
                    "sender_name": str(item.get("sender_name") or "")[:100],
                    "text": item["text"][:4000],
                    "at": _stamp(item.get("at")),
                }
            )
        cursor = data.get("cursor")
        return {"messages": messages, "cursor": cursor if isinstance(cursor, int) else since}

    async def account_send(self, account_id: str, thread_id: str, text: str, kind: str) -> None:
        if not _THREAD_ID.match(thread_id):
            raise ZaloAccountError("invalid_thread", 400)
        payload = {
            "id": self._account_id(account_id),
            "thread_id": thread_id,
            "text": text,
            "thread_type": "group" if kind == "group" else "user",
        }
        result = await self._command("/accounts/send", payload)
        if result.get("status") != "sent":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not send the message")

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
