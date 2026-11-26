# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/brain`` endpoints: notes, search, graph and history. Owner session required."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.brain.graph import build_graph
from eve.brain.notes import Note
from eve.brain.search import search
from eve.brain.store import BrainStore
from eve.security.web import client_ip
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


class SavedNote(BaseModel):
    """Result of a write."""

    note: NoteOut
    commit: str | None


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
    result = store.write(
        path, body.body, body.frontmatter, actor=info.username, base_hash=body.base_hash or None
    )
    state.audit.record(
        "brain.note.write",
        "success",
        actor=info.username,
        target=result.note.path,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details={"commit": result.commit},
    )
    return SavedNote(note=_out(result.note), commit=result.commit)


@router.delete("/notes/{path:path}", status_code=204)
def delete_note(
    path: str, request: Request, store: StoreDep, state: StateDep, info: SessionDep
) -> None:
    """Delete a note (recoverable from git history)."""
    commit = store.delete(path, actor=info.username)
    state.audit.record(
        "brain.note.delete",
        "success",
        actor=info.username,
        target=path,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details={"commit": commit},
    )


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


@router.get("/history")
def history(
    store: StoreDep,
    _: SessionDep,
    path: Annotated[str | None, Query(max_length=400)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> list[CommitOut]:
    """Git history of the vault or of one note."""
    return [CommitOut(**c.__dict__) for c in store.history(path, limit)]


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
