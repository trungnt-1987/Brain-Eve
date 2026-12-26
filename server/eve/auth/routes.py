# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/auth`` endpoints: login, logout, current session, lock and PIN unlock; from M9 PR9
also the password change, the device list and the security log of Cài đặt > Tài khoản và
bảo mật (round 12 S3 to S5)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from starlette.requests import HTTPConnection

from eve.auth.about import ABOUT_MAX
from eve.auth.avatar import MAX_BYTES as AVATAR_MAX_BYTES
from eve.auth.avatar import InvalidAvatarError
from eve.auth.devices import Kind
from eve.auth.display import DisplayPrefs
from eve.auth.layout import UiLayout
from eve.auth.service import SessionInfo, SessionView, UnlockResult, hash_token
from eve.core.config import Environment, Settings
from eve.core.db import utcnow
from eve.core.errors import EveError, NotFoundError, PermissionDeniedError, RateLimitedError
from eve.core.notify import NotifyChange, NotifyPrefs
from eve.security import audit_view
from eve.security.web import SAFE_METHODS, client_ip, from_here
from eve.state import AppState, get_state

router = APIRouter(prefix="/api/auth", tags=["auth"])

CSRF_HEADER = "X-CSRF-Token"
#: Sent by the web app on requests the owner did not cause (polls, reconnects), so they do
#: not keep an idle session from locking.
BACKGROUND_HEADER = "X-Eve-Background"


def cookie_name(secure: bool) -> str:
    """``__Host-`` prefix forces Secure, Path=/ and no Domain when served over HTTPS."""
    return "__Host-eve_session" if secure else "eve_session"


def _auto_cookies(settings: Settings) -> bool:
    """Neither prod nor an explicit EVE_COOKIE_SECURE: the cookie follows the page's scheme."""
    return settings.cookie_secure is None and settings.env is not Environment.PROD


def cookie_secure_for(request: HTTPConnection, settings: Settings) -> bool:
    """Whether the session cookie set in answer to ``request`` carries Secure (v0.1.0).

    Set in the settings (EVE_COOKIE_SECURE, or prod): as set. Otherwise Secure exactly when the
    browser says the page is on HTTPS (its Origin or Referer, or the connection itself), so the
    same Eve works on plain http://<IP>:8080 at home and on https:// through Remote access, with
    nothing to edit. A browser on http that got a Secure cookie would never send it back.
    """
    if not _auto_cookies(settings):
        return settings.secure_cookies
    seen = request.headers.get("origin") or request.headers.get("referer") or ""
    return seen.lower().startswith("https://") or request.url.scheme in {"https", "wss"}


def session_token(request: HTTPConnection, settings: Settings) -> str | None:
    """The session cookie of this request (either name when it follows the page's scheme)."""
    if not _auto_cookies(settings):
        return request.cookies.get(cookie_name(settings.secure_cookies))
    return request.cookies.get(cookie_name(True)) or request.cookies.get(cookie_name(False))


#: What confirms a step that widens what Eve may do: a 6-digit code when two-factor sign-in is
#: on, else the password or PIN (v0.0.3 Đợt 5, 5B).
StepUp = Annotated[str, Field(min_length=1, max_length=256)]


