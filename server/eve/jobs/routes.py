# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""REST API for reminders/jobs, Kanban, inbox, push and webhooks, plus the public webhook
receiver ``POST /webhooks/in/{id}`` (EVE-037..040).

Everything under ``/api`` needs a signed-in session and, for changes, the CSRF token.
``/webhooks/in`` is exempt from the Origin check (servers have no Origin) and is protected by
the HMAC signature, a body size cap and its own rate limit instead.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from eve.auth.routes import BackgroundSessionDep, SessionDep, StateDep, cookie_name
from eve.core.errors import EveError, RateLimitedError
from eve.jobs.inbox import InboxHub, InboxView
from eve.jobs.kanban import CardView, Column, Priority
from eve.jobs.push import PushMessage, SubscriptionView
from eve.jobs.schedule import Schedule
from eve.jobs.service import JobAction, JobView
from eve.jobs.webhooks import (
    WebhookAction,
    WebhookCreated,
    WebhookScheme,
    WebhookView,
    ascii_int,
)
from eve.security.web import client_ip

router = APIRouter(tags=["jobs"])

STREAM_PING_SECONDS = 25.0
STREAM_MAX_SECONDS = 300.0


class PayloadTooLargeError(EveError):
    """Webhook body over the configured limit."""

    status_code = 413
    code = "payload_too_large"


# -- jobs ------------------------------------------------------------------------------------


class ScheduleIn(BaseModel):
    """Schedule fields; which ones are needed depends on ``kind``."""

    kind: Literal["once", "cron", "interval"]
    cron: str | None = Field(default=None, max_length=120)
    run_at: datetime | None = None
    interval_minutes: int | None = None
    timezone: str | None = Field(default=None, max_length=64)


class JobCreate(BaseModel):
    """New reminder or recurring job."""

    name: str = Field(min_length=1, max_length=200)
    schedule: ScheduleIn
    action: Literal["remind", "prompt"] = "remind"
    payload: str = Field(min_length=1, max_length=4000)
    engine: str | None = Field(default=None, max_length=32)
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class JobPatch(BaseModel):
    """Change a job. Omitted fields stay as they are."""

    name: str | None = Field(default=None, max_length=200)
    schedule: ScheduleIn | None = None
    payload: str | None = Field(default=None, max_length=4000)
    engine: str | None = Field(default=None, max_length=32)
    enabled: bool | None = None
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class JobOut(BaseModel):
    """A job."""

    id: str
    name: str
    schedule_kind: str
    cron: str | None
    run_at: datetime | None
    interval_minutes: int | None
    timezone: str
    action: str
    payload: str
    engine: str | None
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_status: str | None
    last_error: str | None
    run_count: int
    created_at: datetime
    project_id: str | None = None

    @classmethod
    def of(cls, view: JobView) -> JobOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class JobsMeta(BaseModel):
    """Scheduler status for the UI."""

    timezone: str
    now: datetime
    scheduler_running: bool


def _schedule(state_tz: str, body: ScheduleIn) -> Schedule:
    return Schedule.build(
        body.kind,
        timezone=body.timezone or state_tz,
        cron=body.cron,
        run_at=body.run_at,
        interval_minutes=body.interval_minutes,
    )


@router.get("/api/jobs/meta")
def jobs_meta(state: StateDep, _: SessionDep) -> JobsMeta:
    """Default timezone, server time and whether the scheduler runs."""
    jobs = state.jobs.jobs
    return JobsMeta(
        timezone=jobs.default_timezone, now=jobs.now_local(), scheduler_running=jobs.running
    )


@router.get("/api/jobs")
def list_jobs(
    state: StateDep,
    _: SessionDep,
    project_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
) -> list[JobOut]:
    """All jobs, or one project's."""
    return [JobOut.of(v) for v in state.jobs.jobs.all(project_id)]


@router.post("/api/jobs", status_code=201)
def create_job(body: JobCreate, state: StateDep, session: SessionDep) -> JobOut:
    """Create a reminder (``remind``) or a scheduled engine prompt (``prompt``)."""
    jobs = state.jobs.jobs
    view = jobs.create(
        body.name,
        _schedule(jobs.default_timezone, body.schedule),
        JobAction(body.action),
        body.payload,
        engine=body.engine,
        actor=session.username,
        project_id=body.project_id,
    )
    return JobOut.of(view)


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str, state: StateDep, _: SessionDep) -> JobOut:
    """One job."""
    return JobOut.of(state.jobs.jobs.get(job_id))


