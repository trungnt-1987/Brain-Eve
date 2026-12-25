# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""HTTP protections: Host allow-list (DNS rebinding), Origin check (CSRF), security
headers and rate limiting (ISO 27001 A.8.26, A.8.28, SEC-04).

Written from scratch for Eve as pure ASGI middleware so it also covers WebSocket upgrades.
"""

from __future__ import annotations

import ipaddress
import json
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from eve.core.config import Settings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        # blob: is the preview of a picture just attached in the chat (URL.createObjectURL).
        "img-src 'self' data: blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


# Swagger UI (/api/docs, never served in prod) loads its bundle from jsDelivr and starts
# with an inline script, so it gets a looser policy of its own.
DOCS_CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net",
        "img-src 'self' data: https://fastapi.tiangolo.com",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ]
)


def _headers(scope: Scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


def _port_ok(suffix: str) -> bool:
    """True for "" or ":" followed by 1-5 ASCII digits (RFC 3986 ``port = *DIGIT``)."""
    if not suffix:
        return True
    port = suffix[1:]
    return suffix[0] == ":" and 1 <= len(port) <= 5 and port.isascii() and port.isdigit()


def host_without_port(host: str) -> str:
    """Strip the port from a Host header value, keeping IPv6 brackets out.

    Returns "" (never allowed) when the port is not numeric or text follows "]", so a
    value such as ``allowed.host:8080.evil.com`` cannot pass as ``allowed.host`` (F14).
    """
    host = host.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return host
        return host[1:end] if _port_ok(host[end + 1 :]) else ""
    if host.count(":") == 1:
        name, _, port = host.partition(":")
        return name if _port_ok(":" + port) else ""
    return host


def host_allowed(host: str, allowed: Iterable[str]) -> bool:
    """Exact match or ``*.example.com`` wildcard (which does not match the apex)."""
    name = host_without_port(host)
    if not name:
        return False
    for pattern in allowed:
        pattern = pattern.lower()
        if pattern == "*":
            return True
        if pattern.startswith("*."):
            if name.endswith(pattern[1:]) and len(name) > len(pattern) - 1:
                return True
        elif name == pattern:
            return True
    return False


#: Name endings nobody can register on the public Internet: a web page on another site cannot
#: make a browser send them (``.local`` is mDNS, ``.home.arpa`` is RFC 8375).
_LOCAL_SUFFIXES = (".local", ".home.arpa")


def derived_host_ok(host: str) -> bool:
    """A Host Eve may accept without being listed (v0.1.0), outside prod.

    DNS rebinding works because the attacker's own name (``evil.example``) starts to point at
    the server, so the browser sends ``Host: evil.example``. An IP address, a one-word name
    (``eve``, ``nas``) or a ``.local`` name cannot be an attacker's name: opening
    ``http://192.168.1.50:8080`` sends that very address, which no other site can cause. A name
    with dots (``eve.example.com``) is never accepted here: list it in ``EVE_ALLOWED_HOSTS`` or
    turn on Remote access, which adds its own address.
    """
    name = host_without_port(host)
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
    except ValueError:
        pass
    else:
        return True
    if not name.isascii():
        return False
    labels = name.split(".")
    if len(labels) > 1 and not name.endswith(_LOCAL_SUFFIXES):
        return False
    return all(
        label and label.replace("-", "a").isalnum() and label[0] != "-" and label[-1] != "-"
        for label in labels
    )


def _host_port(host: str, default: int) -> int:
    """The port of a Host header value (already checked by ``host_without_port``)."""
    host = host.strip()
    if host.startswith("["):
        rest = host[host.find("]") + 1 :]
    elif host.count(":") == 1:
        rest = ":" + host.partition(":")[2]
    else:
        rest = ""
    return int(rest[1:]) if rest else default


def same_origin(origin: str, host: str) -> bool:
    """``origin`` (scheme://host[:port]) names the very ``host`` the request was sent to.

    A page of another site always carries its own address in ``Origin``, so a request whose
    Origin equals its (already checked) Host header was made from a page this server served.
    A port the Host leaves out is the default of the Origin's scheme.
    """
    parts = urlsplit(origin)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return False
    default = 443 if parts.scheme == "https" else 80
    try:
        origin_port = parts.port or default
    except ValueError:
        return False
    name = host_without_port(host)
    if not name or name != parts.hostname.lower():
        return False
    return origin_port == _host_port(host, default)


def origin_of(url: str) -> str | None:
    """``scheme://host[:port]`` of a URL, or None if it is not http(s)."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def client_ip(scope: Scope, trusted_header: str | None) -> str:
    """Client address. A proxy header is used only when explicitly trusted in settings."""
    if trusted_header:
        value = _headers(scope).get(trusted_header.lower())
        if value:
            return value.split(",")[0].strip()[:64]
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


def from_here(scope: Mapping[str, Any]) -> bool:
    """Asked on this computer, by this computer's own name: not through Remote access."""
    client = scope.get("client") or ("",)
    hosts = [v for k, v in scope.get("headers", []) if k.lower() == b"host"]
    return (
        client[0] == "127.0.0.1"
        and len(hosts) == 1
        and host_without_port(hosts[0].decode("latin-1")) in {"127.0.0.1", "localhost"}
    )


async def _reject(send: Send, status: int, code: str, message: str) -> None:
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class HostGuardMiddleware:
    """Reject requests whose Host header is not allowed. Stops DNS rebinding attacks."""

    def __init__(
        self,
        app: ASGIApp,
        allowed_hosts: list[str],
        extra: Callable[[], Iterable[str]] | None = None,
        derive: bool = False,
    ) -> None:
        self.app = app
        self.allowed = allowed_hosts
        #: Also accept the Hosts of ``derived_host_ok`` (not in prod).
        self.derive = derive
        #: Hosts known only at run time: the Remote access tunnel's (v0.1.0).
        self.extra = extra

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        host = _headers(scope).get("host", "")
        if (
            # Two of them: each check would believe a different one (RFC 9112 3.2 asks for 400).
            sum(name.lower() == b"host" for name, _ in scope.get("headers", [])) > 1
            or (
                not host_allowed(host, self.allowed)
                and not (self.derive and derived_host_ok(host))
                and not (self.extra is not None and host_allowed(host, self.extra()))
            )
        ):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await _reject(send, 400, "invalid_host", "invalid host header")
            return
        await self.app(scope, receive, send)


class OriginCheckMiddleware:
    """CSRF defence layer 1: state-changing requests must come from an allowed Origin.

    Layer 2 (a per-session token in ``X-CSRF-Token``) is enforced by the auth dependency.
    WebSocket handshakes are always checked because browsers do not apply SameSite to them
    consistently. Paths in ``exempt_prefixes`` (signed webhooks) skip this check.
    """

    def __init__(
        self,
        app: ASGIApp,
        allowed_origins: list[str],
        exempt_prefixes: tuple[str, ...] = ("/webhooks/",),
        extra: Callable[[], Iterable[str]] | None = None,
        derive: bool = False,
    ) -> None:
        self.app = app
        self.allowed = {o.lower() for o in allowed_origins}
        #: Also accept an Origin that is the request's own Host (not in prod).
        self.derive = derive
        self.exempt = exempt_prefixes
        #: Origins known only at run time: the Remote access tunnel's (v0.1.0).
        self.extra = extra

    def _origin_ok(self, scope: Scope) -> bool:
        headers = _headers(scope)
        origin = headers.get("origin")
        if origin is None and headers.get("referer"):
            origin = origin_of(headers["referer"])
        if origin is None or origin == "null":
            return False
        origin = origin.lower()
        if origin in self.allowed:
            return True
        if self.derive and same_origin(origin, headers.get("host", "")):
            return True
        return self.extra is not None and origin in {o.lower() for o in self.extra()}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        path: str = scope.get("path", "")
        needs_check = (kind == "websocket") or (
            kind == "http" and scope.get("method", "GET") not in SAFE_METHODS
        )
        if needs_check and not path.startswith(self.exempt) and not self._origin_ok(scope):
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await _reject(send, 403, "csrf_origin", "origin not allowed")
            return
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Add browser hardening headers to every HTTP response."""

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        headers = {
            "content-security-policy": CONTENT_SECURITY_POLICY,
            "x-content-type-options": "nosniff",
            "x-frame-options": "DENY",
            "referrer-policy": "no-referrer",
            "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
            "cross-origin-opener-policy": "same-origin",
            "cross-origin-resource-policy": "same-origin",
            "x-robots-tag": "noindex, nofollow",
        }
        if hsts:
            headers["strict-transport-security"] = "max-age=31536000; includeSubDomains"
        self.headers = [(k.encode(), v.encode()) for k, v in headers.items()]
        self.docs_headers = [
            (k, DOCS_CONTENT_SECURITY_POLICY.encode() if k == b"content-security-policy" else v)
            for k, v in self.headers
        ]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        defaults = self.docs_headers if path.rstrip("/") == "/api/docs" else self.headers

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                existing = {k.lower() for k, _ in message.get("headers", [])}
                extra = [(k, v) for k, v in defaults if k not in existing]
                if path.startswith("/api/") and b"cache-control" not in existing:
                    extra.append((b"cache-control", b"no-store"))
                message["headers"] = [*message.get("headers", []), *extra]
            await send(message)

        await self.app(scope, receive, send_wrapper)


@dataclass
class RateLimiter:
    """Sliding-window limiter kept in memory (one process in v0)."""

    limit: int
    window_seconds: float = 60.0
    _hits: dict[str, deque[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def hit(self, key: str, now: float | None = None) -> int:
        """Record a hit. Returns 0 if allowed, else seconds to wait before retrying."""
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= now - self.window_seconds:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return max(1, math.ceil(bucket[0] + self.window_seconds - now))
            bucket.append(now)
            if len(self._hits) > 10_000:
                self._prune(now)
            return 0

    def _prune(self, now: float) -> None:
        stale = [k for k, b in self._hits.items() if not b or b[-1] <= now - self.window_seconds]
        for key in stale:
            del self._hits[key]

    def reset(self) -> None:
        """Forget all hits (tests, admin unlock)."""
        with self._lock:
            self._hits.clear()


class RateLimitMiddleware:
    """Per-client-IP request limit for ``/api`` and WebSocket routes."""

    def __init__(
        self,
        app: ASGIApp,
        limiter: RateLimiter,
        trusted_header: str | None,
        unlimited: Callable[[Scope], bool] | None = None,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.trusted_header = trusted_header
        #: Eve's own window on Windows: other programs of the same computer share its address,
        #: and must not be able to use up its requests.
        self.unlimited = unlimited

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] in {"http", "websocket"}
            and scope.get("path", "").startswith(("/api/", "/ws"))
            and not (self.unlimited is not None and self.unlimited(scope))
        ):
            wait = self.limiter.hit(client_ip(scope, self.trusted_header))
            if wait:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1013})
                    return
                body = json.dumps(
                    {"error": {"code": "rate_limited", "message": "too many requests"}}
                ).encode()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 429,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"retry-after", str(wait).encode()),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


class ProxyHeaderGuardMiddleware:
    """Drop the trusted client-IP header unless the peer is a configured proxy.

    Without this, any container that can reach Eve directly (a compromised sidecar, a
    mis-set tunnel route) could pick its own IP for the login and webhook rate limits.
    """

    def __init__(
        self,
        app: ASGIApp,
        header: str | None,
        cidrs: Iterable[str],
        direct: Callable[[Scope], bool | None] | None = None,
    ) -> None:
        self.app = app
        self.header = header.lower().encode() if header else None
        #: Eve for Windows: the proxy and every other program share this computer's address, so
        #: a request that did not come through the proxy is told by its Host. ``None``: not there.
        self.direct = direct
        self.networks = [ipaddress.ip_network(c, strict=False) for c in cidrs]

    def _trusted(self, scope: Scope) -> bool:
        client = scope.get("client")
        try:
            peer = ipaddress.ip_address(str(client[0])) if client else None
        except ValueError:
            return False
        return peer is not None and any(peer in net for net in self.networks)

    def _from_outside(self, scope: Scope) -> bool:
        """The proxy named a visitor, and not this computer."""
        given = [v for k, v in scope.get("headers", []) if k.lower() == self.header]
        try:
            return len(given) == 1 and not ipaddress.ip_address(given[0].decode()).is_loopback
        except ValueError:
            return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        asked = scope["type"] in ("http", "websocket")
        direct = self.direct(scope) if asked and self.direct is not None else None
        if direct is False and not self._from_outside(scope):
            # A program on this computer that uses the public name: its failed sign-ins would
            # count as the window's.
            if scope["type"] == "http":
                await _reject(send, 403, "permission_denied", "not a request of Remote access")
            else:
                await send({"type": "websocket.close", "code": 1008})
            return
        if asked and self.header and self.networks and (not self._trusted(scope) or direct is True):
            headers = [(k, v) for k, v in scope.get("headers", []) if k.lower() != self.header]
            scope = {**scope, "headers": headers}
        await self.app(scope, receive, send)


def install_web_security(
    app: ASGIApp,
    settings: Settings,
    limiter: RateLimiter,
    *,
    extra_hosts: Callable[[], Iterable[str]] | None = None,
    extra_origins: Callable[[], Iterable[str]] | None = None,
    unlimited: Callable[[Scope], bool] | None = None,
    direct: Callable[[Scope], bool | None] | None = None,
) -> ASGIApp:
    """Wrap ``app`` with all protections. Outermost runs first: Host, headers, rate, Origin.

    ``extra_hosts`` / ``extra_origins``: the Remote access tunnel's address (v0.1.0).
    """
    wrapped: ASGIApp = OriginCheckMiddleware(
        app, settings.allowed_origins, extra=extra_origins, derive=settings.auto_hosts
    )
    wrapped = RateLimitMiddleware(wrapped, limiter, settings.trusted_proxy_header, unlimited)
    wrapped = SecurityHeadersMiddleware(wrapped, hsts=settings.secure_cookies)
    wrapped = HostGuardMiddleware(
        wrapped, settings.allowed_hosts, extra=extra_hosts, derive=settings.auto_hosts
    )
    return ProxyHeaderGuardMiddleware(
        wrapped, settings.trusted_proxy_header, settings.trusted_proxy_cidrs, direct
    )
