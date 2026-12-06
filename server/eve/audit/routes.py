# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/audit``: code uploaded for the security-audit skill, and ``/api/sandbox/status``.

Owner only (the code may be private; the sandbox runs it). An upload is the raw request body
(a ``.zip``), streamed to a temporary file in the Brain's own folder, then unpacked strictly
into a new workspace (:mod:`eve.audit.workspace`).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from eve.audit.workspace import KEEP_DAYS, MAX_WORKSPACES
from eve.auth.routes import SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.core.errors import EveError, PermissionDeniedError
from eve.security.web import client_ip
from eve.state import AppState, CoreState, get_core

router = APIRouter(tags=["audit"])
CoreDep = Annotated[CoreState, Depends(get_core)]
_UPLOADS = asyncio.Semaphore(2)


class PayloadTooLargeError(EveError):
    status_code = 413
    code = "payload_too_large"


class BusyError(EveError):
    status_code = 429
    code = "too_many_uploads"


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can upload code or use the sandbox")


class WorkspaceOut(BaseModel):
    id: str
    name: str
    files: int
    bytes: int
    created: int
    expires: int


class UploadOut(WorkspaceOut):
    #: Names of the oldest uploads removed to keep the cap (bảng 2F A2).
    removed: list[str] = []


class DelegateModel(BaseModel):
    """The Model of the delegated audit roles (bảng 2F A4); null = the order of use."""

    provider: str | None = None
    model: str | None = None


class WorkspacesOut(BaseModel):
    workspaces: list[WorkspaceOut]
    max_upload_bytes: int
    keep_days: int
    max_workspaces: int
    delegate: DelegateModel


def _record(state: AppState, request: Request, action: str, actor: str, **details: Any) -> None:
    state.audit.record(
        f"audit.{action}",
        "success",
        actor=actor,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details=details,
    )


def _listing(state: AppState) -> WorkspacesOut:
    return WorkspacesOut(
        workspaces=[WorkspaceOut(**w.as_dict()) for w in state.audit_workspaces.all()],
        max_upload_bytes=state.settings.audit_max_upload_mb * 1024 * 1024,
        keep_days=KEEP_DAYS,
        max_workspaces=MAX_WORKSPACES,
        delegate=DelegateModel(**state.audit_workspaces.settings()),
    )


@router.get("/api/audit/workspaces")
async def list_workspaces(state: StateDep, info: SessionDep) -> WorkspacesOut:
    _owner(info)
    return await asyncio.to_thread(_listing, state)


@router.post("/api/audit/workspaces", status_code=201)
async def upload(
    request: Request,
    state: StateDep,
    info: SessionDep,
    name: Annotated[str, Query(min_length=5, max_length=255)],
) -> UploadOut:
    """The raw body is the ``.zip``; ``name`` is its file name."""
    _owner(info)
    limit = state.settings.audit_max_upload_mb * 1024 * 1024
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise PayloadTooLargeError("the .zip is too large", limit=limit)
    if _UPLOADS.locked():
        raise BusyError("another upload is running; try again shortly")
    root: Path = state.audit_workspaces.root
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    async with _UPLOADS:
        fd, tmp = tempfile.mkstemp(dir=root, prefix=".zip-", suffix=".part")
        part = Path(tmp)
        try:
            size = 0
            with os.fdopen(fd, "wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise PayloadTooLargeError("the .zip is too large", limit=limit)
                    out.write(chunk)

            def unpack() -> Any:
                with part.open("rb") as handle:
                    return state.audit_workspaces.create(handle, name)

            ws, removed = await asyncio.to_thread(unpack)
        finally:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
    _record(
        state,
        request,
        "upload",
        info.username,
        workspace=ws.id,
        files=ws.files,
        bytes=size,
        removed=len(removed),
    )
    return UploadOut(**ws.as_dict(), removed=removed)


@router.put("/api/audit/settings")
async def save_settings(
    body: DelegateModel, request: Request, state: StateDep, info: SessionDep
) -> DelegateModel:
    """Pick the Model of the delegated roles (hunter, verifier) of a full audit."""
    _owner(info)
    await asyncio.to_thread(state.audit_workspaces.save_settings, body.provider, body.model)
    _record(state, request, "settings", info.username, provider=body.provider, model=body.model)
    return DelegateModel(**state.audit_workspaces.settings())


@router.delete("/api/audit/workspaces/{ws_id}", status_code=204)
async def delete_workspace(ws_id: str, request: Request, state: StateDep, info: SessionDep) -> None:
    _owner(info)
    await asyncio.to_thread(state.audit_workspaces.delete, ws_id)
    _record(state, request, "delete", info.username, workspace=ws_id)


@router.get("/api/sandbox/status")
async def sandbox_status(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    """Whether the shared sandbox answers, with its Python and Node versions."""
    _owner(info)
    status = await asyncio.to_thread(core.sandbox.status)
    return status.as_dict()
