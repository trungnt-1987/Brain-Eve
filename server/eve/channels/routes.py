# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Channel endpoints (EVE-046..052).

Public (exempt from the browser Origin check, protected by path token + platform signature,
a body size cap and a rate limit):

* ``POST /webhooks/ch/{channel}/{token}``: platform delivers messages.
* ``GET  /webhooks/ch/{channel}/{token}``: platform verification handshake (Messenger).

Owner API (session + CSRF): ``/api/channels``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep, StateDep
from eve.channels.base import ascii_int
from eve.channels.oauth import OAUTH_CHANNELS
from eve.channels.service import GENERIC_ERROR, ChannelView
from eve.core.errors import (
    AuthenticationError,
    BrainPausedError,
    EveError,
    NotFoundError,
    RateLimitedError,
)
from eve.security.web import client_ip
from eve.state import CoreState, get_core

router = APIRouter(tags=["channels"])


class PayloadTooLargeError(EveError):
    """Webhook body over the configured limit."""

    status_code = 413
    code = "payload_too_large"


class ChannelOut(BaseModel):
    """A channel without secret values. ``webhook_url`` is only for the signed-in owner."""

    id: str
    label: str
    available: bool
    unavailable_reason: str
    enabled: bool
    auto_webhook: bool
    polling: bool
    can_check: bool
    needs_risk_ack: bool
    secrets: list[str]
    missing_secrets: list[str]
    webhook_set: bool | None
    owner_bound: bool
    owner_label: str | None
    pairing_active: bool
    webhook_path: str
    webhook_url: str | None
    received_count: int
    rejected_count: int
    last_received_at: datetime | None
    poll_failures: int = 0
    poll_error: str | None = None
    agent_slug: str | None = None
    formats: dict[str, str] = {}

    @classmethod
    def of(cls, view: ChannelView) -> ChannelOut:
        return cls(**view.__dict__)


class PairingOut(BaseModel):
    """One-time code the owner sends to the bot as ``/pair <code>``."""

    channel: str
    code: str
    expires_at: datetime


class EnabledIn(BaseModel):
    """``accept_risk``: the owner ticked "I understand the risk" (Zalo personal, round 6 D3)."""

    enabled: bool
    accept_risk: bool = False


class AgentIn(BaseModel):
    """The Trợ lý that answers the owner on a channel; null: Eve herself."""

    agent: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")


class CheckOut(BaseModel):
    """The platform account the stored token belongs to."""

    channel: str
    account: str


# -- owner API -------------------------------------------------------------------------------


@router.get("/api/channels")
def list_channels(state: StateDep, _: SessionDep) -> list[ChannelOut]:
    return [ChannelOut.of(v) for v in state.channels.all()]


@router.get("/api/channels/{channel_id}")
def get_channel(channel_id: str, state: StateDep, _: SessionDep) -> ChannelOut:
    return ChannelOut.of(state.channels.get(channel_id))


@router.put("/api/channels/{channel_id}/enabled")
def set_enabled(channel_id: str, body: EnabledIn, state: StateDep, info: SessionDep) -> ChannelOut:
    return ChannelOut.of(
        state.channels.set_enabled(
            channel_id, body.enabled, actor=info.username, accept_risk=body.accept_risk
        )
    )


@router.put("/api/channels/{channel_id}/agent")
def set_agent(channel_id: str, body: AgentIn, state: StateDep, info: SessionDep) -> ChannelOut:
    return ChannelOut.of(state.channels.set_agent(channel_id, body.agent, actor=info.username))


@router.post("/api/channels/{channel_id}/pairing", status_code=201)
async def start_pairing(channel_id: str, state: StateDep, info: SessionDep) -> PairingOut:
    """New one-time pairing code (10 minutes, single use). The owner chose no TOTP here (M11,
    26/11): the signed-in session and CSRF guard it, and every pairing is audited. Since v0.1.24
    a bot that does not answer the platform gets no code."""
    code = await state.channels.begin_pairing(channel_id, actor=info.username)
    return PairingOut(channel=code.channel, code=code.code, expires_at=code.expires_at)


