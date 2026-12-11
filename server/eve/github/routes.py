# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""GitHub connection and repository snapshots API (v0.1.0). Owner session; the connection
needs the password or PIN to be set, replaced or removed. The token is never returned."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.core.errors import EveError, NotFoundError, PermissionDeniedError
from eve.github.oauth import DeviceFlow, DeviceFlowError
from eve.github.service import GitHubService

router = APIRouter(tags=["github"])

ConvPath = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can connect GitHub")


def _service(state: Any) -> GitHubService:
    service = getattr(state.chat, "github", None)
    if service is None:
        raise NotFoundError("GitHub is not available")
    return service  # type: ignore[no-any-return]


class TokenIn(BaseModel):
    token: str = Field(min_length=1, max_length=400)
    code: str | None = Field(default=None, max_length=256)


class CodeIn(BaseModel):
    code: str | None = Field(default=None, max_length=256)


class AttachIn(BaseModel):
    owner: str = Field(min_length=1, max_length=39)
    name: str = Field(min_length=1, max_length=100)
    ref: str = Field(default="", max_length=100)


def _flow(state: Any) -> DeviceFlow:
    flow = getattr(_service(state), "oauth", None)
    if flow is None:
        raise NotFoundError("GitHub sign-in is not available")
    return flow  # type: ignore[no-any-return]


@router.get("/api/github")
async def github_status(state: StateDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    status = await asyncio.to_thread(_service(state).status)
    flow = getattr(_service(state), "oauth", None)
    return {
        **status,
        "signin": {
            "enabled": bool(flow and flow.enabled()),
            "install_url": flow.install_url() if flow else None,
        },
    }


@router.post("/api/github/oauth/start")
async def github_signin_start(
    body: CodeIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Ask GitHub for a short code. Needs the password or PIN, like pasting a token."""
    _owner(info)
    confirm_with_secret(state, request, info.user_id, body.code)
    flow = _flow(state)
    try:
        out = await asyncio.to_thread(flow.start, info.user_id)
    except DeviceFlowError as exc:
        return {"status": "error", "reason": exc.reason}
    state.core.audit.record("github.signin_start", "success", actor=info.username)
    return {"status": "pending", **out, "install_url": flow.install_url()}


@router.post("/api/github/oauth/poll")
async def github_signin_poll(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """One poll. The user token stays on the server: it is checked, stored and forgotten."""
    _owner(info)
    flow = _flow(state)
    try:
        status, token = await asyncio.to_thread(flow.poll, info.user_id)
    except DeviceFlowError as exc:
        return {"status": "error", "reason": exc.reason}
    if status != "done" or token is None:
        return {"status": "pending"}
    try:
        connected = await asyncio.to_thread(
            _service(state).connect, token, actor=info.username, via="device"
        )
    except EveError:
        return {"status": "error", "reason": "other"}
    return {**connected, "status": "connected"}


@router.post("/api/github/oauth/cancel", status_code=204)
async def github_signin_cancel(state: StateDep, info: SessionDep) -> None:
    _owner(info)
    _flow(state).cancel(info.user_id)


@router.put("/api/github/token")
async def github_connect(
    body: TokenIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    confirm_with_secret(state, request, info.user_id, body.code)
    return await asyncio.to_thread(_service(state).connect, body.token, actor=info.username)


@router.post("/api/github/disconnect")
async def github_disconnect(
    body: CodeIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    confirm_with_secret(state, request, info.user_id, body.code)
    return await asyncio.to_thread(_service(state).disconnect, actor=info.username)


@router.get("/api/github/repos")
async def github_repos(
    state: StateDep, info: SessionDep, q: Annotated[str, Query(max_length=100)] = ""
) -> dict[str, Any]:
    _owner(info)
    return {"repos": await asyncio.to_thread(_service(state).repos, q)}


@router.get("/api/chat/conversations/{conversation_id}/repos")
def chat_repos(conversation_id: ConvPath, state: StateDep, info: SessionDep) -> dict[str, Any]:
    state.chat.get(info.user_id, conversation_id)
    return {"repos": _service(state).attached(conversation_id)}


@router.post("/api/chat/conversations/{conversation_id}/repos", status_code=201)
async def attach_repo(
    conversation_id: ConvPath, body: AttachIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    state.chat.get(info.user_id, conversation_id)
    service = _service(state)
    return await asyncio.to_thread(
        service.attach, conversation_id, body.owner, body.name, body.ref, actor=info.username
    )


@router.delete("/api/chat/conversations/{conversation_id}/repos/{attach_id}", status_code=204)
def detach_repo(
    conversation_id: ConvPath,
    attach_id: Annotated[int, Path(ge=1, le=2**31 - 1)],
    state: StateDep,
    info: SessionDep,
) -> None:
    state.chat.get(info.user_id, conversation_id)
    _service(state).detach(conversation_id, attach_id, actor=info.username)
