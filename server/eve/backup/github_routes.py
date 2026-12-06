# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/backup/github``: two-way sync of every Brain with a private GitHub repository (2E).

Server-wide like the rest of the Backup screen, owner session only. The token is write-only:
no answer ever carries it, only ``token_set``.

* ``GET``: settings, last round, Brains and their folders.
* ``PUT`` ``{repo_url?, token?, branch?, enabled?, interval_hours?, sync_images?, totp?}``: a
  new repository, branch or token needs a TOTP code (bảng giữ/bỏ 2E, G1: whoever holds a stolen
  session must not be able to point every Brain's notes somewhere else).
* ``POST /test``: reach the repository with the token (``git ls-remote``), refuse a public one.
* ``POST /run``: one round now (409 while one runs).
* ``POST /disconnect`` ``{totp}``: forget the token and the repository; the repository itself
  is never touched.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_totp
from eve.auth.routes import SessionDep
from eve.auth.service import SessionInfo
from eve.backup.github_sync import check_branch, check_url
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
    totp: str | None = Field(default=None, max_length=8)


class TotpIn(BaseModel):
    totp: str | None = Field(default=None, max_length=8)


def _moves(core: CoreState, body: ConfigIn) -> bool:
    """The change points the sync somewhere else: another repository, branch or token.

    The new values are checked first, so a typo is answered before the TOTP code is spent."""
    sync = core.github_sync
    data = sync.config()
    moves = bool(body.token and body.token.strip())
    if body.repo_url is not None:
        url = check_url(body.repo_url, allow_file=sync.allow_file) if body.repo_url.strip() else ""
        moves = moves or url != data["repo_url"]
    if body.branch is not None:
        moves = moves or check_branch(body.branch) != data["branch"]
    return moves


@router.get("/api/backup/github")
def github_status(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return core.github_sync.status()


@router.put("/api/backup/github")
def github_configure(
    body: ConfigIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    if _moves(core, body):
        confirm_with_totp(core, request, info.user_id, body.totp)
    fields = body.model_dump(exclude={"totp"})
    return core.github_sync.configure(actor=info.username, **fields)


@router.post("/api/backup/github/test")
async def github_test(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return await core.github_sync.test()


@router.post("/api/backup/github/run")
async def github_run(core: CoreDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    await core.github_sync.run(actor=info.username)
    return core.github_sync.status()


@router.post("/api/backup/github/disconnect")
def github_disconnect(
    body: TotpIn, request: Request, core: CoreDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    confirm_with_totp(core, request, info.user_id, body.totp)
    return core.github_sync.disconnect(actor=info.username)