@router.delete("/api/channels/{channel_id}/owner")
def unpair(channel_id: str, state: StateDep, info: SessionDep) -> ChannelOut:
    return ChannelOut.of(state.channels.unpair(channel_id, actor=info.username))


@router.post("/api/channels/{channel_id}/rotate-path")
def rotate_path(channel_id: str, state: StateDep, info: SessionDep) -> ChannelOut:
    return ChannelOut.of(state.channels.rotate_path(channel_id, actor=info.username))


@router.post("/api/channels/{channel_id}/webhook")
async def register_webhook(channel_id: str, state: StateDep, info: SessionDep) -> ChannelOut:
    """Register the webhook with the platform (Telegram, Zalo Bot)."""
    return ChannelOut.of(await state.channels.register_webhook(channel_id, actor=info.username))


@router.post("/api/channels/{channel_id}/check")
async def check_token(channel_id: str, state: StateDep, info: SessionDep) -> CheckOut:
    """Ask the platform which bot the stored token belongs to (Telegram, Zalo Bot)."""
    account = await state.channels.check(channel_id, actor=info.username)
    return CheckOut(channel=channel_id, account=account)


@router.post("/api/channels/{channel_id}/test", status_code=204)
async def send_test(channel_id: str, state: StateDep, info: SessionDep) -> None:
    """Send a short test message to the paired owner account."""
    await state.channels.send_test(channel_id, actor=info.username)


@router.get("/api/channels/{channel_id}/session")
async def channel_session(channel_id: str, state: StateDep, _: SessionDep) -> dict[str, object]:
    """Login state; for Zalo personal it includes the QR image while a login runs."""
    return await state.channels.session(channel_id)


@router.post("/api/channels/{channel_id}/login")
async def channel_login(channel_id: str, state: StateDep, info: SessionDep) -> dict[str, object]:
    return await state.channels.login(channel_id, actor=info.username)


@router.post("/api/channels/{channel_id}/logout")
async def channel_logout(channel_id: str, state: StateDep, info: SessionDep) -> dict[str, object]:
    return await state.channels.logout(channel_id, actor=info.username)


# -- Zalo personal accounts (M12a) ----------------------------------------------------------

ZALO = "/api/channels/zalo_personal/accounts"


class ZaloAddIn(BaseModel):
    """A new Zalo account: an optional nickname and the "I understand the risk" tick."""

    nickname: str = Field("", max_length=200)
    accept_risk: bool = False


class ZaloNameIn(BaseModel):
    nickname: str = Field("", max_length=200)


class ZaloAccountOut(BaseModel):
    """One Zalo account. ``qr`` is a PNG data URL only while it waits for a scan."""

    id: str
    nickname: str
    zalo_name: str
    chat: bool
    state: str
    login_running: bool
    qr: str | None
    reason: str | None


@router.get(ZALO)
async def zalo_accounts(state: StateDep, _: SessionDep) -> list[ZaloAccountOut]:
    return [ZaloAccountOut(**view) for view in await state.channels.zalo_accounts()]


@router.post(ZALO, status_code=201)
async def zalo_add(body: ZaloAddIn, state: StateDep, info: SessionDep) -> ZaloAccountOut:
    view = await state.channels.zalo_add(
        body.nickname, accept_risk=body.accept_risk, actor=info.username
    )
    return ZaloAccountOut(**view)


@router.get(ZALO + "/{account_id}")
async def zalo_status(account_id: str, state: StateDep, _: SessionDep) -> ZaloAccountOut:
    return ZaloAccountOut(**await state.channels.zalo_account(account_id))


@router.post(ZALO + "/{account_id}/login")
async def zalo_login(account_id: str, state: StateDep, info: SessionDep) -> ZaloAccountOut:
    return ZaloAccountOut(**await state.channels.zalo_login(account_id, actor=info.username))


