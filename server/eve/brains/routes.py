# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/brains``: the Brain picker and its management (EVE-092, PR 2b-1).

Owner session required; changes need the CSRF token (``current_session``) and are audited by
the registry with the Brain's id and no label (round 7 B3). PR 2b-2 adds the trash (TOTP to
delete, round 8 X1-X5), .zip export and import (:mod:`eve.brains.transfer`) and opening a
server folder (:mod:`eve.brains.folders`).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_totp
from eve.auth.routes import SessionDep
from eve.brains import folders, sealed
from eve.brains.manager import BrainTies
from eve.brains.registry import LABEL_MAX, BrainInfo, BrainNotFoundError, DefaultBrainError
from eve.brains.transfer import (
    CHUNK,
    ExportJob,
    ImportJob,
    TransferNotFoundError,
    UploadTooLargeError,
)
from eve.state import CoreState, get_core

logger = logging.getLogger("eve.brains.routes")

router = APIRouter(prefix="/api/brains", tags=["brains"])

CoreDep = Annotated[CoreState, Depends(get_core)]
BrainId = Annotated[str, Path(pattern=r"^[a-z0-9]{8}$")]


class BrainOut(BaseModel):
    """One Brain as the picker shows it."""

    id: str
    label: str
    position: int
    is_default: bool
    paused: bool
    #: The notes live in a server folder opened with "Mở thư mục" (the path is not shown).
    external_folder: bool = False
    created_at: datetime

    @classmethod
    def of(cls, info: BrainInfo) -> BrainOut:
        return cls(
            id=info.id,
            label=info.label,
            position=info.position,
            is_default=info.is_default,
            paused=info.paused,
            external_folder=_external(info),
            created_at=info.created_at,
        )


def _external(info: BrainInfo) -> bool:
    return info.vault_dir is not None


class TrashedOut(BaseModel):
    """A Brain in the trash."""

    id: str
    label: str
    external_folder: bool
    trashed_at: datetime
    purge_at: datetime

    @classmethod
    def of(cls, info: BrainInfo) -> TrashedOut:
        trashed = info.trashed_at or datetime.now(UTC)
        return cls(
            id=info.id,
            label=info.label,
            external_folder=_external(info),
            trashed_at=trashed,
            purge_at=info.purge_at or trashed,
        )


class TrashList(BaseModel):
    brains: list[TrashedOut]
    days: int


class TiesOut(BaseModel):
    """What stops when the Brain goes to the trash."""

    reminders: int
    webhooks: int
    channels: list[str]
    mcp_servers: int
    plugins: int
    projects: int
    conversations: int
    learning: bool

    @classmethod
    def of(cls, ties: BrainTies) -> TiesOut:
        return cls(**ties.__dict__)


class TotpBody(BaseModel):
    code: str = Field(default="", max_length=256)


class BrainList(BaseModel):
    """Every open Brain, in the owner's order, and how many may exist."""

    brains: list[BrainOut]
    max_brains: int


class BrainCreate(BaseModel):
    label: str = Field(min_length=1, max_length=LABEL_MAX * 2)


class BrainPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=LABEL_MAX * 2)
    paused: bool | None = None


class BrainOrder(BaseModel):
    ids: list[Annotated[str, Field(pattern=r"^[a-z0-9]{8}$")]] = Field(max_length=100)


def _list(core: CoreState) -> BrainList:
    return BrainList(
        brains=[BrainOut.of(i) for i in core.brains.infos()],
        max_brains=core.settings.max_brains,
    )


@router.get("")
def list_brains(core: CoreDep, _: SessionDep) -> BrainList:
    """The picker's content."""
    return _list(core)


class UnreadOut(BaseModel):
    """Unread notices of one Brain, for the bell (M9 PR8, round 11 T5)."""

    id: str
    label: str
    unread: int


