# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/meta`` endpoints, the shared Meta webhook and the public privacy page (v0.1.3).

Every change needs the owner's session and CSRF token; signing in and disconnecting also need the
password or PIN. App secrets and Page tokens are never returned.

Public: ``/webhooks/meta/{token}`` (path token, then Meta's signature; size and rate limited) and
``/privacy/meta``, the fixed page a Meta app has to name before it can go live.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep, StateDep
from eve.channels.routes import _read_limited
from eve.channels.service import GENERIC_ERROR, PAUSE_RETRY
from eve.core.errors import (
    AuthenticationError,
    BrainPausedError,
    EveError,
    RateLimitedError,
)
from eve.meta.pages import CALLBACK_PATH, PRIVACY_PATH
from eve.meta.privacy import PRIVACY_HTML
from eve.security.web import client_ip
from eve.state import AppState, CoreState, get_core

router = APIRouter(tags=["meta"])
PageId = Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]


class StartIn(BaseModel):
    """Empty app fields use the stored app. ``code``: password or PIN."""

    app_id: str | None = Field(default=None, max_length=64)
    app_secret: str | None = Field(default=None, max_length=256)
    #: Without the Instagram and insights permissions.
    basic: bool = False
    code: str | None = Field(default=None, max_length=256)


class StartOut(BaseModel):
    authorization_url: str


class FinishIn(BaseModel):
    page_ids: list[PageId] = Field(min_length=1, max_length=50)


class PageIn(BaseModel):
    page_id: PageId


class OptionsIn(PageIn):
    comments: Literal["off", "inbox", "reply"] | None = None
    private_reply: bool | None = None
    instagram: bool | None = None


class UseIn(PageIn):
    use: Literal["owner", "chatbot"]
    label: str = Field(default="", max_length=80)


class DisconnectIn(PageIn):
    code: str | None = Field(default=None, max_length=256)


async def _view(state: AppState) -> dict[str, Any]:
    return await asyncio.to_thread(state.meta.view)


@router.get("/api/meta")
async def meta_status(state: StateDep, _: SessionDep) -> dict[str, Any]:
    return await _view(state)


@router.post("/api/meta/signin")
async def meta_start(
    body: StartIn, request: Request, state: StateDep, info: SessionDep
) -> StartOut:
    """Begin a sign-in after the password or PIN; the browser opens Facebook's page."""
    await run_in_threadpool(confirm_with_secret, state, request, info.user_id, body.code)
    url = await state.meta.pages.start(
        info.session_id,
        app_id=body.app_id,
        app_secret=body.app_secret,
        basic=body.basic,
        actor=info.username,
    )
    return StartOut(authorization_url=url)


@router.get("/api/meta/signin")
async def meta_signin(state: StateDep, info: SessionDep) -> dict[str, Any]:
    return state.meta.pages.status(info.session_id)