class LoginRequest(BaseModel):
    """Credentials. ``totp`` is the 6-digit code or a recovery code, and only needed when the
    account has two-factor sign-in on: without it a right password gets ``totp_required``."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    totp: str = Field(default="", max_length=32)


class SessionResponse(BaseModel):
    """Who is signed in, plus the token the client must echo in ``X-CSRF-Token``."""

    username: str
    role: str
    csrf_token: str
    locked: bool
    pin_set: bool
    pin_unlock: bool
    lock_minutes: int
    quick_unlock_days: int
    #: Name shown for the account (M12 D2-31); empty means "show the sign-in name".
    display_name: str = ""
    #: Where the profile picture is served, or None for the letter avatar.
    avatar_url: str | None = None
    #: Two-factor sign-in is on (optional since v0.0.3 Đợt 5, 5B).
    two_factor: bool = False
    recovery_left: int = 0
    #: Show the welcome screen (new account, not finished or skipped yet).
    welcome: bool = False
    #: The installer made the password: suggest changing it.
    generated_password: bool = False
    #: The window of Eve for Windows (ADR 0029).
    desktop: bool = False
    #: No password and no PIN yet: confirmation boxes only show their button.
    no_secret: bool = False
    #: Show the two steps of the first start on Windows.
    first_run: bool = False

    @classmethod
    def of(cls, info: SessionInfo) -> SessionResponse:
        return cls(
            username=info.username,
            role=info.role,
            csrf_token=info.csrf_token,
            locked=info.locked,
            pin_set=info.pin_set,
            pin_unlock=info.pin_unlock,
            lock_minutes=info.lock_minutes,
            quick_unlock_days=info.quick_unlock_days,
            display_name=info.display_name,
            avatar_url=f"/api/auth/avatar/{info.avatar}" if info.avatar else None,
            two_factor=info.two_factor,
            recovery_left=info.recovery_left,
            welcome=info.welcome,
            generated_password=info.generated_password,
            desktop=info.desktop,
            no_secret=info.no_secret,
            first_run=info.first_run,
        )


class UnlockRequest(BaseModel):
    """Either the PIN, or the password (``totp`` is ignored since M12)."""

    pin: str | None = Field(default=None, min_length=1, max_length=16)
    password: str | None = Field(default=None, min_length=1, max_length=256)
    totp: str | None = Field(default=None, min_length=6, max_length=8)


class PinRequest(BaseModel):
    """A new 6-digit PIN, confirmed with a fresh TOTP code (the password when two-factor is
    off)."""

    pin: str = Field(min_length=1, max_length=16)
    totp: StepUp


class DisplayResponse(DisplayPrefs):
    """The saved display choices plus the server's own time zone (``EVE_TIMEZONE``),
    which applies while no time zone is chosen."""

    server_timezone: str


class PreferencesRequest(BaseModel):
    """Account preferences kept on the server, shared by every device."""

    #: 5 to 60, or 0 to switch auto-lock off (M12).
    lock_minutes: int = Field(ge=0, le=60)

    @field_validator("lock_minutes")
    @classmethod
    def _off_or_range(cls, value: int) -> int:
        if 0 < value < 5:
            raise ValueError("lock time must be 0 (off) or 5 to 60 minutes")
        return value


StateDep = Annotated[AppState, Depends(get_state)]


def _session(request: Request, state: AppState, *, allow_locked: bool, touch: bool) -> SessionInfo:
    token = session_token(request, state.settings)
    info = state.auth.validate(
        token,
        allow_locked=allow_locked,
        touch=touch and request.headers.get(BACKGROUND_HEADER) != "1",
    )
    if request.method not in SAFE_METHODS and not info.csrf_matches(
        request.headers.get(CSRF_HEADER)
    ):
        raise PermissionDeniedError("missing or invalid CSRF token")
    return info


def current_session(request: Request, state: StateDep) -> SessionInfo:
    """Require a valid, unlocked session; for unsafe methods also require the CSRF token."""
    return _session(request, state, allow_locked=False, touch=True)


def background_session(request: Request, state: StateDep) -> SessionInfo:
    """Like :func:`current_session`, but never counts as the owner being active."""
    return _session(request, state, allow_locked=False, touch=False)


def any_session(request: Request, state: StateDep) -> SessionInfo:
    """A valid session that may be locked: only for session, lock, unlock and logout, and for the
    sound of a recording that was already running when the screen locked (v0.1.30)."""
    return _session(request, state, allow_locked=True, touch=False)


SessionDep = Annotated[SessionInfo, Depends(current_session)]
BackgroundSessionDep = Annotated[SessionInfo, Depends(background_session)]
AnySessionDep = Annotated[SessionInfo, Depends(any_session)]


def set_session_cookie(
    response: Response, request: Request, state: AppState, token: str, expires_at: datetime
) -> None:
    """The cookie lives exactly as long as the session row on the server."""
    desktop = state.core.desktop
    if desktop is not None and from_here(request.scope):
        desktop.gave(token)
    secure = cookie_secure_for(request, state.settings)
    response.set_cookie(
        cookie_name(secure),
        token,
        max_age=max(1, int((expires_at - utcnow()).total_seconds())),
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )


def not_on_windows_itself(request: Request, state: StateDep) -> None:
    """Eve for Windows opens in its own window, never by a password from a browser of the same
    computer. Refused before anything counts: otherwise any program there could use up the
    owner's tries and lock the password of the lock screen."""
    if state.core.desktop is not None and from_here(request.scope):
        raise PermissionDeniedError("Eve trên máy này mở bằng cửa sổ Eve Brain.")


