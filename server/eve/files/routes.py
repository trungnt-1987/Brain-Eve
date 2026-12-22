# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/files``: the Tệp tin page (v0.0.3 C6). Owner session required for every route."""

from __future__ import annotations

import asyncio
import contextlib
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError
from eve.files.area import IMAGE_EXTS, Change, Entry, FileArea, FolderSize
from eve.security.web import client_ip
from eve.state import AppState

router = APIRouter(prefix="/api/files", tags=["files"])

PathQuery = Annotated[str, Query(max_length=600)]
_UPLOADS = asyncio.Semaphore(4)
_ZIPS = asyncio.Semaphore(2)
#: A picture opened on its own tab: no script, no plugin, no request of its own.
_SANDBOX = "default-src 'none'; style-src 'unsafe-inline'; sandbox"


class PayloadTooLargeError(EveError):
    """An upload is above the configured limit."""

    status_code = 413
    code = "payload_too_large"


class TooManyUploadsError(EveError):
    """Several uploads are already being received."""

    status_code = 429
    code = "too_many_uploads"


class EntryOut(BaseModel):
    """A folder or a file."""

    name: str
    path: str
    kind: str
    size: int | None = None
    modified_at: datetime | None = None
    match: str | None = None
    line: int | None = None
    snippet: str | None = None

    @classmethod
    def of(cls, entry: Entry) -> EntryOut:
        return cls(**entry.__dict__)


class Listing(BaseModel):
    """One folder: its path (``""`` = the Brain folder) and its entries."""

    path: str
    entries: list[EntryOut]
    upload_max_bytes: int


class TextOut(BaseModel):
    """A text file for the editor."""

    path: str
    text: str
    content_hash: str
    size: int
    modified_at: datetime


class TextIn(BaseModel):
    """Save a text file; ``base_hash`` from the last read, ``""`` for a file that must be new."""

    path: str = Field(min_length=1, max_length=600)
    text: str = Field(max_length=2 * 1024 * 1024)
    base_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$|^$")


class CreateIn(BaseModel):
    """ "+ Thư mục" / "+ Tệp"."""

    folder: str = Field(default="", max_length=600)
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["dir", "file"]


class RenameIn(BaseModel):
    """New name, in the same folder."""

    path: str = Field(min_length=1, max_length=600)
    name: str = Field(min_length=1, max_length=120)


class PathIn(BaseModel):
    """One file or folder."""

    path: str = Field(min_length=1, max_length=600)


class ChangeOut(BaseModel):
    """Result of a change: ``commit`` is ``None`` when it is not in the vault history."""

    path: str
    commit: str | None

    @classmethod
    def of(cls, change: Change) -> ChangeOut:
        return cls(path=change.path, commit=change.commit)


class FolderSizeOut(BaseModel):
    """What "Tải thư mục" would pack."""

    files: int
    bytes: int
    too_large: bool
    ask_first: bool

    @classmethod
    def of(cls, size: FolderSize) -> FolderSizeOut:
        return cls(**size.__dict__)


def _area(state: AppState) -> FileArea:
    return FileArea(state.brain)


def _audit(
    state: AppState, request: Request, action: str, actor: str, target: str, **details: object
) -> None:
    state.audit.record(
        f"files.{action}",
        "success",
        actor=actor,
        target=target,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details=details,
    )


def _disposition(kind: str, name: str) -> str:
    """``inline``/``attachment`` with the real (Vietnamese) file name kept (RFC 6266)."""
    ascii_name = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


@router.get("/list")
def list_folder(state: StateDep, _: SessionDep, path: PathQuery = "") -> Listing:
    """One folder of the Brain."""
    area = _area(state)
    rel, _full = area.resolve(path)
    return Listing(
        path=rel,
        entries=[EntryOut.of(e) for e in area.list_dir(rel)],
        upload_max_bytes=state.settings.files_max_upload_mb * 1024 * 1024,
    )


@router.get("/search")
def search_files(
    state: StateDep,
    _: SessionDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    scope: Literal["name", "content"] = "name",
) -> list[EntryOut]:
    """Files of the whole Brain by name or by the text inside."""
    return [EntryOut.of(e) for e in _area(state).search(q, content=scope == "content")]


@router.get("/text")
def read_text(state: StateDep, _: SessionDep, path: PathQuery) -> TextOut:
    """A text file for the editor."""
    return TextOut(**_area(state).read_text(path).__dict__)


@router.put("/text")
def write_text(body: TextIn, request: Request, state: StateDep, info: SessionDep) -> ChangeOut:
    """Save a text file (one commit)."""
    change = _area(state).write_text(
        body.path, body.text, base_hash=body.base_hash, actor=info.username
    )
    _audit(state, request, "write", info.username, change.path, commit=change.commit)
    return ChangeOut.of(change)


