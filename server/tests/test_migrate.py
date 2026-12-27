# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Migrations keep the data: no table rebuild may cascade-delete chat messages."""

from __future__ import annotations

import logging
import shutil
import sqlite3
from pathlib import Path

import pytest

from eve.core import migrate

NOW = "2026-11-26 10:00:00"


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _seed(path: Path, *, orphan: bool = False) -> None:
    """One user, one project and two chats with two messages each (three chats if ``orphan``,
    the third pointing at a project that does not exist)."""
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute(
        "insert into users (id, username, password_hash, role, is_active, failed_logins,"
        " lockouts, created_at, updated_at) values (1, 'trung', 'x', 'owner', 1, 0, 0, ?, ?)",
        (NOW, NOW),
    )
    con.execute(
        "insert into projects (id, user_id, name, description, icon, color, folder, source_kind,"
        " source_access, created_at, updated_at)"
        " values ('p1', 1, 'P', '', 'folder', '#000000', 'p', 'none', 'read', ?, ?)",
        (NOW, NOW),
    )
    chats = [("c1", "p1"), ("c2", None)] + ([("c3", "gone")] if orphan else [])
    for chat_id, project_id in chats:
        con.execute(
            "insert into conversations (id, user_id, title, engine, created_at, updated_at,"
            " project_id) values (?, 1, 't', 'eve', ?, ?, ?)",
            (chat_id, NOW, NOW, project_id),
        )
        for role in ("user", "assistant"):
            con.execute(
                "insert into chat_messages (conversation_id, role, content, input_tokens,"
                " output_tokens, tokens_estimated, status, created_at)"
                " values (?, ?, 'hi', 0, 0, 0, 'done', ?)",
                (chat_id, role, NOW),
            )
    con.commit()
    con.close()


def _count(path: Path, table: str) -> int:
    con = sqlite3.connect(path)
    try:
        return int(con.execute(f"select count(*) from {table}").fetchone()[0])  # noqa: S608
    finally:
        con.close()


def _tables(path: Path) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {row[0] for row in con.execute("select name from sqlite_master where type='table'")}
    finally:
        con.close()


@pytest.fixture
def at_0010(tmp_path: Path) -> Path:
    path = tmp_path / "eve.db"
    migrate.upgrade(_url(path), "0010_ui_layout")
    return path


def test_upgrade_puts_full_access_projects_back(at_0010: Path) -> None:
    """ "full" meant "ask each time" before v0.1.2: it is not turned into "never ask" unasked."""
    _seed(at_0010)
    url = _url(at_0010)
    migrate.upgrade(url, "0038_channel_agent")
    con = sqlite3.connect(at_0010)
    con.execute("UPDATE projects SET tool_mode = 'full'")
    con.commit()
    con.close()
    migrate.upgrade(url)
    con = sqlite3.connect(at_0010)
    assert con.execute("SELECT tool_mode FROM projects").fetchall() == [(None,)]
    con.close()


def _old_goal(con: sqlite3.Connection, goal_id: int, message: int | None) -> None:
    """A goal as a version before v0.1.29 left it, with just enough in its columns."""
    row: dict[str, object] = {"id": goal_id, "source_message_id": message}
    for _, name, kind, required, default, _pk in con.execute("PRAGMA table_info(goals)"):
        if required and default is None and name not in row:
            row[name] = {"JSON": "[]", "DATETIME": NOW}.get(kind, 0 if "CHAR" not in kind else "x")
    marks = ", ".join("?" for _ in row)
    con.execute(f"INSERT INTO goals ({', '.join(row)}) VALUES ({marks})", tuple(row.values()))  # noqa: S608


def test_goals_from_before_take_the_project_of_their_message(at_0010: Path) -> None:
    """v0.1.29: only a goal formed from a message says which project it came from."""
    _seed(at_0010)
    url = _url(at_0010)
    migrate.upgrade(url, "0042_conversation_meta")
    con = sqlite3.connect(at_0010)
    first = {
        chat: con.execute(
            "SELECT min(id) FROM chat_messages WHERE conversation_id = ?", (chat,)
        ).fetchone()[0]
        for chat in ("c1", "c2")
    }
    for goal, message in ((1, first["c1"]), (2, first["c2"]), (3, None), (4, 9999)):
        _old_goal(con, goal, message)
    con.commit()
    con.close()
    migrate.upgrade(url, "0043_goal_project")
    con = sqlite3.connect(at_0010)
    rows = con.execute("SELECT id, project_id FROM goals ORDER BY id").fetchall()
    assert rows == [(1, "p1"), (2, None), (3, None), (4, None)]
    con.close()
    migrate.downgrade(url, "0042_conversation_meta")
    assert _count(at_0010, "goals") == 4