@router.post(ZALO + "/{account_id}/cancel")
async def zalo_cancel(account_id: str, state: StateDep, info: SessionDep) -> ZaloAccountOut | None:
    """Close the QR dialog: stop the login; an account that never logged in goes away."""
    view = await state.channels.zalo_cancel(account_id, actor=info.username)
    return ZaloAccountOut(**view) if view else None


@router.put(ZALO + "/{account_id}/name")
async def zalo_rename(
    account_id: str, body: ZaloNameIn, state: StateDep, info: SessionDep
) -> ZaloAccountOut:
    view = await state.channels.zalo_rename(account_id, body.nickname, actor=info.username)
    return ZaloAccountOut(**view)


@router.post(ZALO + "/{account_id}/chat")
async def zalo_set_chat(account_id: str, state: StateDep, info: SessionDep) -> ZaloAccountOut:
    """Talk with Eve through this account from now on."""
    return ZaloAccountOut(**await state.channels.zalo_set_chat(account_id, actor=info.username))


@router.delete(ZALO + "/{account_id}", status_code=204)
async def zalo_remove(account_id: str, state: StateDep, info: SessionDep) -> None:
    """Log out, delete the saved login in the sidecar and forget the account."""
    await state.channels.zalo_remove(account_id, actor=info.username)


# -- public webhooks -------------------------------------------------------------------------


async def _read_limited(request: Request, limit: int) -> bytes:
    declared = ascii_int(request.headers.get("content-length", ""))
    if declared is not None and declared > limit:
        raise PayloadTooLargeError("payload too large", limit=limit)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise PayloadTooLargeError("payload too large", limit=limit)
        chunks.append(chunk)
    return b"".join(chunks)


def _limit(request: Request, state: StateDep, channel_id: str) -> str:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    # Unknown ids share one key per IP, so random ids cannot multiply the limiter's budget.
    known = channel_id if channel_id in state.channels.adapters else "-"
    wait = state.channels.webhook_limiter.hit(f"{ip}:{known}")
    if wait:
        raise RateLimitedError("too many webhook calls", retry_after=wait)
    return ip


@router.post("/webhooks/ch/{channel_id}/{token}", tags=["webhooks"])
async def channel_webhook(
    channel_id: str,
    token: str,
    request: Request,
    background: BackgroundTasks,
    state: StateDep,
) -> dict[str, str]:
    """Platform delivery. Answers at once; Eve replies through the platform API afterwards."""
    ip = _limit(request, state, channel_id)
    body = await _read_limited(request, state.settings.channel_max_body_bytes)
    headers = {k.lower(): v for k, v in request.headers.items()}
    if channel_id == "messenger":
        # The address the owner's Messenger channel used (gone in v0.1.14): a Meta app still
        # pointed here keeps its customer Pages answered. Only a body signed by an app of this
        # Brain is read.
        if state.paused:
            raise BrainPausedError("Brain is paused; try again later", retry_after=300)
        if not await state.meta.deliver(body, headers):
            raise AuthenticationError(GENERIC_ERROR)
        return {"status": "ok"}
    messages = await asyncio.to_thread(
        state.channels.receive, channel_id[:32], token, body, headers, ip=ip, hold=state.paused
    )
    for message in messages:
        if state.channels.reserve(channel_id):
            background.add_task(state.channels.handle, channel_id, message)
    return {"status": "ok"}


@router.get("/webhooks/ch/{channel_id}/{token}", tags=["webhooks"])
def channel_handshake(
    channel_id: str, token: str, request: Request, state: StateDep
) -> PlainTextResponse:
    """Platform subscription check (WhatsApp): echo ``hub.challenge`` if the token matches."""
    ip = _limit(request, state, channel_id)
    answer = state.channels.handshake(channel_id[:32], token, dict(request.query_params), ip=ip)
    return PlainTextResponse(answer)