@router.post("/api/meta/signin/finish")
async def meta_finish(body: FinishIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Store the Pages ticked. Only the session that started the sign-in can."""
    pages = await state.meta.pages.finish(info.session_id, body.page_ids, actor=info.username)
    await state.meta.connected(pages)
    return await _view(state)


@router.delete("/api/meta/signin", status_code=204)
async def meta_cancel(state: StateDep, info: SessionDep) -> None:
    state.meta.pages.cancel(info.session_id)


@router.post("/api/meta/pages/options")
async def meta_options(body: OptionsIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    def change() -> None:
        state.meta.pages.set_options(
            body.page_id,
            comments=body.comments,
            private_reply=body.private_reply,
            instagram=body.instagram,
            actor=info.username,
        )

    await asyncio.to_thread(change)
    return await _view(state)


@router.post("/api/meta/pages/use")
async def meta_use(body: UseIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Give a connected Page its work: the owner's own chat, or a channel of the Chatbots."""
    if body.use == "owner":
        await state.meta.use_for_owner(body.page_id, actor=info.username)
    else:
        await state.meta.use_for_chatbot(body.page_id, body.label, actor=info.username)
    return await _view(state)


@router.post("/api/meta/pages/check")
async def meta_check(body: PageIn, state: StateDep, _: SessionDep) -> list[dict[str, Any]]:
    used = await asyncio.to_thread(state.meta.in_use, body.page_id)
    return await state.meta.pages.check(body.page_id, in_use=used)


@router.post("/api/meta/pages/repair")
async def meta_repair(body: PageIn, state: StateDep, info: SessionDep) -> list[dict[str, Any]]:
    used = await asyncio.to_thread(state.meta.in_use, body.page_id)
    await state.meta.pages.repair(body.page_id, in_use=used, actor=info.username)
    return await state.meta.pages.check(body.page_id, in_use=used)


@router.post("/api/meta/pages/disconnect")
async def meta_disconnect(
    body: DisconnectIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    await run_in_threadpool(confirm_with_secret, state, request, info.user_id, body.code)
    await state.meta.disconnect(body.page_id, actor=info.username)
    return await _view(state)


# -- public ------------------------------------------------------------------------------------


def _limit(request: Request, state: AppState, what: str) -> None:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.channels.webhook_limiter.hit(f"{ip}:{what}")
    if wait:
        raise RateLimitedError("too many calls", retry_after=wait)


@router.get(CALLBACK_PATH, include_in_schema=False)
async def meta_callback(
    request: Request,
    core: Annotated[CoreState, Depends(get_core)],
    state: StateDep,
    code: str = Query(default="", max_length=4096),
    state_param: str = Query(default="", alias="state", max_length=256),
    error: str = Query(default="", max_length=200),
) -> RedirectResponse:
    """Facebook sends the browser back here, without Eve's cookie (SameSite strict). The code is
    exchanged at once; the page then shows the result to the owner."""
    _limit(request, state, "meta-signin")
    # One address for every Brain: the Brain whose sign-in waits for this one-time state.
    waiting = [b for b in core.brains.all() if b.meta.pages.waiting_for(state_param)]
    target = waiting[0] if waiting else state
    try:
        await target.meta.pages.callback(state_param, code, error)
        outcome = "done"
    except EveError:
        outcome = "expired"
    # 303 drops the code from the address bar and the history.
    response = RedirectResponse(f"/connections?meta={outcome}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/webhooks/meta/{token}", tags=["webhooks"])
async def meta_handshake(token: str, request: Request, state: StateDep) -> PlainTextResponse:
    """Meta's subscription check: the challenge comes back only when both secrets match."""
    _limit(request, state, "meta")
    answer = await asyncio.to_thread(
        state.meta.handshake, token, dict(request.query_params)
    )
    if answer is None:
        raise AuthenticationError(GENERIC_ERROR)
    return PlainTextResponse(answer)


@router.post("/webhooks/meta/{token}", tags=["webhooks"])
async def meta_webhook(
    token: str,
    request: Request,
    core: Annotated[CoreState, Depends(get_core)],
    state: StateDep,
) -> dict[str, str]:
    """Everything one Meta app sends. Nothing is read before its signature is checked.

    One app has one address, so Pages of the same app in other Brains arrive here as well; each
    Brain takes only what is signed with an app secret it holds itself."""
    _limit(request, state, "meta")
    body = await _read_limited(request, state.settings.channel_max_body_bytes)
    headers = {k.lower(): v for k, v in request.headers.items()}
    if not await asyncio.to_thread(state.meta.path_ok, token):
        raise AuthenticationError(GENERIC_ERROR)
    signed = held = False
    for brain in core.brains.all():
        if await asyncio.to_thread(brain.meta.signed_for, body, headers) is None:
            continue
        signed = True
        if brain.paused:
            held = held or await asyncio.to_thread(brain.meta.concerns, body, headers)
            continue
        # One Brain's trouble must not take the event away from the next.
        with contextlib.suppress(EveError):
            await brain.meta.deliver(body, headers)
    if not signed:
        raise AuthenticationError(GENERIC_ERROR)
    if held:
        # Meta sends it again later; who already handled it knows the message id.
        raise BrainPausedError("Brain is paused; try again later", retry_after=PAUSE_RETRY)
    return {"status": "ok"}


@router.get(PRIVACY_PATH, include_in_schema=False)
async def meta_privacy() -> HTMLResponse:
    """What an app of Eve does with Facebook data, for Meta's review and the Page's customers."""
    return HTMLResponse(
        PRIVACY_HTML,
        headers={
            "Cache-Control": "public, max-age=3600",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        },
    )
