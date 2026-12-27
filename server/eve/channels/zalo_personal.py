# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo personal account through the Node.js sidecar (EVE-051, decision N5, risk R02).

The sidecar (``sidecars/zalo-personal``) runs the not yet official Zalo client on the private Docker
network. It is the only part that talks to Zalo; Eve never holds the Zalo cookies.

* Sidecar → Eve: signed events on the normal channel webhook
  ``/webhooks/ch/zalo_personal/<path token>``: ``{"type": "message", ...}`` for a private text
  and ``{"type": "status", "state": ...}`` for login progress (including the QR image).
* Eve → sidecar: signed ``POST /send``, ``/login``, ``/logout`` to ``EVE_ZALO_PERSONAL_URL``.
* Several accounts (M12a, like ma_nguon-mau's "Zalo Agent MCP"): signed ``POST /accounts/*``.
  Each account has a nickname the owner chooses and its own encrypted login in the sidecar.
  One of them is the *chat* account, the one this channel talks through; every logged-in
  account serves Eve's Zalo tools (:mod:`eve.tools.zalo`).
* Zalo cá nhân đầy đủ (v0.0.3 Đợt 3, 3D, like ma_nguon-mau's javis-zalo 1.12.0): the sidecar
  keeps every kind of entry (photos, files, voice, stickers, links, own messages, reactions,
  recalls, group joins and join requests), searches its 30-day history, reads labels and join
  requests, sends files, reactions and quoted replies, downloads media, and sends
  ``{"type": "feed", "account": ..., "kinds": [...], "cursor": ...}`` when an account has new
  entries: a wake-up with no content, for the chatbot inbox (3A/3B) to read through the API.

Both directions use the ``eve`` HMAC scheme of M5 webhooks (``X-Eve-Timestamp`` and
``X-Eve-Signature: v1=HMAC(secret, "<ts>." + body)``) with secret
``channel.zalo_personal.sidecar_secret``, a 5-minute window and replay rejection. Every body
carries a random nonce, so equal bodies never share a signature.

Nothing to set up (v0.1.0, owner 10/12/2026, as in ma_nguon-mau): the sidecar is always in the
Docker stack and idles until the owner switches the channel on. Eve then makes the shared secret
itself and writes it, with the webhook path, to ``link.json`` in ``EVE_ZALO_LINK_DIR``, a volume
only eve-server and the sidecar mount (:func:`write_link`). A secret set by hand earlier is kept.

Safeguards agreed in N5, as changed on 10/12/2026: the owner accepts the account-lock risk by
ticking "I understand the risk" each time the channel is switched on or an account is added
(round 6, D3), or once with ``EVE_ZALO_PERSONAL_ACCEPT_RISK=true``; ``EVE_ZALO_PERSONAL_ENABLED``
(now on by default) can still switch the channel off for the whole server; use a secondary
account; the sidecar paces and caps outgoing messages and replies only to accounts that wrote in
the last 24 hours; only private text is read; login data is stored encrypted.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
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
from eve.core import hostos
from eve.core.db import utcnow
from eve.core.errors import EveError
from eve.core.tls import never_sent

logger = logging.getLogger(__name__)

TOLERANCE_SECONDS = 300
STATES = frozenset({"logged_out", "qr", "scanned", "logged_in", "unknown"})
_QR = re.compile(r"^data:image/png;base64,[A-Za-z0-9+/=]{16,200000}$")
_REASON = re.compile(r"^[a-z0-9_]{1,40}$")
#: Sidecar answers to a picture request that mean "this chat has no (usable) picture".
_NO_PICTURE = frozenset({"not_found", "media_unavailable", "bad_media", "too_large"})
ACCOUNT_ID = re.compile(r"^[a-f0-9]{12}$")
ACCOUNT_STATES = STATES | {"error"}
_THREAD_ID = re.compile(r"^[0-9]{1,40}$")
_ISO = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.]+Z$")
_MSG_ID = re.compile(r"^[0-9]{1,40}$")
_KIND = re.compile(r"^[a-z][a-z_.]{0,29}$")
_HTTPS = re.compile(r"^https://[^\s]{1,1990}$")
#: Media and file transfers carry up to 25 MB (base64 in the signed body).
TRANSFER_TIMEOUT = 120.0
FILE_MAX_BYTES = 25 * 1024 * 1024
#: The sidecar sends one message every 3 to 4.5 seconds, so one may wait behind many (RQA4-03).
#: It answers "queued" after SEND_ASK_MS; Eve asks on for as long as the caller has patience.
SEND_ASK_MS = 10_000
SEND_PATIENCE_S = 100.0
SEND_ASK_AGAIN_S = 2.0
SEND_ASK_MISSES = 5
#: The owner channel's reply waits its turn in the same queue.
REPLY_TIMEOUT = 600.0
#: A conversation's small picture (group photo, contact avatar).
AVATAR_MAX_BYTES = 300 * 1024


#: A send whose end nobody saw. A Model reads it too, so it says what to do.
NOT_KNOWN = (
    "Zalo cá nhân: it is not known whether the message went out; it may still arrive, "
    "do not send it again"
)
#: Errors of the sidecar that say nothing about what Zalo did: its connection to Zalo may have
#: broken after the message left (R3S-01).
SAYS_NOTHING = frozenset({"internal", "sidecar_error"})


def is_wake_up(body: bytes) -> bool:
    """Whether an event only says that accounts have new entries (no content in it)."""
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return False
    return isinstance(data, dict) and data.get("type") == "feed" and "op" not in data


def _text(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _opt_id(value: object) -> str | None:
    text = str(value) if isinstance(value, (str, int)) else ""
    return text if _MSG_ID.match(text) else None


def entry_view(item: object) -> dict[str, Any] | None:
    """One sidecar entry, checked field by field (the sidecar is trusted less than Eve: its
    content comes from other people). Media addresses are not passed on: zalo_media fetches
    them through the sidecar by message id."""
    if not isinstance(item, dict) or not isinstance(item.get("text"), str):
        return None
    if not _THREAD_ID.match(str(item.get("thread_id", ""))):
        return None
    kind = str(item.get("kind") or "text")
    out: dict[str, Any] = {
        "seq": item["seq"] if isinstance(item.get("seq"), int) else None,
        "thread_id": str(item["thread_id"]),
        "type": "group" if item.get("thread_type") == "group" else "user",
        "kind": kind if _KIND.match(kind) else "other",
        "msg_id": _opt_id(item.get("msg_id")),
        "sender_id": _opt_id(item.get("sender_id")) or "",
        "sender_name": _text(item.get("sender_name"), 100),
        "text": item["text"][:4000],
        "at": _stamp(item.get("at")),
    }
    if item.get("from_self") is True:
        out["from_self"] = True
    for flag in ("replayed", "recovered"):
        if item.get(flag) is True:
            out[flag] = True
    if item.get("group_name"):
        out["group_name"] = _text(item.get("group_name"), 100)
    attachment = item.get("attachment")
    if isinstance(attachment, dict):
        size = attachment.get("size")
        out["attachment"] = {
            "name": _text(attachment.get("name"), 200) or None,
            "title": _text(attachment.get("title"), 300) or None,
            "ext": _text(attachment.get("ext"), 10) or None,
            "size": size if isinstance(size, int) and size > 0 else None,
            "downloadable": isinstance(attachment.get("url"), str)
            and bool(_HTTPS.match(attachment["url"])),
        }
    reply = item.get("reply_to")
    if isinstance(reply, dict):
        out["reply_to"] = {
            "msg_id": _opt_id(reply.get("msg_id")),
            "sender_id": _opt_id(reply.get("sender_id")),
            "sender_name": _text(reply.get("sender_name"), 100) or None,
            "text": _text(reply.get("text"), 500) or None,
        }
    mentions = item.get("mentions")
    if isinstance(mentions, list):
        out["mentions"] = [m for m in (_opt_id(x) for x in mentions[:50]) if m]
    reaction = item.get("reaction")
    if isinstance(reaction, dict):
        out["reaction"] = {
            "name": _text(reaction.get("name"), 30) or None,
            "removed": reaction.get("removed") is True,
        }
    target = item.get("target")
    if isinstance(target, dict):
        out["target_msg_id"] = _opt_id(target.get("msg_id"))
    actor = _opt_id(item.get("actor_id"))
    if actor:
        out["added_by"] = actor
    return out


def sync_view(raw: object) -> dict[str, Any] | None:
    """Coverage of a read: whether a message from the period could be missing."""
    if not isinstance(raw, dict):
        return None
    gaps = raw.get("gaps")
    return {
        "complete": raw.get("complete") is True,
        "connected": raw.get("connected") is True,
        "tracking_since": _stamp(raw.get("tracking_since")),
        "gaps": [
            {"from": _stamp(g.get("from")), "to": _stamp(g.get("to"))}
            for g in (gaps if isinstance(gaps, list) else [])[:5]
            if isinstance(g, dict)
        ],
    }


DISABLED = (
    "Zalo personal is switched off on this server (EVE_ZALO_PERSONAL_ENABLED=false in .env; "
    "not yet official API, the account can be locked; use a secondary account)"
)

#: The file Eve writes into ``EVE_ZALO_LINK_DIR`` for the sidecar (``sidecars/.../link.js``).
LINK_FILE = "link.json"
#: Same rule as the sidecar's: printable ASCII without spaces, 32 to 512 characters.
_LINK_SECRET = re.compile(r"^[\x21-\x7e]{32,512}$")


def read_link(folder: Path) -> dict[str, str]:
    """``{"secret", "webhook_path"}`` of the current link, or ``{}`` when there is none."""
    try:
        raw = json.loads((folder / LINK_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    secret, path = raw.get("secret"), raw.get("webhook_path")
    if not isinstance(secret, str) or not _LINK_SECRET.match(secret) or not isinstance(path, str):
        return {}
    return {"secret": secret, "webhook_path": path}


def write_link(folder: Path, secret: str, webhook_path: str) -> bool:
    """Replace ``link.json`` in one step (mode 640: owner eve, read by the sidecar through group
    10001). False when it already says the same, so the sidecar is not disturbed."""
    if read_link(folder) == {"secret": secret, "webhook_path": webhook_path}:
        return False
    body = json.dumps({"schema": 1, "secret": secret, "webhook_path": webhook_path})
    tmp = folder / f".{LINK_FILE}.{secrets.token_hex(4)}.tmp"
    fd = hostos.open_fd(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(body)
        os.chmod(tmp, 0o640)  # whatever the umask
        hostos.replace(tmp, folder / LINK_FILE)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return True


class ZaloAccountError(EveError):
    """The sidecar refused an account command; ``reason`` is its short error code."""

    code = "zalo_account"

    def __init__(self, reason: str, status: int, **details: Any) -> None:
        super().__init__(f"Zalo cá nhân: {reason.replace('_', ' ')}", reason=reason, **details)
        self.status_code = status if status in {400, 403, 404, 409, 413, 429} else 502


ALIAS_MAX = 60
_ALIAS_KEEP = frozenset({"\u200c", "\u200d"})


def clean_alias(value: object) -> str:
    """A friend's alias (tên gợi nhớ), same rule as the sidecar: :func:`clean_text_line`, at
    most 60 characters."""
    return clean_text_line(value)[:ALIAS_MAX]


def clean_text_line(value: object) -> str:
    """Untrusted text for one line (a person's name): NFC, no control, format (bidi overrides,
    zero-width tricks) or private-use characters (the joiners emoji need are kept), spaces
    collapsed. Not cut."""
    out = []
    for ch in unicodedata.normalize("NFC", str(value or "")):
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Zl", "Zp"):
            out.append(" ")
        elif cat not in ("Cf", "Co", "Cs", "Cn") or ch in _ALIAS_KEEP:
            out.append(ch)
    return " ".join("".join(out).split())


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
        #: Where the sidecar answers; Eve for Windows starts it first (``CoreState``).
        self.address: Callable[[], Awaitable[str | None]] | None = None
        self._replay = SeenCache(ttl=2 * TOLERANCE_SECONDS)
        self._session: dict[str, Any] = {"state": "unknown", "updated_at": None}
        self._feed_listeners: list[Callable[[dict[str, Any]], None]] = []
        self._removed_listeners: list[Callable[[str], None]] = []

    def missing_secrets(self) -> list[str]:
        # With the shared link folder (Docker, v0.1.0) Eve makes the sidecar secret itself when
        # the channel is switched on: nothing is left for the owner to set.
        if self._settings.zalo_link_dir is not None:
            return []
        return super().missing_secrets()

    def linked(self) -> bool:
        """Whether this Brain has the sidecar secret (Zalo set up here at least once)."""
        return bool(self.secret("sidecar_secret"))

    def on_account_removed(self, listener: Callable[[str], None]) -> None:
        """Call ``listener`` with the account id after an account is removed."""
        self._removed_listeners.append(listener)

    # -- live feed (3D) -----------------------------------------------------------------------

    def on_feed(self, listener: Callable[[dict[str, Any]], None]) -> None:
        """Call ``listener`` with ``{account, kinds, cursor, connected, at}`` when an account has
        new entries (the chatbot inbox, 3A/3B). Listeners must not block."""
        self._feed_listeners.append(listener)

    def _feeds_in(self, data: Mapping[str, Any]) -> None:
        """One wake-up event lists the accounts with new entries (at most every 5 seconds)."""
        items = data.get("accounts")
        for item in (items if isinstance(items, list) else [])[:50]:
            if isinstance(item, dict):
                self._feed(item)

    def _feed(self, data: Mapping[str, Any]) -> None:
        account = str(data.get("account", ""))
        cursor = data.get("cursor")
        kinds = data.get("kinds")
        if not ACCOUNT_ID.match(account) or not isinstance(cursor, int):
            return
        wake = {
            "account": account,
            "kinds": [
                k
                for k in (kinds if isinstance(kinds, list) else [])[:20]
                if isinstance(k, str) and _KIND.match(k)
            ],
            "cursor": cursor,
            "connected": data.get("connected") is True,
            "at": utcnow().isoformat(),
        }
        for listener in list(self._feed_listeners):
            try:
                listener(dict(wake))
            except Exception:  # one listener must not stop the webhook
                logger.warning("zalo feed listener failed", exc_info=True)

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
        if data.get("type") == "feed":
            self._feeds_in(data)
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

    async def _url(self, path: str) -> str:
        self.require("sidecar_secret")  # never set up: nothing to wait for
        place = await self.address() if self.address else self._settings.zalo_personal_url
        if place is None:
            raise ChannelSendError("Zalo cá nhân: cannot reach the sidecar", unsent=True)
        return f"{place}{path}"

    async def _call(
        self,
        path: str,
        payload: dict[str, Any],
        action: str,
        read_timeout: float = HTTP_TIMEOUT,
    ) -> dict[str, Any]:
        url = await self._url(path)
        body, headers = self._signed(path, payload)
        return await self.request_json(
            "POST",
            url,
            content=body,
            headers=headers,
            action=action,
            read_timeout=read_timeout,
        )

    async def _command(
        self, path: str, payload: dict[str, Any], timeout: float = HTTP_TIMEOUT
    ) -> dict[str, Any]:
        """An account command. Unlike :meth:`_call`, the sidecar's error code reaches the
        owner (e.g. ``busy``, ``not_allowed``), so the web UI can say what went wrong."""
        if not self.available:
            raise ChannelError(self.unavailable_reason)
        url = await self._url(path)
        body, headers = self._signed(path, payload)
        try:
            async with self.client(timeout) as client:
                response = await client.post(url, content=body, headers=headers)
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
            raise ChannelSendError(
                "Zalo cá nhân: cannot reach the sidecar", unsent=never_sent(exc)
            ) from None
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code >= 400:
            reason = data.get("error") if isinstance(data, dict) else None
            if not isinstance(reason, str) or not _REASON.match(reason):
                reason = "sidecar_error"
            # The sidecar looks at the login before it hands anything to Zalo.
            raise ZaloAccountError(reason, response.status_code, unsent=reason == "not_logged_in")
        if not isinstance(data, dict):
            raise ChannelSendError("Zalo cá nhân: the sidecar gave no answer")
        return data

    async def _send_command(
        self, path: str, payload: dict[str, Any], timeout: float = HTTP_TIMEOUT
    ) -> dict[str, Any]:
        """A command that sends something: no answer does not mean that nothing went out."""
        try:
            return await self._command(path, payload, timeout)
        except ChannelSendError as exc:
            if exc.details.get("unsent"):
                raise
            raise ChannelSendError(NOT_KNOWN, unknown=True) from None
        except ZaloAccountError as exc:
            if exc.details.get("reason") in SAYS_NOTHING:
                raise ChannelSendError(NOT_KNOWN, unknown=True) from None
            raise

    # -- several accounts (M12a) --------------------------------------------------------------

    @staticmethod
    def _account_id(value: object) -> str:
        text = str(value or "")
        if not ACCOUNT_ID.match(text):
            raise ZaloAccountError("not_found", 404)
        return text

    async def accounts(self) -> list[dict[str, Any]]:
        # Before the first account is added there is no link with the sidecar yet (its secret is
        # made then): nothing to list is an empty answer, not an error, so the screen opens clean.
        if self.secret("sidecar_secret") is None:
            return []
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
        aid = self._account_id(account_id)
        await self._command("/accounts/remove", {"id": aid})
        for listener in list(self._removed_listeners):
            try:
                listener(aid)  # e.g. delete the account's downloaded media (review 3D, 7)
            except Exception:  # one listener must not fail the removal
                logger.warning("zalo account removal listener failed", exc_info=True)

    async def account_threads(
        self, account_id: str, query: str, kind: str = "all"
    ) -> list[dict[str, Any]]:
        payload = {
            "id": self._account_id(account_id),
            "query": query[:100],
            "type": kind if kind in {"user", "group"} else "all",
        }
        raw = (await self._command("/accounts/threads", payload)).get("threads")
        out = []
        for item in raw if isinstance(raw, list) else []:
            if isinstance(item, dict) and _THREAD_ID.match(str(item.get("thread_id", ""))):
                row: dict[str, Any] = {
                    "thread_id": str(item["thread_id"]),
                    "type": "group" if item.get("thread_type") == "group" else "user",
                    "name": str(item.get("name") or "")[:100],
                    "last_at": _stamp(item.get("last_at")),
                }
                if isinstance(item.get("members"), int):
                    row["members"] = item["members"]
                out.append(row)
        return out[:50]

    @staticmethod
    def _entries(data: Mapping[str, Any]) -> list[dict[str, Any]]:
        raw = data.get("messages")
        views = [entry_view(item) for item in raw] if isinstance(raw, list) else []
        return [view for view in views if view is not None]

    async def account_messages(
        self,
        account_id: str,
        thread_id: str | None,
        since: int | None,
        limit: int,
        *,
        oldest_first: bool = False,
    ) -> dict[str, Any]:
        """New entries after ``since`` (None: after the zalo_mark_read cursor). More than
        ``limit``: the newest ones, or with ``oldest_first`` the oldest ones, and the cursor
        stands right after them. ``has_more`` is None from a sidecar before v0.1.34, which
        always gives the newest."""
        payload: dict[str, Any] = {"id": self._account_id(account_id), "limit": limit}
        if since is not None:
            payload["since"] = since
        if thread_id:
            payload["thread_id"] = self._thread(thread_id)
        if oldest_first:
            payload["oldest_first"] = True
        data = await self._command("/accounts/messages", payload)
        cursor, has_more = data.get("cursor"), data.get("has_more")
        return {
            "messages": self._entries(data),
            "cursor": cursor if isinstance(cursor, int) else (since or 0),
            "has_more": has_more if isinstance(has_more, bool) else None,
            "sync": sync_view(data.get("sync")),
        }

    async def account_mark_read(self, account_id: str, cursor: int) -> dict[str, Any]:
        payload = {"id": self._account_id(account_id), "cursor": max(0, int(cursor))}
        data = await self._command("/accounts/mark_read", payload)
        discarded = data.get("discarded")
        return {"discarded": discarded if isinstance(discarded, int) else 0}

    async def account_history(
        self,
        account_id: str,
        *,
        thread_id: str | None = None,
        sender_id: str | None = None,
        since_ms: int | None = None,
        until_ms: int | None = None,
        text: str | None = None,
        kinds: list[str] | None = None,
        limit: int = 50,
        before: int | None = None,
    ) -> dict[str, Any]:
        """The 30-day history: one thread, one sender, a time range, a text, some kinds."""
        payload: dict[str, Any] = {"id": self._account_id(account_id), "limit": limit}
        if thread_id:
            payload["thread_id"] = self._thread(thread_id)
        if sender_id:
            payload["sender_id"] = self._thread(sender_id)
        for key, value in (("from", since_ms), ("until", until_ms), ("before", before)):
            if value is not None:
                payload[key] = int(value)
        if text:
            payload["text"] = text[:200]
        if kinds:
            payload["kinds"] = [k for k in kinds[:20] if _KIND.match(k)]
        data = await self._command("/accounts/history", payload)
        cursor = data.get("cursor")
        return {
            "messages": self._entries(data),
            "cursor": cursor if isinstance(cursor, int) else None,
            "has_more": data.get("has_more") is True,
            "sync": sync_view(data.get("sync")),
        }

    async def account_labels(
        self, account_id: str, thread_id: str | None, refresh: bool
    ) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"id": self._account_id(account_id), "refresh": refresh}
        if thread_id:
            payload["thread_id"] = self._thread(thread_id)
        raw = (await self._command("/accounts/labels", payload)).get("labels")
        out = []
        for label in raw if isinstance(raw, list) else []:
            if not isinstance(label, dict) or not _text(label.get("name"), 100):
                continue
            row: dict[str, Any] = {
                "name": _text(label.get("name"), 100),
                "emoji": _text(label.get("emoji"), 10),
                "color": _text(label.get("color"), 20),
            }
            if isinstance(label.get("id"), int):
                row["id"] = label["id"]
            threads = label.get("threads")
            if isinstance(threads, list):
                row["threads"] = [
                    {
                        "thread_id": str(t["thread_id"]),
                        "type": "group" if t.get("thread_type") == "group" else "user",
                    }
                    for t in threads[:2000]
                    if isinstance(t, dict) and _THREAD_ID.match(str(t.get("thread_id", "")))
                ]
            out.append(row)
        return out[:100]

    async def account_labels_edit(
        self, account_id: str, ops: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Change the labels inside the Zalo account (v0.1.13, two-way sync). Ops: create, update,
        delete, assign; a label is named by ``label`` (its name). Returns the labels after."""
        clean: list[dict[str, Any]] = []
        for op in ops[:200]:
            kind = op.get("op")
            label = _text(op.get("label"), 100)
            if kind not in ("create", "update", "delete", "assign") or not label:
                continue
            row: dict[str, Any] = {"op": kind, "label": label}
            if kind == "create":
                row["name"] = label
            if kind == "update" and op.get("name"):
                row["name"] = _text(op.get("name"), 100)
            for key in ("color", "emoji"):
                if key in op:
                    row[key] = _text(op.get(key), 20)
            if kind == "assign":
                row["thread_id"] = self._thread(str(op.get("thread_id", "")))
                row["thread_type"] = "group" if op.get("thread_type") == "group" else "user"
                row["on"] = op.get("on") is True
            clean.append(row)
        if not clean:
            return []
        data = await self._command(
            "/accounts/labels/edit", {"id": self._account_id(account_id), "ops": clean}
        )
        return [x for x in data.get("labels") or [] if isinstance(x, dict)]

    async def account_join_requests(self, account_id: str, group_id: str) -> list[dict[str, Any]]:
        payload = {"id": self._account_id(account_id), "thread_id": self._thread(group_id)}
        raw = (await self._command("/accounts/join_requests", payload)).get("requests")
        return [
            {"user_id": str(r["user_id"]), "name": _text(r.get("name"), 100)}
            for r in (raw if isinstance(raw, list) else [])[:500]
            if isinstance(r, dict) and _THREAD_ID.match(str(r.get("user_id", "")))
        ]

    async def account_review_join(
        self, account_id: str, group_id: str, user_ids: list[str], approve: bool
    ) -> list[dict[str, Any]]:
        payload = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(group_id),
            "user_ids": [self._thread(u) for u in user_ids[:100]],
            "action": "approve" if approve else "reject",
        }
        raw = (await self._command("/accounts/review_join", payload)).get("results")
        return [
            {"user_id": str(r["user_id"]), "outcome": _text(r.get("outcome"), 30)}
            for r in (raw if isinstance(raw, list) else [])[:100]
            if isinstance(r, dict) and _THREAD_ID.match(str(r.get("user_id", "")))
        ]

    async def account_block(self, account_id: str, user_id: str, on: bool) -> None:
        """Block (or unblock) a person on Zalo, from the Hộp thư's "Chặn" (owner only)."""
        payload = {"id": self._account_id(account_id), "user_id": self._thread(user_id), "on": on}
        result = await self._command("/accounts/block", payload)
        if result.get("status") != "done":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not block")

    async def account_leave_group(self, account_id: str, group_id: str) -> None:
        """Leave a Zalo group, from the Hộp thư's "Rời nhóm" (owner only)."""
        payload = {"id": self._account_id(account_id), "thread_id": self._thread(group_id)}
        result = await self._command("/accounts/leave_group", payload)
        if result.get("status") != "done":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not leave the group")

    async def account_friend_requests(self, account_id: str) -> list[dict[str, Any]]:
        """Friend requests waiting on the account, with the introduction they carry."""
        payload = {"id": self._account_id(account_id)}
        raw = (await self._command("/accounts/friend_requests", payload)).get("requests")
        return [
            {
                "user_id": str(r["user_id"]),
                "name": _text(r.get("name"), 100),
                "message": _text(r.get("message"), 500),
                "at": _stamp(r.get("at")),
            }
            for r in (raw if isinstance(raw, list) else [])[:100]
            if isinstance(r, dict) and _THREAD_ID.match(str(r.get("user_id", "")))
        ]

    async def account_accept_friend(self, account_id: str, user_id: str) -> None:
        payload = {"id": self._account_id(account_id), "user_id": self._thread(user_id)}
        result = await self._command("/accounts/friend_accept", payload)
        if result.get("status") != "done":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not accept the request")

    async def account_aliases(
        self, account_id: str, user_id: str | None = None, *, refresh: bool = False
    ) -> dict[str, Any]:
        """Friends' aliases (tên gợi nhớ) the sidecar keeps, all or one person's (v0.1.16).

        The sidecar pulls Zalo's list every 15 minutes; ``refresh`` asks it to pull now, which it
        does at most once a minute. Returns ``aliases`` (user id -> alias), ``update_time``
        (epoch ms of Zalo's newest change, or None), ``fetched_at`` (or None: never read) and
        ``complete`` (False: the list was cut, see the sidecar)."""
        payload: dict[str, Any] = {"id": self._account_id(account_id), "refresh": refresh}
        if user_id:
            payload["user_id"] = self._thread(user_id)
        data = await self._command("/accounts/aliases", payload, timeout=30.0)
        raw = data.get("aliases")
        aliases: dict[str, str] = {}
        for item in (raw if isinstance(raw, list) else [])[:20_000]:
            if isinstance(item, dict) and _THREAD_ID.match(str(item.get("user_id", ""))):
                alias = clean_alias(item.get("alias"))
                if alias:
                    aliases[str(item["user_id"])] = alias

        def ms(value: object) -> int | None:
            if isinstance(value, bool) or not isinstance(value, int):
                return None
            return value if value > 0 else None

        return {
            "aliases": aliases,
            "update_time": ms(data.get("update_time")),
            "fetched_at": ms(data.get("fetched_at")),
            # False: the sidecar cut Zalo's list (50 pages); a friend missing from it may still
            # have an alias, so Eve does not clear that name (QA S7).
            "complete": data.get("complete") is not False,
        }

    async def account_set_alias(self, account_id: str, user_id: str, alias: str) -> str:
        """Set a friend's alias on Zalo ("" removes it). Returns ``done`` or ``not_friend``
        (Zalo keeps aliases for friends only); a refusal raises ZaloAccountError."""
        payload = {
            "id": self._account_id(account_id),
            "user_id": self._thread(user_id),
            "alias": clean_alias(alias),
        }
        status = (await self._command("/accounts/alias", payload)).get("status")
        if status not in {"done", "not_friend"}:
            raise ChannelSendError("Zalo cá nhân: the sidecar did not change the alias")
        return str(status)

    async def account_typing(
        self, account_id: str, thread_id: str, kind: str, *, bot: bool = False
    ) -> None:
        payload = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(thread_id),
            "thread_type": "group" if kind == "group" else "user",
        }
        if bot:
            payload["purpose"] = "bot"
        await self._command("/accounts/typing", payload)

    async def account_react(
        self,
        account_id: str,
        thread_id: str,
        kind: str,
        msg_id: str,
        reaction: str,
        *,
        bot: bool = False,
    ) -> None:
        payload = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(thread_id),
            "thread_type": "group" if kind == "group" else "user",
            "msg_id": self._thread(msg_id),
            "reaction": reaction[:20],
        }
        if bot:
            payload["purpose"] = "bot"
        result = await self._command("/accounts/react", payload)
        if result.get("status") != "sent":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not react")

    async def account_send_file(
        self,
        account_id: str,
        thread_id: str,
        kind: str,
        name: str,
        data: bytes,
        caption: str,
        *,
        owner: bool = False,
    ) -> None:
        """Send one file or picture. ``owner``: the owner's own file from the Hộp thư (v0.1.25):
        to a friend or a chat the account has talked with, not counted in the hourly cap."""
        if not data or len(data) > FILE_MAX_BYTES:
            raise ZaloAccountError("too_large", 413)
        payload: dict[str, Any] = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(thread_id),
            "thread_type": "group" if kind == "group" else "user",
            "name": name[:120],
            "data": base64.b64encode(data).decode("ascii"),
            "caption": caption[:2000],
        }
        if owner:
            payload["purpose"] = "owner"
        result = await self._send_command("/accounts/send_file", payload, TRANSFER_TIMEOUT)
        if result.get("status") != "sent":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not send the file")

    async def account_media(self, account_id: str, thread_id: str, msg_id: str) -> dict[str, Any]:
        """The bytes of a message's photo, voice, video or file (at most 25 MB)."""
        payload = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(thread_id),
            "msg_id": self._thread(msg_id),
        }
        data = await self._command("/accounts/media", payload, timeout=TRANSFER_TIMEOUT)
        raw = data.get("data")
        try:
            blob = base64.b64decode(raw, validate=True) if isinstance(raw, str) else b""
        except ValueError:
            blob = b""
        if not blob or len(blob) > FILE_MAX_BYTES:
            raise ChannelSendError("Zalo cá nhân: the sidecar gave no media")
        return {
            "kind": _text(data.get("kind"), 20) or "file",
            "name": _text(data.get("name"), 200) or None,
            "ext": _text(data.get("ext"), 10) or None,
            "content_type": _text(data.get("content_type"), 100),
            "at": _stamp(data.get("at")),
            "sender_id": _opt_id(data.get("sender_id")),
            "data": blob,
        }

    async def account_profile_name(self, account_id: str, thread_id: str) -> str:
        """The name of a person (a private chat Eve has no name for), or "" when Zalo gives none."""
        payload = {"id": self._account_id(account_id), "thread_id": self._thread(thread_id)}
        try:
            data = await self._command("/accounts/profile", payload, timeout=30.0)
        except (ChannelSendError, ZaloAccountError):
            return ""
        return _text(data.get("name"), 100)

    async def account_avatar(
        self, account_id: str, thread_id: str, chat_type: str
    ) -> dict[str, Any] | None:
        """The small picture of a chat (a group's photo or a contact's avatar), or None when
        Zalo has none. The sidecar finds the address and downloads it with its own checks."""
        payload = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(thread_id),
            "type": "group" if chat_type == "group" else "user",
        }
        try:
            data = await self._command("/accounts/avatar", payload, timeout=30.0)
        except ZaloAccountError as exc:
            reason = str(exc.details.get("reason") or "")
            if reason in _NO_PICTURE:
                return None  # Zalo has no picture for this chat (or it is not an image)
            # Not logged in yet, a busy or old sidecar: the picture may well exist, so this is
            # an error (the caller stops and asks again later), not "this chat has none".
            logger.info("zalo avatar of a %s chat not fetched: %s", payload["type"], reason)
            raise
        raw = data.get("data")
        try:
            blob = base64.b64decode(raw, validate=True) if isinstance(raw, str) else b""
        except ValueError:
            blob = b""
        if not blob or len(blob) > AVATAR_MAX_BYTES:
            return None
        return {"content_type": _text(data.get("content_type"), 100).lower(), "data": blob}

    @staticmethod
    def _thread(value: str) -> str:
        if not _THREAD_ID.match(str(value)):
            raise ZaloAccountError("invalid_thread", 400)
        return str(value)

    async def account_send(
        self,
        account_id: str,
        thread_id: str,
        text: str,
        kind: str,
        *,
        reply_to: str | None = None,
        styles: list[dict[str, Any]] | None = None,
        bot: bool = False,
        owner: bool = False,
        mention: tuple[str, str] | None = None,
        ref: str = "",
        patience: float = SEND_PATIENCE_S,
    ) -> str | None:
        """Send a text; returns Zalo's id of the sent message when known. ``bot``: a chatbot's
        reply (only to a chat that wrote in the last 24 hours; not counted against the tools'
        hourly cap, v0.0.3 Đợt 3 Q4). ``owner``: the owner's own reply from the Hộp thư (to a
        friend or a chat the account has talked with; not counted either). ``mention``:
        ``(uid, name)`` tagged at the start of a group message (3B, ma_nguon-mau 0.65.7).
        ``ref``: the name of this message; the sidecar never sends the same name twice.
        ``patience``: how long to wait for its turn in the sidecar's queue. An error with
        ``unknown=True`` means: nobody can say whether the message went out."""
        payload: dict[str, Any] = {
            "id": self._account_id(account_id),
            "thread_id": self._thread(thread_id),
            "text": text,
            "thread_type": "group" if kind == "group" else "user",
        }
        if reply_to:
            payload["reply_to"] = self._thread(reply_to)
        if styles:
            payload["styles"] = styles[:100]
        if owner:
            payload["purpose"] = "owner"
        elif bot:
            payload["purpose"] = "bot"
        if mention and kind == "group" and _THREAD_ID.match(str(mention[0])):
            name = _text(mention[1], 80)
            if name:
                payload["mention"] = {"uid": str(mention[0]), "name": name}
        ref = ref or secrets.token_hex(16)
        payload |= {"ref": ref, "wait_ms": SEND_ASK_MS}
        result = await self._send_command("/accounts/send", payload)
        result = await self._its_turn(payload["id"], ref, result, patience)
        if result.get("status") != "sent":
            raise ChannelSendError("Zalo cá nhân: the sidecar did not send the message")
        return _opt_id(result.get("msg_id"))

    async def _its_turn(
        self, account_id: str, ref: str, result: dict[str, Any], patience: float
    ) -> dict[str, Any]:
        """Ask on while the message waits in the sidecar's queue. A sidecar before v0.1.34 never
        answers "queued", so it is never asked."""
        until = time.monotonic() + patience
        misses = 0
        ask = {"id": account_id, "ref": ref, "wait_ms": SEND_ASK_MS}
        while result.get("status") == "queued" and time.monotonic() < until:
            try:
                result = await self._command("/accounts/sent", ask)
                misses = 0
            except EveError:  # the sidecar may be starting again
                misses += 1
                if misses >= SEND_ASK_MISSES:
                    break
                await asyncio.sleep(SEND_ASK_AGAIN_S)
        reason = str(result.get("error") or "")
        if not _REASON.match(reason):
            reason = "sidecar_error"
        failed = result.get("status") == "failed"
        if result.get("status") in ("queued", "unknown") or (failed and reason in SAYS_NOTHING):
            raise ChannelSendError(NOT_KNOWN, unknown=True)
        if failed:
            raise ZaloAccountError(reason, 409, unsent=reason == "not_logged_in")
        return result

    async def send(self, chat_id: str, text: str) -> None:
        result = await self._call(
            "/send", {"thread_id": chat_id, "text": text}, "send", REPLY_TIMEOUT
        )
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
