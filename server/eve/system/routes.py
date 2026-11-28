# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/system``: read-only facts about this server for the signed-in owner (round 12 S7).

Not under a Brain: the version, build and packages belong to the whole server. Nothing here
calls out to the Internet.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from eve import __version__
from eve.auth.routes import SessionDep
from eve.core.errors import PermissionDeniedError
from eve.state import CoreState, get_core
from eve.system import about

router = APIRouter(prefix="/api/system", tags=["system"])

CoreDep = Annotated[CoreState, Depends(get_core)]


class PackageOut(BaseModel):
    name: str
    version: str
    license: str | None


class BrainDbOut(BaseModel):
    id: str
    label: str
    revision: str | None


class AboutOut(BaseModel):
    """Version and build, the server's time zone and databases, and the Python packages."""

    version: str
    commit: str | None
    built_at: datetime | None
    python: str
    server_timezone: str
    core_revision: str | None
    brains: list[BrainDbOut]
    packages: list[PackageOut]


@router.get("/about")
def get_about(core: CoreDep, me: SessionDep, response: Response) -> AboutOut:
    """Cài đặt > Giới thiệu. Owner session only; the answer is not cached by the browser."""
    if me.role != "owner":
        raise PermissionDeniedError("only the owner can read the server details")
    response.headers["Cache-Control"] = "no-store"
    build = about.build_stamp()
    brains: list[BrainDbOut] = []
    for info in core.brains.infos():
        try:
            revision = about.revision(core.brains.get(info.id).db)
        except Exception:  # a Brain that cannot be read still shows, without its revision
            revision = None
        brains.append(BrainDbOut(id=info.id, label=info.label, revision=revision))
    return AboutOut(
        version=__version__,
        commit=build.commit,
        built_at=build.built_at,
        python=about.python_version(),
        server_timezone=core.settings.timezone,
        core_revision=about.revision(core.db),
        brains=brains,
        packages=[
            PackageOut(name=p.name, version=p.version, license=p.license) for p in about.packages()
        ],
    )
