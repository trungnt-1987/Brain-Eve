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
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from eve.auth.routes import BackgroundSessionDep, SessionDep, StateDep, session_token
from eve.brain.store import InvalidPathError, normalize_path
from eve.core.errors import ConflictError, EveError, NotFoundError, RateLimitedError
from eve.core.notify import Category
from eve.core.notify_policy import Group as NoticeGroup
from eve.core.notify_policy import Mode as NoticeMode
from eve.core.notify_policy import describe
from eve.jobs.inbox import MAX_QUERY, InboxHub, InboxView, View, cite_text
from eve.jobs.kanban import (
    MAX_CARDS_PER_COLUMN,
    MAX_LINKS,
    MAX_REMIND_MINUTES,
    MAX_SUBTASKS,
    CardView,
    Column,
    LinkKind,
    LinkView,
    Priority,
    Rescheduled,
)
from eve.jobs.push import PushMessage, SubscriptionView
from eve.jobs.schedule import Schedule, zone
from eve.jobs.service import JobAction, JobView, RunView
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
    provider: str | None = Field(default=None, max_length=32)
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    #: "Tự làm rồi báo": Chỉ đọc / Được ghi / Toàn quyền, and "Nhớ kết quả lần trước". A new
    #: one is "Toàn quyền" as in ma_nguon-mau (2C keep/remove table K2, 05/12).
    tool_mode: Literal["readonly", "safe", "full"] = "full"
    remember_last: bool = False


class JobPatch(BaseModel):
    """Change a job. Omitted fields stay as they are."""

    name: str | None = Field(default=None, max_length=200)
    schedule: ScheduleIn | None = None
    payload: str | None = Field(default=None, max_length=4000)
    provider: str | None = Field(default=None, max_length=32)
    enabled: bool | None = None
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    tool_mode: Literal["readonly", "safe", "full"] | None = None
    remember_last: bool | None = None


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
    provider: str | None
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_status: str | None
    last_error: str | None
    run_count: int
    created_at: datetime
    project_id: str | None = None
    card_id: str | None = None
    skip_until: datetime | None = None
    running: bool = False
    tool_mode: str = "readonly"
    remember_last: bool = False
    next_runs: list[datetime] = []

    @classmethod
    def of(cls, view: JobView) -> JobOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class RunOut(BaseModel):
    """One run of a job (E2)."""

    id: int
    job_id: str
    card_id: str | None
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    error: str | None
    output: str
    job_name: str = ""

    @classmethod
    def of(cls, view: RunView) -> RunOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class UpcomingOut(BaseModel):
    """Runs of one job on one calendar day (E5)."""

    job_id: str
    day: date
    first_at: datetime
    count: int


class CardJobError(ConflictError):
    """A card's reminder or Eve's work on a card is changed from the card."""

    code = "card_job"


def _not_card_job(state: Any, job_id: str) -> JobView:
    view: JobView = state.jobs.jobs.get(job_id)
    if view.card_id and _card_exists(state, view.card_id):
        raise CardJobError("change this job from its card")
    return view


def _card_exists(state: Any, card_id: str) -> bool:
    """A job whose card is gone (e.g. from an imported file) is an ordinary job again, so
    it can still be paused or deleted."""
    try:
        state.jobs.kanban.get(card_id)
    except NotFoundError:
        return False
    return True


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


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


@router.get("/api/jobs/upcoming")
def upcoming_runs(
    state: StateDep,
    _: SessionDep,
    start: datetime,
    end: datetime,
    tz: Annotated[str | None, Query(max_length=64)] = None,
) -> list[UpcomingOut]:
    """Runs ahead, per job and per day, for the calendar (at most six weeks)."""
    jobs = state.jobs.jobs
    found = jobs.upcoming(_aware(start), _aware(end), zone(tz or jobs.default_timezone))
    return [UpcomingOut(**u.__dict__) for u in found]


