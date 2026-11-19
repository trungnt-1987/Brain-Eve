# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from eve.core.config import Settings
from eve.security.web import (
    ProxyHeaderGuardMiddleware,
    RateLimiter,
    client_ip,
    host_allowed,
    host_without_port,
    origin_of,
)
from eve.state import AppState


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("localhost:8000", "localhost"),
        ("[::1]:8000", "::1"),
        ("::1", "::1"),
        ("EVE.Example.com", "eve.example.com"),
        ("192.168.116.15:8080", "192.168.116.15"),
        # F14 (EVE-062): a non-numeric "port" must not be stripped away.
        ("192.168.116.15:8080.evil.com", ""),
        ("localhost:evil.com", ""),
        ("localhost:", ""),
        ("localhost:123456", ""),
        ("localhost:\uff18\uff10", ""),  # fullwidth digits
        ("[::1]:8000.evil.com", ""),
        ("[::1]evil.com", ""),
    ],
)
def test_host_without_port(host: str, expected: str) -> None:
    assert host_without_port(host) == expected


def test_host_allowed_rejects_non_numeric_port() -> None:
    allowed = ["localhost", "127.0.0.1", "192.168.116.15"]
    assert host_allowed("192.168.116.15:8080", allowed)
    assert not host_allowed("192.168.116.15:8080.evil.com", allowed)
    assert not host_allowed("localhost:5173.evil.com", allowed)
    assert not host_allowed("[::1]:80.evil.com", ["::1"])


def test_host_allowed_rules() -> None:
    allowed = ["localhost", "*.example.com"]
    assert host_allowed("localhost:5173", allowed)
    assert host_allowed("eve.example.com", allowed)
    assert not host_allowed("example.com", allowed)
    assert not host_allowed("evil.com", allowed)
    assert not host_allowed("", allowed)
    assert host_allowed("anything", ["*"])


def test_origin_of() -> None:
    assert origin_of("https://Eve.example.com/path?q=1") == "https://eve.example.com"
    assert origin_of("javascript:alert(1)") is None


def test_client_ip_trusts_header_only_when_configured() -> None:
    scope = {"client": ("10.0.0.1", 1), "headers": [(b"cf-connecting-ip", b"1.2.3.4, 5.6.7.8")]}
    assert client_ip(scope, None) == "10.0.0.1"
    assert client_ip(scope, "CF-Connecting-IP") == "1.2.3.4"
    assert client_ip({"headers": []}, None) == "unknown"


def test_rate_limiter_window() -> None:
    limiter = RateLimiter(limit=2, window_seconds=10)
    assert limiter.hit("a", now=0) == 0
    assert limiter.hit("a", now=1) == 0
    assert limiter.hit("a", now=2) == 8
    assert limiter.hit("b", now=2) == 0
    assert limiter.hit("a", now=10.5) == 0
    limiter._prune(100)
    assert not limiter._hits
    limiter.hit("c", now=1)
    limiter.reset()
    assert not limiter._hits


def test_dns_rebinding_host_rejected(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Host": "attacker.example"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_host"


def test_host_with_non_numeric_port_rejected(client: TestClient) -> None:
    # F14 (EVE-062): found on the test VM, "192.168.116.15:8080.evil.com" returned 200.
    assert client.get("/api/health", headers={"Host": "localhost:8080"}).status_code == 200
    response = client.get("/api/health", headers={"Host": "localhost:8080.evil.com"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_host"


def test_origin_required_for_post(client: TestClient) -> None:
    body = {"username": "x", "password": "y", "totp": "000000"}
    bad = client.post("/api/auth/login", json=body, headers={"Origin": "https://evil.example"})
    assert bad.status_code == 403
    assert bad.json()["error"]["code"] == "csrf_origin"
    client.headers.pop("Origin")
    assert client.post("/api/auth/login", json=body).status_code == 403
    referer = client.post(
        "/api/auth/login", json=body, headers={"Referer": "http://localhost:5173/login"}
    )
    assert referer.status_code == 401


def test_webhooks_are_exempt_from_origin(client: TestClient) -> None:
    client.headers.pop("Origin")
    assert client.post("/webhooks/telegram").status_code == 404


def test_security_headers(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.json()["status"] == "ok"
    headers = response.headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store"
    assert headers["x-robots-tag"].startswith("noindex")
    assert "strict-transport-security" not in headers
    assert "x-request-id" in headers


def test_api_rate_limit(client: TestClient, state: AppState) -> None:
    state.api_limiter.limit = 3
    state.api_limiter.reset()
    codes = [client.get("/api/health").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_websocket_checks(client: TestClient) -> None:
    from starlette.websockets import WebSocketDisconnect

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}),
    ):
        pass
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws", headers={"Host": "evil.example"}),
    ):
        pass


def test_docs_get_their_own_csp(client: TestClient) -> None:
    docs = client.get("/api/docs")
    assert "https://cdn.jsdelivr.net" in docs.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in docs.headers["content-security-policy"]
    api = client.get("/api/health")
    assert "cdn.jsdelivr.net" not in api.headers["content-security-policy"]


def test_proxy_header_dropped_unless_peer_is_trusted_proxy() -> None:
    seen: list[str] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(client_ip(scope, "X-Real-IP"))

    guard = ProxyHeaderGuardMiddleware(app, "X-Real-IP", ["172.31.250.0/28"])

    def scope(peer: str) -> Scope:
        return {"type": "http", "client": (peer, 1), "headers": [(b"x-real-ip", b"9.9.9.9")]}

    async def run() -> None:
        async def receive() -> Message:
            return {"type": "http.disconnect"}

        async def send(message: Message) -> None:
            return None

        await guard(scope("172.31.250.3"), receive, send)  # eve-web: header kept
        await guard(scope("172.31.252.2"), receive, send)  # sidecar: header dropped
        await guard(scope("not-an-ip"), receive, send)

    asyncio.run(run())
    assert seen == ["9.9.9.9", "172.31.252.2", "not-an-ip"]
    with pytest.raises(ValueError, match="trusted_proxy_cidrs"):
        Settings(trusted_proxy_cidrs="10.0.0.0/33")
    assert Settings(trusted_proxy_cidrs="10.0.0.0/8, 172.31.250.0/28").trusted_proxy_cidrs == [
        "10.0.0.0/8",
        "172.31.250.0/28",
    ]