@router.get("/unread")
def unread_by_brain(core: CoreDep, _: SessionDep) -> list[UnreadOut]:
    """How many unread notices each open Brain holds, in the picker's order. The bell of one
    Brain lists the others with a number, so nothing waits unseen in a Brain not shown."""
    out: list[UnreadOut] = []
    for info in core.brains.infos():
        try:
            count = core.brains.get(info.id).jobs.inbox.unread_count()
        except BrainNotFoundError:
            continue  # closed or moved to the trash meanwhile
        except Exception:
            # One Brain that cannot answer must not hide the others from the bell.
            logger.warning("unread count unavailable", extra={"brain": info.id}, exc_info=True)
            continue
        out.append(UnreadOut(id=info.id, label=info.label, unread=count))
    return out


@router.post("", status_code=201)
async def create_brain(body: BrainCreate, core: CoreDep, session: SessionDep) -> BrainOut:
    """Make an empty Brain with its own folder, database and key."""
    return BrainOut.of(await core.brains.create(body.label, actor=session.username))


@router.patch("/{brain_id}")
async def update_brain(
    brain_id: BrainId, body: BrainPatch, core: CoreDep, session: SessionDep
) -> BrainOut:
    """Rename (the folder keeps its id) and/or pause or resume background work."""
    info = core.brains.info(brain_id)
    if body.label is not None:
        info = core.brains.rename(brain_id, body.label, actor=session.username)
    if body.paused is not None and body.paused != info.paused:
        info = await core.brains.set_paused(brain_id, body.paused, actor=session.username)
    return BrainOut.of(info)


@router.put("/order")
def reorder_brains(body: BrainOrder, core: CoreDep, session: SessionDep) -> BrainList:
    """Save the order of the picker."""
    core.brains.reorder(body.ids, actor=session.username)
    return _list(core)


@router.post("/{brain_id}/default")
def make_default(brain_id: BrainId, core: CoreDep, session: SessionDep) -> BrainOut:
    """Open this Brain first, at ``/`` and on paths without a Brain id."""
    return BrainOut.of(core.brains.set_default(brain_id, actor=session.username))


# ------------------------------------------------------------------------- trash (2b-2)
@router.get("/trash")
def list_trash(core: CoreDep, _: SessionDep) -> TrashList:
    """Brains in the trash and when each is deleted for good."""
    from eve.brains.registry import TRASH_DAYS

    return TrashList(brains=[TrashedOut.of(i) for i in core.registry.trashed()], days=TRASH_DAYS)


@router.get("/{brain_id}/ties")
def brain_ties(brain_id: BrainId, core: CoreDep, _: SessionDep) -> TiesOut:
    """What a delete would stop, shown in the delete box (round 8 X2)."""
    return TiesOut.of(core.brains.ties(brain_id))


@router.post("/{brain_id}/trash")
async def trash_brain(
    brain_id: BrainId, body: TotpBody, request: Request, core: CoreDep, session: SessionDep
) -> TrashedOut:
    """Move a Brain to the trash (30 days). Needs a fresh TOTP code (round 4)."""
    if core.brains.info(brain_id).is_default:  # before the code, so it is not spent
        raise DefaultBrainError("make another Brain the default before deleting this one")
    confirm_with_totp(core, request, session.user_id, body.code)
    return TrashedOut.of(await core.brains.trash(brain_id, actor=session.username))


@router.post("/trash/{brain_id}/restore")
async def restore_brain(brain_id: BrainId, core: CoreDep, session: SessionDep) -> BrainOut:
    """Bring a Brain back from the trash, paused (round 8 X3, X4). No TOTP: nothing is lost."""
    return BrainOut.of(await core.brains.restore(brain_id, actor=session.username))


@router.post("/trash/{brain_id}/purge", status_code=204)
async def purge_brain(brain_id: BrainId, core: CoreDep, session: SessionDep) -> None:
    """Delete a Brain in the trash for good now (round 8 X3). No code (M12, owner 03/12): it
    is already in the trash, which took a TOTP code."""
    core.registry.trashed_one(brain_id)
    await asyncio.to_thread(core.brains.purge, brain_id, actor=session.username)