@router.get("/api/jobs/runs/failed")
def failed_runs(
    state: StateDep,
    _: SessionDep,
    days: Annotated[int, Query(ge=1, le=30)] = 7,
) -> list[RunOut]:
    """ "Chạy lỗi": failed runs of every kind in the last days (E1)."""
    return [RunOut.of(r) for r in state.jobs.jobs.failed_runs(days)]


@router.post("/api/jobs", status_code=201)
def create_job(body: JobCreate, state: StateDep, session: SessionDep) -> JobOut:
    """Create a reminder (``remind``) or a scheduled provider prompt (``prompt``)."""
    jobs = state.jobs.jobs
    view = jobs.create(
        body.name,
        _schedule(jobs.default_timezone, body.schedule),
        JobAction(body.action),
        body.payload,
        provider=body.provider,
        actor=session.username,
        project_id=body.project_id,
        tool_mode=body.tool_mode,
        remember_last=body.remember_last,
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
    _not_card_job(state, job_id)
    extra: dict[str, Any] = {}
    if "project_id" in body.model_fields_set:
        extra["project_id"] = body.project_id
    view = jobs.update(
        job_id,
        name=body.name,
        schedule=_schedule(jobs.default_timezone, body.schedule) if body.schedule else None,
        payload=body.payload,
        provider=body.provider,
        enabled=body.enabled,
        actor=session.username,
        tool_mode=body.tool_mode,
        remember_last=body.remember_last,
        **extra,
    )
    return JobOut.of(view)


@router.delete("/api/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, state: StateDep, session: SessionDep) -> Response:
    """Delete a job (the web waits 8 s for "Hoàn tác" before it sends this, K1)."""
    _not_card_job(state, job_id)
    state.jobs.jobs.delete(job_id, actor=session.username)
    return Response(status_code=204)


@router.post("/api/jobs/{job_id}/run")
async def run_job(job_id: str, state: StateDep, _: SessionDep) -> JobOut:
    """Run now (does not change the schedule). Eve's work on a card starts from the card."""
    view = state.jobs.jobs.get(job_id)
    if view.card_id and view.action == JobAction.PROMPT:
        raise CardJobError("hand the card to Eve from the card")
    return JobOut.of(await state.jobs.jobs.run_job(job_id, manual=True))


@router.post("/api/jobs/{job_id}/stop")
def stop_job(job_id: str, state: StateDep, session: SessionDep) -> JobOut:
    """ "Dừng": stop the run under way; the schedule stays (E3)."""
    return JobOut.of(state.jobs.jobs.stop(job_id, actor=session.username))


@router.post("/api/jobs/{job_id}/skip")
def skip_job(job_id: str, state: StateDep, session: SessionDep) -> JobOut:
    """ "Bỏ qua lần tới" for a repeating job (E3)."""
    _not_card_job(state, job_id)
    return JobOut.of(state.jobs.jobs.skip(job_id, actor=session.username))


@router.delete("/api/jobs/{job_id}/skip")
def unskip_job(job_id: str, state: StateDep, session: SessionDep) -> JobOut:
    """Undo "Bỏ qua lần tới"."""
    _not_card_job(state, job_id)
    return JobOut.of(state.jobs.jobs.unskip(job_id, actor=session.username))


@router.post("/api/jobs/{job_id}/duplicate", status_code=201)
def duplicate_job(job_id: str, state: StateDep, session: SessionDep) -> JobOut:
    """ "Nhân bản" (E3)."""
    _not_card_job(state, job_id)
    return JobOut.of(state.jobs.jobs.duplicate(job_id, actor=session.username))


@router.get("/api/jobs/{job_id}/runs")
def job_runs(
    job_id: str,
    state: StateDep,
    _: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[RunOut]:
    """The job's latest runs, newest first (kept 30 days, at most 200, E2)."""
    return [RunOut.of(r) for r in state.jobs.jobs.runs(job_id, limit)]


# -- kanban ----------------------------------------------------------------------------------


class SubtaskIn(BaseModel):
    """One checklist item (C3). A new item has no ``id`` yet."""

    id: str | None = Field(default=None, max_length=16)
    text: str = Field(max_length=300)
    done: bool = False


class SubtaskOut(BaseModel):
    """One checklist item."""

    id: str
    text: str
    done: bool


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
    subtasks: list[SubtaskOut] = Field(default_factory=list)
    due_all_day: bool = False
    remind_minutes: int | None = None
    assignee: str = "me"
    eve_state: str | None = None
    link_count: int = 0
    member_id: str | None = None
    member_name: str = ""
    meeting_id: str | None = None

    @classmethod
    def of(cls, view: CardView) -> CardOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class LinkIn(BaseModel):
    """A note (vault path) or a conversation (id) to attach (C4)."""

    kind: LinkKind
    target: str = Field(min_length=1, max_length=500)


class LinkOut(BaseModel):
    """A card link with the current title of what it points to."""

    id: int
    card_id: str
    kind: str
    target: str
    created_at: datetime
    title: str
    missing: bool

    @classmethod
    def of(cls, view: LinkView) -> LinkOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class CardCreate(BaseModel):
    """New card. ``links`` attaches notes or chats at once ("Tạo việc" in a chat, G2)."""

    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20000)
    column: Column = Column.BACKLOG
    priority: Priority = Priority.NORMAL
    labels: list[str] = Field(default_factory=list, max_length=10)
    due_at: datetime | None = None
    due_all_day: bool = False
    remind_minutes: int | None = Field(default=None, ge=0, le=MAX_REMIND_MINUTES)
    subtasks: list[SubtaskIn] = Field(default_factory=list, max_length=MAX_SUBTASKS)
    links: list[LinkIn] = Field(default_factory=list, max_length=MAX_LINKS)
    source: Literal["web", "chat"] = "web"
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class CardPatch(BaseModel):
    """Edit a card; ``version`` must match the stored one. ``remind_minutes: null`` turns the
    reminder off; leaving it out keeps it."""

    version: int
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=20000)
    priority: Priority | None = None
    labels: list[str] | None = Field(default=None, max_length=10)
    due_at: datetime | None = None
    due_all_day: bool | None = None
    clear_due: bool = False
    remind_minutes: int | None = Field(default=None, ge=0, le=MAX_REMIND_MINUTES)
    subtasks: list[SubtaskIn] | None = Field(default=None, max_length=MAX_SUBTASKS)
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    member_id: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{32}$", description="Null: given to nobody."
    )