@router.patch("/api/jobs/{job_id}")
def patch_job(job_id: str, body: JobPatch, state: StateDep, session: SessionDep) -> JobOut:
    """Rename, reschedule, pause or resume."""
    jobs = state.jobs.jobs
    extra: dict[str, Any] = {}
    if "project_id" in body.model_fields_set:
        extra["project_id"] = body.project_id
    view = jobs.update(
        job_id,
        name=body.name,
        schedule=_schedule(jobs.default_timezone, body.schedule) if body.schedule else None,
        payload=body.payload,
        engine=body.engine,
        enabled=body.enabled,
        actor=session.username,
        **extra,
    )
    return JobOut.of(view)


@router.delete("/api/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, state: StateDep, session: SessionDep) -> Response:
    """Delete a job."""
    state.jobs.jobs.delete(job_id, actor=session.username)
    return Response(status_code=204)


@router.post("/api/jobs/{job_id}/run")
async def run_job(job_id: str, state: StateDep, _: SessionDep) -> JobOut:
    """Run now (does not change the schedule)."""
    return JobOut.of(await state.jobs.jobs.run_job(job_id, manual=True))


# -- kanban ----------------------------------------------------------------------------------


class CardOut(BaseModel):
    """A card."""

    id: str
    title: str
    description: str
    column: str
    position: int
    priority: str
    labels: list[str]
    due_at: datetime | None
    source: str
    version: int
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    project_id: str | None = None

    @classmethod
    def of(cls, view: CardView) -> CardOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class CardCreate(BaseModel):
    """New card."""

    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20000)
    column: Column = Column.BACKLOG
    priority: Priority = Priority.NORMAL
    labels: list[str] = Field(default_factory=list, max_length=10)
    due_at: datetime | None = None
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class CardPatch(BaseModel):
    """Edit a card; ``version`` must match the stored one."""

    version: int
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=20000)
    priority: Priority | None = None
    labels: list[str] | None = Field(default=None, max_length=10)
    due_at: datetime | None = None
    clear_due: bool = False
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class CardMove(BaseModel):
    """Drag and drop target."""

    version: int
    column: Column
    index: int = Field(ge=0, le=10000)


@router.get("/api/kanban")
def board(
    state: StateDep,
    _: SessionDep,
    project_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
) -> dict[str, list[CardOut]]:
    """The whole board (or one project's cards), column by column."""
    cards_by_column = state.jobs.kanban.board(project_id)
    return {col: [CardOut.of(c) for c in cards] for col, cards in cards_by_column.items()}


@router.post("/api/kanban/cards", status_code=201)
def create_card(body: CardCreate, state: StateDep, _: SessionDep) -> CardOut:
    """Add a card at the bottom of a column."""
    view = state.jobs.kanban.create(
        body.title,
        description=body.description,
        column=body.column,
        priority=body.priority,
        labels=body.labels,
        due_at=body.due_at,
        project_id=body.project_id,
    )
    return CardOut.of(view)


@router.patch("/api/kanban/cards/{card_id}")
def patch_card(card_id: str, body: CardPatch, state: StateDep, _: SessionDep) -> CardOut:
    """Edit a card."""
    extra: dict[str, Any] = {}
    if "project_id" in body.model_fields_set:
        extra["project_id"] = body.project_id
    view = state.jobs.kanban.update(
        card_id,
        body.version,
        title=body.title,
        description=body.description,
        priority=body.priority,
        labels=body.labels,
        due_at=body.due_at,
        clear_due=body.clear_due,
        **extra,
    )
    return CardOut.of(view)


@router.post("/api/kanban/cards/{card_id}/move")
def move_card(card_id: str, body: CardMove, state: StateDep, _: SessionDep) -> CardOut:
    """Move a card to a column and position."""
    return CardOut.of(state.jobs.kanban.move(card_id, body.version, body.column, body.index))


@router.delete("/api/kanban/cards/{card_id}", status_code=204)
def delete_card(
    card_id: str, version: Annotated[int, Query()], state: StateDep, _: SessionDep
) -> Response:
    """Delete a card."""
    state.jobs.kanban.delete(card_id, version)
    return Response(status_code=204)


# -- inbox -----------------------------------------------------------------------------------


class InboxOut(BaseModel):
    """An inbox item."""

    id: int
    kind: str
    level: str
    title: str
    body: str
    source_ref: str | None
    untrusted: bool
    read: bool
    archived: bool
    created_at: datetime

    @classmethod
    def of(cls, view: InboxView) -> InboxOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class InboxPatch(BaseModel):
    """Flags to change."""

    read: bool | None = None
    archived: bool | None = None


class Count(BaseModel):
    """A number."""

    count: int