@router.post("/login", dependencies=[Depends(not_on_windows_itself)])
def login(
    body: LoginRequest, request: Request, response: Response, state: StateDep
) -> SessionResponse:
    """Sign in with username, password and TOTP code."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"login:{ip}")
    if wait:
        raise RateLimitedError("too many login attempts", retry_after=wait)
    old = session_token(request, state.settings)
    result = state.auth.login(
        body.username,
        body.password,
        body.totp,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
        replaces=hash_token(old) if old and old.isascii() else None,
    )
    set_session_cookie(response, request, state, result.token, result.expires_at)
    return SessionResponse.of(state.auth.validate(result.token))


class PasswordRecoveryRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    recovery_code: str = Field(min_length=1, max_length=64)
    new_password: str = Field(min_length=1, max_length=256)


@router.post("/password/recover", status_code=204, dependencies=[Depends(not_on_windows_itself)])
def recover_password(body: PasswordRecoveryRequest, request: Request, state: StateDep) -> None:
    """Forgot password: a recovery code of the two-factor sign-in sets a new password (v0.1.0,
    B10). Ends every session; the next sign-in still asks for a code. Same rate limits as a
    sign-in."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"login:{ip}")
    if wait:
        raise RateLimitedError("too many attempts", retry_after=wait)
    state.auth.reset_password_with_recovery(
        body.username, body.recovery_code, body.new_password, ip=ip
    )


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, state: StateDep, info: AnySessionDep) -> None:
    """End the current session. Works while locked, so a locked screen can sign out."""
    state.auth.logout(
        info.session_id,
        actor=info.username,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )
    if _auto_cookies(state.settings):
        names = {cookie_name(True), cookie_name(False)}  # whichever the page used
    else:
        names = {cookie_name(state.settings.secure_cookies)}
    for name in sorted(names):
        response.delete_cookie(name, path="/", secure=name == cookie_name(True), httponly=True)


@router.get("/session")
def session(info: AnySessionDep) -> SessionResponse:
    """Current session (``locked`` says whether it needs unlocking), or 401."""
    return SessionResponse.of(info)


@router.post("/activity", status_code=204)
def activity(info: SessionDep) -> None:
    """The owner is using the page (typing, clicking) without calling the API."""


@router.post("/lock", status_code=204)
def lock(request: Request, state: StateDep, info: AnySessionDep) -> None:
    """Lock this session now."""
    state.auth.lock(
        info.session_id,
        actor=info.username,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )


@router.post("/unlock")
def unlock(
    body: UnlockRequest,
    request: Request,
    response: Response,
    state: StateDep,
    info: AnySessionDep,
) -> SessionResponse:
    """Open a locked session with the PIN, or with the password (no TOTP since M12)."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"unlock:{ip}")
    if wait:
        raise RateLimitedError("too many unlock attempts", retry_after=wait)
    if body.pin is not None:
        result: UnlockResult | SessionInfo = state.auth.unlock_with_pin(
            info.session_id, body.pin, ip=ip
        )
    elif body.password is not None:
        result = state.auth.unlock_with_password(info.session_id, body.password, ip=ip)
    else:
        raise EveError("send the PIN or the password")
    if isinstance(result, UnlockResult):
        set_session_cookie(response, request, state, result.token, result.expires_at)
        return SessionResponse.of(result.info)
    return SessionResponse.of(result)


@router.put("/pin", status_code=204)
def set_pin(body: PinRequest, request: Request, state: StateDep, info: SessionDep) -> None:
    """Set or change the PIN (one PIN for every device)."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"pin:{ip}")
    if wait:
        raise RateLimitedError("too many attempts", retry_after=wait)
    state.auth.set_pin(info.user_id, body.pin, body.totp, ip=ip)