class CardMove(BaseModel):
    """Drag and drop target."""

    version: int
    column: Column
    index: int = Field(ge=0, le=10000)


class Delegate(BaseModel):
    """ "Giao cho Eve": now, or at the card's due time (G1)."""

    when: Literal["now", "due"] = "now"


class RescheduleIn(BaseModel):
    """ "Dời tất cả sang hôm nay" for the whole board or one project (B1)."""

    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class RescheduledItem(BaseModel):
    """A card moved to today, with the due date it had (sent back for "Hoàn tác")."""

    id: str = Field(min_length=1, max_length=32)
    version: int
    due_at: datetime | None
    due_all_day: bool


class RestoreDue(BaseModel):
    """ "Hoàn tác" of "Dời tất cả sang hôm nay"."""

    items: list[RescheduledItem] = Field(max_length=MAX_CARDS_PER_COLUMN * 3)


def _subtasks(items: list[SubtaskIn] | None) -> list[dict[str, Any]] | None:
    return None if items is None else [i.model_dump(exclude_none=True) for i in items]


@router.get("/api/kanban")
def board(
    state: StateDep,
    _: SessionDep,
    project_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
) -> dict[str, list[CardOut]]:
    """The whole board (or one project's cards), column by column. "Xong" holds the cards
    finished in the last 14 days (C7)."""
    cards_by_column = state.jobs.kanban.board(project_id)
    return {col: [CardOut.of(c) for c in cards] for col, cards in cards_by_column.items()}


