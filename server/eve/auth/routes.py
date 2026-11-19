# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""``/api/auth`` endpoints: login, logout, current session."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from eve.auth.service import SessionInfo
from eve.core.errors import PermissionDeniedError, RateLimitedError
from eve.security.web import SAFE_METHODS, client_ip
from eve.state import AppState, get_state

router = APIRouter(prefix="/api/auth", tags=["auth"])

CSRF_HEADER = "X-CSRF-Token"


def cookie_name(secure: bool) -> str:
    """``__Host-`` prefix forces Secure, Path=/ and no Domain when served over HTTPS."""
    return "__Host-eve_session" if secure else "eve_session"


class LoginRequest(BaseModel):
    """Credentials. All three are checked before any answer is given."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    totp: str = Field(min_length=6, max_length=8)


class SessionResponse(BaseModel):
    """Who is signed in, plus the token the client must echo in ``X-CSRF-Token``."""

    username: str
    role: str
    csrf_token: str


StateDep = Annotated[AppState, Depends(get_state)]


def current_session(request: Request, state: StateDep) -> SessionInfo:
    """Require a valid session; for unsafe methods also require the CSRF token."""
    token = request.cookies.get(cookie_name(state.settings.secure_cookies))
    info = state.auth.validate(token)
    if request.method not in SAFE_METHODS and not info.csrf_matches(
        request.headers.get(CSRF_HEADER)
    ):
        raise PermissionDeniedError("missing or invalid CSRF token")
    return info


SessionDep = Annotated[SessionInfo, Depends(current_session)]


@router.post("/login")
def login(
    body: LoginRequest, request: Request, response: Response, state: StateDep
) -> SessionResponse:
    """Sign in with username, password and TOTP code."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"login:{ip}")
    if wait:
        raise RateLimitedError("too many login attempts", retry_after=wait)
    result = state.auth.login(
        body.username,
        body.password,
        body.totp,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
    )
    secure = state.settings.secure_cookies
    response.set_cookie(
        cookie_name(secure),
        result.token,
        max_age=state.settings.session_absolute_hours * 3600,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )
    return SessionResponse(username=result.username, role="owner", csrf_token=result.csrf_token)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, state: StateDep, info: SessionDep) -> None:
    """End the current session."""
    state.auth.logout(
        info.session_id,
        actor=info.username,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )
    secure = state.settings.secure_cookies
    response.delete_cookie(cookie_name(secure), path="/", secure=secure, httponly=True)


@router.get("/session")
def session(info: SessionDep) -> SessionResponse:
    """Current session, or 401. The web app calls this on load."""
    return SessionResponse(username=info.username, role=info.role, csrf_token=info.csrf_token)