@router.post("/pin/remove", status_code=204)
def remove_pin(request: Request, state: StateDep, info: SessionDep) -> None:
    """Switch PIN unlock off (no code since M12, owner 03/12)."""
    state.auth.remove_pin(
        info.user_id, ip=client_ip(request.scope, state.settings.trusted_proxy_header)
    )


@router.get("/layout")
def get_layout(state: StateDep, info: SessionDep) -> UiLayout:
    """The screen layout saved for every device (Overview cards for now)."""
    return state.auth.get_layout(info.user_id)


@router.put("/layout")
def put_layout(body: UiLayout, state: StateDep, info: SessionDep) -> UiLayout:
    """Replace the saved screen layout."""
    return state.auth.set_layout(info.user_id, body)


@router.get("/display")
def get_display(state: StateDep, info: SessionDep) -> DisplayResponse:
    """Language, date format, clock, time zone and palette saved for every device."""
    prefs = state.auth.get_display(info.user_id)
    return DisplayResponse(**prefs.model_dump(), server_timezone=state.settings.timezone)


@router.patch("/display")
def patch_display(body: DisplayPrefs, state: StateDep, info: SessionDep) -> DisplayResponse:
    """Change the display choices the body names; a field left out keeps its value and a
    field sent as null goes back to its default."""
    prefs = state.auth.update_display(info.user_id, body)
    return DisplayResponse(**prefs.model_dump(), server_timezone=state.settings.timezone)


@router.get("/notify")
def get_notify(state: StateDep, info: SessionDep) -> NotifyPrefs:
    """Where each kind of notice goes and how long old ones stay (Settings > Thông báo)."""
    return state.auth.get_notify(info.user_id)


@router.patch("/notify")
def patch_notify(
    body: NotifyChange, request: Request, state: StateDep, info: SessionDep
) -> NotifyPrefs:
    """Change the routes or retention days the body names; the rest keep their values."""
    return state.auth.update_notify(
        info.user_id,
        body,
        actor=info.username,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )


@router.put("/preferences")
def preferences(
    body: PreferencesRequest, request: Request, state: StateDep, info: SessionDep
) -> SessionResponse:
    """Save the auto-lock time (0 switches it off)."""
    state.auth.set_lock_minutes(
        info.user_id,
        body.lock_minutes,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )
    token = session_token(request, state.settings)
    return SessionResponse.of(state.auth.validate(token))


# ---- Hồ sơ: tên hiển thị và ảnh đại diện (M12 D2-31) ----------------------------------------


def _fresh(request: Request, state: AppState) -> SessionResponse:
    token = session_token(request, state.settings)
    return SessionResponse.of(state.auth.validate(token))


class ProfileRequest(BaseModel):
    """The name shown for the account; empty or null goes back to the sign-in name."""

    display_name: str | None = Field(default=None, max_length=200)


@router.put("/profile")
def save_profile(
    body: ProfileRequest, request: Request, state: StateDep, info: SessionDep
) -> SessionResponse:
    """Save the display name (Cài đặt > Tài khoản, "Sửa thông tin")."""
    state.auth.set_display_name(
        info.user_id,
        body.display_name,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )
    return _fresh(request, state)


class AboutBody(BaseModel):
    """The user profile (H16): how to address the person, language, layout, detail."""

    about: str = Field(default="", max_length=8000)


