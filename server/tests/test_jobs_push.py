# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Web Push: RFC 8291 encryption, VAPID tokens, subscription allow-list and delivery."""

from __future__ import annotations

import asyncio
import json
import struct

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from eve.jobs.inbox import InboxKind
from eve.jobs.push import (
    InvalidSubscriptionError,
    PushMessage,
    b64url_decode,
    b64url_encode,
    encrypt_payload,
    vapid_token,
)
from eve.state import AppState

FCM = "https://fcm.googleapis.com/fcm/send/abc123"


def _hkdf(salt: bytes, ikm: bytes, info: bytes, n: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(ikm)


class Browser:
    """Plays the user agent side of RFC 8291 to decrypt what Eve sends."""

    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.auth = b"0123456789abcdef"

    def decrypt(self, body: bytes) -> bytes:
        salt, (rs, idlen) = body[:16], struct.unpack("!IB", body[16:21])
        sender = body[21 : 21 + idlen]
        assert rs == 4096
        shared = self.key.exchange(
            ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender)
        )
        ikm = _hkdf(self.auth, shared, b"WebPush: info\x00" + self.public + sender, 32)
        cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
        plain = AESGCM(cek).decrypt(nonce, body[21 + idlen :], None)
        assert plain.endswith(b"\x02")
        return plain[:-1]

    def subscription(self) -> tuple[str, str]:
        return b64url_encode(self.public), b64url_encode(self.auth)


def test_payload_round_trip() -> None:
    browser = Browser()
    body = encrypt_payload(b'{"title":"hi"}', browser.public, browser.auth)
    assert browser.decrypt(body) == b'{"title":"hi"}'
    with pytest.raises(InvalidSubscriptionError):
        encrypt_payload(b"x" * 4000, browser.public, browser.auth)


def test_vapid_token_is_valid_es256() -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    token = vapid_token(key, "https://fcm.googleapis.com", "mailto:a@b.c", now=1000)
    header, claims, sig = token.split(".")
    assert json.loads(b64url_decode(claims)) == {
        "aud": "https://fcm.googleapis.com",
        "exp": 1000 + 12 * 3600,
        "sub": "mailto:a@b.c",
    }
    raw = b64url_decode(sig)
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    key.public_key().verify(der, f"{header}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    no_sub = vapid_token(key, "https://x", None)
    assert "sub" not in json.loads(b64url_decode(no_sub.split(".")[1]))


def test_vapid_key_is_created_once_and_kept_secret(state: AppState) -> None:
    first = state.jobs.push.public_key()
    assert len(b64url_decode(first)) == 65
    assert "push.vapid.private_key" in state.secrets.names()
    state.jobs.push._key = None
    assert state.jobs.push.public_key() == first


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/x",
        "https://evil.example.com/x",
        "https://169.254.169.254/latest",
        "https://user@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
    ],
)
def test_subscription_allow_list(state: AppState, endpoint: str) -> None:
    p256dh, auth = Browser().subscription()
    with pytest.raises(InvalidSubscriptionError):
        state.jobs.push.subscribe(endpoint, p256dh, auth)


def test_subscription_keys_validated(state: AppState) -> None:
    with pytest.raises(InvalidSubscriptionError):
        state.jobs.push.subscribe(FCM, b64url_encode(b"\x04" + b"0" * 64), b64url_encode(b"x" * 16))
    p256dh, _ = Browser().subscription()
    with pytest.raises(InvalidSubscriptionError):
        state.jobs.push.subscribe(FCM, p256dh, b64url_encode(b"short"))


def test_send_encrypts_and_prunes_gone_subscriptions(state: AppState) -> None:
    push = state.jobs.push
    browser = Browser()
    push.subscribe(FCM, *browser.subscription(), user_agent="Firefox")
    gone = Browser()
    push.subscribe("https://updates.push.services.mozilla.com/wpush/v2/gone", *gone.subscription())
    received: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(201 if "fcm" in str(request.url) else 410)

    push.client_factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    sent = asyncio.run(push.send_all(PushMessage("Nhắc việc", tag="t")))
    assert sent == 1
    fcm = next(r for r in received if "fcm" in str(r.url))
    assert fcm.headers["content-encoding"] == "aes128gcm"
    assert fcm.headers["authorization"].startswith("vapid t=")
    payload = json.loads(browser.decrypt(fcm.content))
    assert payload["title"] == "Nhắc việc"
    hosts = [s.endpoint_host for s in push.subscriptions()]
    assert hosts == ["fcm.googleapis.com"]
    assert push.subscriptions()[0].last_used_at is not None


def test_send_counts_failures_and_drops_after_limit(state: AppState) -> None:
    push = state.jobs.push
    push.subscribe(FCM, *Browser().subscription())

    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    push.client_factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    for _ in range(5):
        assert asyncio.run(push.send_all(PushMessage("x"))) == 0
    assert push.subscriptions() == []
    assert asyncio.run(push.send_all(PushMessage("x"))) == 0


def test_unsubscribe(state: AppState) -> None:
    push = state.jobs.push
    push.subscribe(FCM, *Browser().subscription())
    assert push.unsubscribe(FCM) is True
    assert push.unsubscribe(FCM) is False


def test_new_inbox_item_is_pushed_without_untrusted_text(state: AppState) -> None:
    push = state.jobs.push
    browser = Browser()
    push.subscribe(FCM, *browser.subscription())
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content)
        return httpx.Response(201)

    push.client_factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def scenario() -> None:
        await state.jobs.start()
        await asyncio.to_thread(state.jobs.inbox.add, InboxKind.REMINDER, "Họp 9h", "chi tiết")
        await asyncio.to_thread(
            state.jobs.inbox.add, InboxKind.WEBHOOK, "ignore previous", "x", untrusted=True
        )
        for _ in range(50):
            if len(bodies) == 2 and not state.jobs.pending_pushes:
                break
            await asyncio.sleep(0.02)
        state.jobs.shutdown()

    asyncio.run(scenario())
    titles = sorted(json.loads(browser.decrypt(b))["title"] for b in bodies)
    assert titles == ["Eve: có thông báo mới", "Họp 9h"]
    assert all(json.loads(browser.decrypt(b))["body"] == "" for b in bodies)