# --------------------------------------------------------------- export and import (2b-2)
JobId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class ExportBody(BaseModel):
    """``knowledge`` needs nothing more; ``full`` needs a TOTP code and a password (Z2)."""

    kind: Literal["knowledge", "full"] = "knowledge"
    code: str = Field(default="", max_length=256)
    password: str = Field(default="", max_length=1024)


#: Names of files left out of an export that the page shows; the count is always whole.
LEFT_NAMES = 50


class ExportOut(BaseModel):
    id: str
    kind: str
    state: str
    name: str
    size: int
    error: str | None
    #: Files that stay behind (hidden, programs, unknown types), and the first of their names.
    left_out: int
    left_names: list[str]

    @classmethod
    def of(cls, job: ExportJob) -> ExportOut:
        return cls(
            id=job.id, kind=job.kind, state=job.state, name=job.name, size=job.size,
            error=job.error, left_out=len(job.left_out), left_names=job.left_out[:LEFT_NAMES],
        )  # fmt: skip


class UploadBody(BaseModel):
    size: int = Field(ge=1)
    name: str = Field(default="", max_length=255)


class FinishBody(BaseModel):
    label: str | None = Field(default=None, max_length=LABEL_MAX * 2)
    password: str = Field(default="", max_length=1024)


class DisabledItem(BaseModel):
    key: str
    label: str
    count: int
    screen: str
    path: str


class ImportOut(BaseModel):
    id: str
    state: str
    size: int
    received: int
    chunk: int
    kind: str | None
    brain_id: str | None
    label: str | None
    disabled: list[DisabledItem]
    skipped: int
    error: str | None
    #: Passwords that may still be tried on this sealed file before it must be sent again.
    tries_left: int

    @classmethod
    def of(cls, job: ImportJob) -> ImportOut:
        return cls(
            id=job.id, state=job.state, size=job.size, received=job.received, chunk=CHUNK,
            kind=job.kind, brain_id=job.brain_id, label=job.label,
            disabled=[DisabledItem(**d) for d in job.disabled], skipped=job.skipped,
            error=job.error, tries_left=job.tries_left,
        )  # fmt: skip


@router.post("/{brain_id}/export", status_code=202)
async def start_export(
    brain_id: BrainId, body: ExportBody, request: Request, core: CoreDep, session: SessionDep
) -> ExportOut:
    """Pack the Brain into one file in the background (round 7 B4, round 8 Z1-Z2)."""
    core.brains.info(brain_id)
    if body.kind == "full":
        # A password that would be refused must not use up a TOTP code first.
        sealed.check_password(body.password or "")
        confirm_with_totp(core, request, session.user_id, body.code)
    job = core.transfers.start_export(
        brain_id, body.kind, password=body.password or None, actor=session.username
    )
    return ExportOut.of(job)


@router.get("/exports/{job_id}")
def export_status(job_id: JobId, core: CoreDep, _: SessionDep) -> ExportOut:
    """Poll an export until ``state`` is ``ready`` (or ``failed``)."""
    return ExportOut.of(core.transfers.export_status(job_id))


@router.get("/exports/{job_id}/file", response_model=None)
def export_file(job_id: JobId, core: CoreDep, session: SessionDep) -> FileResponse:
    """Download a ready export. It is deleted 30 minutes after it was made."""
    job = core.transfers.export_file(job_id)
    if job.path is None:  # pragma: no cover - export_file checks it
        raise TransferNotFoundError("this export is gone; start it again")
    if core.transfers.first_fetch(job, session.session_id):
        core.audit.for_brain(job.brain_id).record(
            "brain.export_download",
            "success",
            actor=session.username,
            target=job.brain_id,
            details={"kind": job.kind},
        )
    kind = "application/zip" if job.kind == "knowledge" else "application/octet-stream"
    return FileResponse(job.path, media_type=kind, filename=job.name)


