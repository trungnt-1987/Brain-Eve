# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Incoming webhooks verified with HMAC-SHA256 (EVE-040, ISO 27001 A.8.20, risk R12).

Each endpoint has a random public id (the URL path) and its own secret kept encrypted in the
secret store. Two signature schemes are accepted:

``eve`` (default, recommended)
    ``X-Eve-Timestamp: <unix seconds>`` and ``X-Eve-Signature: v1=<hex>`` where the signature
    is ``HMAC-SHA256(secret, "<timestamp>." + raw_body)``. Requests older or newer than the
    tolerance (5 minutes) are refused and a signature is accepted only once, which stops
    replays.

``github``
    ``X-Hub-Signature-256: sha256=<hex>`` over the raw body, as GitHub sends it. GitHub signs
    no timestamp, so replays are stopped by remembering ``X-GitHub-Delivery`` ids.

Unknown ids, disabled endpoints and bad signatures all get the same 401 so the endpoint list
cannot be probed. Payloads are stored as untrusted data and are never run as instructions.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select

from eve.core.db import Database, utcnow
from eve.core.errors import (
    AuthenticationError,
    BrainPausedError,
    ConflictError,
    EveError,
    NotFoundError,
)
from eve.jobs.inbox import InboxKind, InboxService
from eve.jobs.kanban import KanbanService
from eve.jobs.models import WebhookEndpoint
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

MAX_ENDPOINTS = 50
TOLERANCE_SECONDS = 300
REPLAY_CACHE_SIZE = 10_000
GENERIC_ERROR = "invalid webhook signature"
#: Seconds a sender is asked to wait when the Brain is paused (Retry-After).
PAUSE_RETRY = 300


class WebhookScheme(StrEnum):
    """How the sender signs requests."""

    EVE = "eve"
    GITHUB = "github"


class WebhookAction(StrEnum):
    """What Eve does with a verified payload."""

    INBOX = "inbox"
    KANBAN = "kanban"


class InvalidWebhookError(EveError):
    """Bad webhook configuration input."""

    code = "invalid_webhook"


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_DIGITS = re.compile(r"[0-9]{1,16}")


def ascii_int(value: str | None) -> int | None:
    """ASCII digits only (SR-03): ``"²".isdigit()`` is true but ``int("²")`` raises, and a
    5000-digit value trips Python's int size guard; both used to give an unauthenticated 500.
    """
    return int(value) if value is not None and _DIGITS.fullmatch(value) else None


@dataclass(frozen=True)
class WebhookView:
    """An endpoint as returned by the API. Never includes the secret."""

    id: str
    name: str
    scheme: str
    action: str
    enabled: bool
    received_count: int
    last_received_at: datetime | None
    created_at: datetime
    path: str

    @classmethod
    def of(cls, row: WebhookEndpoint, prefix: str = "") -> WebhookView:
        """Build from a row."""
        return cls(
            id=row.id,
            name=row.name,
            scheme=row.scheme,
            action=row.action,
            enabled=row.enabled,
            received_count=row.received_count,
            last_received_at=row.last_received_at,
            created_at=row.created_at,
            path=f"/webhooks{prefix}/in/{row.id}",
        )


@dataclass(frozen=True)
class WebhookCreated:
    """Returned once at creation or rotation: the only time the secret is shown."""

    endpoint: WebhookView
    secret: str


def secret_name(endpoint_id: str) -> str:
    """Secret store key of an endpoint."""
    return f"webhook.{endpoint_id}.hmac"


def sign_eve(secret: str, timestamp: int, body: bytes) -> str:
    """Signature value for the ``eve`` scheme (also used by senders and tests)."""
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"v1={digest.hexdigest()}"


def sign_github(secret: str, body: bytes) -> str:
    """Signature value for the ``github`` scheme."""
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class ReplayCache:
    """Remembers recently seen ids for ``ttl`` seconds (bounded, thread-safe)."""

    def __init__(self, ttl: float, size: int = REPLAY_CACHE_SIZE) -> None:
        self.ttl = ttl
        self.size = size
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def check_and_add(self, key: str, now: float | None = None) -> bool:
        """True if ``key`` is new (and remember it); False if it is a replay."""
        now = time.monotonic() if now is None else now
        with self._lock:
            while self._seen:
                oldest, seen_at = next(iter(self._seen.items()))
                if seen_at > now - self.ttl and len(self._seen) < self.size:
                    break
                del self._seen[oldest]
            if key in self._seen:
                return False
            self._seen[key] = now
            return True

    def forget(self, key: str) -> None:
        """Take ``key`` back: its delivery was not kept, so the sender's retry is not a replay."""
        with self._lock:
            self._seen.pop(key, None)


