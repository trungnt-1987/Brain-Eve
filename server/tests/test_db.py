# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError

from eve.core import migrate
from eve.core.config import Settings
from eve.core.db import Database, UTCDateTime, utcnow
from eve.security.models import AuditEvent
from eve.state import AppState


def test_upgrade_creates_tables(db: Database) -> None:
    tables = set(inspect(db.engine).get_table_names())
    assert {"users", "auth_sessions", "secrets", "audit_events", "alembic_version"} <= tables


def test_downgrade_and_upgrade_again(settings: Settings, db: Database) -> None:
    url = settings.resolved_database_url
    migrate.downgrade(url, "base", tree="core")
    assert "users" not in inspect(db.engine).get_table_names()
    migrate.upgrade(url, tree="core")
    assert {"users", "brains"} <= set(inspect(db.engine).get_table_names())


def test_brain_tree_downgrades_and_upgrades(state: AppState) -> None:
    url = state.paths.db_url
    state.db.dispose()
    migrate.downgrade(url, "base")
    assert "conversations" not in inspect(state.db.engine).get_table_names()
    migrate.upgrade(url)
    tables = set(inspect(state.db.engine).get_table_names())
    assert "conversations" in tables
    assert "users" not in tables  # core tables never come back into a Brain database


def test_sqlite_pragmas(db: Database) -> None:
    with db.engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def _add_then_fail(db: Database) -> None:
    with db.session() as session:
        session.add(AuditEvent(action="x", outcome="y"))
        raise RuntimeError


def test_session_rolls_back_on_error(db: Database) -> None:
    with pytest.raises(RuntimeError):
        _add_then_fail(db)
    with db.session() as session:
        assert session.query(AuditEvent).count() == 0


def test_datetimes_round_trip_as_utc(db: Database) -> None:
    local = datetime.now(timezone(timedelta(hours=7)))
    with db.session() as session:
        session.add(AuditEvent(action="x", outcome="y", ts=local))
    with db.session() as session:
        stored = session.query(AuditEvent).one().ts
    assert stored.tzinfo is UTC
    assert stored == local


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError, match="naive"):
        UTCDateTime().process_bind_param(datetime(2026, 1, 1), None)
    assert UTCDateTime().process_bind_param(None, None) is None
    assert UTCDateTime().process_result_value(None, None) is None
    assert utcnow().tzinfo is UTC


def test_memory_database() -> None:
    database = Database("sqlite:///:memory:")
    with database.engine.connect() as conn:
        assert conn.execute(text("select 1")).scalar() == 1
    database.dispose()


def test_sqlite_folder_is_private(tmp_path: Path) -> None:
    import os

    database = Database(f"sqlite:///{tmp_path / 'fresh' / 'eve.db'}")
    database.dispose()
    if os.name == "posix":
        assert oct((tmp_path / "fresh").stat().st_mode & 0o777) == "0o700"


def test_an_error_never_shows_the_values(tmp_path: Path) -> None:
    db = Database(f"sqlite:///{tmp_path / 'x.db'}")
    with pytest.raises(OperationalError) as failed, db.session() as session:
        session.execute(text("INSERT INTO nowhere VALUES (:said)"), {"said": "lời riêng"})
    assert "lời riêng" not in str(failed.value)
    db.dispose()
