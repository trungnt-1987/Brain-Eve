# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/backup``: the Backup screen (M11 EVE-106).

* ``GET /api/backup``: status, archives, cloud targets, running job. Never paths or secrets.
* ``POST /api/backup/jobs/{kind}``: ``backup`` (create, then push) or ``restore_test``. One job
  at a time, each at most once every 10 minutes, no TOTP (round 6, E3).
* ``POST /api/backup/archives/{name}/download`` ``{code}``: fresh TOTP, then a one-time link
  valid for 60 seconds: ``GET /api/backup/download/{token}`` (same owner, cookie session).

Restore stays a CLI step (round 1): swapping the live data needs the server stopped.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_totp
from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import NotFoundError, RateLimitedError
from eve.security.web import client_ip

router = APIRouter(tags=["backup"])


class JobOut(BaseModel):
    kind: str
    actor: str
    started_at: datetime
    finished_at: datetime | None
    ok: bool | None
    summary: str


class StatusOut(BaseModel):
    schedule: str
    timezone: str
    next_run: datetime
    keep: int
    remote_keep_days: int
    last_backup: dict[str, Any] | None
    stale: bool
    last_restore_test: dict[str, Any] | None
    archives: list[dict[str, Any]]
    targets: list[dict[str, Any]]
    rclone_config: bool
    synology: str
    running: JobOut | None
    last_jobs: dict[str, JobOut]
    wait_seconds: dict[str, int]


class CodeIn(BaseModel):
    code: str | None = Field(default=None, max_length=16)


class DownloadOut(BaseModel):
    url: str
    expires_in: int


def _status(state: StateDep) -> StatusOut:
    data = state.backup.status()
    return StatusOut(
        schedule=data.schedule,
        timezone=data.timezone,
        next_run=data.next_run,
        keep=data.keep,
        remote_keep_days=data.remote_keep_days,
        last_backup=data.last_backup,
        stale=data.stale,
        last_restore_test=data.last_restore_test,
        archives=data.archives,
        targets=data.targets,
        rclone_config=data.rclone_config,
        synology=data.synology,
        running=JobOut(**asdict(data.running)) if data.running else None,
        last_jobs={k: JobOut(**asdict(v)) for k, v in data.last_jobs.items()},
        wait_seconds=data.wait_seconds,
    )


@router.get("/api/backup")
def backup_status(state: StateDep, _: SessionDep) -> StatusOut:
    return _status(state)


@router.post("/api/backup/jobs/{kind}", status_code=202)
async def start_job(kind: str, state: StateDep, info: SessionDep) -> StatusOut:
    # async: the job runs as a task on the server's event loop, its work in a thread.
    state.backup.start(kind, actor=info.username)
    return await asyncio.to_thread(_status, state)


@router.post("/api/backup/archives/{name}/download")
def offer_download(
    name: str, body: CodeIn, request: Request, state: StateDep, info: SessionDep
) -> DownloadOut:
    state.backup.archive_path(name)  # 404 before asking for a code
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"backup-download:{ip}")
    if wait:
        raise RateLimitedError("too many download requests", retry_after=wait)
    confirm_with_totp(state, request, info.user_id, body.code)
    token = state.backup.offer_download(name, info.user_id)
    state.audit.record(
        "backup.download_offer", "success", actor=info.username, ip=ip, details={"file": name}
    )
    return DownloadOut(url=f"/api/backup/download/{token}", expires_in=60)


@router.get("/api/backup/download/{token}")
def download(token: str, request: Request, state: StateDep, info: SessionDep) -> FileResponse:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    try:
        path = state.backup.take_download(token, info.user_id)
    except NotFoundError:
        state.audit.record("backup.download", "failure", actor=info.username, ip=ip)
        raise
    # The archive is plaintext (chats, vault): every copy that leaves is on record (A.8.15).
    state.audit.record(
        "backup.download", "success", actor=info.username, ip=ip, details={"file": path.name}
    )
    return FileResponse(
        path,
        media_type="application/gzip",
        filename=path.name,
        headers={"Cache-Control": "no-store"},
    )
