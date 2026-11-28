# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What Cài đặt > Giới thiệu shows about this server (round 12 S7).

Everything is read locally: Eve does not ask the Internet whether a newer version exists.
The build stamp comes from files the server image writes when it is built (see
``server/Dockerfile``); a server run from a source checkout has none and says so.
"""

from __future__ import annotations

import functools
import importlib.metadata as metadata
import platform
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from alembic.runtime.migration import MigrationContext

from eve.core.db import Database

#: The distribution name in ``server/pyproject.toml``.
DIST_NAME = "brain-eve"
_COMMIT = re.compile(r"[0-9a-f]{7,40}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?=\s*(?:\[([^\]]*)\])?)")
_EXTRA = re.compile(r"""extra\s*==\s*["']([^"']+)["']""")


@dataclass(frozen=True)
class Build:
    commit: str | None
    built_at: datetime | None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()[:64]
    except OSError:
        return ""


def build_stamp(root: Path | None = None) -> Build:
    """The commit and build time written into the image, if any (``BUILD_COMMIT`` and
    ``BUILD_DATE`` next to the virtual environment)."""
    base = root if root is not None else Path(sys.prefix)
    commit = _read(base / "BUILD_COMMIT").lower()
    raw_date = _read(base / "BUILD_DATE")
    built_at: datetime | None = None
    if raw_date:
        try:
            built_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
        except ValueError:
            built_at = None
    return Build(commit if _COMMIT.fullmatch(commit) else None, built_at)


def revision(db: Database) -> str | None:
    """The Alembic revision a database is at, using the engine the server already has."""
    with db.engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    license: str | None


def _license(meta: metadata.PackageMetadata) -> str | None:
    expression = meta.get("License-Expression")
    if expression:
        return str(expression)[:80]
    text = meta.get("License")
    if text and "\n" not in str(text) and len(str(text)) <= 60:
        return str(text)
    classifiers = [
        c.rsplit("::", 1)[-1].strip()
        for c in (meta.get_all("Classifier") or [])
        if c.startswith("License ::")
    ]
    return ", ".join(classifiers)[:80] or None


@functools.cache
def packages() -> tuple[Package, ...]:
    """The server's runtime dependencies as installed, with their licenses, by name.

    Follows the requirements of Eve's own distribution and the extras it asks for (such as
    ``uvicorn[standard]``); Eve's own extras (dev tools) are left out, and a dependency that
    is not installed here (another platform's) is skipped.
    """
    try:
        roots = metadata.requires(DIST_NAME) or []
    except metadata.PackageNotFoundError:
        return ()
    seen: dict[str, Package] = {}
    followed: set[tuple[str, frozenset[str]]] = set()
    todo: list[tuple[str, frozenset[str]]] = [(r, frozenset()) for r in roots]
    while todo:
        requirement, parent_extras = todo.pop()
        marker = _EXTRA.search(requirement)
        if marker and marker.group(1) not in parent_extras:
            continue
        match = _NAME.match(requirement)
        if not match:
            continue
        key = match.group(0).lower().replace("_", "-").replace(".", "-")
        extras = frozenset(e.strip() for e in (match.group(1) or "").split(",") if e.strip())
        if (key, extras) in followed:
            continue
        followed.add((key, extras))
        try:
            dist = metadata.distribution(match.group(0))
        except metadata.PackageNotFoundError:
            continue
        seen[key] = Package(str(dist.metadata["Name"]), dist.version, _license(dist.metadata))
        todo.extend((r, extras) for r in dist.requires or [])
    return tuple(sorted(seen.values(), key=lambda p: p.name.lower()))


def python_version() -> str:
    return platform.python_version()