@router.get("/api/inbox")
def list_inbox(
    state: StateDep,
    _: SessionDep,
    unread: bool = False,
    archived: bool = False,
    kind: Annotated[str | None, Query(max_length=16)] = None,
    before_id: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[InboxOut]:
    """Newest first. Page with ``before_id``."""
    items = state.jobs.inbox.items(
        unread_only=unread, include_archived=archived, kind=kind, before_id=before_id, limit=limit
    )
    return [InboxOut.of(i) for i in items]


@router.get("/api/inbox/unread-count")
def unread_count(state: StateDep, _: SessionDep) -> Count:
    """Badge number."""
    return Count(count=state.jobs.inbox.unread_count())


@router.post("/api/inbox/read-all")
def read_all(state: StateDep, _: SessionDep) -> Count:
    """Mark everything read."""
    return Count(count=state.jobs.inbox.mark_all_read())


@router.patch("/api/inbox/{item_id}")
def patch_inbox(item_id: int, body: InboxPatch, state: StateDep, _: SessionDep) -> InboxOut:
    """Mark read/unread or archive."""
    return InboxOut.of(state.jobs.inbox.mark(item_id, read=body.read, archived=body.archived))


@router.delete("/api/inbox/{item_id}", status_code=204)
def delete_inbox(item_id: int, state: StateDep, _: SessionDep) -> Response:
    """Delete an item."""
    state.jobs.inbox.delete(item_id)
    return Response(status_code=204)


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


async def inbox_events(
    hub: InboxHub,
    unread: int,
    *,
    ping_seconds: float = STREAM_PING_SECONDS,
    max_seconds: float = STREAM_MAX_SECONDS,
    alive: Callable[[], bool] | None = None,
) -> AsyncIterator[str]:
    """Server-sent events: ``ready``, then ``item`` for each new entry, with keep-alives.

    The stream ends after ``max_seconds`` so the session is checked again on reconnect; the
    web client only reconnects while the tab is visible, so a forgotten tab does not keep a
    session alive (browser push covers hidden tabs). ``alive`` is asked before every event,
    so the stream also stops as soon as the session locks or ends.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max_seconds
    async with hub.subscribe() as queue:
        yield _sse("ready", {"unread": unread})
        while (remaining := deadline - loop.time()) > 0:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=min(ping_seconds, remaining))
            except TimeoutError:
                item = None
            if alive is not None and not await asyncio.to_thread(alive):
                break
            yield (
                ": ping\n\n"
                if item is None
                else _sse("item", InboxOut.of(item).model_dump(mode="json"))
            )
        yield _sse("bye", {})


@router.get("/api/inbox/stream")
def inbox_stream(request: Request, state: StateDep, _: BackgroundSessionDep) -> StreamingResponse:
    """Live inbox updates (``text/event-stream``). Opening it does not count as activity."""
    token = request.cookies.get(cookie_name(state.settings.secure_cookies))

    def alive() -> bool:
        try:
            state.auth.validate(token, touch=False)
        except EveError:
            return False
        return True

    return StreamingResponse(
        inbox_events(state.jobs.hub, state.jobs.inbox.unread_count(), alive=alive),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


# -- push ------------------------------------------------------------------------------------


class PushKey(BaseModel):
    """VAPID application server key."""

    public_key: str
    show_body: bool


class SubscriptionKeys(BaseModel):
    """Keys from ``PushSubscription.toJSON()``."""

    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=64)


class SubscriptionIn(BaseModel):
    """Browser subscription."""

    endpoint: str = Field(min_length=10, max_length=1000)
    keys: SubscriptionKeys


class UnsubscribeIn(BaseModel):
    """Which browser to forget."""

    endpoint: str = Field(min_length=10, max_length=1000)


class SubscriptionOut(BaseModel):
    """A registered browser."""

    id: int
    endpoint_host: str
    user_agent: str | None
    created_at: datetime
    last_used_at: datetime | None

    @classmethod
    def of(cls, view: SubscriptionView) -> SubscriptionOut:
        """Build from a service view."""
        return cls(**view.__dict__)


@router.get("/api/push/key")
def push_key(state: StateDep, _: SessionDep) -> PushKey:
    """Public key for ``pushManager.subscribe``. Created on first use."""
    return PushKey(public_key=state.jobs.push.public_key(), show_body=state.settings.push_show_body)


@router.get("/api/push/subscriptions")
def push_subscriptions(state: StateDep, _: SessionDep) -> list[SubscriptionOut]:
    """Registered browsers."""
    return [SubscriptionOut.of(s) for s in state.jobs.push.subscriptions()]


@router.post("/api/push/subscriptions", status_code=201)
def push_subscribe(
    body: SubscriptionIn, request: Request, state: StateDep, _: SessionDep
) -> SubscriptionOut:
    """Register this browser for notifications."""
    view = state.jobs.push.subscribe(
        body.endpoint,
        body.keys.p256dh,
        body.keys.auth,
        user_agent=request.headers.get("user-agent"),
    )
    return SubscriptionOut.of(view)


@router.post("/api/push/unsubscribe", status_code=204)
def push_unsubscribe(body: UnsubscribeIn, state: StateDep, _: SessionDep) -> Response:
    """Forget a browser."""
    state.jobs.push.unsubscribe(body.endpoint)
    return Response(status_code=204)


@router.post("/api/push/test")
async def push_test(state: StateDep, _: SessionDep) -> Count:
    """Send a test notification to every registered browser."""
    sent = await state.jobs.push.send_all(PushMessage("Eve One: thử thông báo", tag="eve-test"))
    return Count(count=sent)


# -- webhooks (management) -------------------------------------------------------------------


class WebhookOut(BaseModel):
    """An endpoint; never contains the secret."""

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
    def of(cls, view: WebhookView) -> WebhookOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class WebhookSecretOut(BaseModel):
    """Shown once at creation or rotation."""

    endpoint: WebhookOut
    secret: str

    @classmethod
    def of(cls, created: WebhookCreated) -> WebhookSecretOut:
        """Build from a service result."""
        return cls(endpoint=WebhookOut.of(created.endpoint), secret=created.secret)


class WebhookCreate(BaseModel):
    """New endpoint."""

    name: str = Field(min_length=1, max_length=100)
    scheme: WebhookScheme = WebhookScheme.EVE
    action: WebhookAction = WebhookAction.INBOX


class WebhookPatch(BaseModel):
    """Pause or resume."""

    enabled: bool


@router.get("/api/webhooks")
def list_webhooks(state: StateDep, _: SessionDep) -> list[WebhookOut]:
    """All endpoints."""
    return [WebhookOut.of(v) for v in state.jobs.webhooks.all()]


@router.post("/api/webhooks", status_code=201)
def create_webhook(body: WebhookCreate, state: StateDep, session: SessionDep) -> WebhookSecretOut:
    """Create an endpoint. The secret is in this response only."""
    created = state.jobs.webhooks.create(
        body.name, scheme=body.scheme, action=body.action, actor=session.username
    )
    return WebhookSecretOut.of(created)


@router.post("/api/webhooks/{endpoint_id}/rotate")
def rotate_webhook(endpoint_id: str, state: StateDep, session: SessionDep) -> WebhookSecretOut:
    """New secret; the old one stops working."""
    return WebhookSecretOut.of(state.jobs.webhooks.rotate(endpoint_id, actor=session.username))


@router.patch("/api/webhooks/{endpoint_id}")
def patch_webhook(
    endpoint_id: str, body: WebhookPatch, state: StateDep, session: SessionDep
) -> WebhookOut:
    """Enable or disable."""
    view = state.jobs.webhooks.set_enabled(endpoint_id, body.enabled, actor=session.username)
    return WebhookOut.of(view)


@router.delete("/api/webhooks/{endpoint_id}", status_code=204)
def delete_webhook(endpoint_id: str, state: StateDep, session: SessionDep) -> Response:
    """Delete an endpoint and its secret."""
    state.jobs.webhooks.delete(endpoint_id, actor=session.username)
    return Response(status_code=204)


# -- webhooks (public receiver) --------------------------------------------------------------


async def _read_limited(request: Request, limit: int) -> bytes:
    declared = ascii_int(request.headers.get("content-length"))
    if declared is not None and declared > limit:
        raise PayloadTooLargeError("payload too large")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise PayloadTooLargeError("payload too large")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/webhooks/in/{endpoint_id}", status_code=202, tags=["webhooks"])
async def receive_webhook(endpoint_id: str, request: Request, state: StateDep) -> dict[str, str]:
    """Signed delivery from another system. See ``eve.jobs.webhooks`` for the scheme."""
    settings = state.settings
    ip = client_ip(request.scope, settings.trusted_proxy_header)
    endpoint_id = endpoint_id[:64]
    # Unknown ids share one key per IP, so random ids cannot multiply the budget (SR-02).
    known = await asyncio.to_thread(state.jobs.webhooks.known, endpoint_id)
    wait = state.jobs.webhook_limiter.hit(f"{ip}:{endpoint_id if known else '-'}")
    if wait:
        raise RateLimitedError("too many webhook calls", retry_after=wait)
    body = await _read_limited(request, settings.webhook_max_body_bytes)
    headers = {k.lower(): v for k, v in request.headers.items()}
    await asyncio.to_thread(
        state.jobs.webhooks.receive, endpoint_id, body, headers, ip=ip, hold=state.paused
    )
    return {"status": "accepted"}
