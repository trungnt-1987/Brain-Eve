# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/projects``: projects, instructions, memory and knowledge documents (EVE-095).

Every route needs the owner's session (and CSRF token for changes). Uploads are sent as the
raw request body (``application/octet-stream``) with the file name in the query, so no
multipart parser is involved; the body is streamed to disk and cut off at the size limit.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import tempfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError
from eve.projects import gdoc
from eve.projects.extract import FILE_TYPES
from eve.projects.service import (
    COLORS,
    ICONS,
    SOURCE_ACCESS,
    SOURCE_KINDS,
    TOOL_MODES,
    TRASH_DAYS,
    DocumentView,
    InvalidDocumentError,
    MemoryView,
    ProjectView,
)
from eve.security.web import client_ip

router = APIRouter(prefix="/api/projects", tags=["projects"])

#: At most this many uploads are parsed at the same time (each in its own process).
_PARSING = asyncio.Semaphore(2)
#: At most this many uploads are written to disk at the same time; others get 429.
_UPLOADS = asyncio.Semaphore(4)


class TooManyUploadsError(EveError):
    """Too many uploads at once."""

    status_code = 429
    code = "rate_limited"


class PayloadTooLargeError(EveError):
    """The upload is bigger than ``project_max_file_mb``."""

    status_code = 413
    code = "too_large"


class ProjectOut(BaseModel):
    """A project."""

    id: str
    name: str
    description: str
    icon: str
    color: str
    folder: str
    pinned: bool
    archived: bool
    deleted_at: datetime | None
    purge_at: datetime | None
    provider: str | None
    model: str | None
    tool_mode: str | None
    effort: str | None = None
    memory_only: bool
    source_kind: str
    source_access: str
    source_remote: str | None
    chats: int
    documents: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, view: ProjectView) -> ProjectOut:
        """Build from a service view."""
        return cls(**asdict(view))


class ProjectCreate(BaseModel):
    """New project."""

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    icon: str = Field(default="folder", max_length=32)
    color: str = Field(default="blue", max_length=16)


class ProjectPatch(BaseModel):
    """Change a project. Omitted fields stay; ``provider: null`` returns to the default."""

    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=32)
    color: str | None = Field(default=None, max_length=16)
    pinned: bool | None = None
    archived: bool | None = None
    provider: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=128)
    tool_mode: str | None = Field(default=None, max_length=16)
    #: Effort of the project's own card; ``null`` runs the card's own (EVE-100).
    effort: str | None = Field(default=None, max_length=8)
    memory_only: bool | None = None
    source_kind: str | None = Field(default=None, max_length=16)
    source_access: str | None = Field(default=None, max_length=16)
    source_remote: str | None = Field(default=None, max_length=400)


class TrashIn(BaseModel):
    """Deleting a project needs a fresh TOTP code (round 5, Y1)."""

    code: str = Field(min_length=1, max_length=256)
    #: An assistant (``agent:<slug>``) whose chats leave the project before it goes to the
    #: trash, in the same transaction, only once the code is right (#15, QA W1).
    detach_persona: str | None = Field(default=None, pattern=r"^agent:[a-z0-9][a-z0-9-]{0,63}$")


class InstructionsIO(BaseModel):
    """The instructions note. Send back ``content_hash`` from the last read."""

    body: str = Field(max_length=20_000)
    content_hash: str = Field(default="", pattern=r"^[0-9a-f]{64}$|^$")


class MemoryIn(BaseModel):
    """A memory the owner writes."""

    text: str = Field(min_length=1, max_length=2000)


class MemoryEdit(MemoryIn):
    """Edit; ``content_hash`` must match the stored note."""

    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class MemoryOut(BaseModel):
    """One project memory."""

    id: str
    text: str
    source: str
    conversation_id: str | None
    created_at: str
    content_hash: str

    @classmethod
    def of(cls, view: MemoryView) -> MemoryOut:
        """Build from a service view."""
        return cls(**asdict(view))


class DocumentOut(BaseModel):
    """A knowledge document."""

    id: str
    kind: str
    name: str
    note_path: str | None
    file_type: str
    size_bytes: int
    summary: str
    chars: int
    status: str
    created_at: datetime

    @classmethod
    def of(cls, view: DocumentView) -> DocumentOut:
        """Build from a service view."""
        return cls(**asdict(view))


class GoogleLink(BaseModel):
    """A Google Docs or Sheets link pasted as a project document (B9)."""

    url: str = Field(min_length=1, max_length=600)


class NoteLink(BaseModel):
    """Link a Second Brain note (W4: always the latest version)."""

    path: str = Field(min_length=1, max_length=400)


class DocumentPatch(BaseModel):
    """Rewrite the short description."""

    summary: str = Field(max_length=500)


class ProjectsMeta(BaseModel):
    """Choices the web app offers."""

    icons: list[str]
    colors: list[str]
    tool_modes: list[str]
    source_kinds: list[str]
    source_access: list[str]
    drive_available: bool
    file_types: list[str]
    max_file_bytes: int
    trash_days: int