@router.get("/api/kanban/done")
def done_cards(
    state: StateDep,
    _: SessionDep,
    project_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
) -> list[CardOut]:
    """Every finished card, newest first (the "Đã xong" filter, C7)."""
    return [CardOut.of(c) for c in state.jobs.kanban.done(project_id)]


@router.get("/api/kanban/linked")
def linked_cards(
    state: StateDep,
    _: SessionDep,
    kind: LinkKind,
    target: Annotated[str, Query(min_length=1, max_length=500)],
) -> list[CardOut]:
    """Cards that link a note or chat ("Công việc liên quan", C4)."""
    if kind is LinkKind.NOTE:
        try:
            target = normalize_path(target)
        except InvalidPathError:
            return []
    return [CardOut.of(c) for c in state.jobs.kanban.cards_for(kind, target)]


@router.post("/api/kanban/cards", status_code=201)
def create_card(body: CardCreate, state: StateDep, _: SessionDep) -> CardOut:
    """Add a card at the bottom of a column."""
    tasks = state.jobs.tasks
    for link in body.links:
        tasks.check_link(link.kind, link.target)
    view = state.jobs.kanban.create(
        body.title,
        description=body.description,
        column=body.column,
        priority=body.priority,
        labels=body.labels,
        due_at=body.due_at,
        due_all_day=body.due_all_day,
        remind_minutes=body.remind_minutes,
        subtasks=_subtasks(body.subtasks),
        source=body.source,
        project_id=body.project_id,
    )
    for link in body.links:
        tasks.add_link(view.id, link.kind, link.target)
    if body.links:
        view = state.jobs.kanban.get(view.id)
    return CardOut.of(tasks.after_change(view))


@router.get("/api/kanban/cards/{card_id}")
def get_card(card_id: str, state: StateDep, _: SessionDep) -> CardOut:
    """One card."""
    return CardOut.of(state.jobs.kanban.get(card_id))


@router.patch("/api/kanban/cards/{card_id}")
def patch_card(card_id: str, body: CardPatch, state: StateDep, _: SessionDep) -> CardOut:
    """Edit a card (the drawer saves as you type, C6)."""
    extra: dict[str, Any] = {}
    if "project_id" in body.model_fields_set:
        extra["project_id"] = body.project_id
    if "remind_minutes" in body.model_fields_set:
        extra["remind_minutes"] = body.remind_minutes
    if "member_id" in body.model_fields_set:
        extra["member_id"] = body.member_id
    view = state.jobs.kanban.update(
        card_id,
        body.version,
        title=body.title,
        description=body.description,
        priority=body.priority,
        labels=body.labels,
        due_at=body.due_at,
        due_all_day=body.due_all_day,
        clear_due=body.clear_due,
        subtasks=_subtasks(body.subtasks),
        **extra,
    )
    return CardOut.of(state.jobs.tasks.after_change(view))


@router.post("/api/kanban/cards/{card_id}/move")
def move_card(card_id: str, body: CardMove, state: StateDep, _: SessionDep) -> CardOut:
    """Move a card to a column and position."""
    view = state.jobs.kanban.move(card_id, body.version, body.column, body.index)
    return CardOut.of(state.jobs.tasks.after_change(view))


@router.delete("/api/kanban/cards/{card_id}", status_code=204)
def delete_card(
    card_id: str, version: Annotated[int, Query()], state: StateDep, session: SessionDep
) -> Response:
    """Delete a card with its links, reminder and Eve's runs (sent after "Hoàn tác", K1)."""
    state.jobs.tasks.delete(card_id, version, actor=session.username)
    return Response(status_code=204)


@router.post("/api/kanban/cards/{card_id}/delegate")
def delegate_card(card_id: str, body: Delegate, state: StateDep, session: SessionDep) -> CardOut:
    """ "Giao cho Eve": she works on the card once, now or when it is due (G1)."""
    view = state.jobs.tasks.delegate(card_id, at_due=body.when == "due", actor=session.username)
    return CardOut.of(view)


