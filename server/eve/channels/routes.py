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

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.channels.base import ascii_int
from eve.channels.service import ChannelView
from eve.core.errors import EveError, RateLimitedError
from eve.security.web import client_ip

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


@router.post("/api/channels/{channel_id}/pairing", status_code=201)
def start_pairing(channel_id: str, state: StateDep, info: SessionDep) -> PairingOut:
    """New one-time pairing code (10 minutes, single use). The owner chose no TOTP here (M11,
    26/11): the signed-in session and CSRF guard it, and every pairing is audited."""
    code = state.channels.start_pairing(channel_id, actor=info.username)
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
    """Messenger subscription check: echo ``hub.challenge`` if the verify token matches."""
    ip = _limit(request, state, channel_id)
    answer = state.channels.handshake(channel_id[:32], token, dict(request.query_params), ip=ip)
    return PlainTextResponse(answer)
