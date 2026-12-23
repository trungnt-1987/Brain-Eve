# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/brain`` endpoints: notes, search, graph and history. Owner session required."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.brain import tasks
from eve.brain.graph import build_graph
from eve.brain.notes import Note
from eve.brain.search import search
from eve.brain.store import BrainStore, InvalidPathError, normalize_path
from eve.security.web import client_ip
from eve.skills.store import shadows_system_skill
from eve.state import AppState, get_state

router = APIRouter(prefix="/api/brain", tags=["brain"])


def get_store(state: Annotated[AppState, Depends(get_state)]) -> BrainStore:
    """The vault of this Eve instance."""
    return state.brain


StoreDep = Annotated[BrainStore, Depends(get_store)]


class NoteSummary(BaseModel):
    """List entry."""

    path: str
    title: str
    folder: str
    tags: list[str]
    #: When the file last changed on disk; only the list fills it ("recent notes", M9 PR3).
    modified_at: datetime | None = None


class NoteOut(NoteSummary):
    """A full note."""

    frontmatter: dict[str, Any]
    body: str
    links: list[str]
    backlinks: list[str] = Field(default_factory=list)
    content_hash: str


class NoteIn(BaseModel):
    """Create or replace a note. Send ``base_hash`` from the last read to avoid overwriting."""

    body: str = Field(max_length=1_000_000)
    frontmatter: dict[str, Any] = Field(default_factory=dict)
    base_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$|^$")
    #: A save from the note editor: folded into the editing session's commit (round 9 N1).
    session: bool = False
    #: "Khôi phục bản này" in the history (round 9 N4): the commit the old text came from.
    restored_from: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,40}$")
    #: "Ghi chú mới": refuse (409) instead of replacing a note that already exists.
    create: bool = False


class SavedNote(BaseModel):
    """Result of a write."""

    note: NoteOut
    commit: str | None
    #: Folded into the editing session's commit (no new entry in the history).
    merged: bool = False


class CommitOut(BaseModel):
    """History entry."""

    sha: str
    date: str
    author: str
    message: str


class RevertIn(BaseModel):
    """Commit to undo."""

    sha: str = Field(pattern=r"^[0-9a-f]{7,40}$")


def _summary(note: Note) -> NoteSummary:
    return NoteSummary(path=note.path, title=note.title, folder=note.folder, tags=note.tags)


def _out(note: Note, backlinks: list[str] | None = None) -> NoteOut:
    return NoteOut(
        **_summary(note).model_dump(),
        frontmatter=note.frontmatter,
        body=note.body,
        links=note.links,
        backlinks=backlinks or [],
        content_hash=note.content_hash,
    )


@router.get("/notes")
def list_notes(
    store: StoreDep, _: SessionDep, folder: Annotated[str | None, Query(max_length=120)] = None
) -> list[NoteSummary]:
    """Every note, optionally in one top-level folder."""
    if folder is not None and (folder.startswith(".") or "/" in folder or ".." in folder):
        folder = None
    return [
        _summary(n).model_copy(update={"modified_at": store.modified_at(n.path)})
        for n in store.notes(folder)
    ]


@router.get("/notes/{path:path}")
def read_note(path: str, store: StoreDep, _: SessionDep) -> NoteOut:
    """One note with its backlinks."""
    note = store.read(path)
    graph = build_graph(store.notes())
    return _out(note, graph.backlinks(note.path))


@router.put("/notes/{path:path}")
def write_note(
    path: str, body: NoteIn, request: Request, store: StoreDep, state: StateDep, info: SessionDep
) -> SavedNote:
    """Create or replace a note; each save is a git commit."""
    if shadows_system_skill(store.root, normalize_path(path)):
        # No Brain skill over a system skill through the note API either (QA4-008, RSEC-N01).
        raise InvalidPathError("system skills cannot be replaced; make a copy under a new name")
    if body.restored_from:
        store.read_at(path, body.restored_from)  # 404 unless that version of the note exists
    result = store.write(
        path,
        body.body,
        body.frontmatter,
        actor=info.username,
        base_hash=body.base_hash or None,
        session=body.session and not body.restored_from,
        # Only the login session that started an editing commit may add to it.
        session_key=hashlib.sha256(info.session_id.encode()).hexdigest(),
        create_only=body.create,
        message=(
            f"eve: restore {normalize_path(path)} from {body.restored_from[:7]} ({info.username})"
            if body.restored_from
            else None
        ),
    )
    # Every write is audited, autosaves folded into the session's commit too (merged).
    state.audit.record(
        "brain.note.write",
        "success",
        actor=info.username,
        target=result.note.path,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details={"commit": result.commit, "session": body.session, "merged": result.merged},
    )
    return SavedNote(note=_out(result.note), commit=result.commit, merged=result.merged)