# ------------------------------------------------------------------------------------ routes


@router.get("/meta")
def meta(state: StateDep, _: SessionDep) -> ProjectsMeta:
    """Icons, colours, file types and limits."""
    return ProjectsMeta(
        icons=list(ICONS),
        colors=list(COLORS),
        tool_modes=list(TOOL_MODES),
        source_kinds=list(SOURCE_KINDS),
        source_access=list(SOURCE_ACCESS),
        drive_available=False,
        file_types=list(FILE_TYPES),
        max_file_bytes=state.projects.max_file_bytes,
        trash_days=TRASH_DAYS,
    )


class GraphLabelOut(BaseModel):
    id: str
    name: str
    color: str
    #: The project's own folder in the vault (instructions, memory).
    folder: str
    #: Notes linked to the project as knowledge.
    notes: list[str]


@router.get("/graph")
def graph_labels(state: StateDep, info: SessionDep) -> list[GraphLabelOut]:
    """Project labels over the Second Brain graph: click one to light up its notes."""
    return [GraphLabelOut(**x) for x in state.projects.graph_labels(info.user_id)]


@router.get("")
def list_projects(
    state: StateDep,
    info: SessionDep,
    view: Annotated[str, Query(pattern=r"^(active|archived|trash)$")] = "active",
) -> list[ProjectOut]:
    """Active projects (pinned first), archived ones, or the trash."""
    rows = state.projects.list_projects(
        info.user_id, archived=view == "archived", trash=view == "trash"
    )
    return [ProjectOut.of(r) for r in rows]


@router.post("", status_code=201)
def create_project(body: ProjectCreate, state: StateDep, info: SessionDep) -> ProjectOut:
    """Create a project."""
    view = state.projects.create(
        info.user_id,
        name=body.name,
        description=body.description,
        icon=body.icon,
        color=body.color,
        actor=info.username,
    )
    return ProjectOut.of(view)


@router.get("/{project_id}")
def get_project(project_id: str, state: StateDep, info: SessionDep) -> ProjectOut:
    """One project."""
    return ProjectOut.of(state.projects.get(info.user_id, project_id))


@router.patch("/{project_id}")
def patch_project(
    project_id: str, body: ProjectPatch, state: StateDep, info: SessionDep
) -> ProjectOut:
    """Rename, restyle, pin, archive, or change provider, tool mode, memory switch, source."""
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    view = state.projects.update(info.user_id, project_id, changes, actor=info.username)
    return ProjectOut.of(view)


@router.post("/{project_id}/trash")
def trash_project(
    project_id: str, body: TrashIn, request: Request, state: StateDep, info: SessionDep
) -> ProjectOut:
    """Move to the trash for 30 days after re-checking the owner's TOTP code."""
    state.projects.get(info.user_id, project_id)  # 404 before spending a code
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    state.auth.confirm_totp(info.user_id, body.code, ip=ip)
    view = state.projects.trash(
        info.user_id, project_id, actor=info.username, detach_persona=body.detach_persona
    )
    return ProjectOut.of(view)


@router.post("/{project_id}/restore")
def restore_project(project_id: str, state: StateDep, info: SessionDep) -> ProjectOut:
    """Take a project out of the trash."""
    return ProjectOut.of(state.projects.restore(info.user_id, project_id, actor=info.username))


# -- instructions ----------------------------------------------------------------------------


@router.get("/{project_id}/instructions")
def get_instructions(project_id: str, state: StateDep, info: SessionDep) -> InstructionsIO:
    """The project's instructions (empty if none yet)."""
    found = state.projects.instructions(info.user_id, project_id)
    return InstructionsIO(body=found.body, content_hash=found.content_hash)


@router.put("/{project_id}/instructions")
def put_instructions(
    project_id: str, body: InstructionsIO, state: StateDep, info: SessionDep
) -> InstructionsIO:
    """Replace the instructions (409 if they changed since ``content_hash`` was read)."""
    saved = state.projects.save_instructions(
        info.user_id, project_id, body.body, body.content_hash, actor=info.username
    )
    return InstructionsIO(body=saved.body, content_hash=saved.content_hash)


# -- memory ----------------------------------------------------------------------------------


@router.get("/{project_id}/memories")
def list_memories(project_id: str, state: StateDep, info: SessionDep) -> list[MemoryOut]:
    """Project memory, newest first."""
    return [MemoryOut.of(m) for m in state.projects.memories(info.user_id, project_id)]


@router.post("/{project_id}/memories", status_code=201)
def add_memory(project_id: str, body: MemoryIn, state: StateDep, info: SessionDep) -> MemoryOut:
    """Add a memory by hand."""
    return MemoryOut.of(
        state.projects.add_memory(info.user_id, project_id, body.text, actor=info.username)
    )