def _clean(text: str) -> str:
    """``text`` without half characters: JSON may carry ``"\\ud800"`` (a sender that cut an
    emoji in two), which the database cannot store."""
    return text.encode("utf-8", "replace").decode()


def _summary(payload: bytes, content_type: str) -> tuple[str | None, str]:
    """Extract an optional title and a readable body from the payload."""
    text = payload.decode("utf-8", errors="replace")
    if "json" in content_type or text.lstrip().startswith(("{", "[")):
        try:
            data: Any = json.loads(text)
            shown = json.dumps(data, ensure_ascii=False, indent=2)
        except (ValueError, RecursionError):  # not JSON, or nested past any reading
            return None, text
        title = None
        if isinstance(data, dict):
            for key in ("title", "subject", "summary", "text", "message"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    title = value.strip()
                    break
        return _clean(title) if title else None, _clean(shown)
    return None, text


class WebhookService:
    """Manage endpoints and verify incoming deliveries."""

    def __init__(
        self,
        db: Database,
        secrets_store: SecretStore,
        audit: AuditLog,
        inbox: InboxService,
        kanban: KanbanService,
        *,
        tolerance_seconds: int = TOLERANCE_SECONDS,
    ) -> None:
        self._db = db
        self._secrets = secrets_store
        self._audit = audit
        self._inbox = inbox
        self._kanban = kanban
        self.tolerance = tolerance_seconds
        self._replay = ReplayCache(ttl=max(2 * tolerance_seconds, 3600))
        self._dummy_secret = secrets.token_urlsafe(32)
        #: ``/b/<Brain id>`` in the URLs shown (set by :class:`eve.state.AppState`).
        self.path_prefix = ""

    # -- management ---------------------------------------------------------------------------

    def all(self) -> list[WebhookView]:
        """All endpoints."""
        with self._db.session() as session:
            rows = session.scalars(select(WebhookEndpoint).order_by(WebhookEndpoint.created_at))
            return [WebhookView.of(r, self.path_prefix) for r in rows]

    def create(
        self,
        name: str,
        *,
        scheme: WebhookScheme = WebhookScheme.EVE,
        action: WebhookAction = WebhookAction.INBOX,
        actor: str | None = None,
    ) -> WebhookCreated:
        """New endpoint with a fresh 256-bit secret."""
        name = " ".join(_CONTROL.sub(" ", name).split())[:100]
        if not name:
            raise InvalidWebhookError("name is required")
        endpoint_id = secrets.token_hex(16)
        with self._db.session() as session:
            if len(list(session.scalars(select(WebhookEndpoint.id)))) >= MAX_ENDPOINTS:
                raise InvalidWebhookError(f"at most {MAX_ENDPOINTS} webhooks")
        secret = secrets.token_urlsafe(32)
        self._secrets.set(
            secret_name(endpoint_id), secret, description=f"webhook {name}", actor=actor
        )
        with self._db.session() as session:
            row = WebhookEndpoint(
                id=endpoint_id, name=name, scheme=scheme.value, action=action.value, enabled=True
            )
            session.add(row)
            session.flush()
            view = WebhookView.of(row, self.path_prefix)
        self._audit.record("webhook.create", "success", actor=actor, target=endpoint_id)
        return WebhookCreated(view, secret)

    def rotate(self, endpoint_id: str, *, actor: str | None = None) -> WebhookCreated:
        """Replace the secret. The old one stops working immediately."""
        view = self._view(endpoint_id)
        secret = secrets.token_urlsafe(32)
        self._secrets.set(secret_name(endpoint_id), secret, actor=actor)
        self._audit.record("webhook.rotate", "success", actor=actor, target=endpoint_id)
        return WebhookCreated(view, secret)

    def set_enabled(
        self, endpoint_id: str, enabled: bool, *, actor: str | None = None
    ) -> WebhookView:
        """Pause or resume an endpoint."""
        with self._db.session() as session:
            row = session.get(WebhookEndpoint, endpoint_id)
            if row is None:
                raise NotFoundError("webhook not found")
            row.enabled = enabled
            view = WebhookView.of(row, self.path_prefix)
        self._audit.record(
            "webhook.enable" if enabled else "webhook.disable",
            "success",
            actor=actor,
            target=endpoint_id,
        )
        return view

    def delete(self, endpoint_id: str, *, actor: str | None = None) -> None:
        """Remove an endpoint and its secret."""
        with self._db.session() as session:
            row = session.get(WebhookEndpoint, endpoint_id)
            if row is None:
                raise NotFoundError("webhook not found")
            session.delete(row)
        with contextlib.suppress(NotFoundError):
            self._secrets.delete(secret_name(endpoint_id), actor=actor)
        self._audit.record("webhook.delete", "success", actor=actor, target=endpoint_id)

    def _view(self, endpoint_id: str) -> WebhookView:
        with self._db.session() as session:
            row = session.get(WebhookEndpoint, endpoint_id)
            if row is None:
                raise NotFoundError("webhook not found")
            return WebhookView.of(row, self.path_prefix)

    # -- delivery -----------------------------------------------------------------------------

    def receive(
        self,
        endpoint_id: str,
        body: bytes,
        headers: dict[str, str],
        *,
        ip: str | None = None,
        now: float | None = None,
        hold: bool = False,
    ) -> str:
        """Verify and handle one delivery. Returns the created item reference.

        ``hold`` (the Brain is paused): a genuine delivery gets 503 before its replay key is
        kept, so the sender's retry after the Brain runs again is accepted.
        """
        wall = time.time() if now is None else now
        with self._db.session() as session:
            row = session.get(WebhookEndpoint, endpoint_id)
            config = (row.name, row.scheme, row.action, row.enabled) if row else None
        secret = self._dummy_secret
        if config is not None:
            try:
                secret = self._secrets.get(secret_name(endpoint_id))
            except NotFoundError:
                config = None
        name, scheme, action, enabled = config or ("", WebhookScheme.EVE.value, "", False)
        if scheme == WebhookScheme.GITHUB:
            ok, replay_key = self._verify_github(secret, body, headers)
        else:
            ok, replay_key = self._verify_eve(secret, body, headers, wall)
        if not ok or config is None or not enabled:
            # Unknown ids are not audited (SR-02): a sender choosing random ids could
            # otherwise write one audit row per request. Known endpoints keep their record.
            if config is not None:
                self._audit.record("webhook.receive", "failure", target=endpoint_id[:64], ip=ip)
            raise AuthenticationError(GENERIC_ERROR)
        if hold:
            raise BrainPausedError("Brain is paused; try again later", retry_after=PAUSE_RETRY)
        seen = f"{endpoint_id}:{replay_key}"
        if not self._replay.check_and_add(seen):
            self._audit.record(
                "webhook.receive",
                "failure",
                target=endpoint_id,
                ip=ip,
                details={"reason": "replay"},
            )
            raise ConflictError("duplicate delivery")
        try:
            ref = self._handle(endpoint_id, name, action, body, headers.get("content-type", ""))
        except Exception:
            self._replay.forget(seen)
            raise
        with self._db.session() as session:
            stored = session.get(WebhookEndpoint, endpoint_id)
            if stored is not None:
                stored.received_count += 1
                stored.last_received_at = utcnow()
        self._audit.record("webhook.receive", "success", target=endpoint_id, ip=ip)
        return ref

    def known(self, endpoint_id: str) -> bool:
        """Whether an endpoint with this id exists (used to key the rate limiter)."""
        with self._db.session() as session:
            return session.get(WebhookEndpoint, endpoint_id) is not None

    def _verify_eve(
        self, secret: str, body: bytes, headers: dict[str, str], now: float
    ) -> tuple[bool, str]:
        stamp = ascii_int(headers.get("x-eve-timestamp"))
        signature = headers.get("x-eve-signature", "")
        expected = sign_eve(secret, stamp or 0, body)
        valid = hmac.compare_digest(expected.encode(), signature.encode("utf-8", "replace"))
        fresh = stamp is not None and abs(now - stamp) <= self.tolerance
        return valid and fresh, signature

    @staticmethod
    def _verify_github(secret: str, body: bytes, headers: dict[str, str]) -> tuple[bool, str]:
        signature = headers.get("x-hub-signature-256", "")
        valid = hmac.compare_digest(
            sign_github(secret, body).encode(), signature.encode("utf-8", "replace")
        )
        delivery = headers.get("x-github-delivery", "")[:100]
        return valid and bool(delivery), delivery

    def _handle(
        self, endpoint_id: str, name: str, action: str, body: bytes, content_type: str
    ) -> str:
        title, text = _summary(body, content_type)
        heading = f"[{name}] {title}" if title else f"Webhook: {name}"
        if action == WebhookAction.KANBAN:
            card = self._kanban.create(
                heading,
                description="Nội dung từ webhook (dữ liệu bên ngoài, chưa kiểm chứng):\n\n" + text,
                source="webhook",
            )
            return f"card:{card.id}"
        item = self._inbox.add(
            InboxKind.WEBHOOK, heading, text, source_ref=f"webhook:{endpoint_id}", untrusted=True
        )
        return f"inbox:{item.id}"