@router.get("/about")
def get_about(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """The user profile every Brain reads (Cài đặt > Tài khoản, v0.0.3 Đợt 5 H16)."""
    return {"about": state.auth.about(info.user_id), "max": ABOUT_MAX}


@router.put("/about")
def save_about(
    body: AboutBody, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Save the user profile; empty removes it (audited as ``account.about``, no text)."""
    text = state.auth.set_about(
        info.user_id, body.about, ip=client_ip(request.scope, state.settings.trusted_proxy_header)
    )
    return {"about": text, "max": ABOUT_MAX}


@router.put("/avatar")
async def upload_avatar(request: Request, state: StateDep, info: SessionDep) -> SessionResponse:
    """Store a new profile picture: the raw bytes of a square PNG the web app made."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "image/png":
        raise InvalidAvatarError("picture must be a PNG file")
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > AVATAR_MAX_BYTES:
        raise InvalidAvatarError(f"picture must be at most {AVATAR_MAX_BYTES // 1024} KB")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > AVATAR_MAX_BYTES:
            raise InvalidAvatarError(f"picture must be at most {AVATAR_MAX_BYTES // 1024} KB")
        chunks.append(chunk)
    await asyncio.to_thread(
        state.auth.set_avatar,
        info.user_id,
        b"".join(chunks),
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )
    return await asyncio.to_thread(_fresh, request, state)


@router.delete("/avatar")
def remove_avatar(request: Request, state: StateDep, info: SessionDep) -> SessionResponse:
    """Go back to the letter avatar."""
    state.auth.set_avatar(
        info.user_id, None, ip=client_ip(request.scope, state.settings.trusted_proxy_header)
    )
    return _fresh(request, state)


@router.get("/avatar/{name}")
def get_avatar(
    state: StateDep,
    info: BackgroundSessionDep,
    name: Annotated[str, Path(max_length=40)],
) -> Response:
    """The profile picture. Its name changes with every upload; it is kept in the browser
    cache for a day only, so a shared computer does not hold it long after sign-out."""
    path = state.auth.avatar_file(name)
    try:
        data = path.read_bytes() if path is not None else None
    except OSError:
        data = None  # removed between the lookup and the read
    if data is None:
        raise NotFoundError("no such picture")
    return Response(
        data,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": "inline",
        },
    )


# ---- Tài khoản và bảo mật (M9 PR9, round 12 S3 to S5) --------------------------------------


class TwoFactorStartRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class TwoFactorStartResponse(BaseModel):
    """The new secret to scan, shown once; it only counts after ``/2fa/enable``."""

    secret: str
    uri: str
    #: The ``otpauth://`` URI as an SVG QR code, in a ``data:`` URL.
    qr: str


class TwoFactorEnableRequest(BaseModel):
    totp: str = Field(min_length=6, max_length=8)


class TwoFactorDisableRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    #: The current 6-digit code or a recovery code.
    totp: str = Field(min_length=6, max_length=32)


class RecoveryCodesResponse(SessionResponse):
    """One-time recovery codes, shown once, with the session as it is now."""

    recovery_codes: list[str]


def _two_factor_limit(request: Request, state: AppState) -> str:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"2fa:{ip}")
    if wait:
        raise RateLimitedError("too many attempts", retry_after=wait)
    return ip


@router.post("/2fa/start")
def two_factor_start(
    body: TwoFactorStartRequest, request: Request, state: StateDep, info: SessionDep
) -> TwoFactorStartResponse:
    """Step 1 of "Bật xác thực 2 lớp": the password, then a new secret and its QR code."""
    from eve.auth.setup_routes import qr_data_url

    ip = _two_factor_limit(request, state)
    enrollment = state.auth.start_two_factor(info.user_id, body.password, ip=ip)
    uri = enrollment.provisioning_uri or ""
    return TwoFactorStartResponse(secret=enrollment.totp_secret or "", uri=uri, qr=qr_data_url(uri))


@router.post("/2fa/enable")
def two_factor_enable(
    body: TwoFactorEnableRequest, request: Request, state: StateDep, info: SessionDep
) -> RecoveryCodesResponse:
    """Step 2: a code from the new secret turns two-factor on; the recovery codes come back
    once."""
    ip = _two_factor_limit(request, state)
    codes = state.auth.enable_two_factor(info.user_id, body.totp, ip=ip)
    return RecoveryCodesResponse(**_fresh(request, state).model_dump(), recovery_codes=codes)


