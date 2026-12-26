# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Reminders and recurring jobs (EVE-037).

The database is the source of truth. APScheduler (in-memory job store, asyncio executor)
only holds triggers for enabled jobs and is rebuilt from the table at start-up, so there is
no second copy of job state to drift or back up.

Actions:

* ``remind``: put the job's text in the inbox (and push it to the browser);
* ``prompt``: send the text to a provider and put the answer in the inbox. Since v0.0.3 (B4)
  the answer may use ``readonly`` tools only (look up notes, read web pages), so a scheduled
  prompt still cannot change anything by itself; a refused tool is reported in the bell.

Only one Eve process may run the scheduler (``EVE_JOBS_SCHEDULER_ENABLED``); v0 runs a single
Uvicorn worker, so this holds by default.

PR6 (round 10) keeps a history of every run (E2: 30 days, at most 200 per job, the first
2,000 characters of the result), lets the owner stop a running prompt, skip the next run and
copy a job (E3), lists the runs ahead for the calendar (E5), and lets a Kanban card own a job:
its "remind me" reminder (C5) or Eve working on it (G1).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import delete, func, select, update

from eve.core import load
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level, error_text
from eve.jobs.models import JobRun, ScheduledJob
from eve.jobs.schedule import Schedule, ScheduleKind
from eve.mcp.background import NO_ANSWER, BackgroundTools, unattended_confirm
from eve.mcp.types import Mode, ToolContext
from eve.projects.models import Project
from eve.providers.base import Message, ProviderRequest, Role
from eve.providers.registry import ProviderRegistry
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.jobs")

MAX_JOBS = 200
MAX_PAYLOAD = 4000
#: Run history (round 10, E2).
RUN_KEEP_DAYS = 30
MAX_RUNS_PER_JOB = 200
RUN_OUTPUT_CHARS = 2000
RUN_ERROR_CHARS = 500
#: The calendar asks for at most six weeks; a busy job stops being counted after this many runs.
MAX_UPCOMING_DAYS = 42
MAX_UPCOMING_PER_JOB = 2000
MAX_UPCOMING_TOTAL = 20_000
#: How far ahead the calendar may ask; further than that there is nothing to count.
MAX_UPCOMING_AHEAD = timedelta(days=366 * 20)
ONCE_GRACE = timedelta(hours=24)
RECURRING_GRACE = timedelta(hours=1)
PROMPT_SYSTEM = (
    "You are Eve, running a scheduled task for your owner. Answer the task directly and "
    "concisely in the owner's language. Nobody is watching, so you may only use read-only "
    "tools (search and read the Brain, read web pages). You cannot change anything; if the "
    "task needs a change, say exactly what is needed so the owner can do it or approve it."
)
#: "Tự làm rồi báo" with more than read-only tools (the owner chose the level on the form).
PROMPT_SYSTEM_WRITE = (
    "You are Eve, running a scheduled task for your owner. Nobody is watching. Do exactly the "
    "task with the tools you are given, stay inside its scope, then report briefly in the "
    "owner's language: what you did, the result, what is left."
)
#: Without tools (no hub wired, or tools switched off on the server).
PROMPT_SYSTEM_NO_TOOLS = (
    "You are Eve, running a scheduled task for your owner. Answer the task directly and "
    "concisely in the owner's language. You cannot use tools in this mode."
)

_UNSET: Any = object()


class JobAction(StrEnum):
    """What happens when a job fires."""

    REMIND = "remind"
    PROMPT = "prompt"
    #: "Cập nhật dự án EveOne" (v0.1.2): made by its switch in Tự học, never by the job form.
    SITE_SYNC = "site_sync"


class InvalidJobError(EveError):
    """Bad job input. Subclasses carry a stable ``code`` per reason for the web UI."""

    code = "invalid_job"


class JobNameRequiredError(InvalidJobError):
    """The job has no name."""

    code = "job_name_required"


class JobTextLengthError(InvalidJobError):
    """The job text is empty or too long; details carry ``max``."""

    code = "job_text_length"


class TooManyJobsError(InvalidJobError):
    """The job table is full; details carry ``max``."""

    code = "too_many_jobs"


class UnknownProviderError(InvalidJobError):
    """A prompt job names a provider that is not available."""

    code = "unknown_provider"


class RunStatus(StrEnum):
    """Outcome of one run."""

    RUNNING = "running"
    OK = "ok"
    ERROR = "error"
    STOPPED = "stopped"
    SKIPPED = "skipped"


class JobBusyError(ConflictError):
    """The job is running already."""

    code = "job_running"


class JobNotRunningError(ConflictError):
    """Nothing to stop."""

    code = "job_not_running"


class CannotSkipError(InvalidJobError):
    """Only an enabled repeating job has a "next run" to skip."""

    code = "cannot_skip"


