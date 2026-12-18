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

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from eve import __version__
from eve.auth.confirm import confirm_with_totp
from eve.auth.routes import SessionDep
from eve.core.errors import PermissionDeniedError
from eve.state import CoreState, get_core
from eve.system import about
from eve.system.apply import ApplyView as ApplyViewModel
from eve.system.apply import HistoryEntry, Ref, RollbackOffer, RunInfo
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


class VersionOut(BaseModel):
    """Cài đặt > Giới thiệu (v0.1.16): the version and when this build was released."""

    version: str
    released_at: datetime | None


@router.get("/version")
def get_version(me: SessionDep, response: Response) -> VersionOut:
    """Any signed-in account: only the version and the build date, nothing about the server."""
    del me  # the dependency is the sign-in check
    response.headers["Cache-Control"] = "no-store"
    return VersionOut(version=__version__, released_at=about.build_stamp().built_at)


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
    #: Signed with the key pinned on the host: "Cập nhật ngay" is offered only then.
    signed: bool
    sections: list[ReleaseSectionOut]

    @classmethod
    def of(cls, release: Release) -> ReleaseOut:
        return cls(
            tag=release.tag,
            version=release.version,
            commit=release.commit,
            date=release.released_on,
            migrations=release.migrations,
            signed=release.signed,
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


class RefOut(BaseModel):
    version: str | None
    tag: str | None
    commit: str | None

    @classmethod
    def of(cls, ref: Ref) -> RefOut:
        return cls(version=ref.version, tag=ref.tag, commit=ref.commit)


class StepOut(BaseModel):
    key: str
    state: str


class RunOut(BaseModel):
    """The run in progress, or the last one, with its steps."""

    id: str
    action: Literal["update", "rollback"]
    state: Literal["running", "done"]
    result: str | None
    error: str | None
    started_at: datetime | None
    updated_at: datetime | None
    finished_at: datetime | None
    origin: RefOut
    target: RefOut
    steps: list[StepOut]

    @classmethod
    def of(cls, run: RunInfo) -> RunOut:
        return cls(
            id=run.id,
            action=run.action,
            state=run.state,
            result=run.result,
            error=run.error,
            started_at=run.started_at,
            updated_at=run.updated_at,
            finished_at=run.finished_at,
            origin=RefOut.of(run.origin),
            target=RefOut.of(run.target),
            steps=[StepOut(key=s.key, state=s.state) for s in run.steps],
        )


class HistoryOut(BaseModel):
    id: str
    action: Literal["update", "rollback"]
    by: str
    requested_at: datetime | None
    finished_at: datetime | None
    result: str
    error: str | None
    origin: RefOut
    target: RefOut
    migrations: int | None
    data_restored: bool
    count: int

    @classmethod
    def of(cls, entry: HistoryEntry) -> HistoryOut:
        return cls(
            id=entry.id,
            action=entry.action,
            by=entry.by,
            requested_at=entry.requested_at,
            finished_at=entry.finished_at,
            result=entry.result,
            error=entry.error,
            origin=RefOut.of(entry.origin),
            target=RefOut.of(entry.target),
            migrations=entry.migrations,
            data_restored=entry.data_restored,
            count=entry.count,
        )


class RollbackOut(BaseModel):
    update_id: str
    target: RefOut
    until: datetime
    restores_data: bool
    backup_at: datetime | None

    @classmethod
    def of(cls, offer: RollbackOffer) -> RollbackOut:
        return cls(
            update_id=offer.update_id,
            target=RefOut.of(offer.target),
            until=offer.until,
            restores_data=offer.restores_data,
            backup_at=offer.backup_at,
        )


class ApplyOut(BaseModel):
    """ "Cập nhật ngay" and "Quay lại bản trước" (M9 PR11b)."""

    #: The apply step is installed (it wrote apply.json at least once).
    installed: bool
    ready: bool
    update_blocked: str | None
    rollback_blocked: str | None
    pending: bool
    cooldown_until: datetime | None
    run: RunOut | None
    history: list[HistoryOut]
    rollback: RollbackOut | None
    #: Warnings of the apply step that do not block, e.g. ``no_buildx`` (v0.0.3, K8).
    warnings: list[str]

    @classmethod
    def of(cls, view: ApplyViewModel) -> ApplyOut:
        return cls(
            installed=view.installed,
            ready=view.ready,
            update_blocked=view.update_blocked,
            rollback_blocked=view.rollback_blocked,
            pending=view.pending,
            cooldown_until=view.cooldown_until,
            run=RunOut.of(view.run) if view.run else None,
            history=[HistoryOut.of(e) for e in view.history],
            rollback=RollbackOut.of(view.rollback) if view.rollback else None,
            warnings=list(view.warnings),
        )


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
    apply: ApplyOut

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
            apply=ApplyOut.of(view.apply),
        )


