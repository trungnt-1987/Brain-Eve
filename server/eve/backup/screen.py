# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What the Backup screen shows and the two jobs it can start (M11 EVE-106, round 6 E1-E3).

* Status comes from the backup folder and the audit log, so runs started by the daily timer or
  the CLI show up too, not only runs started here.
* "Back up now" and "Restore test" run one at a time (shared with the CLI through
  :meth:`BackupService.lock`) and each at most once every 10 minutes. No TOTP (E3).
* Downloading an archive needs a fresh TOTP code and gives a one-time link valid for a minute.
* Schedule and retention are only shown; they stay in the server config (E2).
* Synology is "in development" (owner decision 26/11): shown, never run from here.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from eve.backup.archive import _NAME, list_backups
from eve.backup.cloud import CloudBackup
from eve.backup.rclone import provider_of, remote_providers
from eve.backup.service import BackupBusyError, BackupService
from eve.core.config import Settings
from eve.core.errors import ConfigurationError, EveError, NotFoundError, RateLimitedError
from eve.security.audit import AuditLog

logger = logging.getLogger(__name__)

JOB_KINDS = ("backup", "restore_test")
MIN_GAP_SECONDS = 600.0
DOWNLOAD_SECONDS = 60.0
#: A daily backup older than this means the timer did not run (24 h + delay + margin).
STALE_HOURS = 26
#: A backup made from the command line (``eve-backup.timer`` runs ``eve backup create``) this
#: recently means the host timer is set up, so the screen may show its next run.
TIMER_SEEN_DAYS = 7
SYNOLOGY_STATUS = "in_development"
_ACTIONS = ("backup.create", "backup.push", "backup.restore_test")
_PATH = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][^\s\\/:'\"]+)+[\\/]?")
NO_RCLONE = "rclone or its config file (rclone.conf) is missing on the server"


def clean(text: object, limit: int = 300) -> str:
    """Text for the screen: no server paths (independent review 26/11, finding 1-2)."""
    return _PATH.sub("…", str(text))[:limit]


@dataclass
class JobView:
    """One job started from the screen."""

    kind: str
    actor: str
    started_at: datetime
    finished_at: datetime | None = None
    ok: bool | None = None
    summary: str = ""


@dataclass
class _Download:
    name: str
    user_id: int
    expires: float


@dataclass
class BackupStatus:
    """Everything the screen shows, without paths or secrets."""

    schedule: str
    timezone: str
    next_run: datetime
    keep: int
    remote_keep_days: int
    last_backup: dict[str, Any] | None
    stale: bool
    #: A command-line backup (the host's eve-backup.timer) succeeded in the last 7 days. Without
    #: it the server cannot know of any timer, so the screen does not promise a next run.
    timer_seen: bool
    last_restore_test: dict[str, Any] | None
    archives: list[dict[str, Any]]
    targets: list[dict[str, Any]]
    rclone_config: bool
    synology: str = SYNOLOGY_STATUS
    running: JobView | None = None
    last_jobs: dict[str, JobView] = field(default_factory=dict)
    wait_seconds: dict[str, int] = field(default_factory=dict)


class BackupScreen:
    """State behind ``/api/backup``."""

    def __init__(
        self,
        settings: Settings,
        audit: AuditLog,
        service: BackupService | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self.audit = audit
        self.service = service or BackupService(settings, audit)
        self._clock = clock
        self._running: JobView | None = None
        self._last: dict[str, JobView] = {}
        self._started: dict[str, float] = {}
        self._task: asyncio.Task[None] | None = None
        self._downloads: dict[str, _Download] = {}
        #: One-click cloud backup (v0.0.3 A5), set by the core state.
        self.cloud: CloudBackup | None = None

    # -- status -----------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """A backup or restore test is running (a restore waits for it)."""
        return self._running is not None

    def next_run(self, now: datetime | None = None) -> datetime:
        """Next daily run of eve-backup.timer in the owner's zone (it adds up to 10 min)."""
        zone = ZoneInfo(self.settings.timezone)
        local = (now or datetime.now(UTC)).astimezone(zone)
        hour, minute = (int(part) for part in self.settings.backup_schedule.split(":"))
        run = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if run <= local:
            run += timedelta(days=1)
        return run

    def wait_seconds(self) -> dict[str, int]:
        """Seconds until each button may be pressed again (0 = now)."""
        now = self._clock()
        out = {}
        for kind in JOB_KINDS:
            started = self._started.get(kind)
            left = 0.0 if started is None else MIN_GAP_SECONDS - (now - started)
            out[kind] = max(0, int(left + 0.999))
        return out

    def status(self, now: datetime | None = None) -> BackupStatus:
        """Read the folder and the audit log; never runs rclone."""
        now = now or datetime.now(UTC)
        # The job state is read BEFORE the audit log. A job writes its audit lines and only then
        # clears ``_running``; read the other way round, an answer could say "no job running"
        # next to a log that still lacked the job's last lines, and the screen, which stops
        # asking once nothing runs, kept showing a target without its copy.
        running, last_jobs = self._running, dict(self._last)
        events = self.audit.latest(_ACTIONS)
        last_backup = last_test = None
        tested: dict[str, bool] = {}
        pushes: dict[str, dict[str, Any]] = {}
        for event in events:
            details = event.details or {}
            ts = event.ts.replace(tzinfo=UTC) if event.ts.tzinfo is None else event.ts
            ok = event.outcome == "success"
            if event.action == "backup.create" and last_backup is None:
                last_backup = {
                    "at": ts,
                    "ok": ok,
                    "file": details.get("file"),
                    "size": details.get("size"),
                    "actor": event.actor,
                }
            elif event.action == "backup.restore_test":
                name = str(details.get("file") or "")
                tested.setdefault(name, ok)
                if last_test is None:
                    errors = details.get("errors") or []
                    last_test = {
                        "at": ts,
                        "ok": ok,
                        "file": name,
                        "errors": [clean(e, 200) for e in errors][:5],
                    }
            elif event.action == "backup.push":
                remote = str(details.get("remote") or "")
                pushes.setdefault(
                    remote, {"at": ts, "ok": ok, "message": clean(details.get("message") or "")}
                )
        good = [e for e in events if e.action == "backup.create" and e.outcome == "success"]
        newest_ok = good[0].ts.replace(tzinfo=UTC) if good else None
        stale = newest_ok is None or now - newest_ok > timedelta(hours=STALE_HOURS)
        timer_seen = any(
            e.actor == "cli"
            and now - (e.ts.replace(tzinfo=UTC) if e.ts.tzinfo is None else e.ts)
            <= timedelta(days=TIMER_SEEN_DAYS)
            for e in good
        )
        archives = [
            {
                "name": item.path.name,
                "size": item.size,
                "created": item.created,
                "restore_test": tested.get(item.path.name),
            }
            for item in list_backups(self.service.backup_dir)
        ]
        config = self.settings.resolved_rclone_config
        providers = remote_providers(config) if config.is_file() else {}
        targets = []
        for role, remote in self.settings.backup_targets:
            own, wide = pushes.get(remote), pushes.get("*")
            last = max((p for p in (own, wide) if p), key=lambda p: p["at"], default=None)
            targets.append(
                {
                    "role": role,
                    "remote": remote,
                    "provider": provider_of(providers, remote) if providers else "unknown",
                    "last_push": last,
                }
            )
        return BackupStatus(
            schedule=self.settings.backup_schedule,
            timezone=self.settings.timezone,
            next_run=self.next_run(now),
            keep=self.settings.backup_keep,
            remote_keep_days=self.settings.backup_remote_keep_days,
            last_backup=last_backup,
            stale=stale,
            timer_seen=timer_seen,
            last_restore_test=last_test,
            archives=archives,
            targets=targets,
            rclone_config=config.is_file(),
            running=running,
            last_jobs=last_jobs,
            wait_seconds=self.wait_seconds(),
        )

    # -- jobs -------------------------------------------------------------------------------

    def start(self, kind: str, actor: str) -> JobView:
        """Start a job in the background; 409 while one runs, 429 within 10 minutes."""
        if kind not in JOB_KINDS:
            raise NotFoundError("unknown backup job")
        if self._running is not None:
            raise BackupBusyError("another backup job is running")
        wait = self.wait_seconds()[kind]
        if wait:
            raise RateLimitedError("this job ran less than 10 minutes ago", retry_after=wait)
        job = JobView(kind=kind, actor=actor, started_at=datetime.now(UTC))
        self._running = job
        self._started[kind] = self._clock()
        self._task = asyncio.get_running_loop().create_task(self._run(job))
        return job

    async def wait(self, timeout: float | None = None) -> None:
        """Wait for the running job (tests and shutdown)."""
        if self._task is not None and not self._task.done():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.gather(self._task, return_exceptions=True), timeout)

    async def _run(self, job: JobView) -> None:
        try:
            job.ok, job.summary = await asyncio.to_thread(self._work, job)
        except BackupBusyError as exc:
            # The CLI or the timer holds the lock: not the owner's fault, so no 10-minute wait.
            self._started.pop(job.kind, None)
            job.ok, job.summary = False, exc.message
        except ConfigurationError:
            job.ok, job.summary = False, NO_RCLONE
        except EveError as exc:
            job.ok, job.summary = False, clean(exc.message)
        except Exception:
            logger.exception("backup job %s failed", job.kind)
            job.ok, job.summary = False, "unexpected error, see the server log"
        finally:
            job.finished_at = datetime.now(UTC)
            self._last[job.kind] = job
            self._running = None

    def _work(self, job: JobView) -> tuple[bool, str]:
        with self.service.lock():
            if job.kind == "restore_test":
                report = self.service.restore_test(actor=job.actor)
                return report.ok, report.archive
            backup, _ = self.service.create(actor=job.actor)
            cloud_ok = self._cloud(job.actor)
            if not self.settings.backup_targets:
                return cloud_ok, backup.path.name
            try:
                results = self.service.push(actor=job.actor)
            except Exception as exc:
                # rclone or its config missing, or rclone timed out: the archive is made, the
                # copy is not. Recorded so every target shows the failure.
                if isinstance(exc, ConfigurationError):
                    message = NO_RCLONE
                elif isinstance(exc, EveError):
                    message = clean(exc.message)
                else:
                    logger.exception("backup push failed")
                    message = "unexpected error, see the server log"
                self.audit.record(
                    "backup.push",
                    "failure",
                    actor=job.actor,
                    details={"remote": "*", "message": message},
                )
                return False, f"{backup.path.name}: {message}"
            failed = [r.remote for r in results if not r.ok]
            return not failed and cloud_ok, backup.path.name

    def _cloud(self, actor: str) -> bool:
        """Copy to the clouds connected on this screen (v0.0.3 A5). True when none failed."""
        if self.cloud is None:
            return True
        try:
            results = self.cloud.push(
                self.service.backup_dir,
                keep_days=self.settings.backup_remote_keep_days,
                actor=actor,
            )
        except Exception:
            logger.exception("cloud backup push failed")
            return False
        return all(r.ok for r in results)

    # -- download ---------------------------------------------------------------------------

    def archive_path(self, name: str) -> Path:
        """An archive in the backup folder by its exact name, or 404."""
        if not _NAME.fullmatch(name):
            raise NotFoundError("unknown archive")
        folder = self.service.backup_dir.resolve()
        path = (folder / name).resolve()
        if path.parent != folder or not path.is_file():
            raise NotFoundError("unknown archive")
        return path

    def offer_download(self, name: str, user_id: int) -> str:
        """A one-time token for ``name`` (call after the TOTP check)."""
        self.archive_path(name)
        now = self._clock()
        self._downloads = {k: v for k, v in self._downloads.items() if v.expires > now}
        token = secrets.token_urlsafe(24)
        self._downloads[token] = _Download(name, user_id, now + DOWNLOAD_SECONDS)
        return token

    def take_download(self, token: str, user_id: int) -> Path:
        """Use a token once; the same owner session only."""
        offer = self._downloads.get(token)
        if offer is None or offer.user_id != user_id:
            raise NotFoundError("download link expired")
        if self._downloads.pop(token, None) is None:  # a parallel request took it first
            raise NotFoundError("download link expired")
        if offer.expires <= self._clock():
            raise NotFoundError("download link expired")
        return self.archive_path(offer.name)
