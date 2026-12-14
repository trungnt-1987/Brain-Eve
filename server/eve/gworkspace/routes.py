# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/google`` endpoints: connect Google accounts, see and remove them (v0.1.3).

Every change needs the owner's session and CSRF token; connecting and disconnecting also need
the password or PIN. Client secret and tokens are never returned.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError, RateLimitedError
from eve.gworkspace.service import CALLBACK_PATH
from eve.security.web import client_ip
from eve.state import CoreState, get_core

router = APIRouter(tags=["google"])


class StartIn(BaseModel):
    """Empty client fields use the stored client. ``code``: password or PIN."""

    client_id: str | None = Field(default=None, max_length=200)
    client_secret: str | None = Field(default=None, max_length=256, repr=False)
    services: list[str] = Field(min_length=1, max_length=20)
    email: str | None = Field(default=None, max_length=256)
    code: str | None = Field(default=None, max_length=256, repr=False)


class StartOut(BaseModel):
    authorization_url: str


class SigninOut(BaseModel):
    """This session's sign-in: none, waiting, ready or failed."""

    status: str
    email: str
    error: str


class DisconnectIn(BaseModel):
    email: str = Field(max_length=256)
    code: str | None = Field(default=None, max_length=256, repr=False)


@router.get("/api/google")
def google_status(state: StateDep, _: SessionDep) -> dict[str, Any]:
    return state.google.view()


@router.post("/api/google/signin")
def google_start(body: StartIn, request: Request, state: StateDep, info: SessionDep) -> StartOut:
    """Begin a sign-in after the password or PIN; the browser opens Google's page."""
    confirm_with_secret(state, request, info.user_id, body.code)
    url = state.google.start(
        info.session_id,
        client_id=body.client_id,
        client_secret=body.client_secret,
        services=body.services,
        email=body.email,
        actor=info.username,
    )
    return StartOut(authorization_url=url)


@router.get("/api/google/signin")
def google_signin(state: StateDep, info: SessionDep) -> SigninOut:
    return SigninOut(**state.google.status(info.session_id))


@router.post("/api/google/signin/finish")
async def google_finish(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Store the account. Only the session that started the sign-in can."""
    await state.google.finish(info.session_id, actor=info.username)
    return await asyncio.to_thread(state.google.view)


@router.delete("/api/google/signin", status_code=204)
def google_cancel(state: StateDep, info: SessionDep) -> None:
    state.google.cancel(info.session_id)


@router.post("/api/google/disconnect")
async def google_disconnect(
    body: DisconnectIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    await asyncio.to_thread(confirm_with_secret, state, request, info.user_id, body.code)
    await state.google.disconnect(body.email.strip().lower(), actor=info.username)
    return await asyncio.to_thread(state.google.view)


@router.get(CALLBACK_PATH, include_in_schema=False)
async def google_callback(
    request: Request,
    core: Annotated[CoreState, Depends(get_core)],
    state: StateDep,
    code: str = Query(default="", max_length=4096),
    state_param: str = Query(default="", alias="state", max_length=256),
    error: str = Query(default="", max_length=200),
) -> RedirectResponse:
    """Google sends the browser back here, without Eve's cookie (SameSite strict). The code is
    exchanged at once; the page then shows the result to the owner."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.channels.webhook_limiter.hit(f"{ip}:google")
    if wait:
        raise RateLimitedError("too many sign-in callbacks", retry_after=wait)
    # One address for every Brain: the Brain whose sign-in waits for this one-time state.
    waiting = [b for b in core.brains.all() if b.google.waiting_for(state_param)]
    target = waiting[0] if waiting else state
    try:
        await target.google.callback(state_param, code, error)
        outcome = "done"
    except EveError:
        outcome = "expired"
    # 303 drops the code from the address bar and the history.
    response = RedirectResponse(
        f"/b/{target.brain_id}/connections?google={outcome}", status_code=303
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