@router.post("/api/kanban/cards/{card_id}/undelegate")
def undelegate_card(card_id: str, state: StateDep, _: SessionDep) -> CardOut:
    """ "Chuyển cho tôi": Eve's pending run is dropped, a run under way is stopped."""
    return CardOut.of(state.jobs.tasks.undelegate(card_id))


@router.get("/api/kanban/cards/{card_id}/runs")
def card_runs(card_id: str, state: StateDep, _: SessionDep) -> list[RunOut]:
    """Eve's runs on the card, newest first: her latest answer shows in the drawer."""
    state.jobs.kanban.get(card_id)
    return [RunOut.of(r) for r in state.jobs.jobs.runs_for_card(card_id)]


@router.get("/api/kanban/cards/{card_id}/links")
def card_links(card_id: str, state: StateDep, _: SessionDep) -> list[LinkOut]:
    """The card's notes and chats; gone ones are marked ``missing`` ("đã xoá")."""
    state.jobs.kanban.get(card_id)
    return [LinkOut.of(link) for link in state.jobs.tasks.links(card_id)]


@router.post("/api/kanban/cards/{card_id}/links", status_code=201)
def add_card_link(card_id: str, body: LinkIn, state: StateDep, _: SessionDep) -> LinkOut:
    """Attach a note or chat of this Brain (at most 10 per card)."""
    return LinkOut.of(state.jobs.tasks.add_link(card_id, body.kind, body.target))


@router.delete("/api/kanban/cards/{card_id}/links/{link_id}", status_code=204)
def remove_card_link(card_id: str, link_id: int, state: StateDep, _: SessionDep) -> Response:
    """Detach a link."""
    state.jobs.kanban.remove_link(card_id, link_id)
    return Response(status_code=204)


@router.post("/api/kanban/reschedule-overdue")
def reschedule_overdue(body: RescheduleIn, state: StateDep, _: SessionDep) -> list[RescheduledItem]:
    """ "Dời tất cả sang hôm nay": overdue cards move to today, keeping their time (B1)."""
    changed = state.jobs.tasks.reschedule_overdue(body.project_id)
    return [RescheduledItem(**c.__dict__) for c in changed]


@router.post("/api/kanban/restore-due")
def restore_due(body: RestoreDue, state: StateDep, _: SessionDep) -> list[CardOut]:
    """ "Hoàn tác" of the above; cards changed since are left alone."""
    items = [Rescheduled(i.id, i.version, i.due_at, i.due_all_day) for i in body.items]
    return [CardOut.of(c) for c in state.jobs.tasks.restore_due(items)]


# -- inbox -----------------------------------------------------------------------------------


class InboxOut(BaseModel):
    """An inbox item."""

    id: int
    kind: str
    level: str
    #: One of the six kinds of notice of Settings > Thông báo (round 11, T4).
    category: str
    title: str
    body: str
    source_ref: str | None
    untrusted: bool
    read: bool
    archived: bool
    created_at: datetime
    #: The filter's group and priority, why it did not ring (None: it rang) and the owner's
    #: feedback (2E).
    group: str = "other"
    priority: str = "important"
    filtered: str | None = None
    feedback: str | None = None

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


class InboxCounts(BaseModel):
    """Numbers of the Thông báo page: each list (T3) and each category of one list (T4)."""

    views: dict[View, int]
    categories: dict[Category, int]