@router.post("/2fa/disable")
def two_factor_disable(
    body: TwoFactorDisableRequest, request: Request, state: StateDep, info: SessionDep
) -> SessionResponse:
    """Turn two-factor off with the password and a current or recovery code."""
    ip = _two_factor_limit(request, state)
    state.auth.disable_two_factor(info.user_id, body.password, body.totp, ip=ip)
    return _fresh(request, state)


@router.post("/2fa/recovery")
def two_factor_recovery(
    body: TwoFactorStartRequest, request: Request, state: StateDep, info: SessionDep
) -> RecoveryCodesResponse:
    """A new set of recovery codes after the password; the old set stops working."""
    ip = _two_factor_limit(request, state)
    codes = state.auth.renew_recovery_codes(info.user_id, body.password, ip=ip)
    return RecoveryCodesResponse(**_fresh(request, state).model_dump(), recovery_codes=codes)


@router.post("/welcome/done")
def welcome_done(request: Request, state: StateDep, info: SessionDep) -> SessionResponse:
    """The welcome screen was finished or skipped."""
    state.auth.finish_welcome(info.user_id)
    return _fresh(request, state)


class PasswordRequest(BaseModel):
    """The current password and the new one, plus a fresh TOTP or recovery code when
    two-factor sign-in is on."""

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    totp: str = Field(default="", max_length=32)


class PasswordResponse(SessionResponse):
    """This session with its new CSRF token, and how many other devices were signed out."""

    sessions_ended: int


@router.post("/password")
def change_password(
    body: PasswordRequest, request: Request, response: Response, state: StateDep, info: SessionDep
) -> PasswordResponse:
    """Change the password. Every other device is signed out; this one stays signed in with a
    new cookie value and CSRF token."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"password:{ip}")
    if wait:
        raise RateLimitedError("too many attempts", retry_after=wait)
    result, ended = state.auth.change_password(
        info.session_id, body.current_password, body.new_password, body.totp, ip=ip
    )
    set_session_cookie(response, request, state, result.token, result.expires_at)
    base = SessionResponse.of(result.info)
    return PasswordResponse(**base.model_dump(), sessions_ended=ended)


class DeviceOut(BaseModel):
    browser: str | None
    os: str | None
    kind: Kind


class SessionOut(BaseModel):
    """One signed-in device. ``ref`` names it for the Đăng xuất button."""

    ref: str
    current: bool
    device: DeviceOut
    ip: str | None
    created_at: datetime
    authenticated_at: datetime | None
    last_seen_at: datetime
    expires_at: datetime
    locked: bool
    needs_code: bool

    @classmethod
    def of(cls, view: SessionView) -> SessionOut:
        return cls(
            ref=view.ref,
            current=view.current,
            device=DeviceOut(browser=view.device.browser, os=view.device.os, kind=view.device.kind),
            ip=view.ip,
            created_at=view.created_at,
            authenticated_at=view.authenticated_at,
            last_seen_at=view.last_seen_at,
            expires_at=view.expires_at,
            locked=view.locked,
            needs_code=view.needs_code,
        )


class EndedResponse(BaseModel):
    ended: int


SessionRef = Annotated[str, Path(pattern=r"^[0-9a-f]{24}$")]


class SessionsOut(BaseModel):
    #: Devices signed in at once; one more sign-in ends the one signed in longest ago.
    limit: int
    sessions: list[SessionOut]


@router.get("/sessions")
def list_sessions(state: StateDep, info: SessionDep, response: Response) -> SessionsOut:
    """Every device signed in to this account, this one first."""
    response.headers["Cache-Control"] = "no-store"
    views = state.auth.list_sessions(info.user_id, info.session_id)
    return SessionsOut(
        limit=state.settings.session_max_per_user, sessions=[SessionOut.of(v) for v in views]
    )


class CodeRequest(BaseModel):
    """A fresh two-factor code (the password or PIN when two-factor is off), to confirm
    signing out a device that signed in after this one. Left out when every device concerned
    signed in earlier (``needs_code`` in the list)."""

    totp: StepUp | None = None


def _sessions_limit(request: Request, state: AppState) -> str:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"sessions:{ip}")
    if wait:
        raise RateLimitedError("too many attempts", retry_after=wait)
    return ip


@router.post("/sessions/{ref}/end", status_code=204)
def end_session(
    ref: SessionRef, body: CodeRequest, request: Request, state: StateDep, info: SessionDep
) -> None:
    """Sign one other device out; a device that signed in after this one needs a fresh
    two-factor code (``totp_required`` without one). The device in use signs out with
    ``/logout`` instead."""
    ip = _sessions_limit(request, state)
    state.auth.end_session(
        info.user_id, info.session_id, ref, body.totp, actor=info.username, ip=ip
    )


@router.post("/sessions/end-others")
def end_other_sessions(
    body: CodeRequest, request: Request, state: StateDep, info: SessionDep
) -> EndedResponse:
    """Sign every other device out; a fresh two-factor code is needed when one of them
    signed in after this one."""
    ip = _sessions_limit(request, state)
    ended = state.auth.end_other_sessions(
        info.user_id, info.session_id, body.totp, actor=info.username, ip=ip
    )
    return EndedResponse(ended=ended)


class LogEntryOut(BaseModel):
    id: int
    ts: datetime
    action: str
    category: audit_view.Category
    outcome: str
    ok: bool
    actor: str | None
    target: str | None
    ip: str | None
    brain_id: str | None
    brain: str | None
    details: dict[str, Any] | None


class LogPageOut(BaseModel):
    entries: list[LogEntryOut]
    next_before: int | None


Days = Annotated[int, Query(ge=1, le=audit_view.MAX_DAYS)]
CategoryQuery = Annotated[audit_view.Category | None, Query()]
OutcomeQuery = Annotated[audit_view.Outcome | None, Query()]
#: Only the events that matter for security (sign-ins, refusals, account, deletions, edits...).
ImportantQuery = Annotated[bool, Query()]


def _owner(info: SessionInfo) -> None:
    """The security log shows every Brain's events and their IP addresses: owner only."""
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can read the security log")