# -- sign-in button (Zalo OA; v0.1.0) ---------------------------------------------


class OAuthStartIn(BaseModel):
    """Empty fields use the values stored before. ``code``: password or PIN (step-up)."""

    app_id: str | None = Field(default=None, max_length=64)
    app_secret: str | None = Field(default=None, max_length=256)
    oa_secret_key: str | None = Field(default=None, max_length=256)
    code: str | None = Field(default=None, max_length=256)


class OAuthStartOut(BaseModel):
    """The platform's own page; the browser opens it."""

    authorization_url: str


class OAuthPageOut(BaseModel):
    id: str
    name: str


class OAuthStatusOut(BaseModel):
    """This session's sign-in: none, waiting, ready or failed. Never a token."""

    status: str
    name: str
    pages: list[OAuthPageOut]
    error: str
    redirect_url: str | None


class OAuthFinishIn(BaseModel):
    page_id: str | None = Field(default=None, max_length=40)


@router.post("/api/channels/{channel_id}/oauth/start")
async def oauth_start(
    channel_id: str, body: OAuthStartIn, request: Request, state: StateDep, info: SessionDep
) -> OAuthStartOut:
    """Begin "Kết nối bằng nút đăng nhập" after the password or PIN."""
    confirm_with_secret(state, request, info.user_id, body.code)
    url = await state.channels.oauth.start(
        channel_id,
        info.session_id,
        app_id=body.app_id,
        app_secret=body.app_secret,
        oa_secret_key=body.oa_secret_key,
        actor=info.username,
    )
    return OAuthStartOut(authorization_url=url)


@router.get("/api/channels/{channel_id}/oauth")
def oauth_status(channel_id: str, state: StateDep, info: SessionDep) -> OAuthStatusOut:
    state.channels.adapter(channel_id)
    found = state.channels.oauth.status(channel_id, info.session_id)
    return OAuthStatusOut(**found, redirect_url=state.channels.oauth.redirect_url(channel_id))


@router.post("/api/channels/{channel_id}/oauth/finish")
async def oauth_finish(
    channel_id: str, body: OAuthFinishIn, state: StateDep, info: SessionDep
) -> ChannelOut:
    view = await state.channels.oauth.finish(
        channel_id, info.session_id, page_id=body.page_id, actor=info.username
    )
    return ChannelOut.of(view)


@router.delete("/api/channels/{channel_id}/oauth", status_code=204)
def oauth_cancel(channel_id: str, state: StateDep, info: SessionDep) -> None:
    state.channels.oauth.cancel(channel_id, info.session_id)


@router.get("/api/channels/oauth-callback/{channel_id}", include_in_schema=False)
async def oauth_callback(
    channel_id: str,
    request: Request,
    core: Annotated[CoreState, Depends(get_core)],
    state: StateDep,
    code: str = Query(default="", max_length=4096),
    state_param: str = Query(default="", alias="state", max_length=256),
    error: str = Query(default="", max_length=200),
) -> RedirectResponse:
    """The platform sends the browser back here (no Eve session: the cookie is SameSite
    strict). The code is exchanged at once; the page then shows the result to the owner."""
    _limit(request, state, channel_id)
    # The name that goes into the redirect comes from the fixed list, never from the path itself.
    channel = next((name for name in OAUTH_CHANNELS if name == channel_id), None)
    if channel is None:
        raise NotFoundError("channel not found")
    # One address for every Brain: the Brain whose sign-in waits for this one-time state.
    waiting = [b for b in core.brains.all() if b.channels.oauth.waiting_for(state_param)]
    target = waiting[0] if waiting else state
    try:
        await target.channels.oauth.callback(channel, state_param, code, error)
        outcome = "done"
    except EveError:
        outcome = "expired"
    # 303 drops the code from the address bar and the history.
    response = RedirectResponse(f"/channels?oauth={channel}&result={outcome}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