@router.get("/api/inbox")
def list_inbox(
    state: StateDep,
    _: SessionDep,
    unread: bool = False,
    archived: bool = False,
    kind: Annotated[str | None, Query(max_length=16)] = None,
    view: View | None = None,
    category: Category | None = None,
    q: Annotated[str | None, Query(max_length=MAX_QUERY)] = None,
    before_id: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[InboxOut]:
    """Newest first. Page with ``before_id``. ``view`` (Chưa đọc, Tất cả, Đã lưu trữ),
    ``category`` and the search ``q`` are the filters of the Thông báo page; ``unread`` and
    ``archived`` are the older switches, used when ``view`` is not given."""
    items = state.jobs.inbox.items(
        unread_only=unread,
        include_archived=archived,
        kind=kind,
        view=view,
        category=category,
        query=q,
        before_id=before_id,
        limit=limit,
    )
    return [InboxOut.of(i) for i in items]


@router.get("/api/inbox/counts")
def inbox_counts(state: StateDep, _: SessionDep, view: View = "unread") -> InboxCounts:
    """How many items each list holds, and each category of ``view``."""
    return InboxCounts.model_validate(state.jobs.inbox.counts(view))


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


# -- notification filter (v0.0.3 Đợt 2, 2E) ------------------------------------------------------


class FeedbackIn(BaseModel):
    """ "Nên báo" (``needed``) or "Không cần báo" (``not_needed``); None takes it back."""

    model_config = ConfigDict(extra="forbid")

    value: Literal["needed", "not_needed"] | None


class PolicyOut(BaseModel):
    """The filter as the bell's "Bộ lọc" and Settings > Thông báo show it."""

    groups: list[dict[str, Any]]
    rules: list[dict[str, Any]]
    changes: list[dict[str, Any]]
    stats: list[dict[str, Any]]
    push_today: int


class FeedbackOut(BaseModel):
    item: InboxOut
    #: What Eve changed because of it, each with a sentence and an id for "Hoàn tác".
    changes: list[dict[str, Any]]


class ModeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: NoticeMode


class RuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: NoticeGroup
    sig: str = Field(min_length=1, max_length=100)
    rule: Literal["mute", "always"] | None
    label: str = Field(default="", max_length=120)


class UndoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[0-9a-f]{12}$")


def _policy_out(state: Any) -> PolicyOut:
    policy = state.core.notify_policy
    status = policy.status()
    for change in status["changes"]:
        change["text"] = describe(change)
    stats = policy.stats()
    return PolicyOut(**status, stats=stats, push_today=stats[-1]["push"] if stats else 0)


def _audit_policy(state: Any, actor: str, change: dict[str, Any] | None, action: str) -> None:
    if change is None:
        return
    state.core.audit.record(
        "notify.policy",
        "success",
        actor=actor,
        target=str(change.get("target") or "")[:100],
        details={"action": action, "kind": change.get("kind"), "to": change.get("to")},
    )


@router.post("/api/inbox/{item_id}/feedback")
def inbox_feedback(
    item_id: int, body: FeedbackIn, state: StateDep, session: SessionDep
) -> FeedbackOut:
    """ "Nên báo" / "Không cần báo" under a notice (N11). The filter learns from it: the kind
    is muted or made to always ring, and a group the owner keeps rating moves one notch; every
    change can be undone in "Bộ lọc"."""
    item = state.jobs.inbox.get(item_id)
    if body.value is None or body.value == item.feedback:
        return FeedbackOut(
            item=InboxOut.of(state.jobs.inbox.set_feedback(item_id, None)), changes=[]
        )
    changes = state.core.notify_policy.react(
        item.group,
        item.title,
        priority=item.priority,
        filtered=item.filtered is not None,
        axis=body.value,
    )
    for change in changes:
        if change.get("set_by") == "owner":
            _audit_policy(state, session.username, change, "feedback")
        change["text"] = describe(change)
    view = state.jobs.inbox.set_feedback(item_id, body.value)
    return FeedbackOut(item=InboxOut.of(view), changes=changes)


class CiteOut(BaseModel):
    conversation_id: str
    path: str


@router.post("/api/inbox/{item_id}/ask-core")
def inbox_ask_core(item_id: int, state: StateDep, session: SessionDep) -> CiteOut:
    """A notice with no screen of its own opens in the Eve Core chat (2E table N1, as
    ma_nguon-mau): it is copied there once with its group, Brain and time, so the owner can
    ask about it at once. The notice itself never changes."""
    item = state.jobs.inbox.get(item_id)
    try:
        brain = state.core.registry.get(state.brain_id).label
    except EveError:
        brain = ""
    zone = state.core.auth.owner_timezone() or state.settings.timezone
    conv_id = state.chat.cite_in_core(
        session.user_id,
        f"inbox:{item.id}",
        cite_text(item, brain=brain, zone=zone),
        untrusted=item.untrusted,
    )
    if not item.read:
        state.jobs.inbox.mark(item.id, read=True)
    return CiteOut(conversation_id=conv_id, path=f"/partners?p=core&c={conv_id}")


@router.get("/api/notify/policy")
def notify_policy(state: StateDep, _: SessionDep) -> PolicyOut:
    """Each group's mode, the per-kind rules, recent changes and the last seven days."""
    return _policy_out(state)


@router.put("/api/notify/policy/groups/{group}")
def notify_set_mode(
    group: NoticeGroup, body: ModeIn, state: StateDep, session: SessionDep
) -> PolicyOut:
    """The owner sets a group's mode (Tất cả, Đáng chú ý trở lên, Chỉ tin khẩn, Tắt)."""
    change = state.core.notify_policy.set_mode(group, body.mode, set_by="owner", reason="")
    _audit_policy(state, session.username, change, "mode")
    return _policy_out(state)


@router.post("/api/notify/policy/rules")
def notify_set_rule(body: RuleIn, state: StateDep, session: SessionDep) -> PolicyOut:
    """The owner sets or removes the rule of one kind."""
    change = state.core.notify_policy.set_rule(
        body.group, body.sig, body.rule, set_by="owner", label=body.label, reason=""
    )
    _audit_policy(state, session.username, change, "rule")
    return _policy_out(state)


@router.post("/api/notify/policy/undo")
def notify_undo(body: UndoIn, state: StateDep, session: SessionDep) -> PolicyOut:
    """ "Hoàn tác" one change. A change something later overtook is refused."""
    change = state.core.notify_policy.undo(body.id)
    if change is None:
        raise ConflictError("this change was undone already or something changed after it")
    _audit_policy(state, session.username, change, "undo")
    return _policy_out(state)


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
        while (remaining := deadline - loop.time()) > 0 and not hub.ending:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=min(ping_seconds, remaining))
            except TimeoutError:
                item = None
            if hub.ending:
                break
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
    token = session_token(request, state.settings)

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
    sent = await state.jobs.push.send_all(PushMessage("Eve: thử thông báo", tag="eve-test"))
    return Count(count=sent)


