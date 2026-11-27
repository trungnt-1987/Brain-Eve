# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/brains``: the Brain picker and its management (EVE-092, PR 2b-1).

Owner session required; changes need the CSRF token (``current_session``) and are audited by
the registry with the Brain's id and no label (round 7 B3). Deleting, exporting, importing and
opening an existing folder arrive in PR 2b-2.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep
from eve.brains.registry import LABEL_MAX, BrainInfo
from eve.state import CoreState, get_core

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
    created_at: datetime

    @classmethod
    def of(cls, info: BrainInfo) -> BrainOut:
        return cls(
            id=info.id,
            label=info.label,
            position=info.position,
            is_default=info.is_default,
            paused=info.paused,
            created_at=info.created_at,
        )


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