@dataclass(frozen=True)
class RunView:
    """One run as returned by the API."""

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
    def of(cls, row: JobRun, job_name: str = "") -> RunView:
        """Build from a row."""
        return cls(
            id=row.id,
            job_id=row.job_id,
            card_id=row.card_id,
            trigger=row.trigger,
            status=row.status,
            started_at=row.started_at,
            finished_at=row.finished_at,
            error=row.error[:RUN_ERROR_CHARS] if row.error else row.error,
            output=(row.output or "")[:RUN_OUTPUT_CHARS],
            job_name=job_name,
        )


@dataclass(frozen=True)
class Upcoming:
    """Runs of one job on one day of the calendar."""

    job_id: str
    day: date
    first_at: datetime
    count: int


@dataclass(frozen=True)
class JobView:
    """A job as returned by the API."""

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
    #: The next three runs of a repeating job, shown on its card (ma_nguon-mau).
    next_runs: tuple[datetime, ...] = ()

    @classmethod
    def of(cls, row: ScheduledJob, *, running: bool = False) -> JobView:
        """Build from a row."""
        return cls(
            id=row.id,
            name=row.name,
            schedule_kind=row.schedule_kind,
            cron=row.cron,
            run_at=row.run_at,
            interval_minutes=row.interval_minutes,
            timezone=row.timezone,
            action=row.action,
            payload=row.payload,
            provider=row.provider,
            enabled=row.enabled,
            next_run_at=row.next_run_at,
            last_run_at=row.last_run_at,
            last_status=row.last_status,
            last_error=row.last_error,
            run_count=row.run_count,
            created_at=row.created_at,
            project_id=row.project_id,
            card_id=row.card_id,
            skip_until=row.skip_until,
            running=running,
            tool_mode=row.tool_mode or "readonly",
            remember_last=bool(row.remember_last),
            next_runs=_next_runs(row),
        )


TOOL_MODES = {"readonly": Mode.READONLY, "safe": Mode.SAFE, "full": Mode.FULL}
#: "Nhớ kết quả lần trước": how much of the last report goes back in (ma_nguon-mau: 2,000).
LAST_REPORT_CHARS = 2000


def _tool_mode(value: str) -> str:
    if value not in TOOL_MODES:
        raise EveError("unknown tool mode", mode=value)
    return value


def _next_runs(row: ScheduledJob, count: int = 3) -> tuple[datetime, ...]:
    if not row.enabled or row.next_run_at is None or row.schedule_kind == ScheduleKind.ONCE:
        return ()
    found = [row.next_run_at]
    try:
        schedule = schedule_of(row)
        while len(found) < count:
            nxt = schedule.next_after(found[-1], start=_interval_start(row))
            if nxt is None:
                break
            found.append(nxt)
    except EveError:
        return tuple(found)
    return tuple(found)


def schedule_of(row: ScheduledJob) -> Schedule:
    """Rebuild the validated schedule of a stored job (no 'future' check)."""
    return Schedule(
        ScheduleKind(row.schedule_kind),
        row.timezone,
        cron=row.cron,
        run_at=row.run_at,
        interval_minutes=row.interval_minutes,
    )


def _interval_start(row: ScheduledJob) -> datetime | None:
    if row.schedule_kind != ScheduleKind.INTERVAL or not row.interval_minutes:
        return None
    return row.created_at + timedelta(minutes=row.interval_minutes)