class UpdateBriefOut(BaseModel):
    """For the red dot next to "Cập nhật" in the menu (round 13 U8), and the version line at
    the foot of the sidebar: which version and commit this server runs (Hỏi đáp 01/12)."""

    available: bool
    version: str | None
    running: RunningOut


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
    """Whether a newer release is out (the menu's red dot) and what runs now (sidebar foot)."""
    _owner(me)
    response.headers["Cache-Control"] = "no-store"
    view = core.updates.view()
    run = view.running
    return UpdateBriefOut(
        available=view.available,
        version=view.newer[0].version if view.newer else None,
        running=RunningOut(
            version=run.version, commit=run.commit, built_at=run.built_at, tag=run.tag
        ),
    )


@router.post("/update/check", status_code=202)
def post_update_check(core: CoreDep, me: SessionDep) -> CheckOut:
    """ "Kiểm tra lại": leave a request; the updater picks it up within a minute (ADR 0013)."""
    _owner(me)
    ident, made = core.updates.request_check(me.username)
    if made:
        core.audit.record("system.update_check", "success", actor=me.username, target=ident)
    return CheckOut(id=ident, made=made)


ApplyId = Field(pattern=r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")


class UpdateBody(BaseModel):
    """ "Cập nhật ngay": the release the owner saw on the page. No TOTP code (Trung
    28/11/2026): the host updates only to the newest release signed with his pinned key."""

    tag: str = Field(pattern=r"^eve-v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$")
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")


class RollbackBody(BaseModel):
    """ "Quay lại bản trước": the update to undo, and a fresh TOTP code."""

    update_id: str = ApplyId
    code: str | None = Field(default=None, max_length=256)


class ApplyAskedOut(BaseModel):
    id: str


@router.post("/update/apply", status_code=202)
def post_update_apply(body: UpdateBody, core: CoreDep, me: SessionDep) -> ApplyAskedOut:
    """ "Cập nhật ngay" (round 13 U4, U5): owner only, CSRF, audited. No TOTP code since Trung
    asked on 28/11/2026; the host's apply step checks everything again on its own (ADR 0013
    §9). "Quay lại bản trước" keeps its code: it can bring back older data."""
    _owner(me)
    core.updates.check_update(body.tag, body.commit)
    ident = core.updates.request_update(me.username, body.tag, body.commit)
    core.audit.record(
        "system.update",
        "success",
        actor=me.username,
        target=ident,
        details={"action": "update", "tag": body.tag, "from": __version__},
    )
    return ApplyAskedOut(id=ident)


@router.post("/update/rollback", status_code=202)
def post_update_rollback(
    body: RollbackBody, request: Request, core: CoreDep, me: SessionDep
) -> ApplyAskedOut:
    """ "Quay lại bản trước" within 7 days of an update (round 13 U9): owner and TOTP."""
    _owner(me)
    core.updates.check_rollback(body.update_id)
    confirm_with_totp(core, request, me.user_id, body.code)
    ident = core.updates.request_rollback(me.username, body.update_id)
    core.audit.record(
        "system.update",
        "success",
        actor=me.username,
        target=ident,
        details={"action": "rollback", "update_id": body.update_id, "from": __version__},
    )
    return ApplyAskedOut(id=ident)
