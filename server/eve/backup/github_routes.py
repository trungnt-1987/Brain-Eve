# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/backup/github``: two-way sync of every Brain with a private GitHub repository (2E).

Server-wide like the rest of the Backup screen, owner session only. The token is write-only:
no answer ever carries it, only ``token_set``.

* ``GET``: settings, last round, Brains and their folders.
* ``PUT`` ``{repo_url?, token?, branch?, enabled?, interval_hours?, sync_images?}``.
* ``POST /test``: reach the repository with the token (``git ls-remote``), refuse a public one.
* ``POST /run``: one round now (409 while one runs).
* ``DELETE``: forget the token and the repository; the repository itself is never touched.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep
from eve.auth.service import SessionInfo
from eve.core.errors import PermissionDeniedError
from eve.state import CoreState, get_core

router = APIRouter(tags=["backup"])

CoreDep = Annotated[CoreState, Depends(get_core)]


def _owner(info: SessionInfo) -> None:
    # The repository receives every Brain's notes.
    if info.role != "owner":
        raise PermissionDeniedError("only the owner can set up the GitHub sync")


class ConfigIn(BaseModel):
    repo_url: str | None = Field(default=None, max_length=300)
    token: str | None = Field(default=None, max_length=400)
    branch: str | None = Field(default=None, max_length=100)
    enabled: bool | None = None
    interval_hours: int | None = None
    sync_images: bool | None = None


@router.get("/api/backup/github")
def github_status(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return core.github_sync.status()


@router.put("/api/backup/github")
def github_configure(body: ConfigIn, core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return core.github_sync.configure(actor=info.username, **body.model_dump())


@router.post("/api/backup/github/test")
async def github_test(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return await core.github_sync.test()


@router.post("/api/backup/github/run")
async def github_run(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    await core.github_sync.run(actor=info.username)
    return core.github_sync.status()


@router.delete("/api/backup/github")
def github_disconnect(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return core.github_sync.disconnect(actor=info.username)
