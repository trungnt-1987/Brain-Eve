# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Reminders and recurring jobs (EVE-037).

The database is the source of truth. APScheduler (in-memory job store, asyncio executor)
only holds triggers for enabled jobs and is rebuilt from the table at start-up, so there is
no second copy of job state to drift or back up.

Actions:

* ``remind``: put the job's text in the inbox (and push it to the browser);
* ``prompt``: send the text to an engine and put the answer in the inbox. Answers are
  generated without tools, so a scheduled prompt cannot act on anything by itself.

Only one Eve process may run the scheduler (``EVE_JOBS_SCHEDULER_ENABLED``); v0 runs a single
Uvicorn worker, so this holds by default.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import func, select

from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.engines.base import EngineRequest, Message, Role
from eve.engines.registry import EngineRegistry
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.jobs.models import ScheduledJob
from eve.jobs.schedule import Schedule, ScheduleKind
from eve.projects.models import Project
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.jobs")

MAX_JOBS = 200
MAX_PAYLOAD = 4000
ONCE_GRACE = timedelta(hours=24)
RECURRING_GRACE = timedelta(hours=1)
PROMPT_SYSTEM = (
    "You are Eve One, running a scheduled task for your owner. Answer the task directly and "
    "concisely in the owner's language. You cannot use tools in this mode."
)

_UNSET: Any = object()


class JobAction(StrEnum):
    """What happens when a job fires."""

    REMIND = "remind"
    PROMPT = "prompt"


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


class UnknownEngineError(InvalidJobError):
    """A prompt job names an engine that is not available."""

    code = "unknown_engine"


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
    def of(cls, row: ScheduledJob) -> JobView:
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
            engine=row.engine,
            enabled=row.enabled,
            next_run_at=row.next_run_at,
            last_run_at=row.last_run_at,
            last_status=row.last_status,
            last_error=row.last_error,
            run_count=row.run_count,
            created_at=row.created_at,
            project_id=row.project_id,
        )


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
        self.engines: EngineRegistry | None = None
        self._clock = clock
        self._scheduler: AsyncIOScheduler | None = None

    # -- CRUD ---------------------------------------------------------------------------------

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
            return [JobView.of(r) for r in rows]

    def get(self, job_id: str) -> JobView:
        """One job."""
        with self._db.session() as session:
            return JobView.of(self._load(session, job_id))

    def create(
        self,
        name: str,
        schedule: Schedule,
        action: JobAction,
        payload: str,
        *,
        engine: str | None = None,
        actor: str | None = None,
        project_id: str | None = None,
    ) -> JobView:
        """Store and schedule a new job."""
        name, payload = self._check(name, payload, action, engine)
        now = self._clock()
        with self._db.session() as session:
            project = self._project(session, project_id) if project_id else None
            total = session.scalar(select(func.count(ScheduledJob.id))) or 0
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
                engine=engine,
                enabled=True,
                created_at=now,
                project_id=project,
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
        engine: str | None = None,
        enabled: bool | None = None,
        actor: str | None = None,
        project_id: str | None = _UNSET,
    ) -> JobView:
        """Change a job and reschedule it. ``project_id=None`` takes it out of its project."""
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            if project_id is not _UNSET:
                row.project_id = self._project(session, project_id) if project_id else None
            new_name, new_payload = self._check(
                name if name is not None else row.name,
                payload if payload is not None else row.payload,
                JobAction(row.action),
                engine if engine is not None else row.engine,
            )
            row.name, row.payload = new_name, new_payload
            if engine is not None:
                row.engine = engine or None
            if schedule is not None:
                row.schedule_kind = schedule.kind.value
                row.cron, row.run_at = schedule.cron, schedule.run_at
                row.interval_minutes, row.timezone = schedule.interval_minutes, schedule.timezone
            if enabled is not None:
                row.enabled = enabled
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
        """Remove a job and its trigger."""
        with self._db.session() as session:
            session.delete(self._load(session, job_id))
        self._unschedule(job_id)
        self._audit.record("job.delete", "success", actor=actor, target=job_id)

    def _check(
        self, name: str, payload: str, action: JobAction, engine: str | None
    ) -> tuple[str, str]:
        name = " ".join(name.split())[:200]
        payload = payload.strip()
        if not name:
            raise JobNameRequiredError("name is required")
        if not payload or len(payload) > MAX_PAYLOAD:
            raise JobTextLengthError(f"text must be 1..{MAX_PAYLOAD} characters", max=MAX_PAYLOAD)
        if action is JobAction.PROMPT and engine and self.engines is not None:
            known = {info.id for info in self.engines.available()}
            if engine not in known:
                raise UnknownEngineError(f"unknown engine {engine!r}")
        return name, payload

    @staticmethod
    def _project(session: Any, project_id: str) -> str:
        row: Project | None = session.get(Project, project_id)
        if row is None or row.deleted_at is not None:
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

    async def run_job(self, job_id: str, *, manual: bool = False) -> JobView:
        """Execute a job now, record the outcome and put the result in the inbox."""
        job = await asyncio.to_thread(self.get, job_id)
        trashed = bool(job.project_id) and await asyncio.to_thread(self._in_trash, job_id)
        if trashed:
            # The project is in the trash: nothing reaches the inbox (EVE-095).
            return await asyncio.to_thread(self._finish, job_id, "skipped", None, manual)
        status, error = "ok", None
        try:
            if job.action == JobAction.PROMPT:
                answer = await self._run_prompt(job)
                await asyncio.to_thread(
                    self._inbox.add, InboxKind.JOB, job.name, answer, source_ref=f"job:{job.id}"
                )
            else:
                await asyncio.to_thread(
                    self._inbox.add,
                    InboxKind.REMINDER,
                    job.name,
                    job.payload,
                    source_ref=f"job:{job.id}",
                )
        except Exception as exc:
            status, error = "error", (str(exc) or type(exc).__name__)[:500]
            logger.warning("job failed", extra={"job_id": job.id, "error": error})
            await asyncio.to_thread(
                self._inbox.add,
                InboxKind.JOB,
                f"Lỗi: {job.name}",
                error,
                level=Level.ERROR,
                source_ref=f"job:{job.id}",
            )
        return await asyncio.to_thread(self._finish, job_id, status, error, manual)

    async def _run_prompt(self, job: JobView) -> str:
        if self.engines is None:
            raise EveError("engines are not available")
        engine = await asyncio.to_thread(self.engines.get, job.engine)
        request = EngineRequest(
            messages=[Message(Role.USER, job.payload)],
            system=PROMPT_SYSTEM,
            max_tokens=self.prompt_max_tokens,
        )
        completion = await engine.complete(request)
        return completion.text.strip() or "(trống)"

    def _finish(self, job_id: str, status: str, error: str | None, manual: bool) -> JobView:
        now = self._clock()
        with self._db.session() as session:
            row = self._load(session, job_id)
            row.last_run_at, row.last_status, row.last_error = now, status, error
            row.run_count += 1
            if row.schedule_kind == ScheduleKind.ONCE and not manual:
                row.enabled, row.next_run_at = False, None
            elif row.enabled:
                row.next_run_at = schedule_of(row).next_after(now, start=_interval_start(row))
            view = JobView.of(row)
        self._audit.record(
            "job.run", status, actor="manual" if manual else "scheduler", target=job_id
        )
        return view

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


def utc(value: datetime) -> datetime:
    """Normalise an aware datetime to UTC."""
    return value.astimezone(UTC)