def test_chat_list_upgrade_and_downgrade_keep_messages(at_0010: Path) -> None:
    _seed(at_0010)
    url = _url(at_0010)
    migrate.upgrade(url, "0011_chat_list")
    assert migrate.current(url) == "0011_chat_list"
    assert _count(at_0010, "chat_messages") == 4
    con = sqlite3.connect(at_0010)
    assert con.execute("select pinned, archived, unread from conversations").fetchall() == [
        (0, 0, 0),
        (0, 0, 0),
    ]
    con.close()
    migrate.downgrade(url, "0010_ui_layout")
    assert _count(at_0010, "chat_messages") == 4


def test_rebuilding_users_does_not_cascade(at_0010: Path) -> None:
    # Downgrading 0010 and 0009 rebuilds ``users``; with foreign keys on, dropping the old table
    # would delete every chat, project and session through ON DELETE CASCADE.
    _seed(at_0010)
    url = _url(at_0010)
    migrate.downgrade(url, "0008_projects")
    assert (_count(at_0010, "conversations"), _count(at_0010, "chat_messages")) == (2, 4)
    assert _count(at_0010, "projects") == 1
    migrate.upgrade(url)
    assert (_count(at_0010, "conversations"), _count(at_0010, "chat_messages")) == (2, 4)


def test_leftover_copy_from_the_first_build_is_dropped(at_0010: Path) -> None:
    _seed(at_0010)
    con = sqlite3.connect(at_0010)
    con.execute("create table _alembic_tmp_conversations (id varchar(32) not null primary key)")
    con.commit()
    con.close()
    migrate.upgrade(_url(at_0010))
    assert "_alembic_tmp_conversations" not in _tables(at_0010)
    assert _count(at_0010, "chat_messages") == 4


def test_leftover_copy_without_the_table_is_left_alone(at_0010: Path) -> None:
    _seed(at_0010)
    con = sqlite3.connect(at_0010)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute("alter table conversations rename to _alembic_tmp_conversations")
    con.commit()
    con.close()
    with pytest.raises(RuntimeError, match="restore the backup"):
        migrate.upgrade(_url(at_0010))
    assert migrate.current(_url(at_0010)) == "0010_ui_layout"
    assert _count(at_0010, "_alembic_tmp_conversations") == 2


def test_dangling_rows_from_before_only_warn(
    at_0010: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _seed(at_0010, orphan=True)
    with caplog.at_level(logging.WARNING, logger="eve.core.migrate"):
        migrate.upgrade(_url(at_0010))
    assert migrate.current(_url(at_0010)) == "0046_documents_links"
    assert "conversations -> projects: 1" in caplog.text
    assert _count(at_0010, "chat_messages") == 6


BAD_REVISION = """
from alembic import op

revision = "0099_bad"
down_revision = "0046_documents_links"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "insert into chat_messages (conversation_id, role, content, input_tokens,"
        " output_tokens, tokens_estimated, status, created_at)"
        " values ('nope', 'user', 'x', 0, 0, 0, 'done', '2026-11-26 10:00:00')"
    )


def downgrade():
    pass
"""


def test_new_dangling_rows_fail_every_start(
    at_0010: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts = tmp_path / "migrations"
    shutil.copytree(migrate.MIGRATIONS_DIR, scripts, ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / "versions" / "0099_bad.py").write_text(BAD_REVISION, encoding="utf-8")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", scripts)
    url = _url(at_0010)
    for _ in range(2):  # the container restarts and upgrades again: it must fail each time
        with pytest.raises(migrate.MigrationError, match="chat_messages"):
            migrate.upgrade(url)
        assert migrate.current(url) == "0046_documents_links"
        assert _count(at_0010, "chat_messages") == 0


def test_split_core_keeps_chats_and_drops_the_core_tables(at_0010: Path) -> None:
    # 0012 rebuilds conversations and projects to drop their foreign key to users; foreign keys
    # are off, so dropping users cascades into nothing (ADR 0012).
    _seed(at_0010)
    url = _url(at_0010)
    migrate.upgrade(url)
    assert migrate.current(url) == "0046_documents_links"
    assert {"users", "auth_sessions", "audit_events", "push_subscriptions"}.isdisjoint(
        _tables(at_0010)
    )
    assert (_count(at_0010, "conversations"), _count(at_0010, "chat_messages")) == (2, 4)
    assert _count(at_0010, "projects") == 1
    con = sqlite3.connect(at_0010)
    hits = con.execute("select rowid from chat_messages_fts where chat_messages_fts match 'hi'")
    assert len(hits.fetchall()) == 4
    con.close()
    migrate.downgrade(url, "0011_chat_list")
    assert _count(at_0010, "users") == 0
    assert _count(at_0010, "chat_messages") == 4