@router.delete("/notes/{path:path}")
def delete_note(
    path: str, request: Request, store: StoreDep, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Delete a note. The answer names the commit, so the page can offer "Hoàn tác" through
    ``POST /brain/revert`` (QA3-004)."""
    commit = store.delete(path, actor=info.username)
    state.audit.record(
        "brain.note.delete",
        "success",
        actor=info.username,
        target=path,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details={"commit": commit},
    )
    return {"commit": commit}


@router.get("/search")
def search_notes(
    store: StoreDep,
    _: SessionDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[dict[str, Any]]:
    """Ranked search, accent-insensitive."""
    return [hit.__dict__ for hit in search(store.notes(), q, limit)]


@router.get("/graph")
def graph(store: StoreDep, _: SessionDep) -> dict[str, Any]:
    """Nodes and wikilink edges for the graph page."""
    result = build_graph(store.notes())
    return {
        "nodes": [n.__dict__ for n in result.nodes],
        "edges": [e.__dict__ for e in result.edges],
    }


@router.get("/graph/timeline")
def graph_timeline(store: StoreDep, _: SessionDep) -> dict[str, int]:
    """When each note came into the vault, for the graph timelapse (unix seconds)."""
    return store.created_times()


@router.get("/history")
def history(
    store: StoreDep,
    _: SessionDep,
    path: Annotated[str | None, Query(max_length=400)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> list[CommitOut]:
    """Git history of the vault or of one note."""
    return [CommitOut(**c.__dict__) for c in store.history(path, limit)]


@router.get("/history/version")
def note_version(
    store: StoreDep,
    _: SessionDep,
    path: Annotated[str, Query(min_length=1, max_length=400)],
    sha: Annotated[str, Query(pattern=r"^[0-9a-f]{7,40}$")],
) -> NoteOut:
    """A note as it was in one commit of its history (to look at or restore it)."""
    return _out(store.read_at(path, sha))


@router.post("/revert")
def revert(
    body: RevertIn, request: Request, store: StoreDep, state: StateDep, info: SessionDep
) -> dict[str, str]:
    """Undo one commit (for example a memory Eve extracted by mistake)."""
    sha = store.revert(body.sha)
    state.audit.record(
        "brain.revert",
        "success",
        actor=info.username,
        target=body.sha,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details={"commit": sha},
    )
    return {"commit": sha}


# ------------------------------------------------------------------ Task and Dataview (C7)
class TaskCheckIn(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    line: int = Field(ge=1, le=1_000_000)
    checked: bool
    #: The task line as the page showed it; a moved line is found again by it.
    expect: str = Field(default="", max_length=4000)


class TaskAddIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    due: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    #: A note to add to; empty = "<dashboard folder>/Task Inbox.md".
    path: str = Field(default="", max_length=400)


def _norm(path: str) -> str:
    return normalize_path(path)  # relative, no hidden or ".." segment, .md only


@router.get("/mdindex")
def md_index(
    request: Request,
    store: StoreDep,
    _: SessionDep,
    path: Annotated[list[str] | None, Query(max_length=20)] = None,
) -> Response:
    """The notes index the ``dataview`` and ``tasks`` blocks query (frontmatter, tags, tasks).
    ``path`` narrows it to folders (repeatable). An unchanged index answers 304."""
    prefixes = [p.strip().replace("\\", "/").strip("/") for p in (path or []) if p.strip("/ ")]
    files, etag, capped = tasks.index_of(store.root).collect(prefixes)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return JSONResponse(
        {"files": files, "etag": etag, "capped": capped},
        headers={"ETag": etag, "Cache-Control": "private, no-cache"},
    )


@router.post("/tasks/check")
def check_task(
    body: TaskCheckIn, store: StoreDep, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Tick or untick one task line in its own note ("tick là lưu")."""
    today = datetime.now(state.jobs.tasks.tz).date()
    return tasks.check_task(
        store,
        _norm(body.path),
        body.line,
        body.checked,
        expect=body.expect,
        today=today,
        actor=info.username,
    )


@router.post("/tasks/add", status_code=201)
def add_task(body: TaskAddIn, store: StoreDep, info: SessionDep) -> dict[str, Any]:
    """ "+ Việc": a task at the end of the Task Inbox (or the note named)."""
    target = _norm(body.path) if body.path else ""
    return tasks.add_task(store, body.text, due=body.due, path=target, actor=info.username)