def _brain_names(state: AppState) -> dict[str, str]:
    return {b.id: b.label for b in state.core.brains.infos()}


@router.get("/security-log")
def security_log(
    state: StateDep,
    info: SessionDep,
    response: Response,
    days: Days = audit_view.MAX_DAYS,
    category: CategoryQuery = None,
    outcome: OutcomeQuery = None,
    before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
    limit: Annotated[int, Query(ge=1, le=audit_view.PAGE_MAX)] = 50,
    important: ImportantQuery = False,
) -> LogPageOut:
    """The audit trail, newest first, a page at a time. Read-only."""
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    page = audit_view.AuditReader(state.core.db).page(
        days=days,
        wanted=category,
        outcome=outcome,
        before=before,
        limit=limit,
        only_important=important,
    )
    names = _brain_names(state)
    return LogPageOut(
        entries=[
            LogEntryOut(
                **e.__dict__, brain=names.get(e.brain_id) if e.brain_id is not None else None
            )
            for e in page.entries
        ],
        next_before=page.next_before,
    )


@router.get("/security-log.csv")
def security_log_csv(
    request: Request,
    state: StateDep,
    info: SessionDep,
    days: Days = audit_view.MAX_DAYS,
    category: CategoryQuery = None,
    outcome: OutcomeQuery = None,
    important: ImportantQuery = False,
) -> Response:
    """The same rows as one CSV file. The download itself is written to the log."""
    _owner(info)
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    # Up to 50,000 rows each time: the same per-minute budget as sign-in attempts.
    wait = state.login_limiter.hit(f"audit-csv:{ip}")
    if wait:
        raise RateLimitedError("too many downloads", retry_after=wait)
    rows = audit_view.AuditReader(state.core.db).rows(
        days=days, wanted=category, outcome=outcome, only_important=important
    )
    body = audit_view.to_csv(rows, _brain_names(state))
    state.core.audit.record(
        "audit.export",
        "success",
        actor=info.username,
        ip=ip,
        details={
            "rows": len(rows),
            "days": days,
            "category": category,
            "outcome": outcome,
            "important": important,
        },
    )
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="eve-nhat-ky-bao-mat-{stamp}.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