@router.post("/create", status_code=201)
def create(body: CreateIn, request: Request, state: StateDep, info: SessionDep) -> ChangeOut:
    """A new empty folder or file."""
    change = _area(state).create(body.folder, body.name, kind=body.kind, actor=info.username)
    _audit(state, request, f"create_{body.kind}", info.username, change.path, commit=change.commit)
    return ChangeOut.of(change)


@router.post("/rename")
def rename(body: RenameIn, request: Request, state: StateDep, info: SessionDep) -> ChangeOut:
    """Rename a file or folder in place."""
    change = _area(state).rename(body.path, body.name, actor=info.username)
    _audit(state, request, "rename", info.username, body.path, to=change.path, commit=change.commit)
    return ChangeOut.of(change)


class DeleteCheck(BaseModel):
    """What a delete cannot give back: files that are not in the vault history."""

    unrecoverable: int


@router.get("/delete/check")
def delete_check(
    state: StateDep, _: SessionDep, path: Annotated[str, Query(min_length=1, max_length=600)]
) -> DeleteCheck:
    """Before "Xoá?": how many of the files would be gone for good (QA3-009)."""
    return DeleteCheck(unrecoverable=_area(state).unrecoverable(path))


@router.post("/delete")
def delete(body: PathIn, request: Request, state: StateDep, info: SessionDep) -> ChangeOut:
    """Delete a file or a folder with everything in it."""
    change = _area(state).delete(body.path, actor=info.username)
    _audit(state, request, "delete", info.username, change.path, commit=change.commit)
    return ChangeOut.of(change)


@router.post("/upload", status_code=201)
async def upload(
    request: Request,
    state: StateDep,
    info: SessionDep,
    name: Annotated[str, Query(min_length=1, max_length=255)],
    folder: PathQuery = "",
) -> ChangeOut:
    """Add one file to ``folder``: the raw body is the file. A taken name gets ``_1``."""
    limit = state.settings.files_max_upload_mb * 1024 * 1024
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise PayloadTooLargeError("file is too large", limit=limit)
    area = _area(state)
    _rel, target = await asyncio.to_thread(area.upload_target, folder, name)
    if _UPLOADS.locked():
        raise TooManyUploadsError("too many uploads at once; try again shortly")
    async with _UPLOADS:
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".upload-", suffix=".part")
        part = Path(tmp)
        try:
            size = 0
            with os.fdopen(fd, "wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise PayloadTooLargeError("file is too large", limit=limit)
                    out.write(chunk)
            change = await asyncio.to_thread(
                area.place_upload, part, folder, name, actor=info.username
            )
        finally:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
    _audit(state, request, "upload", info.username, change.path, bytes=size, commit=change.commit)
    return ChangeOut.of(change)


@router.get("/raw")
def raw(
    state: StateDep,
    _: SessionDep,
    path: PathQuery,
    download: bool = False,
) -> FileResponse:
    """One file. Pictures and PDFs open in the browser; everything else is downloaded.

    A picture is served sandboxed (an SVG cannot run script); HTML is never rendered here."""
    _rel, full = _area(state).file_path(path)
    ext = full.suffix.lower()
    inline = not download and (ext in IMAGE_EXTS or ext in {".svg", ".pdf"})
    headers = {
        "Content-Disposition": _disposition("inline" if inline else "attachment", full.name),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if ext != ".pdf" or not inline:
        headers["Content-Security-Policy"] = _SANDBOX
    media = None if inline else "application/octet-stream"
    return FileResponse(full, media_type=media, headers=headers)


@router.get("/zip/size")
def zip_size(state: StateDep, _: SessionDep, path: PathQuery = "") -> FolderSizeOut:
    """Count a folder before packing it ("Tải thư mục" asks above 200 MB)."""
    return FolderSizeOut.of(_area(state).measure(path))


@router.get("/zip")
async def zip_folder(
    request: Request, state: StateDep, info: SessionDep, path: PathQuery = ""
) -> FileResponse:
    """A folder packed as .zip (sub-folders and empty folders kept)."""
    if _ZIPS.locked():
        raise TooManyUploadsError("another folder is being packed; try again shortly")
    async with _ZIPS:
        name, tmp = await asyncio.to_thread(_area(state).zip_folder, path)
    _audit(state, request, "zip", info.username, path or "/", bytes=tmp.stat().st_size)
    return FileResponse(
        tmp,
        media_type="application/zip",
        headers={
            "Content-Disposition": _disposition("attachment", name),
            "X-Content-Type-Options": "nosniff",
        },
        background=BackgroundTask(tmp.unlink, missing_ok=True),
    )
