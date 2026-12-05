# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/auth/setup``: the first owner account, created in the browser with a one-time setup
code (v0.0.3 Đợt 1, D2). Three calls, no session:

1. ``GET`` tells the sign-in page whether to show "Thiết lập lần đầu";
2. ``POST /begin`` checks the code and hands out a fresh TOTP secret (with its QR code);
3. ``POST /finish`` checks the code again, the name and password rules and one code from the
   authenticator app, then creates the account and ends the setup code.

Nothing is kept between 2 and 3: the browser sends the secret back, and it only counts with a
valid setup code and a TOTP code made from it. Every call is refused once an owner exists.
"""

from __future__ import annotations

import base64
import io
import threading
from datetime import datetime
from typing import Annotated

import segno
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from eve.auth import totp
from eve.auth.service import WrongCodeError
from eve.auth.setup_code import OwnerSetup, WrongSetupCodeError
from eve.core.errors import ConflictError, RateLimitedError
from eve.security.web import client_ip
from eve.state import AppState, get_state

router = APIRouter(prefix="/api/auth/setup", tags=["auth"])
StateDep = Annotated[AppState, Depends(get_state)]

#: One finish at a time, so two browsers cannot both pass the "no owner yet" check.
_FINISH = threading.Lock()


class SetupStatusOut(BaseModel):
    #: An owner account exists: the page shows the normal sign-in.
    has_owner: bool
    #: A setup code is waiting to be used.
    code_pending: bool
    expires_at: datetime | None = None


class BeginIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    username: str = Field(min_length=1, max_length=64)


class BeginOut(BaseModel):
    secret: str
    uri: str
    #: The ``otpauth://`` URI as an SVG QR code, in a ``data:`` URL.
    qr: str


class FinishIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    secret: str = Field(min_length=16, max_length=64, pattern=r"^[A-Z2-7]+=*$")
    totp: str = Field(min_length=6, max_length=8)


def _setup(state: AppState) -> OwnerSetup:
    return OwnerSetup(state.settings.data_dir)


def _guard(request: Request, state: AppState) -> None:
    """Shared by both POSTs: the same per-address limit as sign-in, and no owner yet."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"setup:{ip}")
    if wait:
        raise RateLimitedError("too many setup attempts", retry_after=wait)
    if state.auth.has_owner():
        raise ConflictError("an owner account already exists")


def _qr(uri: str) -> str:
    out = io.BytesIO()
    segno.make(uri, error="m").save(out, kind="svg", scale=5, border=2, xmldecl=False, svgns=True)
    return "data:image/svg+xml;base64," + base64.b64encode(out.getvalue()).decode("ascii")


@router.get("")
def setup_status(state: StateDep) -> SetupStatusOut:
    if state.auth.has_owner():
        return SetupStatusOut(has_owner=True, code_pending=False)
    status = _setup(state).status()
    return SetupStatusOut(
        has_owner=False, code_pending=status.pending, expires_at=status.expires_at
    )


@router.post("/begin")
def setup_begin(body: BeginIn, request: Request, state: StateDep) -> BeginOut:
    _guard(request, state)
    _setup(state).check(body.code)
    username = state.auth.clean_username(body.username)
    secret = totp.new_secret()
    uri = totp.provisioning_uri(secret, username)
    return BeginOut(secret=secret, uri=uri, qr=_qr(uri))


@router.post("/finish", status_code=204)
def setup_finish(body: FinishIn, request: Request, state: StateDep) -> None:
    _guard(request, state)
    setup = _setup(state)
    with _FINISH:
        setup.check(body.code)
        username = state.auth.clean_username(body.username)
        step = totp.verify(body.secret, body.totp, None)
        if step is None:
            raise WrongCodeError("the code from the authenticator app is wrong")
        ip = client_ip(request.scope, state.settings.trusted_proxy_header)
        state.auth.create_owner(
            username, body.password, secret=body.secret, totp_step=step, actor=f"setup:{ip}"
        )
        setup.clear()


__all__ = ["WrongSetupCodeError", "router"]