class PresenceIn(BaseModel):
    """One open page: which chat it shows and whether the owner is in front of it (N4)."""

    model_config = ConfigDict(extra="forbid")

    tab: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    conversation: str | None = Field(default=None, max_length=64, pattern=r"^[0-9a-f]*$")
    active: bool


@router.post("/api/push/presence", status_code=204)
def push_presence(body: PresenceIn, state: StateDep, _: BackgroundSessionDep) -> Response:
    """A page reports the chat it shows, so an answer in it does not buzz any device (2E table
    N4). Never counts as the owner being active."""
    state.core.presence.report(body.tab, body.conversation, body.active)
    return Response(status_code=204)


class EngageIn(BaseModel):
    """The owner tapped (``open``) or swiped away (``close``) one push (N2)."""

    model_config = ConfigDict(extra="forbid")

    nid: str = Field(pattern=r"^[0-9a-f]{32}$")
    ev: Literal["open", "close"]


@router.post("/api/push/engage", status_code=204)
def push_engage(body: EngageIn, request: Request, state: StateDep) -> Response:
    """Sent by the service worker, which has the session cookie but not the page's CSRF token:
    the push's own 128-bit id is what proves it came from that push, and the only effect is one
    data point for learning (2E table N2, as ma_nguon-mau). A signed-out browser is refused."""
    state.auth.validate(
        session_token(request, state.settings),
        allow_locked=True,
        touch=False,
    )
    row = state.core.notify_policy.engage(body.nid, body.ev)
    if row is not None and body.ev == "close":
        state.core.learn_from_pushes()
    return Response(status_code=204)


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
