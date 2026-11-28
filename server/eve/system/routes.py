# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/system``: facts about this server for the signed-in owner (round 12 S7) and the
Update page (M9 PR11a, round 13).

Not under a Brain: the version, build and packages belong to the whole server. Nothing here
calls out to the Internet: what is known about new releases comes from the host updater's
state file (ADR 0013).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from eve import __version__
from eve.auth.routes import SessionDep
from eve.core.errors import PermissionDeniedError
from eve.state import CoreState, get_core
from eve.system import about
from eve.system.updates import Release, UpdateView

router = APIRouter(prefix="/api/system", tags=["system"])

CoreDep = Annotated[CoreState, Depends(get_core)]


class PackageOut(BaseModel):
    name: str
    version: str
    license: str | None


class BrainDbOut(BaseModel):
    id: str
    label: str
    revision: str | None


class AboutOut(BaseModel):
    """Version and build, the server's time zone and databases, and the Python packages."""

    version: str
    commit: str | None
    built_at: datetime | None
    python: str
    server_timezone: str
    core_revision: str | None
    brains: list[BrainDbOut]
    packages: list[PackageOut]


@router.get("/about")
def get_about(core: CoreDep, me: SessionDep, response: Response) -> AboutOut:
    """Cài đặt > Giới thiệu. Owner session only; the answer is not cached by the browser."""
    if me.role != "owner":
        raise PermissionDeniedError("only the owner can read the server details")
    response.headers["Cache-Control"] = "no-store"
    build = about.build_stamp()
    brains: list[BrainDbOut] = []
    for info in core.brains.infos():
        try:
            revision = about.revision(core.brains.get(info.id).db)
        except Exception:  # a Brain that cannot be read still shows, without its revision
            revision = None
        brains.append(BrainDbOut(id=info.id, label=info.label, revision=revision))
    return AboutOut(
        version=__version__,
        commit=build.commit,
        built_at=build.built_at,
        python=about.python_version(),
        server_timezone=core.settings.timezone,
        core_revision=about.revision(core.db),
        brains=brains,
        packages=[
            PackageOut(name=p.name, version=p.version, license=p.license) for p in about.packages()
        ],
    )


# ---------------------------------------------------------------------------- Cập nhật


class ReleaseItemOut(BaseModel):
    title: str
    summary: str


class ReleaseSectionOut(BaseModel):
    kind: Literal["features", "fixes", "security", "notes", "other"]
    title: str
    items: list[ReleaseItemOut]


class ReleaseOut(BaseModel):
    tag: str
    version: str
    commit: str
    date: date | None
    migrations: int | None
    sections: list[ReleaseSectionOut]

    @classmethod
    def of(cls, release: Release) -> ReleaseOut:
        return cls(
            tag=release.tag,
            version=release.version,
            commit=release.commit,
            date=release.released_on,
            migrations=release.migrations,
            sections=[
                ReleaseSectionOut(
                    kind=s.kind,
                    title=s.title,
                    items=[ReleaseItemOut(title=i.title, summary=i.summary) for i in s.items],
                )
                for s in release.sections
            ],
        )


class RunningOut(BaseModel):
    version: str
    commit: str | None
    built_at: datetime | None
    tag: str | None


class UpdateOut(BaseModel):
    """Hệ thống > Cập nhật (round 13 U7)."""

    #: The updater left a state file (it is installed and has run at least once).
    installed: bool
    #: The state file is there but cannot be used.
    problem: Literal["unreadable", "too_large"] | None
    running: RunningOut
    checked_at: datetime | None
    check_ok: bool | None
    check_error: str | None
    latest: ReleaseOut | None
    available: bool
    newer: list[ReleaseOut]
    earlier: list[ReleaseOut]
    #: The server is further behind than the list goes (it keeps the newest releases only).
    more_newer: bool
    #: A "check again" request waits for the updater.
    pending_check: bool
    #: Eve can leave a request (the request folder is there and writable).
    can_check: bool

    @classmethod
    def of(cls, view: UpdateView) -> UpdateOut:
        return cls(
            installed=view.installed,
            problem=view.problem,
            running=RunningOut(
                version=view.running.version,
                commit=view.running.commit,
                built_at=view.running.built_at,
                tag=view.running.tag,
            ),
            checked_at=view.checked_at,
            check_ok=view.check_ok,
            check_error=view.check_error,
            latest=ReleaseOut.of(view.latest) if view.latest else None,
            available=view.available,
            newer=[ReleaseOut.of(r) for r in view.newer],
            earlier=[ReleaseOut.of(r) for r in view.earlier],
            more_newer=view.more_newer,
            pending_check=view.pending_check,
            can_check=view.can_check,
        )


class UpdateBriefOut(BaseModel):
    """For the red dot next to "Cập nhật" in the menu (round 13 U8)."""

    available: bool
    version: str | None


class CheckOut(BaseModel):
    id: str
    #: False when a request was already waiting and is reused.
    made: bool


def _owner(me: SessionDep) -> None:
    if me.role != "owner":
        raise PermissionDeniedError("only the owner can see or ask for updates")


@router.get("/update")
def get_update(core: CoreDep, me: SessionDep, response: Response) -> UpdateOut:
    """What runs, what the updater found, and whether a check waits. Owner only, not cached."""
    _owner(me)
    response.headers["Cache-Control"] = "no-store"
    return UpdateOut.of(core.updates.view())


@router.get("/update/brief")
def get_update_brief(core: CoreDep, me: SessionDep, response: Response) -> UpdateBriefOut:
    """Only whether a newer release is out (the menu's red dot)."""
    _owner(me)
    response.headers["Cache-Control"] = "no-store"
    view = core.updates.view()
    return UpdateBriefOut(
        available=view.available, version=view.newer[0].version if view.newer else None
    )


@router.post("/update/check", status_code=202)
def post_update_check(core: CoreDep, me: SessionDep) -> CheckOut:
    """ "Kiểm tra lại": leave a request; the updater picks it up within a minute (ADR 0013)."""
    _owner(me)
    ident, made = core.updates.request_check(me.username)
    if made:
        core.audit.record("system.update_check", "success", actor=me.username, target=ident)
    return CheckOut(id=ident, made=made)