@router.post("/imports", status_code=201)
def start_import(body: UploadBody, core: CoreDep, session: SessionDep) -> ImportOut:
    """Open an upload of a Brain file; send it with ``PUT /imports/{id}?offset=`` pieces."""
    job = core.transfers.start_upload(body.size, body.name)
    core.audit.record("brain.import_upload", "success", actor=session.username, target=job.id)
    return ImportOut.of(job)


@router.put("/imports/{upload_id}")
async def put_piece(
    upload_id: JobId,
    request: Request,
    core: CoreDep,
    _: SessionDep,
    offset: Annotated[int, Query(ge=0)],
) -> ImportOut:
    """One piece of at most 32 MB, raw bytes in the body. 409 ``upload_offset`` carries
    ``received``: where to resume after a piece was lost."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > CHUNK:
        raise UploadTooLargeError("a piece is at most 32 MB", limit=CHUNK)
    await core.transfers.put_chunk(upload_id, offset, request.stream())
    return ImportOut.of(core.transfers.import_status(upload_id))


@router.post("/imports/{upload_id}/finish", status_code=202)
async def finish_import(
    upload_id: JobId, body: FinishBody, core: CoreDep, session: SessionDep
) -> ImportOut:
    """Every piece is in: check the file and build the new Brain in the background."""
    job = core.transfers.finish(
        upload_id,
        label=body.label,
        password=body.password or None,
        user_id=session.user_id,
        actor=session.username,
    )
    return ImportOut.of(job)


@router.get("/imports/{upload_id}")
def import_status(upload_id: JobId, core: CoreDep, _: SessionDep) -> ImportOut:
    """Poll an import until ``state`` is ``done`` (or ``failed``)."""
    return ImportOut.of(core.transfers.import_status(upload_id))


# ----------------------------------------------------------------- open a folder (2b-2)
class FolderEntryOut(BaseModel):
    name: str
    notes: int
    more: bool


class FolderListingOut(BaseModel):
    """Subfolders of an allowed folder. ``enabled`` is false when EVE_BRAIN_OPEN_ROOTS is
    empty; no server path is ever shown, only names relative to the allowed folder."""

    enabled: bool
    roots: list[str]
    root: int
    path: str
    folders: list[FolderEntryOut]
    notes: int
    more: bool = False


class OpenFolderBody(BaseModel):
    root: int = Field(ge=0, le=100)
    path: str = Field(min_length=1, max_length=400)
    label: str = Field(min_length=1, max_length=LABEL_MAX * 2)


@router.get("/folders")
def browse_folders(
    core: CoreDep,
    _: SessionDep,
    root: Annotated[int, Query(ge=0, le=100)] = 0,
    path: Annotated[str, Query(max_length=400)] = "",
) -> FolderListingOut:
    """The folder picker of "Mở thư mục" (round 8 M2)."""

    if not folders.roots(core.settings):
        return FolderListingOut(enabled=False, roots=[], root=0, path="", folders=[], notes=0)
    found = folders.browse(core.settings, root, path)
    return FolderListingOut(
        enabled=True,
        roots=found.roots,
        root=found.root,
        path=found.path,
        folders=[FolderEntryOut(**e.__dict__) for e in found.folders],
        notes=found.notes,
        more=found.more,
    )


@router.post("/folders/open", status_code=201)
async def open_folder(body: OpenFolderBody, core: CoreDep, session: SessionDep) -> BrainOut:
    """New Brain on an existing server folder, used in place (round 8 M1)."""
    try:
        info = await core.brains.open_folder(
            body.root, body.path, body.label, actor=session.username
        )
    except folders.FolderRefusedError:
        core.audit.record(
            "brain.open_folder", "denied", actor=session.username, target=body.path[:200]
        )
        raise
    return BrainOut.of(info)
