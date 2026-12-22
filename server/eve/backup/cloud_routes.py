# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/backup/cloud`` and ``/api/backup/restore``: one-click cloud backup and restoring
from the browser (v0.0.3 A5). Owner session only.

TOTP (decision D2) for: connecting a cloud (a new folder included), disconnecting, switching
encryption off, restoring and taking a restore back. The recovery file and the code shown for
copying by hand need the password (or PIN) and TOTP (C1). The schedule needs neither.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import signal
import threading
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret, confirm_with_totp
from eve.auth.routes import SessionDep
from eve.auth.service import SessionInfo
from eve.backup import restore
from eve.backup.cloud import PROVIDERS, CloudError
from eve.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from eve.state import CoreState, get_core

router = APIRouter(tags=["backup"])
logger = logging.getLogger(__name__)

CoreDep = Annotated[CoreState, Depends(get_core)]
#: Seconds between the answer and the server stopping, so the answer reaches the browser.
RESTART_DELAY = 1.5


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can use the Backup screen")


def _provider(name: str) -> str:
    if name not in PROVIDERS:
        raise NotFoundError("unknown cloud")
    return name


def _brain_ids(core: CoreState) -> list[str]:
    return [i.id for i in core.registry.listing() + core.registry.trashed()]


def restart_server() -> None:
    """Stop the server; Docker (restart: unless-stopped) starts it again, and the entrypoint
    swaps the restored data in before anything opens it.

    Works from a coroutine and from a worker thread alike (QA1-002: a plain ``def`` route runs
    in a thread, where there is no running event loop)."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        timer = threading.Timer(RESTART_DELAY, os.kill, (os.getpid(), signal.SIGTERM))
        timer.daemon = True
        timer.start()
        return
    loop.call_later(RESTART_DELAY, os.kill, os.getpid(), signal.SIGTERM)


#: Tests replace this.
RESTART = {"fn": restart_server}


def restart_or_unstage(core: CoreState, *, action: str, actor: str) -> None:
    """Ask for the restart; when that fails, take the staged swap back before answering.

    A restore or an undo left staged after an error would be applied at some later start,
    long after the owner was told that nothing happened (QA1-002)."""
    try:
        RESTART["fn"]()
    except Exception as exc:
        restore.unstage(core.settings)
        logger.exception("restore: could not ask for the restart, nothing stays staged")
        core.audit.record(action, "failure", actor=actor, details={"reason": "restart_failed"})
        raise restore.RestoreError(
            "Eve chưa tự khởi động lại được nên chưa có gì thay đổi. Thử lại sau ít phút."
        ) from exc


def ensure_quiet(core: CoreState) -> None:
    """No restore while a backup, a cloud copy or a GitHub sync round runs: the restart would
    cut it off half-way (security review 2E, finding 6)."""
    if core.backup.busy or core.cloud.busy or core.github_sync.running:
        raise ConflictError("Đang có sao lưu, gửi lên đám mây hoặc đồng bộ GitHub; thử lại sau.")


class TotpIn(BaseModel):
    totp: str | None = Field(default=None, max_length=256)


class SecretTotpIn(TotpIn):
    secret: str | None = Field(default=None, max_length=256)


class ConnectIn(TotpIn):
    folder: str = Field(default="", max_length=200)


class ClientIn(BaseModel):
    client_id: str = Field(min_length=1, max_length=200)
    client_secret: str = Field(min_length=1, max_length=200)
    #: The password or PIN: the secret widens what Eve may do (a new Google app).
    secret: str | None = Field(default=None, max_length=256)


class SecretIn(BaseModel):
    secret: str | None = Field(default=None, max_length=256)


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=80)


class ScheduleIn(BaseModel):
    enabled: bool
    time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


class EncryptIn(TotpIn):
    on: bool
    accept_risk: bool = False


class RestoreIn(TotpIn):
    source: str = Field(pattern=r"^(local|google|microsoft)$")
    name: str = Field(min_length=1, max_length=80)
    #: The recovery file, base64; needed when the archive comes from another machine.
    recovery: str | None = Field(default=None, max_length=400_000)


def _status(core: CoreState) -> dict[str, Any]:
    return {
        **core.cloud.status(_brain_ids(core)),
        "restore_pending": restore.pending(core.settings),
        "restore_done": restore.done(core.settings),
    }


@router.get("/api/backup/cloud")
def cloud_status(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return _status(core)


@router.post("/api/backup/cloud/key/code")
def show_code(
    body: SecretTotpIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    """The recovery code in groups, to copy by hand."""
    _owner(info)
    confirm_with_secret(core, request, info.user_id, body.secret)
    confirm_with_totp(core, request, info.user_id, body.totp)
    core.audit.record("backup.recovery_code_shown", "success", actor=info.username)
    return {"code": core.cloud.show()}


@router.post("/api/backup/cloud/key/file")
def recovery_file(
    body: SecretTotpIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    """The recovery file (code, master key, Brain keys) for the browser to save."""
    _owner(info)
    confirm_with_secret(core, request, info.user_id, body.secret)
    confirm_with_totp(core, request, info.user_id, body.totp)
    name, content = core.cloud.recovery_file(actor=info.username, brain_ids=_brain_ids(core))
    return {"name": name, "content": base64.b64encode(content).decode()}


@router.post("/api/backup/cloud/key/confirm")
def confirm_code(body: CodeIn, core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    core.cloud.confirm_code(body.code, actor=info.username)
    return _status(core)


@router.put("/api/backup/cloud/schedule")
def set_schedule(body: ScheduleIn, core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    core.cloud.set_schedule(enabled=body.enabled, at=body.time, actor=info.username)
    return _status(core)


@router.post("/api/backup/cloud/encrypt")
def set_encrypt(
    body: EncryptIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    if not body.on:
        confirm_with_totp(core, request, info.user_id, body.totp)
    core.cloud.set_encrypt(body.on, actor=info.username, accept_risk=body.accept_risk)
    return _status(core)


@router.put("/api/backup/cloud/{provider}/client")
def set_client(
    provider: str, body: ClientIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    """Save the owner's Google app (Client ID and Client secret; write-only, never returned)."""
    _owner(info)
    _provider(provider)
    confirm_with_secret(core, request, info.user_id, body.secret)
    core.cloud.set_client(provider, body.client_id, body.client_secret, actor=info.username)
    return _status(core)


