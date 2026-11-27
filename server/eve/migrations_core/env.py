# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Alembic environment of the core database (accounts, sessions, audit, Brain list).

Each Brain's own database uses the tree in ``eve/migrations`` (ADR 0012).
"""

from __future__ import annotations

from typing import Any

from alembic import context
from sqlalchemy import Connection

from eve.brains.layout import CORE_TABLES
from eve.core.config import get_settings
from eve.core.db import create_db_engine
from eve.core.migrate import on_version_apply
from eve.models import metadata

config = context.config


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    return url or get_settings().resolved_database_url


def _core_only(obj: Any, name: str | None, type_: str, *_: Any) -> bool:
    if type_ == "table":
        return name in CORE_TABLES
    table = getattr(obj, "table", None)
    return table is None or table.name in CORE_TABLES


def _configure(connection: Connection | None = None, url: str | None = None) -> None:
    context.configure(
        connection=connection,
        url=url,
        target_metadata=metadata,
        include_object=_core_only,
        render_as_batch=True,  # SQLite needs batch mode for ALTER TABLE
        compare_type=True,
        on_version_apply=on_version_apply(config),  # foreign key check after each revision
    )


def run_offline() -> None:
    """Emit SQL to stdout without a database connection."""
    _configure(url=_url())
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    """Run migrations against the configured database."""
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_db_engine(_url())
    with engine.connect() as conn:
        _configure(connection=conn)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
