# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Run Alembic migrations programmatically (``eve db upgrade``).

There are two trees (ADR 0012): ``core`` for the shared database (accounts, sessions, audit,
Brain list) and ``brain`` for each Brain's own database.

SQLite rebuilds a table to change a constraint (Alembic "batch" mode): it creates a copy, drops
the old table and renames the copy. With foreign keys on, that DROP first deletes every row and
runs ``ON DELETE CASCADE`` on the child tables, so a rebuild of ``conversations`` empties
``chat_messages`` (migrations 0007 and 0008 did, and so would every downgrade that rebuilds
``users``). Migrations therefore run on a connection with foreign keys off.

After each revision, before its transaction commits, ``PRAGMA foreign_key_check`` may not find
a dangling row that was not there before the command started. If it does, the command fails and
that revision's version stamp and row changes are rolled back, so the next ``eve db upgrade``
(on every server start) runs it again and fails again: the server does not quietly start on a
damaged database. Dangling rows are counted per (table, parent table), not per row, because a
rebuilt table may number its rows anew.

SQLite through pysqlite does not make all DDL transactional (a statement before the first row
change in a revision commits at once), so a failed upgrade is not rolled back for certain: the
update procedure takes a backup first (docs/ops/van-hanh.md section 5).
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, create_engine
from sqlalchemy.engine import make_url

from eve.core.db import create_db_engine
from eve.core.errors import EveError

Tree = Literal["core", "brain"]

_PACKAGE = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = _PACKAGE / "migrations"
CORE_MIGRATIONS_DIR = _PACKAGE / "migrations_core"
_CHECK = "after_each_migration"

logger = logging.getLogger(__name__)


class MigrationError(EveError):
    """A migration left dangling foreign keys; that revision is not marked as applied."""

    status_code = 500
    code = "migration_error"


def alembic_config(url: str, tree: Tree = "brain") -> Config:
    """Alembic config pointing at the packaged migrations of ``tree`` and the given database."""
    config = Config()
    location = CORE_MIGRATIONS_DIR if tree == "core" else MIGRATIONS_DIR
    config.set_main_option("script_location", str(location))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def dangling_foreign_keys(connection: Connection) -> Counter[tuple[str, str]]:
    """Rows whose foreign key points at nothing, counted per (table, parent table)."""
    rows = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    return Counter((str(row[0]), str(row[2])) for row in rows)


def _run(url: str, tree: Tree, action: Callable[[Config], None]) -> None:
    config = alembic_config(url, tree)
    if make_url(url).get_backend_name() != "sqlite":
        action(config)
        return
    engine = create_db_engine(url)
    try:
        with engine.connect() as connection:
            # Must run before any transaction starts, or SQLite ignores it.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            before = dangling_foreign_keys(connection)
            connection.commit()
            if before:
                logger.warning(
                    "rows with dangling foreign keys before migrating: %s",
                    ", ".join(f"{t} -> {p}: {n}" for (t, p), n in sorted(before.items())),
                )

            def check(conn: Connection) -> None:
                # Called by env.py after each revision, before its transaction commits.
                new = dangling_foreign_keys(conn) - before
                if new:
                    tables = sorted({table for table, _ in new})
                    raise MigrationError(
                        f"foreign key check failed after migration: {', '.join(tables)}"
                    )

            config.attributes["connection"] = connection
            config.attributes[_CHECK] = check
            action(config)
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    finally:
        engine.dispose()


def on_version_apply(config: Config) -> Callable[..., None]:
    """The ``on_version_apply`` callback both env.py files pass to Alembic.

    Alembic runs it after each revision and its version stamp, before that revision's
    transaction commits: raising rolls back the stamp, so the revision is not marked as applied.
    """
    check = config.attributes.get(_CHECK)

    def after_step(*, ctx: MigrationContext, **_: Any) -> None:
        if check is not None and ctx.connection is not None:
            check(ctx.connection)

    return after_step


def upgrade(url: str, revision: str = "head", *, tree: Tree = "brain") -> None:
    """Upgrade the schema to ``revision``."""
    _run(url, tree, lambda config: command.upgrade(config, revision))


def downgrade(url: str, revision: str, *, tree: Tree = "brain") -> None:
    """Downgrade the schema to ``revision`` (rollback path, ISO 27001 A.8.32)."""
    _run(url, tree, lambda config: command.downgrade(config, revision))


def current(url: str) -> str | None:
    """Revision the database is at now, or ``None`` before the first upgrade.

    Used before an update to note the rollback target (docs/ops/van-hanh.md section 5).
    """
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()
