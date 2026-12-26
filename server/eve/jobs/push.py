# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Browser push notifications (EVE-039): Web Push with VAPID (RFC 8030, 8291, 8292).

Written for Eve on top of ``cryptography`` so no extra dependency is needed:

* payloads are encrypted end to end with ``aes128gcm`` (RFC 8291), so the browser vendor's
  push service only sees ciphertext;
* requests carry a VAPID token (RFC 8292) signed with a P-256 key kept in the secret store;
* Eve only posts to push services on an allow-list (``EVE_PUSH_ALLOWED_HOSTS``). The endpoint
  URL comes from the browser, so without the list a stolen session could make Eve call any
  URL (SSRF, ISO 27001 A.8.20).

By default a notification shows only the item title, or a generic line for untrusted items,
so message bodies do not end up on lock screens.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import select

from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.core.tls import shared_tls
from eve.jobs.models import PushSubscription
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.jobs.push")

VAPID_KEY_NAME = "push.vapid.private_key"
RECORD_SIZE = 4096
MAX_PAYLOAD = 3000
MAX_FAILURES = 5
DEFAULT_ALLOWED_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "web.push.apple.com",
    "*.notify.windows.com",
)


class InvalidSubscriptionError(EveError):
    """The browser subscription is malformed or points to a host Eve will not call."""

    code = "invalid_push_subscription"


def b64url_encode(data: bytes) -> str:
    """Base64url without padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    """Base64url, padding optional."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def encrypt_payload(
    plaintext: bytes,
    ua_public: bytes,
    auth_secret: bytes,
    *,
    sender_key: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """Encrypt one record with ``aes128gcm`` as RFC 8291 section 3 describes."""
    if len(plaintext) > RECORD_SIZE - 17 - 86:
        raise InvalidSubscriptionError("push payload too large")
    # RFC 8291/8292 fix P-256 for Web Push: browsers accept no other curve.
    sender = sender_key or ec.generate_private_key(ec.SECP256R1())  # nosemgrep
    as_public = _public_bytes(sender.public_key())
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = sender.exchange(ec.ECDH(), receiver)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public
    return header + ciphertext