@router.put("/{project_id}/memories/{memory_id}")
def edit_memory(
    project_id: str, memory_id: str, body: MemoryEdit, state: StateDep, info: SessionDep
) -> MemoryOut:
    """Correct a memory."""
    view = state.projects.edit_memory(
        info.user_id, project_id, memory_id, body.text, body.content_hash, actor=info.username
    )
    return MemoryOut.of(view)


@router.delete("/{project_id}/memories/{memory_id}", status_code=204)
def delete_memory(project_id: str, memory_id: str, state: StateDep, info: SessionDep) -> Response:
    """Delete a memory (also "Hoàn tác" under an answer)."""
    state.projects.delete_memory(info.user_id, project_id, memory_id, actor=info.username)
    return Response(status_code=204)


# -- documents -------------------------------------------------------------------------------


@router.get("/{project_id}/documents")
def list_documents(project_id: str, state: StateDep, info: SessionDep) -> list[DocumentOut]:
    """Knowledge documents, newest first."""
    return [DocumentOut.of(d) for d in state.projects.documents(info.user_id, project_id)]


@router.post("/{project_id}/documents", status_code=201)
async def upload_document(
    project_id: str,
    request: Request,
    state: StateDep,
    info: SessionDep,
    name: Annotated[str, Query(min_length=1, max_length=255)],
) -> DocumentOut:
    """Add a file: the raw body is the file, ``name`` its file name."""
    service = state.projects
    limit = service.max_file_bytes
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise PayloadTooLargeError("file is too large", limit=limit)
    # Type, project and document limit are checked before a byte is written (no wasted disk).
    files = await asyncio.to_thread(service.upload_dir, info.user_id, project_id, name)
    if _UPLOADS.locked():
        raise TooManyUploadsError("too many uploads at once; try again shortly")
    async with _UPLOADS:
        return await _store_upload(request, state, info, project_id, name, files, limit)


async def _store_upload(
    request: Request,
    state: StateDep,
    info: SessionDep,
    project_id: str,
    name: str,
    files: Path,
    limit: int,
) -> DocumentOut:
    service = state.projects
    fd, tmp = tempfile.mkstemp(dir=files, prefix=".upload-", suffix=".part")
    path = Path(tmp)
    try:
        size = 0
        with os.fdopen(fd, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise PayloadTooLargeError("file is too large", limit=limit)
                out.write(chunk)
        async with _PARSING:
            view = await asyncio.to_thread(
                service.add_file, info.user_id, project_id, name, path, actor=info.username
            )
    finally:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
    return DocumentOut.of(view)


@router.post("/{project_id}/documents/google", status_code=201)
async def add_google_document(
    project_id: str, body: GoogleLink, state: StateDep, info: SessionDep
) -> DocumentOut:
    """Add a Google Docs or Sheets document by its link (shared as \"Anyone with the link\").
    Only the document id is used: Eve asks Google's export address itself."""
    service = state.projects
    try:
        doc = gdoc.parse(body.url)
    except gdoc.GoogleLinkError as exc:
        raise InvalidDocumentError("link refused", reason=exc.reason) from exc
    files = await asyncio.to_thread(service.upload_dir, info.user_id, project_id, doc.fallback_name)
    if _UPLOADS.locked():
        raise TooManyUploadsError("too many uploads at once; try again shortly")
    async with _UPLOADS:
        try:
            name, data = await gdoc.download(doc, service.max_file_bytes)
        except gdoc.GoogleLinkError as exc:
            raise InvalidDocumentError("link refused", reason=exc.reason) from exc
        fd, tmp = tempfile.mkstemp(dir=files, prefix=".upload-", suffix=".part")
        path = Path(tmp)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
            async with _PARSING:
                view = await asyncio.to_thread(
                    service.add_file, info.user_id, project_id, name, path, actor=info.username
                )
        finally:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
    return DocumentOut.of(view)


@router.post("/{project_id}/documents/notes", status_code=201)
def link_note(project_id: str, body: NoteLink, state: StateDep, info: SessionDep) -> DocumentOut:
    """Add a Second Brain note."""
    return DocumentOut.of(
        state.projects.link_note(info.user_id, project_id, body.path, actor=info.username)
    )


@router.patch("/{project_id}/documents/{document_id}")
def patch_document(
    project_id: str, document_id: str, body: DocumentPatch, state: StateDep, info: SessionDep
) -> DocumentOut:
    """Rewrite a document's short description."""
    view = state.projects.update_document(
        info.user_id, project_id, document_id, body.summary, actor=info.username
    )
    return DocumentOut.of(view)


@router.delete("/{project_id}/documents/{document_id}", status_code=204)
def delete_document(
    project_id: str, document_id: str, state: StateDep, info: SessionDep
) -> Response:
    """Remove a document and its stored file."""
    state.projects.delete_document(info.user_id, project_id, document_id, actor=info.username)
    return Response(status_code=204)
