# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Migration 0046: up, down and up again with a bot already there (v0.1.35)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from eve.core import migrate

NOW = "2026-11-26 10:00:00"
PREVIOUS = "0045_status_indexes"
LINK = (
    "insert into chatbot_links (bot_id, name, when_text, url, file_id, enabled, created_at) "
    "values (?, 'n', '', 'u', 'f1234567890', 1, ?)"
)


def tables(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}


def add_bot(con: sqlite3.Connection) -> None:
    """A bot with only the columns that must be filled."""
    values: dict[str, object] = {"id": "bot1"}
    for _cid, name, kind, notnull, default, _pk in con.execute("pragma table_info(chatbots)"):
        if name in values or not notnull or default is not None:
            continue
        text = kind.upper().startswith(("VARCHAR", "TEXT"))
        values[name] = NOW if name.endswith("_at") else ("x" if text else 0)
    marks = ",".join("?" * len(values))
    columns = ",".join(values)
    con.execute(
        f"insert into chatbots ({columns}) values ({marks})",  # noqa: S608
        list(values.values()),
    )


def test_up_down_up_with_data(tmp_path: Path) -> None:
    path = tmp_path / "eve.db"
    url = f"sqlite:///{path.as_posix()}"
    migrate.upgrade(url, PREVIOUS)
    con = sqlite3.connect(path)
    add_bot(con)
    con.commit()
    con.close()

    migrate.upgrade(url)
    con = sqlite3.connect(path)
    assert con.execute("select send_links from chatbots where id='bot1'").fetchone() == (0,)
    con.execute(LINK, ("bot1", NOW))
    con.execute(
        "insert into chatbot_link_sends (bot_id, account_id, chat_id, link_id, at) "
        "values ('bot1', 'a', 'c', 1, ?)",
        (NOW,),
    )
    con.commit()
    con.close()

    migrate.downgrade(url, PREVIOUS)
    con = sqlite3.connect(path)
    assert con.execute("select count(*) from chatbots").fetchone() == (1,)
    gone = {"chatbot_links", "google_docs_made", "chatbot_link_sends"}
    assert not gone & tables(con)
    assert "send_links" not in [r[1] for r in con.execute("pragma table_info(chatbots)")]
    con.close()

    migrate.upgrade(url)
    con = sqlite3.connect(path)
    assert con.execute("select count(*) from chatbots").fetchone() == (1,)
    con.execute("pragma foreign_keys=ON")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(LINK, ("nope", NOW))
    con.close()
