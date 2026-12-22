# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/auth/setup/restore``: bring an earlier Eve back on a fresh install (v0.0.3 Đợt 2,
PR 2E, cloud backup design C2), from the "Thiết lập lần đầu" screen, before any account exists.

The same one-time setup code that opens "Thiết lập lần đầu" opens this, and the recovery file
("Tệp khoá khôi phục") of the old machine is needed too: it holds the keys the archive was made
with and, for encrypted cloud copies, the code they were encrypted with. Steps:

1. ``POST /begin`` checks the setup code and the recovery file, then starts a sign-in to the cloud
   (link + short code) or, for ``local``, lists the archives already in this machine's backups
   folder. It answers a random session key; the next calls need it and nothing else.
2. ``GET /{session}`` shows the sign-in and, once it is done, the folders copies may be in.
3. ``GET /{session}/archives?location=`` lists the archives in one of those folders.
4. ``POST /{session}/start`` checks the setup code again, downloads the archive, checks and
   stages it, then restarts the server; the restored accounts are used from then on.

The cloud token and the recovery file stay in memory only, for at most 30 minutes, and are gone
after the restart. Every call is refused once an owner account exists.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from eve.auth.setup_code import OwnerSetup
from eve.backup import restore
from eve.backup.cloud import PROVIDERS, CloudError, Flow
from eve.backup.cloud_routes import ensure_quiet, restart_or_unstage
from eve.core.errors import ConflictError, NotFoundError, RateLimitedError
from eve.security.web import client_ip
from eve.state import CoreState, get_core

router = APIRouter(prefix="/api/auth/setup/restore", tags=["auth"])
CoreDep = Annotated[CoreState, Depends(get_core)]

#: How long one restore session lives.
SESSION_SECONDS = 30 * 60
#: At most this many at once (one person at a time is the normal case).
SESSIONS_MAX = 4


@dataclass
class _Session:
    source: str
    recovery: restore.RecoveryFile
    created: float
    flow_id: str = ""
    archives: dict[str, list[str]] = field(default_factory=dict)


_SESSIONS: dict[str, _Session] = {}
_LOCK = threading.Lock()
#: One start at a time.
_START = threading.Lock()


class BeginIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    source: str = Field(pattern=r"^(local|google|microsoft)$")
    #: The recovery file, base64.
    recovery: str = Field(min_length=1, max_length=400_000)


class StartIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    location: str = Field(default="", max_length=200)


def _guard(request: Request, core: CoreState) -> None:
    """Like "Thiết lập lần đầu": a per-address limit, and no owner yet."""
    ip = client_ip(request.scope, core.settings.trusted_proxy_header)
    wait = core.login_limiter.hit(f"setup:{ip}")
    if wait:
        raise RateLimitedError("too many setup attempts", retry_after=wait)
    _no_owner(core)


def _no_owner(core: CoreState) -> None:
    if core.auth.has_owner():
        raise ConflictError("an owner account already exists")


def _expire(core: CoreState) -> None:
    now = time.monotonic()
    with _LOCK:
        for key, item in list(_SESSIONS.items()):
            if now - item.created > SESSION_SECONDS:
                _SESSIONS.pop(key, None)
                if item.flow_id:
                    _cancel(core, item.flow_id)


def _cancel(core: CoreState, flow_id: str) -> None:
    with contextlib.suppress(NotFoundError):
        core.cloud.cancel(flow_id)


def _session(core: CoreState, key: str) -> _Session:
    _no_owner(core)
    _expire(core)
    with _LOCK:
        item = _SESSIONS.get(key)
    if item is None:
        raise NotFoundError("restore session not found")
    return item


def _flow(core: CoreState, item: _Session) -> Flow:
    return core.cloud.flow(item.flow_id)


def _local(core: CoreState) -> list[dict[str, Any]]:
    return [
        {"name": a["name"], "size": a.get("size"), "created": a.get("created")}
        for a in core.backup.status().archives
    ]