def vapid_token(
    key: ec.EllipticCurvePrivateKey, audience: str, subject: str | None, *, now: float | None = None
) -> str:
    """ES256 JWT for the ``Authorization: vapid`` header (valid 12 hours)."""
    header = b64url_encode(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims: dict[str, Any] = {"aud": audience, "exp": int((now or time.time()) + 12 * 3600)}
    if subject:
        claims["sub"] = subject
    body = b64url_encode(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header}.{body}".encode()
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{header}.{body}.{b64url_encode(signature)}"


def host_allowed(host: str, allowed: tuple[str, ...] | list[str]) -> bool:
    """Exact host or ``*.suffix`` match."""
    host = host.lower()
    for pattern in allowed:
        pattern = pattern.lower()
        if pattern.startswith("*.") and host.endswith(pattern[1:]):
            return True
        if host == pattern:
            return True
    return False


@dataclass(frozen=True)
class SubscriptionView:
    """A registered browser (endpoint shortened for display)."""

    id: int
    endpoint_host: str
    user_agent: str | None
    created_at: datetime
    last_used_at: datetime | None


@dataclass(frozen=True)
class PushMessage:
    """What the service worker receives."""

    title: str
    body: str = ""
    url: str = "/inbox"
    tag: str | None = None
    #: The push's id, sent back by the service worker when it is tapped or swiped away (N2).
    nid: str | None = None
    #: A push about one chat: a device that shows this chat to the owner stays quiet (N4).
    conversation: str | None = None
    #: A reminder the owner set: Windows offers to ring again later (never sent to phones).
    reminder: bool = False

    def encode(self) -> bytes:
        """JSON bytes, clipped to fit one record."""
        data: dict[str, Any] = {
            "title": self.title[:200],
            "body": self.body[:1000],
            "url": self.url,
        }
        if self.tag:
            data["tag"] = self.tag
        if self.nid:
            data["nid"] = self.nid
        if self.conversation:
            data["conversation"] = self.conversation
        raw = json.dumps(data, ensure_ascii=False).encode()
        return raw[:MAX_PAYLOAD]


class PushService:
    """Stores subscriptions and sends notifications to them."""

    def __init__(
        self,
        db: Database,
        secrets: SecretStore,
        *,
        subject: str | None,
        allowed_hosts: list[str],
        timeout: float = 10.0,
    ) -> None:
        self._db = db
        self._secrets = secrets
        self.subject = subject
        self.allowed_hosts = allowed_hosts
        self.timeout = timeout
        self._key: ec.EllipticCurvePrivateKey | None = None
        #: Also shows each notice on this computer (Eve for Windows, ADR 0029).
        self.on_this_computer: Callable[[PushMessage], None] | None = None
        self.client_factory: Callable[[], httpx.AsyncClient] = lambda: httpx.AsyncClient(
            timeout=self.timeout, follow_redirects=False, verify=shared_tls()
        )

    # -- keys ---------------------------------------------------------------------------------

    def _private_key(self) -> ec.EllipticCurvePrivateKey:
        if self._key is not None:
            return self._key
        try:
            pem = self._secrets.get(VAPID_KEY_NAME)
        except NotFoundError:
            key = ec.generate_private_key(ec.SECP256R1())  # nosemgrep  # VAPID is P-256 (RFC 8292)
            pem = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode("ascii")
            self._secrets.set(VAPID_KEY_NAME, pem, description="Web Push VAPID key", actor="system")
        loaded = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
        if not isinstance(loaded, ec.EllipticCurvePrivateKey):
            raise EveError("VAPID key is not an EC key")
        self._key = loaded
        return loaded

    def public_key(self) -> str:
        """Application server key for ``pushManager.subscribe`` (base64url)."""
        return b64url_encode(_public_bytes(self._private_key().public_key()))

    # -- subscriptions ------------------------------------------------------------------------

    def subscribe(
        self, endpoint: str, p256dh: str, auth: str, *, user_agent: str | None = None
    ) -> SubscriptionView:
        """Register or refresh a browser subscription."""
        parts = urlsplit(endpoint)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.port:
            raise InvalidSubscriptionError("endpoint must be a plain https URL")
        if not host_allowed(parts.hostname, self.allowed_hosts):
            raise InvalidSubscriptionError("push service host is not on the allow-list")
        try:
            key_bytes = b64url_decode(p256dh)
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key_bytes)
            auth_bytes = b64url_decode(auth)
        except (ValueError, TypeError) as exc:
            raise InvalidSubscriptionError("invalid subscription keys") from exc
        if len(auth_bytes) != 16:
            raise InvalidSubscriptionError("invalid subscription keys")
        with self._db.session() as session:
            row = session.scalar(
                select(PushSubscription).where(PushSubscription.endpoint == endpoint)
            )
            if row is None:
                row = PushSubscription(endpoint=endpoint, p256dh=p256dh, auth=auth)
                session.add(row)
            row.p256dh, row.auth, row.failures = p256dh, auth, 0
            row.user_agent = (user_agent or "")[:200] or None
            session.flush()
            return self._view(row)

    def unsubscribe(self, endpoint: str) -> bool:
        """Forget a browser. Returns whether it was known."""
        with self._db.session() as session:
            row = session.scalar(
                select(PushSubscription).where(PushSubscription.endpoint == endpoint)
            )
            if row is None:
                return False
            session.delete(row)
            return True

    def subscriptions(self) -> list[SubscriptionView]:
        """All registered browsers."""
        with self._db.session() as session:
            return [self._view(r) for r in session.scalars(select(PushSubscription))]

    @staticmethod
    def _view(row: PushSubscription) -> SubscriptionView:
        return SubscriptionView(
            id=row.id,
            endpoint_host=urlsplit(row.endpoint).hostname or "",
            user_agent=row.user_agent,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
        )

    # -- sending ------------------------------------------------------------------------------

    async def send_all(self, message: PushMessage, *, ttl: int = 3600) -> int:
        """Send to every subscription. Returns how many push services accepted it."""
        if self.on_this_computer is not None:
            self.on_this_computer(message)
        with self._db.session() as session:
            rows = [
                (r.id, r.endpoint, r.p256dh, r.auth)
                for r in session.scalars(select(PushSubscription))
            ]
        if not rows:
            return 0
        key = self._private_key()
        public = b64url_encode(_public_bytes(key.public_key()))
        payload = message.encode()
        delivered = 0
        async with self.client_factory() as client:
            for sub_id, endpoint, p256dh, auth in rows:
                parts = urlsplit(endpoint)
                if not parts.hostname or not host_allowed(parts.hostname, self.allowed_hosts):
                    continue
                body = encrypt_payload(payload, b64url_decode(p256dh), b64url_decode(auth))
                token = vapid_token(key, f"{parts.scheme}://{parts.netloc}", self.subject)
                headers = {
                    "TTL": str(ttl),
                    "Urgency": "normal",
                    "Content-Encoding": "aes128gcm",
                    "Content-Type": "application/octet-stream",
                    "Authorization": f"vapid t={token}, k={public}",
                }
                try:
                    response = await client.post(endpoint, content=body, headers=headers)
                    status = response.status_code
                except httpx.HTTPError as exc:
                    logger.warning(
                        "push failed", extra={"push_host": parts.hostname, "error": str(exc)}
                    )
                    status = 0
                delivered += int(200 <= status < 300)
                self._record(sub_id, status)
        return delivered

    def _record(self, sub_id: int, status: int) -> None:
        with self._db.session() as session:
            row = session.get(PushSubscription, sub_id)
            if row is None:
                return
            if status in (404, 410):
                session.delete(row)
            elif 200 <= status < 300:
                row.failures, row.last_used_at = 0, utcnow()
            else:
                row.failures += 1
                if row.failures >= MAX_FAILURES:
                    session.delete(row)
