# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/auth/setup``: the first owner account, created in the browser with a one-time setup
code (v0.0.3 Đợt 1, D2). Three calls, no session:

1. ``GET`` tells the sign-in page whether to show "Thiết lập lần đầu";
2. ``POST /begin`` checks the code and hands out a fresh TOTP secret (with its QR code);
3. ``POST /finish`` checks the code again and the name and password rules, then creates the
   account and ends the setup code.

Two-factor sign-in is optional (v0.0.3 Đợt 5, 5B, ADR 0020): ``/finish`` without ``secret``
makes a password-only account. With ``secret`` it also needs one code from the authenticator
app, and answers with the recovery codes, shown once.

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
from eve.auth.service import AccountLockedError, WrongCodeError
from eve.auth.setup_code import OwnerSetup, WrongSetupCodeError
from eve.core.db import utcnow
from eve.core.errors import ConflictError, RateLimitedError
from eve.security.web import client_ip
from eve.state import AppState, CoreState, get_state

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
    #: Clouds "Khôi phục từ bản sao lưu" may sign in to: those this server has an app for
    #: (a client ID in .env). The page hides the others. Empty once an owner exists.
    clouds: list[str] = Field(default_factory=list)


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
    #: Both left out: no two-factor sign-in (it can be turned on later in Cài đặt).
    secret: str | None = Field(default=None, min_length=16, max_length=64, pattern=r"^[A-Z2-7]+=*$")
    totp: str | None = Field(default=None, min_length=6, max_length=8)


class FinishOut(BaseModel):
    #: Empty without two-factor sign-in.
    recovery_codes: list[str]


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


def check_setup_code(core: CoreState, request: Request, code: str) -> None:
    """The setup code that is waiting, or :class:`WrongSetupCodeError`.

    A wrong code counts against the address it comes from, with the lockout of a wrong password
    at sign-in, and is written to the security log; it never ends the code, so a stranger cannot
    stop the owner from setting Eve up (SEC1-002). A new code from ``eve owner setup-code``
    starts every address from zero again."""
    ip = client_ip(request.scope, core.settings.trusted_proxy_header)
    setup = OwnerSetup(core.settings.data_dir)
    key = f"setup:{ip}:{setup.fingerprint()}"
    now = utcnow()
    throttle = core.auth.throttle
    wait = throttle.reserve(key, now)
    if wait:
        core.audit.record("auth.setup_code", "locked", actor=f"setup:{ip}", ip=ip)
        raise AccountLockedError("too many wrong setup codes", retry_after=wait)
    try:
        setup.check(code)
    except WrongSetupCodeError:
        locked = throttle.fail(key, now)
        core.audit.record(
            "auth.setup_code",
            "failure",
            actor=f"setup:{ip}",
            ip=ip,
            details={"client_locked": locked},
        )
        raise
    except BaseException:
        throttle.release(key)
        raise
    throttle.success(key)


def qr_data_url(uri: str) -> str:
    """The URI as an SVG QR code in a ``data:`` URL, drawn on the server so the secret goes
    through no extra library in the browser."""
    out = io.BytesIO()
    segno.make(uri, error="m").save(out, kind="svg", scale=5, border=2, xmldecl=False, svgns=True)
    return "data:image/svg+xml;base64," + base64.b64encode(out.getvalue()).decode("ascii")


@router.get("")
def setup_status(state: StateDep) -> SetupStatusOut:
    if state.auth.has_owner():
        return SetupStatusOut(has_owner=True, code_pending=False)
    status = _setup(state).status()
    settings = state.settings
    clouds = [
        name
        for name, client in (
            ("google", settings.cloud_google_client_id),
            ("microsoft", settings.cloud_microsoft_client_id),
        )
        if client
    ]
    return SetupStatusOut(
        has_owner=False,
        code_pending=status.pending,
        expires_at=status.expires_at,
        clouds=clouds,
    )


@router.post("/begin")
def setup_begin(body: BeginIn, request: Request, state: StateDep) -> BeginOut:
    _guard(request, state)
    check_setup_code(state.core, request, body.code)
    username = state.auth.clean_username(body.username)
    secret = totp.new_secret()
    uri = totp.provisioning_uri(secret, username)
    return BeginOut(secret=secret, uri=uri, qr=qr_data_url(uri))


@router.post("/finish")
def setup_finish(body: FinishIn, request: Request, state: StateDep) -> FinishOut:
    _guard(request, state)
    setup = _setup(state)
    with _FINISH:
        check_setup_code(state.core, request, body.code)
        username = state.auth.clean_username(body.username)
        step: int | None = None
        if body.secret is not None:
            step = totp.verify(body.secret, body.totp or "", None)
            if step is None:
                raise WrongCodeError("the code from the authenticator app is wrong")
        ip = client_ip(request.scope, state.settings.trusted_proxy_header)
        enrollment = state.auth.create_owner(
            username,
            body.password,
            secret=body.secret,
            totp_step=step,
            actor=f"setup:{ip}",
            two_factor=body.secret is not None,
        )
        setup.clear()
    return FinishOut(recovery_codes=list(enrollment.recovery_codes))


__all__ = ["WrongSetupCodeError", "router"]