@router.delete("/api/backup/cloud/{provider}/client")
def clear_client(
    provider: str, body: SecretIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    _provider(provider)
    confirm_with_secret(core, request, info.user_id, body.secret)
    core.cloud.clear_client(provider, actor=info.username)
    return _status(core)


@router.post("/api/backup/cloud/{provider}/connect")
async def connect(
    provider: str, body: ConnectIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    _provider(provider)
    confirm_with_totp(core, request, info.user_id, body.totp)
    flow = await core.cloud.start(provider, folder=body.folder, actor=info.username)
    return flow.view()


@router.get("/api/backup/cloud/flows/{flow_id}")
def flow_status(flow_id: str, core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return core.cloud.flow(flow_id).view()


@router.delete("/api/backup/cloud/flows/{flow_id}", status_code=204)
def flow_cancel(flow_id: str, core: CoreDep, info: SessionDep) -> None:
    _owner(info)
    core.cloud.cancel(flow_id)


@router.post("/api/backup/cloud/{provider}/disconnect")
def disconnect(
    provider: str, body: TotpIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    _provider(provider)
    confirm_with_totp(core, request, info.user_id, body.totp)
    core.cloud.disconnect(provider, actor=info.username)
    return _status(core)


@router.get("/api/backup/cloud/{provider}/archives")
async def cloud_archives(provider: str, core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    _provider(provider)
    try:
        items = await asyncio.to_thread(core.cloud.list_archives, provider)
    except CloudError:
        raise
    except Exception as exc:
        raise CloudError("Không đọc được danh sách bản sao lưu trên đám mây.") from exc
    return {"archives": items}


@router.post("/api/backup/restore", status_code=202)
async def start_restore(
    body: RestoreIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    """Stage an archive and restart the server; the old data is kept to go back to."""
    _owner(info)
    ensure_quiet(core)
    confirm_with_totp(core, request, info.user_id, body.totp)
    recovery = None
    if body.recovery:
        try:
            raw = base64.b64decode(body.recovery, validate=True)
        except ValueError as exc:
            raise restore.RestoreError("Tệp khoá khôi phục không đọc được.") from exc
        recovery = restore.read_recovery(raw)
    if body.source == "local":
        path = core.backup.archive_path(body.name)
    else:
        if body.source not in {p.key for p in core.cloud.connected()}:
            raise CloudError(
                "Đám mây này chưa được kết nối nên chưa khôi phục được từ đó. "
                "Kết nối lại ở trang Sao lưu rồi thử lại."
            )
        code = recovery.code if recovery else None
        try:
            path = await asyncio.to_thread(
                core.cloud.fetch,
                body.source,
                body.name,
                core.settings.resolved_backup_dir,
                code=code,
            )
        except CloudError:
            raise
        except Exception as exc:
            # Never the raw rclone output (QA1-003).
            logger.warning("restore: could not fetch the archive from the cloud", exc_info=True)
            raise CloudError("Không tải được bản sao lưu từ đám mây.") from exc
    staged = await asyncio.to_thread(
        restore.stage, core.settings, path, recovery, actor=info.username, source=body.source
    )
    restart_or_unstage(core, action="backup.restore", actor=info.username)
    core.audit.record(
        "backup.restore",
        "success",
        actor=info.username,
        details={"archive": staged["archive"], "source": body.source, "keys": staged["keys"]},
    )
    return {"restarting": True, **staged}


@router.post("/api/backup/restore/undo", status_code=202)
def undo_restore(body: TotpIn, request: Request, core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    ensure_quiet(core)
    confirm_with_totp(core, request, info.user_id, body.totp)
    staged = restore.ask_undo(core.settings, actor=info.username)
    restart_or_unstage(core, action="backup.restore_undo", actor=info.username)
    core.audit.record(
        "backup.restore_undo",
        "success",
        actor=info.username,
        details={"archive": staged["archive"]},
    )
    return {"restarting": True}
