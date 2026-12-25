# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/desktop``: Eve for Windows only (ADR 0029); 404 everywhere else.

``/shell/*`` is for the window program: its key, and a Host of this machine, so nothing that
comes in through Remote access reaches it. The rest is for the page in the window: the session
that window was given, never a browser's.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from eve import __version__
from eve.auth.routes import SessionDep, set_session_cookie
from eve.auth.service import SessionInfo
from eve.core import load
from eve.core.errors import (
    AuthenticationError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
)
from eve.desktop import claude_code
from eve.desktop.host import LEVEL_MB, LEVEL_TURNS, Desktop, DesktopReport, Level
from eve.desktop.sizes import folder_mb
from eve.desktop.update import Phase, Problem, When, WindowsUpdates
from eve.providers.claude_login import LoginState
from eve.security.web import client_ip, from_here
from eve.state import AppState, CoreState, get_core, get_state
from eve.system.routes import ReleaseOut

router = APIRouter(prefix="/api/desktop", tags=["desktop"])

OLLAMA = "http://127.0.0.1:11434"
KEY_HEADER = "X-Eve-Desktop"
CoreDep = Annotated[CoreState, Depends(get_core)]
StateDep = Annotated[AppState, Depends(get_state)]


def _desktop(request: Request, core: CoreDep) -> Desktop:
    if core.desktop is None:
        raise NotFoundError("not found")
    return core.desktop


def _shell(request: Request, desktop: Annotated[Desktop, Depends(_desktop)]) -> Desktop:
    if not from_here(request.scope) or not desktop.key_ok(request.headers.get(KEY_HEADER)):
        raise NotFoundError("not found")
    return desktop


def _window(info: SessionDep, desktop: Annotated[Desktop, Depends(_desktop)]) -> Desktop:
    """The signed-in, unlocked page of the Eve window. A browser signed in from elsewhere
    cannot open folders or change how Eve runs on this computer."""
    if not info.desktop:
        raise PermissionDeniedError("only the Eve window can do this")
    return desktop


ShellDep = Annotated[Desktop, Depends(_shell)]
WindowDep = Annotated[Desktop, Depends(_window)]


# -- the window program  ----


class TicketOut(BaseModel):
    path: str


@router.post("/shell/ticket")
def ticket(desktop: ShellDep) -> TicketOut:
    """One-time address that signs the window in."""
    return TicketOut(path=f"/api/desktop/open?ticket={desktop.ticket()}")


class EventsOut(BaseModel):
    last: int
    events: list[dict[str, Any]]


@router.get("/shell/events")
async def events(desktop: ShellDep, after: Annotated[int, Query(ge=0)] = 0) -> EventsOut:
    """What happened since ``after``; waits up to 25 seconds for something."""
    last, found = await desktop.events(after)
    return EventsOut(last=last, events=found)


class LockIn(BaseModel):
    reason: Literal["user", "windows"] = "user"


class LockOut(BaseModel):
    #: False: there is no PIN yet, nothing was locked.
    locked: bool


@router.post("/shell/lock")
def lock(body: LockIn, desktop: ShellDep, core: CoreDep) -> LockOut:
    """Lock the window (tray menu, or Windows locked its screen and the owner wants that)."""
    if body.reason == "windows" and not (
        desktop.settings().lock_with_windows and core.auth.owner_has_pin()
    ):
        return LockOut(locked=False)
    return LockOut(locked=core.auth.lock_desktop(reason=body.reason))


@router.post("/shell/report", status_code=204)
async def report(body: DesktopReport, desktop: ShellDep) -> None:
    """Memory, CPU and the start-up entry, asked for by the settings page."""
    desktop.reported(body)


class LeavingOut(BaseModel):
    #: A meeting is being recorded: the window asks before it ends Eve.
    recording: bool


@router.post("/shell/leaving")
async def leaving(desktop: ShellDep) -> LeavingOut:
    """The owner wants to quit Eve."""
    return LeavingOut(recording=await desktop.recording())


class SetupEndIn(BaseModel):
    #: Exit code of the setup.
    code: int


@router.post("/shell/update", status_code=204)
async def setup_ended(body: SetupEndIn, desktop: ShellDep) -> None:
    """The setup ended while Eve still runs: the update did not happen."""
    if desktop.updates is not None:
        desktop.updates.ended(body.code)


# -- the window's sign-in  ----


@router.get("/open")
def open_window(
    request: Request,
    state: StateDep,
    desktop: Annotated[Desktop, Depends(_desktop)],
    ticket: Annotated[str, Query(min_length=1, max_length=128)],
) -> Response:
    """Trade the ticket for the session cookie and go to Eve's first page."""
    if not from_here(request.scope) or request.headers.get("sec-fetch-site") == "cross-site":
        raise NotFoundError("not found")
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    response = RedirectResponse("/", status_code=303)
    try:
        result = desktop.open(ticket, ip=ip)
    except AuthenticationError:
        # Only wrong tickets count, so nobody can use up the tries of the window itself. The
        # first page then asks the window for a new ticket.
        wait = state.login_limiter.hit("desktop:open")
        if wait:
            raise RateLimitedError("too many attempts", retry_after=wait) from None
        return response
    set_session_cookie(response, request, state, result.token, result.expires_at)
    return response


# -- the page: Cài đặt > Eve trên Windows  ----


class DesktopOut(BaseModel):
    version: str
    close: Literal["tray", "quit"] | None
    lock_with_windows: bool
    level: Level
    limit_mb: int
    memory_mb: int
    cpu_percent: float
    autostart: str
    home: str
    size_mb: int
    pin_set: bool


async def _out(desktop: Desktop, info: SessionInfo) -> DesktopOut:
    report, size = await asyncio.gather(
        desktop.report(), asyncio.to_thread(folder_mb, desktop.home)
    )
    settings = desktop.settings()
    return DesktopOut(
        version=__version__,
        close=settings.close,
        lock_with_windows=settings.lock_with_windows and info.pin_set,
        level=settings.level,
        limit_mb=LEVEL_MB[settings.level],
        memory_mb=report.memory_mb,
        cpu_percent=report.cpu_percent,
        autostart=report.autostart,
        home=str(desktop.home),
        size_mb=size,
        pin_set=info.pin_set,
    )


@router.get("")
async def read(desktop: WindowDep, info: SessionDep) -> DesktopOut:
    return await _out(desktop, info)


class SettingsIn(BaseModel):
    """Only what is sent changes."""

    model_config = ConfigDict(extra="forbid")

    close: Literal["tray", "quit"] | None = None
    lock_with_windows: bool | None = None
    level: Level | None = None
    autostart: bool | None = None


@router.patch("")
async def change(
    body: SettingsIn, desktop: WindowDep, info: SessionDep, core: CoreDep
) -> DesktopOut:
    if body.lock_with_windows and not info.pin_set:
        raise PermissionDeniedError("set a PIN first")
    values = body.model_dump(exclude_none=True, exclude={"autostart"})
    if values:
        settings = await asyncio.to_thread(desktop.change, **values)
        load.background.change(LEVEL_TURNS[settings.level])
    if body.autostart is not None:
        desktop.emit("autostart", on=body.autostart)
    changed = body.model_dump(exclude_none=True)
    if changed:
        core.audit.record("desktop.settings", "success", actor=info.username, details=changed)
    return await _out(desktop, info)


@router.post("/show/{what}", status_code=204)
def show(what: Literal["data", "log"], desktop: WindowDep) -> None:
    """Open the data folder or the activity log in Windows."""
    desktop.emit("show", what=what)


class DesktopUpdateOut(BaseModel):
    """A newer Eve for this computer, if there is one."""

    #: The newer version; ``None``: this one is the newest, as far as Eve knows.
    version: str | None
    size_mb: int
    done_mb: int
    #: Downloaded; "now" waits for the end of a meeting that is being recorded.
    waiting: bool
    when: When | None
    phase: Phase
    problem: Problem | None
    checked_at: datetime | None
    check_ok: bool | None
    #: What the versions after this one bring, newest first.
    newer: list[ReleaseOut]


def _updates(desktop: WindowDep) -> WindowsUpdates:
    if desktop.updates is None:
        raise NotFoundError("not found")
    return desktop.updates


UpdatesDep = Annotated[WindowsUpdates, Depends(_updates)]


def _update_out(updates: WindowsUpdates, core: CoreState) -> DesktopUpdateOut:
    setup = updates.setup
    return DesktopUpdateOut(
        version=setup.version if setup else None,
        size_mb=round(setup.size / 1e6) if setup else 0,
        done_mb=round(updates.done / 1e6),
        waiting=updates.waiting,
        when=updates.when,
        phase=updates.phase,
        problem=updates.problem,
        checked_at=updates.checked_at,
        check_ok=updates.check_ok,
        newer=[ReleaseOut.of(r) for r in core.updates.view().newer] if setup else [],
    )


@router.get("/update")
def read_update(updates: UpdatesDep, core: CoreDep) -> DesktopUpdateOut:
    return _update_out(updates, core)


@router.post("/update/check")
async def check_update(updates: UpdatesDep, core: CoreDep) -> DesktopUpdateOut:
    """ "Kiểm tra bản mới"."""
    await updates.check()
    return _update_out(updates, core)


class UpdateIn(BaseModel):
    """ "Cập nhật ngay", "Tối nay", or neither any more."""

    model_config = ConfigDict(extra="forbid")

    when: When | None


@router.post("/update")
async def choose_update(
    body: UpdateIn, updates: UpdatesDep, info: SessionDep, core: CoreDep
) -> DesktopUpdateOut:
    if updates.setup is not None:
        updates.choose(body.when)
        core.audit.record(
            "desktop.update",
            "success",
            actor=info.username,
            target=updates.setup.version,
            details={"when": body.when or "none"},
        )
    return _update_out(updates, core)


class ProtectIn(BaseModel):
    pin: str = Field(min_length=1, max_length=16)
    password: str = Field(min_length=1, max_length=256)


@router.post("/protect", status_code=204)
def protect(
    body: ProtectIn, request: Request, state: StateDep, desktop: WindowDep, info: SessionDep
) -> None:
    """The first PIN, with the password that opens Eve when it is forgotten."""
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"pin:{ip}")
    if wait:
        raise RateLimitedError("too many attempts", retry_after=wait)
    state.auth.protect(info.user_id, body.pin, body.password, ip=ip)
    desktop.change(lock_with_windows=True)


@router.post("/first-run/done", status_code=204)
def first_run_done(desktop: WindowDep, info: SessionDep, core: CoreDep) -> None:
    core.auth.finish_first_run(info.user_id)


class OllamaOut(BaseModel):
    url: str | None = None
    models: list[str] = []


@router.get("/ollama")
async def ollama(desktop: WindowDep) -> OllamaOut:
    """Whether Ollama runs on this computer, and the models it has: for the first start."""
    try:
        async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
            answer = await client.get(f"{OLLAMA}/api/tags")
            names = [str(m["name"])[:100] for m in answer.raise_for_status().json()["models"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return OllamaOut()
    return OllamaOut(url=OLLAMA, models=names[:50])


# -- Claude Code comes from its maker and signs in in its own window  ----


class ClaudeCodeOut(BaseModel):
    phase: claude_code.Phase
    problem: claude_code.Problem | None
    size_mb: int
    done_mb: int


def _claude(desktop: WindowDep) -> claude_code.ClaudeCode:
    if desktop.claude is None:
        raise NotFoundError("not found")
    return desktop.claude


ClaudeDep = Annotated[claude_code.ClaudeCode, Depends(_claude)]


@router.get("/claude-code")
def read_claude(claude: ClaudeDep) -> ClaudeCodeOut:
    """Whether Claude Code is on this computer, or how far it is."""
    return ClaudeCodeOut(
        phase=claude.phase,
        problem=claude.problem,
        size_mb=round(claude.about.size / 1e6),
        done_mb=round(claude.done / 1e6),
    )


@router.post("/claude-code")
async def want_claude(claude: ClaudeDep, info: SessionDep, core: CoreDep) -> ClaudeCodeOut:
    """ "Tải Claude Code", or "Thử lại"."""
    claude.want()
    core.audit.record(
        "desktop.claude_code", "success", actor=info.username, target=claude.about.version
    )
    return read_claude(claude)


class ClaudeOut(BaseModel):
    #: "waiting", "ended" (closed without a session), "done" or "idle".
    state: str
    account: str | None = None
    run: str = ""

    @classmethod
    def of(cls, state: LoginState) -> ClaudeOut:
        return cls(state=state.state, account=state.account, run=state.run)


@router.post("/claude/start")
async def claude_start(desktop: WindowDep, info: SessionDep, core: CoreDep) -> ClaudeOut:
    """Open Claude Code's own sign-in window. Eve never sees the password or the token."""
    run = await core.models.login_window_start("claude_code", actor=info.username)
    return ClaudeOut(state="waiting", run=run)


@router.get("/claude/{run}")
async def claude_state(run: str, desktop: WindowDep, info: SessionDep, core: CoreDep) -> ClaudeOut:
    """Whether that window finished; saves the session the first time it did."""
    return ClaudeOut.of(
        await core.models.login_window_state("claude_code", run, actor=info.username)
    )


@router.post("/claude/{run}/stop", status_code=204)
def claude_stop(run: str, desktop: WindowDep, info: SessionDep, core: CoreDep) -> None:
    core.models.login_stop("claude_code", run)
