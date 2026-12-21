# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/store``: Eve Store (v0.1.24). Owner session required.

The page asks for the catalog, opens a pack (a preview that shows what would be written and
the digest of the pack), then installs it with that digest. Every change is one commit of the
Brain and one audit line.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.security.web import client_ip
from eve.state import AppState

router = APIRouter(prefix="/api/store", tags=["store"])

ItemPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")]


class InstallIn(BaseModel):
    """The digest the confirm screen showed."""

    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")


def _audit(state: AppState, request: Request, user: str, action: str, target: str) -> None:
    state.audit.record(
        action,
        "success",
        actor=user,
        target=target,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )


@router.get("")
async def catalog(state: StateDep, _: SessionDep, refresh: bool = False) -> dict[str, Any]:
    """The catalog with what this Brain has installed. ``refresh`` asks the repository again."""
    return await state.store.listing(refresh=refresh)


@router.get("/items/{item_id}")
async def preview(item_id: ItemPath, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """What a pack holds and what installing it would do. Nothing is written."""
    return await state.store.preview(item_id)


@router.post("/items/{item_id}/install", status_code=201)
async def install(
    item_id: ItemPath, body: InstallIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Install or update a pack (one commit)."""
    result = await state.store.install(item_id, body.sha256, actor=info.username)
    _audit(
        state,
        request,
        info.username,
        "store.update" if result["update"] else "store.install",
        f"{item_id}@{result['version']}",
    )
    return result


@router.delete("/items/{item_id}")
def remove(
    item_id: ItemPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Delete what the pack installed (each deletion is a commit that "Hoàn tác" restores)."""
    result = state.store.remove(item_id, actor=info.username)
    _audit(state, request, info.username, "store.remove", item_id)
    return result