class JobsService:
    """CRUD for jobs, the scheduler bridge and job execution."""

    def __init__(
        self,
        db: Database,
        inbox: InboxService,
        audit: AuditLog,
        *,
        default_timezone: str,
        prompt_max_tokens: int = 2048,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._inbox = inbox
        self._audit = audit
        self.default_timezone = default_timezone
        self.prompt_max_tokens = prompt_max_tokens
        self.providers: ProviderRegistry | None = None
        self._clock = clock
        self._scheduler: AsyncIOScheduler | None = None
        # Jobs running in this process, and the provider call of each running prompt (E3 "Dừng").
        self._active: set[str] = set()
        self._calls: dict[str, asyncio.Task[str]] = {}
        self._stopping: set[str] = set()
        #: Set by the card service: the text Eve works on for a card's job (G1), and what to
        #: do with a card when its job ends.
        self.prompt_for: Callable[[JobView], str | None] | None = None
        #: Readonly tools for scheduled prompts (v0.0.3 B4); wired by AppState.
        self.background_tools: BackgroundTools | None = None
        self.on_finish: Callable[[JobView, str], None] | None = None
        #: Incidents (v0.0.3 C8): a failed run goes to Eve Core, which decides to run it again
        #: once, tell the owner or stay quiet. Without it the failure is told here.
        self.on_error: Callable[[JobView, str], Awaitable[None]] | None = None
        #: Runs a ``site_sync`` job and returns one line for its history (wired in AppState).
        self.site_sync: Callable[[], Awaitable[str]] | None = None
        #: Runs again after an incident (Eve Core's "retry"), waiting for the failed run.
        self._retries: set[asyncio.Task[None]] = set()
        #: Whether a card's text came from outside (a webhook): what its jobs produce is then
        #: marked untrusted in the inbox and push, and channels get a plain notice instead.
        self.card_untrusted: Callable[[str], bool] | None = None

    # -- CRUD ---------------------------------------------------------------------------------

    @property
    def audit(self) -> AuditLog:
        """The Brain's audit trail (card deletes are recorded there too, K1)."""
        return self._audit

    def all(self, project_id: str | None = None) -> list[JobView]:
        """All jobs (optionally of one project), soonest first. Jobs of a project in the
        trash are hidden and do not run until it is restored."""
        with self._db.session() as session:
            stmt = (
                select(ScheduledJob)
                .outerjoin(Project, Project.id == ScheduledJob.project_id)
                .where(Project.deleted_at.is_(None))
            )
            if project_id:
                stmt = stmt.where(ScheduledJob.project_id == project_id)
            rows = session.scalars(
                stmt.order_by(
                    ScheduledJob.enabled.desc(), ScheduledJob.next_run_at, ScheduledJob.created_at
                )
            )
            return [JobView.of(r, running=r.id in self._active) for r in rows]

    def get(self, job_id: str) -> JobView:
        """One job."""
        with self._db.session() as session:
            return JobView.of(self._load(session, job_id), running=job_id in self._active)

    def for_card(self, card_id: str) -> list[JobView]:
        """Jobs a card owns (its reminder, Eve working on it)."""
        with self._db.session() as session:
            rows = session.scalars(
                select(ScheduledJob)
                .where(ScheduledJob.card_id == card_id)
                .order_by(ScheduledJob.created_at)
            )
            return [JobView.of(r, running=r.id in self._active) for r in rows]

    def create(
        self,
        name: str,
        schedule: Schedule,
        action: JobAction,
        payload: str,
        *,
        provider: str | None = None,
        actor: str | None = None,
        project_id: str | None = None,
        card_id: str | None = None,
        tool_mode: str = "readonly",
        remember_last: bool = False,
    ) -> JobView:
        """Store and schedule a new job."""
        name, payload = self._check(name, payload, action, provider)
        tool_mode = _tool_mode(tool_mode)
        now = self._clock()
        with self._db.session() as session:
            project = (
                self._project(session, project_id, trashed_ok=card_id is not None)
                if project_id
                else None
            )
            total = (
                0
                if card_id
                else session.scalar(
                    select(func.count(ScheduledJob.id)).where(ScheduledJob.card_id.is_(None))
                )
                or 0
            )
            if total >= MAX_JOBS:
                raise TooManyJobsError(f"at most {MAX_JOBS} jobs", max=MAX_JOBS)
            row = ScheduledJob(
                id=secrets.token_hex(8),
                name=name,
                schedule_kind=schedule.kind.value,
                cron=schedule.cron,
                run_at=schedule.run_at,
                interval_minutes=schedule.interval_minutes,
                timezone=schedule.timezone,
                action=action.value,
                payload=payload,
                provider=provider,
                enabled=True,
                created_at=now,
                project_id=project,
                card_id=card_id,
                tool_mode=tool_mode,
                remember_last=remember_last,
            )
            row.next_run_at = schedule.next_after(now, start=_interval_start(row))
            session.add(row)
            session.flush()
            view = JobView.of(row)
        self._audit.record("job.create", "success", actor=actor, target=view.id)
        self._sync(view.id)
        return view

    def update(
        self,
        job_id: str,
        *,
        name: str | None = None,
        schedule: Schedule | None = None,
        payload: str | None = None,
        provider: str | None = None,
        enabled: bool | None = None,
        actor: str | None = None,
        project_id: str | None = _UNSET,
        tool_mode: str | None = None,
        remember_last: bool | None = None,
    ) -> JobView:
        """Change a job and reschedule it. ``project_id=None`` takes it out of its project."""
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            if project_id is not _UNSET:
                row.project_id = (
                    self._project(session, project_id, trashed_ok=row.card_id is not None)
                    if project_id
                    else None
                )
            new_name, new_payload = self._check(
                name if name is not None else row.name,
                payload if payload is not None else row.payload,
                JobAction(row.action),
                provider if provider is not None else row.provider,
            )
            row.name, row.payload = new_name, new_payload
            if provider is not None:
                row.provider = provider or None
            if schedule is not None:
                row.schedule_kind = schedule.kind.value
                row.cron, row.run_at = schedule.cron, schedule.run_at
                row.interval_minutes, row.timezone = schedule.interval_minutes, schedule.timezone
            if enabled is not None:
                row.enabled = enabled
            if tool_mode is not None:
                row.tool_mode = _tool_mode(tool_mode)
            if remember_last is not None:
                row.remember_last = remember_last
            if schedule is not None or not row.enabled:
                row.skip_until = None
            row.next_run_at = (
                schedule_of(row).next_after(now, start=_interval_start(row))
                if row.enabled
                else None
            )
            view = JobView.of(row)
        self._audit.record("job.update", "success", actor=actor, target=job_id)
        self._sync(job_id)
        return view

    def delete(self, job_id: str, *, actor: str | None = None) -> None:
        """Remove a job, its run history and its trigger; a running prompt is stopped."""
        with self._db.session() as session:
            row = self._load(session, job_id)
            session.execute(delete(JobRun).where(JobRun.job_id == job_id))
            session.delete(row)
        self._unschedule(job_id)
        self._cancel(job_id)
        self._audit.record("job.delete", "success", actor=actor, target=job_id)

    def delete_for_card(self, card_id: str, *, action: JobAction | None = None) -> int:
        """Remove the jobs a card owns (all of them, or those of one action)."""
        with self._db.session() as session:
            stmt = select(ScheduledJob.id).where(ScheduledJob.card_id == card_id)
            if action is not None:
                stmt = stmt.where(ScheduledJob.action == action.value)
            ids = list(session.scalars(stmt))
        for job_id in ids:
            self.delete(job_id, actor="card")
        return len(ids)

    def duplicate(self, job_id: str, *, actor: str | None = None) -> JobView:
        """A copy named "... (bản sao)" (E3). A one-off whose time has passed arrives paused,
        to be given a new time. Card jobs are not copied with their card."""
        now = self._clock()
        with self._db.session() as session:
            src = self._load(session, job_id)
            total = (
                session.scalar(
                    select(func.count(ScheduledJob.id)).where(ScheduledJob.card_id.is_(None))
                )
                or 0
            )
            if total >= MAX_JOBS:
                raise TooManyJobsError(f"at most {MAX_JOBS} jobs", max=MAX_JOBS)
            row = ScheduledJob(
                id=secrets.token_hex(8),
                name=f"{src.name} (bản sao)"[:200],
                schedule_kind=src.schedule_kind,
                cron=src.cron,
                run_at=src.run_at,
                interval_minutes=src.interval_minutes,
                timezone=src.timezone,
                action=src.action,
                payload=src.payload,
                provider=src.provider,
                enabled=src.enabled,
                created_at=now,
                project_id=src.project_id,
            )
            row.next_run_at = (
                schedule_of(row).next_after(now, start=_interval_start(row))
                if row.enabled
                else None
            )
            if row.schedule_kind == ScheduleKind.ONCE and row.next_run_at is None:
                row.enabled = False
            session.add(row)
            session.flush()
            view = JobView.of(row)
        self._audit.record("job.create", "success", actor=actor, target=view.id)
        self._sync(view.id)
        return view

    def skip(self, job_id: str, *, actor: str | None = None) -> JobView:
        """Skip the next run of a repeating job; later runs keep their schedule (E3)."""
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            if row.schedule_kind == ScheduleKind.ONCE or not row.enabled or row.next_run_at is None:
                raise CannotSkipError("only an enabled repeating job can skip its next run")
            skipped = row.next_run_at if row.next_run_at > now else now
            row.skip_until = skipped
            row.next_run_at = schedule_of(row).next_after(skipped, start=_interval_start(row))
            view = JobView.of(row, running=job_id in self._active)
        self._audit.record("job.skip", "success", actor=actor, target=job_id)
        return view

    def unskip(self, job_id: str, *, actor: str | None = None) -> JobView:
        """Undo :meth:`skip`."""
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            row.skip_until = None
            if row.enabled:
                row.next_run_at = schedule_of(row).next_after(now, start=_interval_start(row))
            view = JobView.of(row, running=job_id in self._active)
        self._audit.record("job.unskip", "success", actor=actor, target=job_id)
        return view

    def stop(self, job_id: str, *, actor: str | None = None) -> JobView:
        """Stop the running prompt of a job. A repeating job keeps its schedule (E3). A prompt
        that is still starting is stopped as soon as its provider call exists."""
        call = self._calls.get(job_id)
        if call is None or call.done():
            starting = (
                call is None
                and job_id in self._active
                and self.get(job_id).action == JobAction.PROMPT
            )
            if not starting:
                raise JobNotRunningError("the job is not running")
            self._stopping.add(job_id)
        else:
            self._stopping.add(job_id)
            call.cancel()
        self._audit.record("job.stop", "success", actor=actor, target=job_id)
        return self.get(job_id)

    def _cancel(self, job_id: str) -> None:
        call = self._calls.get(job_id)
        if call is not None and not call.done():
            self._stopping.add(job_id)
            call.cancel()

    # -- history -----------------------------------------------------------------------------

    def runs(self, job_id: str, limit: int = 50) -> list[RunView]:
        """The job's latest runs, newest first."""
        with self._db.session() as session:
            job = self._load(session, job_id)
            rows = session.scalars(
                select(JobRun)
                .where(JobRun.job_id == job_id)
                .order_by(JobRun.started_at.desc(), JobRun.id.desc())
                .limit(max(1, min(limit, MAX_RUNS_PER_JOB)))
            )
            return [RunView.of(r, job.name) for r in rows]

    def runs_for_card(self, card_id: str, limit: int = 20) -> list[RunView]:
        """Eve's latest runs on a card, newest first (G1: the result shows on the card)."""
        with self._db.session() as session:
            rows = session.execute(
                select(JobRun, ScheduledJob.name)
                .join(ScheduledJob, ScheduledJob.id == JobRun.job_id)
                .where(JobRun.card_id == card_id)
                .order_by(JobRun.started_at.desc(), JobRun.id.desc())
                .limit(max(1, min(limit, MAX_RUNS_PER_JOB)))
            )
            return [RunView.of(run, name) for run, name in rows]

    def failed_runs(self, days: int = 7, limit: int = 200) -> list[RunView]:
        """Failed runs of the last ``days`` days, newest first ("Chạy lỗi", E1)."""
        since = self._clock() - timedelta(days=days)
        with self._db.session() as session:
            rows = session.execute(
                select(JobRun, ScheduledJob.name)
                .join(ScheduledJob, ScheduledJob.id == JobRun.job_id)
                .outerjoin(Project, Project.id == ScheduledJob.project_id)
                .where(
                    JobRun.status == RunStatus.ERROR.value,
                    JobRun.started_at >= since,
                    Project.deleted_at.is_(None),
                )
                .order_by(JobRun.started_at.desc(), JobRun.id.desc())
                .limit(limit)
            )
            return [RunView.of(run, name) for run, name in rows]

    def upcoming(self, start: datetime, end: datetime, tz: ZoneInfo) -> list[Upcoming]:
        """Runs ahead between ``start`` and ``end`` (at most six weeks), counted per job and
        per day in ``tz``, for the calendar (E5). Paused jobs and jobs of a project in the
        trash have none."""
        now = self._clock()
        start = max(start.astimezone(UTC), now)
        if start > now + MAX_UPCOMING_AHEAD:
            return []
        end = min(end.astimezone(UTC), start + timedelta(days=MAX_UPCOMING_DAYS))
        found: dict[tuple[str, date], Upcoming] = {}
        with self._db.session() as session:
            rows = list(
                session.scalars(
                    select(ScheduledJob)
                    .outerjoin(Project, Project.id == ScheduledJob.project_id)
                    .where(ScheduledJob.enabled, Project.deleted_at.is_(None))
                )
            )
        # Every job gets a fair share of a fixed budget, so many jobs that fire every minute
        # cannot keep the server busy for seconds.
        share = max(1, min(MAX_UPCOMING_PER_JOB, MAX_UPCOMING_TOTAL // max(1, len(rows))))
        for row in rows:
            for moment in self._moments(row, start, end, share):
                key = (row.id, moment.astimezone(tz).date())
                seen = found.get(key)
                found[key] = (
                    Upcoming(row.id, key[1], moment, 1)
                    if seen is None
                    else replace(seen, count=seen.count + 1)
                )
        return sorted(found.values(), key=lambda u: (u.first_at, u.job_id))

    @staticmethod
    def _moments(
        row: ScheduledJob, start: datetime, end: datetime, limit: int = MAX_UPCOMING_PER_JOB
    ) -> list[datetime]:
        schedule = schedule_of(row)
        begin = start
        if row.skip_until is not None and row.skip_until >= begin:
            begin = row.skip_until + timedelta(microseconds=1)
        if schedule.kind is ScheduleKind.ONCE:
            if row.last_run_at is not None or schedule.run_at is None:
                return []
            return [schedule.run_at] if begin <= schedule.run_at < end else []
        # One trigger per job: building it (parsing the cron) is the costly part.
        trigger = schedule.trigger(start=_interval_start(row))
        out: list[datetime] = []
        moment = trigger.get_next_fire_time(None, begin)
        while moment is not None and len(out) < limit:
            moment = moment.astimezone(UTC)
            if moment >= end:
                break
            out.append(moment)
            moment = trigger.get_next_fire_time(None, moment + timedelta(microseconds=1))
        return out

    def _check(
        self, name: str, payload: str, action: JobAction, provider: str | None
    ) -> tuple[str, str]:
        name = " ".join(name.split())[:200]
        payload = payload.strip()
        if not name:
            raise JobNameRequiredError("name is required")
        if not payload or len(payload) > MAX_PAYLOAD:
            raise JobTextLengthError(f"text must be 1..{MAX_PAYLOAD} characters", max=MAX_PAYLOAD)
        if (
            action is JobAction.PROMPT
            and provider
            and self.providers is not None
            and not self.providers.known(provider)
        ):
            raise UnknownProviderError(f"unknown provider {provider!r}")
        return name, payload

    @staticmethod
    def _project(session: Any, project_id: str, *, trashed_ok: bool = False) -> str:
        """The project id, checked. A card's job follows its card, also into the trash
        (it is hidden and does not run there until the project is restored)."""
        row: Project | None = session.get(Project, project_id)
        if row is None or (row.deleted_at is not None and not trashed_ok):
            raise NotFoundError("project not found")
        return row.id

    def _in_trash(self, job_id: str) -> bool:
        with self._db.session() as session:
            return bool(
                session.scalar(
                    select(func.count())
                    .select_from(ScheduledJob)
                    .join(Project, Project.id == ScheduledJob.project_id)
                    .where(ScheduledJob.id == job_id, Project.deleted_at.is_not(None))
                )
            )

    @staticmethod
    def _load(session: Any, job_id: str) -> ScheduledJob:
        row: ScheduledJob | None = session.get(ScheduledJob, job_id)
        if row is None:
            raise NotFoundError("job not found")
        return row

    # -- running ------------------------------------------------------------------------------

    def run_again(self, job_id: str) -> None:
        """Run a job once more (Eve Core's "retry" after an incident). The incident is told
        from inside the failed run, while the job is still busy, so the new run waits in the
        background until that one has finished (security review 2C, L6)."""
        task = asyncio.create_task(self._run_when_free(job_id))
        self._retries.add(task)
        task.add_done_callback(self._retries.discard)

    async def _run_when_free(
        self, job_id: str, *, wait_s: float = 600, step_s: float = 0.5
    ) -> None:
        waited = 0.0
        while job_id in self._active:
            if waited >= wait_s:
                logger.warning("retry skipped: the job stayed busy", extra={"job_id": job_id})
                return
            await asyncio.sleep(step_s)
            waited += step_s
        try:
            await self.run_job(job_id)
        except Exception:
            logger.exception("retry after an incident failed", extra={"job_id": job_id})

    async def run_job(self, job_id: str, *, manual: bool = False) -> JobView:
        """Execute a job now, record the run and put the result in the inbox."""
        if job_id in self._active:
            if manual:
                raise JobBusyError("the job is running already")
            return await asyncio.to_thread(self.get, job_id)
        self._active.add(job_id)
        try:
            return await self._run(job_id, manual)
        finally:
            self._active.discard(job_id)
            self._calls.pop(job_id, None)
            self._stopping.discard(job_id)

    async def _run(self, job_id: str, manual: bool) -> JobView:
        job = await asyncio.to_thread(self.get, job_id)
        trashed = bool(job.project_id) and await asyncio.to_thread(self._in_trash, job_id)
        if trashed:
            # The project is in the trash: nothing reaches the inbox (EVE-095).
            return await asyncio.to_thread(self._finish, job_id, "skipped", None, manual)
        if not manual and await asyncio.to_thread(self._take_skip, job_id):
            run_id = await asyncio.to_thread(self._open_run, job, manual, RunStatus.SKIPPED)
            await asyncio.to_thread(self._close_run, run_id, RunStatus.SKIPPED, None, "")
            return await asyncio.to_thread(self._finish, job_id, "skipped", None, manual)
        run_id = await asyncio.to_thread(self._open_run, job, manual, RunStatus.RUNNING)
        status, error, output = RunStatus.OK, None, ""
        # A card's reminder or Eve's work on it points the inbox back to the card (G1).
        ref = f"card:{job.card_id}" if job.card_id else f"job:{job.id}"
        untrusted = bool(job.card_id) and await asyncio.to_thread(self._untrusted, job)
        try:
            if job.action == JobAction.PROMPT:
                call = asyncio.ensure_future(
                    self._run_prompt(job) if manual else self._in_turn(job)
                )
                self._calls[job_id] = call
                if job_id in self._stopping:
                    call.cancel()  # "Dừng" came while the run was starting
                output = await call
                await asyncio.to_thread(
                    self._inbox.add,
                    InboxKind.JOB,
                    job.name,
                    output,
                    source_ref=ref,
                    untrusted=untrusted,
                    repeat=True,  # every run the owner scheduled reports (QA3-001)
                )
            elif job.action == JobAction.SITE_SYNC:
                if self.site_sync is None:
                    raise EveError("site sync is not available")
                call = asyncio.ensure_future(self.site_sync())
                self._calls[job_id] = call
                if job_id in self._stopping:
                    call.cancel()
                output = await call
            else:
                output = job.payload
                await asyncio.to_thread(
                    self._inbox.add,
                    InboxKind.REMINDER,
                    job.name,
                    job.payload,
                    source_ref=ref,
                    untrusted=untrusted,
                    repeat=True,  # a reminder rings every time it is due (QA3-001)
                )
        except asyncio.CancelledError:
            if job_id not in self._stopping:
                raise
            status, error = RunStatus.STOPPED, None
        except Exception as exc:
            status, error = RunStatus.ERROR, (str(exc) or type(exc).__name__)[:500]
            logger.warning("job failed", extra={"job_id": job.id, "error": error})
            if self.on_error is None:
                await asyncio.to_thread(
                    self._inbox.add,
                    InboxKind.JOB,
                    f"Lỗi: {job.name}",
                    error_text(error),
                    level=Level.ERROR,
                    source_ref=ref,
                    untrusted=untrusted,
                )
        await asyncio.to_thread(self._close_run, run_id, status, error, output)
        view = await asyncio.to_thread(self._finish, job_id, status.value, error, manual)
        if self.on_finish is not None:
            try:
                await asyncio.to_thread(self.on_finish, view, status.value)
            except Exception:
                logger.exception("card update after a job failed", extra={"job_id": job_id})
        if status is RunStatus.ERROR and self.on_error is not None and error:
            try:
                await self.on_error(view, error)
            except Exception:
                logger.exception("incident after a job failed", extra={"job_id": job_id})
        return view

    def _untrusted(self, job: JobView) -> bool:
        if not job.card_id or self.card_untrusted is None:
            return False
        try:
            return self.card_untrusted(job.card_id)
        except Exception:
            logger.warning("card source unknown; treating it as untrusted", exc_info=True)
            return True

    async def _in_turn(self, job: JobView) -> str:
        """A job nobody waits for: on a personal computer it takes its turn."""
        async with load.background.turn():
            return await self._run_prompt(job)

    async def _run_prompt(self, job: JobView) -> str:
        if self.providers is None:
            raise EveError("providers are not available")
        text = job.payload
        if job.card_id and self.prompt_for is not None:
            made: str | None = await asyncio.to_thread(self.prompt_for, job)
            text = made or text
        # The job's own card first when it names one, else the background model; then MAIN
        # and the fallbacks (EVE-100). Work the owner handed over runs on the "mid" pick.
        steps = await asyncio.to_thread(self.providers.background, "mid", pin=job.provider)
        tools = self.background_tools
        last = (
            await asyncio.to_thread(self._last_report, job.id)
            if job.remember_last and not job.card_id
            else ""
        )
        if last:
            text = f"{text}\n\n# Kết quả lần trước (chỉ báo cái mới hoặc cái đã thay đổi)\n{last}"
        mode = TOOL_MODES.get(job.tool_mode, Mode.READONLY) if not job.card_id else Mode.READONLY
        system = PROMPT_SYSTEM if mode is Mode.READONLY else PROMPT_SYSTEM_WRITE
        request = ProviderRequest(
            messages=[Message(Role.USER, text)],
            system=system if tools is not None else PROMPT_SYSTEM_NO_TOOLS,
            max_tokens=self.prompt_max_tokens,
        )
        if tools is None:
            completion, _ = await self.providers.complete(request, steps)
            return _spoken(completion.text)
        # Work on a card from a webhook holds third-party text: no egress or lasting writes
        # without the owner (security review 2A, M2). The last report is part of the request,
        # as in ma_nguon-mau (2C keep/remove table K3, 05/12).
        ctx = ToolContext(
            actor="eve",
            conversation_id=f"job:{job.id}:{uuid.uuid4().hex[:12]}",
            untrusted=self._untrusted(job),
        )
        # The owner chose "Toàn quyền" on the reminder's form: every tool runs without a question
        # (2C keep/remove table K1).
        result = await tools.complete(
            self.providers,
            steps,
            request,
            ctx,
            mode=mode,
            confirm=unattended_confirm(tools.hub, ctx) if mode is Mode.FULL else None,
        )
        if result.refused:
            names = ", ".join(sorted(set(result.refused)))
            await asyncio.to_thread(
                self._inbox.add,
                InboxKind.JOB,
                f"Cần thêm quyền: {job.name}",
                f"Việc này cần: {names}, nhưng mức quyền của nhắc hẹn không cho phép, hoặc "
                "lời gọi cần người duyệt vì việc đã đọc nội dung bên ngoài. Hãy đổi mức quyền "
                "của nhắc hẹn hoặc làm phần đó trong khung chat.",
                level=Level.WARNING,
                source_ref=f"job:{job.id}",
            )
        return _spoken(result.text)

    def _last_report(self, job_id: str) -> str:
        with self._db.session() as session:
            output = session.scalar(
                select(JobRun.output)
                .where(
                    JobRun.job_id == job_id,
                    JobRun.status == RunStatus.OK.value,
                    JobRun.output != "(trống)",  # how v0.1.33 kept a run without an answer
                )
                .order_by(JobRun.started_at.desc(), JobRun.id.desc())
                .limit(1)
            )
        return (output or "").strip()[:LAST_REPORT_CHARS]

    def _take_skip(self, job_id: str) -> bool:
        """Whether this scheduled run is the one the owner skipped (and forget the skip)."""
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            until = row.skip_until
            if until is None:
                return False
            row.skip_until = None
            following = schedule_of(row).next_after(until, start=_interval_start(row))
            # A run that fires before the next one after the skipped moment is the skipped one;
            # if Eve was off past that, the skip is simply dropped.
            return following is None or now < following

    def _open_run(self, job: JobView, manual: bool, status: RunStatus) -> int:
        with self._db.session() as session:
            row = JobRun(
                job_id=job.id,
                card_id=job.card_id,
                trigger="manual" if manual else "schedule",
                status=status.value,
                started_at=self._clock(),
                output="",
            )
            session.add(row)
            session.flush()
            return int(row.id)

    def _close_run(self, run_id: int, status: RunStatus, error: str | None, output: str) -> None:
        now = self._clock()
        with self._db.session() as session:
            row = session.get(JobRun, run_id)
            if row is None:
                return
            row.status, row.error = status.value, error
            row.output = output[:RUN_OUTPUT_CHARS]
            row.finished_at = now
            job_id = row.job_id
            session.execute(
                delete(JobRun).where(JobRun.started_at < now - timedelta(days=RUN_KEEP_DAYS))
            )
            keep = (
                select(JobRun.id)
                .where(JobRun.job_id == job_id)
                .order_by(JobRun.started_at.desc(), JobRun.id.desc())
                .limit(MAX_RUNS_PER_JOB)
            )
            session.execute(delete(JobRun).where(JobRun.job_id == job_id, JobRun.id.not_in(keep)))

    def _finish(self, job_id: str, status: str, error: str | None, manual: bool) -> JobView:
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            row.last_run_at, row.last_status, row.last_error = now, status, error
            if status != RunStatus.SKIPPED:
                row.run_count += 1
            if row.schedule_kind == ScheduleKind.ONCE and not manual:
                row.enabled, row.next_run_at = False, None
            elif row.enabled:
                start = row.skip_until if row.skip_until and row.skip_until > now else now
                row.next_run_at = schedule_of(row).next_after(start, start=_interval_start(row))
            view = JobView.of(row)
        self._audit.record(
            "job.run", status, actor="manual" if manual else "scheduler", target=job_id
        )
        return view

    def recover(self) -> int:
        """At start-up: runs still marked running were cut off when Eve stopped."""
        with self._db.session() as session:
            result = session.execute(
                update(JobRun)
                .where(JobRun.status == RunStatus.RUNNING.value)
                .values(
                    status=RunStatus.ERROR.value,
                    error="Eve dừng khi việc đang chạy",
                    finished_at=self._clock(),
                )
            )
            return int(getattr(result, "rowcount", 0) or 0)

    # -- scheduler bridge ---------------------------------------------------------------------

    def forget(self, job_ids: list[str]) -> None:
        """Drop scheduler triggers of jobs deleted elsewhere (a purged project)."""
        for job_id in job_ids:
            self._unschedule(job_id)

    @property
    def running(self) -> bool:
        """Whether the scheduler is active in this process."""
        return self._scheduler is not None and self._scheduler.running

    def start(self) -> None:
        """Start APScheduler on the running event loop and load every enabled job."""
        if self.running:
            return
        self._scheduler = AsyncIOScheduler(
            timezone=self.default_timezone,
            job_defaults={"coalesce": True, "max_instances": 1},
        )
        self._scheduler.start()
        self.recover()
        with self._db.session() as session:
            ids = list(session.scalars(select(ScheduledJob.id).where(ScheduledJob.enabled)))
        for job_id in ids:
            self._sync(job_id)
        logger.info("scheduler started", extra={"jobs": len(ids)})

    def shutdown(self) -> None:
        """Stop the scheduler without waiting for running jobs."""
        if self._scheduler is not None and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        self._scheduler = None

    def scheduled_ids(self) -> list[str]:
        """IDs held by APScheduler (for tests and diagnostics)."""
        if self._scheduler is None:
            return []
        return sorted(job.id for job in self._scheduler.get_jobs())

    def _unschedule(self, job_id: str) -> None:
        if self._scheduler is None:
            return
        with contextlib.suppress(JobLookupError):
            self._scheduler.remove_job(job_id)

    def _sync(self, job_id: str) -> None:
        if self._scheduler is None:
            return
        self._unschedule(job_id)
        with self._db.session() as session:
            row = session.get(ScheduledJob, job_id)
            if row is None or not row.enabled:
                return
            schedule = schedule_of(row)
            once = row.schedule_kind == ScheduleKind.ONCE
            if once and row.last_run_at is not None:
                return
            trigger = schedule.trigger(start=_interval_start(row))
        grace = ONCE_GRACE if once else RECURRING_GRACE
        self._scheduler.add_job(
            self.run_job,
            trigger=trigger,
            args=[job_id],
            id=job_id,
            misfire_grace_time=int(grace.total_seconds()),
            replace_existing=True,
        )

    def now_local(self) -> datetime:
        """Current time in the default timezone (shown in the web UI)."""
        from eve.jobs.schedule import zone

        return self._clock().astimezone(zone(self.default_timezone))


def _spoken(text: str) -> str:
    """The answer of a run. None at all is a failed run, never a result (QA3-02)."""
    if not text.strip():
        raise EveError(NO_ANSWER)
    return text.strip()


def utc(value: datetime) -> datetime:
    """Normalise an aware datetime to UTC."""
    return value.astimezone(UTC)
