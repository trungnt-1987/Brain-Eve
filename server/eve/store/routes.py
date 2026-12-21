# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/store``: Eve Store (v0.1.24). Owner session required.

The page asks for the catalog, opens a pack (a preview that shows what would be written and
the digest of the pack), then installs it with that digest. Every change is one commit of the
Brain and one audit line.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.security.web import client_ip
from eve.state import AppState

router = APIRouter(prefix="/api/store", tags=["store"])

ItemPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")]


class InstallIn(BaseModel):
    """The digest the confirm screen showed."""

    sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")


def _audit(
    state: AppState,
    request: Request,
    user: str,
    action: str,
    target: str,
    *,
    failed: Exception | None = None,
) -> None:
    """One line of the security log; a failure also says why (SEC-02, v0.1.24)."""
    details = None
    if failed is not None:
        details = {
            "error": str(getattr(failed, "code", "") or type(failed).__name__)[:60],
            "reason": (str(failed) or type(failed).__name__)[:200],
        }
    state.audit.record(
        action,
        "failure" if failed is not None else "success",
        actor=user,
        target=target,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
        details=details,
    )


@router.get("")
async def catalog(state: StateDep, _: SessionDep, refresh: bool = False) -> dict[str, Any]:
    """The catalog with what this Brain has installed. ``refresh`` asks the repository again."""
    return await state.store.listing(refresh=refresh)


@router.get("/items/{item_id}")
async def preview(item_id: ItemPath, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """What a pack holds and what installing it would do. Nothing is written."""
    return await state.store.preview(item_id)


@router.get("/items/{item_id}/content")
async def content(
    item_id: ItemPath,
    state: StateDep,
    _: SessionDep,
    path: Annotated[str, Query(min_length=4, max_length=300)],
) -> dict[str, Any]:
    """The text of one file of a pack, for "Xem nội dung" on the confirm screen (SEC-01)."""
    return await state.store.content(item_id, path)


@router.post("/items/{item_id}/install", status_code=201)
async def install(
    item_id: ItemPath, body: InstallIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Install or update a pack (one commit). A refused or failed install is logged too
    (a digest that differs, a damaged pack, an unreachable catalog: SEC-02)."""
    try:
        result = await state.store.install(item_id, body.sha256, actor=info.username)
    except Exception as exc:
        _audit(state, request, info.username, "store.install", item_id, failed=exc)
        raise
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
    try:
        result = state.store.remove(item_id, actor=info.username)
    except Exception as exc:
        _audit(state, request, info.username, "store.remove", item_id, failed=exc)
        raise
    _audit(state, request, info.username, "store.remove", item_id)
    return result
