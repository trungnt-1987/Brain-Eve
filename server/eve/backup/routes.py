# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/backup``: the Backup screen (M11 EVE-106).

Server-wide, not under a Brain (ADR 0012): one archive holds the core database and every Brain,
so ``/api/b/<id>/backup`` is refused like the other core groups. Owner session only.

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
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_totp
from eve.auth.routes import SessionDep
from eve.auth.service import SessionInfo
from eve.core.errors import NotFoundError, PermissionDeniedError, RateLimitedError
from eve.security.web import client_ip
from eve.state import CoreState, get_core

router = APIRouter(tags=["backup"])

CoreDep = Annotated[CoreState, Depends(get_core)]


def _owner(info: SessionInfo) -> None:
    # An archive holds every Brain's chats and vault in plaintext.
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can use the Backup screen")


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


def _status(core: CoreState) -> StatusOut:
    data = core.backup.status()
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
def backup_status(core: CoreDep, info: SessionDep) -> StatusOut:
    _owner(info)
    return _status(core)


@router.post("/api/backup/jobs/{kind}", status_code=202)
async def start_job(kind: str, core: CoreDep, info: SessionDep) -> StatusOut:
    # async: the job runs as a task on the server's event loop, its work in a thread.
    _owner(info)
    core.backup.start(kind, actor=info.username)
    return await asyncio.to_thread(_status, core)


@router.post("/api/backup/archives/{name}/download")
def offer_download(
    name: str, body: CodeIn, request: Request, core: CoreDep, info: SessionDep
) -> DownloadOut:
    _owner(info)
    core.backup.archive_path(name)  # 404 before asking for a code
    ip = client_ip(request.scope, core.settings.trusted_proxy_header)
    wait = core.login_limiter.hit(f"backup-download:{ip}")
    if wait:
        raise RateLimitedError("too many download requests", retry_after=wait)
    confirm_with_totp(core, request, info.user_id, body.code)
    token = core.backup.offer_download(name, info.user_id)
    core.audit.record(
        "backup.download_offer", "success", actor=info.username, ip=ip, details={"file": name}
    )
    return DownloadOut(url=f"/api/backup/download/{token}", expires_in=60)


@router.get("/api/backup/download/{token}")
def download(token: str, request: Request, core: CoreDep, info: SessionDep) -> FileResponse:
    _owner(info)
    ip = client_ip(request.scope, core.settings.trusted_proxy_header)
    try:
        path = core.backup.take_download(token, info.user_id)
    except NotFoundError:
        core.audit.record("backup.download", "failure", actor=info.username, ip=ip)
        raise
    # The archive is plaintext (chats, vault): every copy that leaves is on record (A.8.15).
    core.audit.record(
        "backup.download", "success", actor=info.username, ip=ip, details={"file": path.name}
    )
    return FileResponse(
        path,
        media_type="application/gzip",
        filename=path.name,
        headers={"Cache-Control": "no-store"},
    )
