# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/remote-access``: Cài đặt > Truy cập từ xa (v0.1.0). Owner session only.

Turning the tunnel on or changing it puts Eve on the Internet, so it needs the password or PIN
(step-up), like the sample's "set a password first". Turning it off needs nothing more.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep
from eve.auth.service import SessionInfo
from eve.core.errors import PermissionDeniedError
from eve.remote.tunnel import RemoteAccessError, TunnelStatus
from eve.state import CoreState, get_core

router = APIRouter(tags=["remote-access"])
CoreDep = Annotated[CoreState, Depends(get_core)]


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can change remote access")


class RemoteOut(BaseModel):
    """Never the token: only whether one is saved."""

    available: bool
    enabled: bool
    mode: str
    has_token: bool
    hostname: str
    state: str
    url: str | None
    error: str
    fixed_url: str | None

    @classmethod
    def of(cls, status: TunnelStatus) -> RemoteOut:
        return cls(**status.__dict__)


class EnableIn(BaseModel):
    mode: str = Field(pattern="^(quick|token)$")
    #: The tunnel token or the whole install command Cloudflare shows; empty keeps the saved one.
    token: str | None = Field(default=None, max_length=8192)
    #: The public hostname set in Cloudflare (when Eve cannot read it from the tunnel).
    hostname: str | None = Field(default=None, max_length=253)
    code: str | None = Field(default=None, max_length=256)


@router.get("/api/remote-access")
def remote_status(core: CoreDep, info: SessionDep) -> RemoteOut:
    _owner(info)
    return RemoteOut.of(core.remote.status())


@router.post("/api/remote-access/enable")
async def remote_enable(
    body: EnableIn, request: Request, core: CoreDep, info: SessionDep
) -> RemoteOut:
    _owner(info)
    if info.no_secret:
        raise RemoteAccessError("choose a password first: other devices sign in with it")
    confirm_with_secret(core, request, info.user_id, body.code)
    status = await asyncio.to_thread(
        core.remote.enable,
        body.mode,
        token=body.token,
        hostname=body.hostname,
        actor=info.username,
    )
    return RemoteOut.of(status)


@router.post("/api/remote-access/disable")
async def remote_disable(core: CoreDep, info: SessionDep) -> RemoteOut:
    _owner(info)
    return RemoteOut.of(await asyncio.to_thread(core.remote.disable, actor=info.username))