def _view(core: CoreState, key: str, item: _Session) -> dict[str, Any]:
    out: dict[str, Any] = {"session": key, "source": item.source}
    if item.source == "local":
        out["archives"] = _local(core)
    else:
        out["signin"] = _flow(core, item).view()
    return out


@router.post("/begin")
async def restore_begin(body: BeginIn, request: Request, core: CoreDep) -> dict[str, Any]:
    _guard(request, core)
    OwnerSetup(core.settings.data_dir).check(body.code)
    try:
        raw = base64.b64decode(body.recovery, validate=True)
    except ValueError as exc:
        raise restore.RestoreError("Tệp khoá khôi phục không đọc được.") from exc
    recovery = restore.read_recovery(raw)
    _expire(core)
    with _LOCK:
        if len(_SESSIONS) >= SESSIONS_MAX:
            raise ConflictError("too many restores at once, try again in a few minutes")
    item = _Session(source=body.source, recovery=recovery, created=time.monotonic())
    if body.source in PROVIDERS:
        flow = await core.cloud.start(body.source, folder="", actor="setup", purpose="restore")
        item.flow_id = flow.id
    key = secrets.token_urlsafe(32)
    with _LOCK:
        _SESSIONS[key] = item
    return _view(core, key, item)


@router.get("/{session}")
def restore_status(session: str, core: CoreDep) -> dict[str, Any]:
    item = _session(core, session)
    return _view(core, session, item)


@router.get("/{session}/archives")
async def restore_archives(session: str, core: CoreDep, location: str = "") -> dict[str, Any]:
    item = _session(core, session)
    if item.source == "local":
        return {"archives": _local(core)}
    flow = _flow(core, item)
    try:
        found = await asyncio.to_thread(
            core.cloud.list_archives,
            item.source,
            flow=flow,
            location=location,
            code=item.recovery.code,
        )
    except CloudError:
        raise
    except Exception as exc:
        # No rclone output before an owner exists: it can name paths and provider errors.
        raise CloudError("Không đọc được danh sách bản sao lưu trên đám mây.") from exc
    item.archives[location] = [str(a["name"]) for a in found]
    return {"archives": found}


@router.post("/{session}/start", status_code=202)
async def restore_start(
    session: str, body: StartIn, request: Request, core: CoreDep
) -> dict[str, Any]:
    _guard(request, core)
    item = _session(core, session)
    OwnerSetup(core.settings.data_dir).check(body.code)
    ensure_quiet(core)
    if not _START.acquire(blocking=False):
        raise ConflictError("a restore is already starting")
    try:
        if item.source == "local":
            path = core.backup.archive_path(body.name)
        else:
            if body.name not in item.archives.get(body.location, []):
                raise NotFoundError("archive not found in that folder")
            try:
                path = await asyncio.to_thread(
                    core.cloud.fetch,
                    item.source,
                    body.name,
                    core.settings.resolved_backup_dir,
                    flow=_flow(core, item),
                    location=body.location,
                    code=item.recovery.code,
                )
            except CloudError:
                raise
            except Exception as exc:
                raise CloudError("Không tải được bản sao lưu từ đám mây.") from exc
        ip = client_ip(request.scope, core.settings.trusted_proxy_header)
        staged = await asyncio.to_thread(
            restore.stage,
            core.settings,
            path,
            item.recovery,
            actor=f"setup:{ip}",
            source=item.source,
        )
        restart_or_unstage(core, action="backup.restore", actor=f"setup:{ip}")
        core.audit.record(
            "backup.restore",
            "success",
            actor=f"setup:{ip}",
            details={"archive": staged["archive"], "source": item.source, "fresh": True},
        )
        with _LOCK:
            _SESSIONS.pop(session, None)
        if item.flow_id:
            _cancel(core, item.flow_id)
        return {"restarting": True, **staged}
    finally:
        _START.release()


def forget_all() -> None:
    """Tests: drop every session."""
    with _LOCK:
        _SESSIONS.clear()


__all__ = ["forget_all", "router"]
