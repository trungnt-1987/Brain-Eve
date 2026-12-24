# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Check the database of an imported "Toàn bộ" Brain file before Eve uses it (2b-2).

The file comes from outside (ISO 27001 A.8.7): the person who made it chose every byte of
``brain.db``, its schema included. A trigger, a view or a changed table in that schema would
run on Eve's own statements and could undo what the import switches off (security review
27/11, H1). So the schema must be exactly the one Eve's migrations make at the file's
revision, checked before migrating and again after; and values Eve later turns into file
paths must have the same shape the API allows (H2).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from eve.brain.store import InvalidPathError, normalize_path
from eve.core import migrate

from .bundle import BadBundleError

_SPACE = re.compile(r"\s+")
_FOLDER = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
_STORED = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{1,5}$")
_REVISION = re.compile(r"^[0-9a-z_]{1,64}$")
#: Schema objects that hold code or change how a table behaves: their SQL must match exactly.
_CODE = ("trigger", "view")
#: Table clauses that change behaviour but show in no PRAGMA.
_WORDS = ("collate", "generated", "without rowid", "strict", "autoincrement")
_CHECK = re.compile(r"check\s*\((?:[^()]|\([^()]*\))*\)")


class UnsafeDatabaseError(BadBundleError):
    """The Brain database of the file is not one Eve made."""

    code = "bad_file"


@contextmanager
def _read_only(path: Path) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        # Functions named in the schema may not run while it is read (SQLite 3.31+).
        con.execute("PRAGMA trusted_schema=OFF")
        yield con
    finally:
        con.close()


def _norm(sql: str | None) -> str:
    return _SPACE.sub(" ", (sql or "").strip()).lower()


def _default(value: object) -> str | None:
    """A column DEFAULT, spelled the same whichever Eve version wrote it."""
    if value is None:
        return None
    text = _norm(str(value))
    while text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    return text


def _table(con: sqlite3.Connection, name: str, sql: str) -> object:
    """A table by what changes how Eve's statements behave on it, not by how its SQL is
    spelled (an older Eve may word the same table differently)."""
    quoted = '"' + name.replace('"', '""') + '"'  # the name comes from the file
    cols = tuple(
        (c[1], str(c[2]).upper(), c[3], _default(c[4]), c[5], c[6])
        for c in con.execute(f"PRAGMA table_xinfo({quoted})")
    )
    keys = tuple(
        sorted(tuple(map(str, k)) for k in con.execute(f"PRAGMA foreign_key_list({quoted})"))
    )
    # CHECK, COLLATE, GENERATED, WITHOUT ROWID and STRICT live only in the SQL text.
    words = tuple((w, len(re.findall(rf"\b{w}\b", sql))) for w in _WORDS)
    checks = tuple(sorted(_norm(m) for m in _CHECK.findall(sql)))
    return cols, keys, words, checks


def _index(con: sqlite3.Connection, name: str, table: str, sql: str) -> object:
    quoted = '"' + name.replace('"', '""') + '"'
    parts = tuple(
        (c[0], c[1], c[2], c[3], str(c[4]).upper(), c[5])
        for c in con.execute(f"PRAGMA index_xinfo({quoted})")
    )
    # An index made by SQLite for a UNIQUE or PRIMARY KEY has no SQL; a partial index has WHERE.
    where = sql.partition(" where ")[2] if sql else ""
    return table, sql.startswith("create unique"), parts, where


def _shape(con: sqlite3.Connection) -> dict[tuple[str, str], object]:
    """Every schema object: tables and indexes by what they do, code and virtual tables by
    their SQL."""
    out: dict[tuple[str, str], object] = {}
    rows = con.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for kind, name, table, sql in rows:
        text = _norm(sql)
        if kind in _CODE or text.startswith("create virtual table"):
            out[(kind, name)] = text
        elif kind == "table":
            out[(kind, name)] = _table(con, name, text)
        else:  # index
            out[(kind, name)] = _index(con, name, table, text)
    return out


def _revision(con: sqlite3.Connection) -> str:
    try:
        rows = con.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.DatabaseError as exc:
        raise UnsafeDatabaseError("the Brain database has no version") from exc
    if len(rows) != 1 or not isinstance(rows[0][0], str) or not _REVISION.match(rows[0][0]):
        raise UnsafeDatabaseError("the Brain database has no valid version")
    return str(rows[0][0])


def _reference(work: Path, revision: str) -> dict[tuple[str, str], object]:
    ref = work / f"reference-{revision}.db"
    ref.unlink(missing_ok=True)
    try:
        migrate.upgrade(f"sqlite:///{ref.as_posix()}", revision)
    except Exception as exc:
        raise UnsafeDatabaseError("the Brain database is from an unknown Eve version") from exc
    try:
        with _read_only(ref) as con:
            return _shape(con)
    finally:
        ref.unlink(missing_ok=True)


def check_schema(path: Path, work: Path) -> str:
    """Refuse a database that is damaged or whose schema differs from Eve's. Returns its
    revision."""
    try:
        with _read_only(path) as con:
            if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise UnsafeDatabaseError("the Brain database is damaged")
            revision = _revision(con)
            shape = _shape(con)
    except (sqlite3.DatabaseError, UnicodeDecodeError) as exc:
        raise UnsafeDatabaseError("the Brain database cannot be read") from exc
    if shape != _reference(work, revision):
        raise UnsafeDatabaseError("the Brain database has objects Eve did not make")
    return revision


def check_values(con: sqlite3.Connection) -> None:
    """Values Eve turns into file paths must look like the ones the API writes (H2)."""

    def bad(sql: str, ok: object) -> bool:
        return any(not ok(v) for (v,) in con.execute(sql))  # type: ignore[operator]

    def note(value: object) -> bool:
        if value is None:
            return True
        try:
            return normalize_path(str(value)) == value
        except InvalidPathError:
            return False

    checks = (
        ("SELECT folder FROM projects", lambda v: isinstance(v, str) and bool(_FOLDER.match(v))),
        (
            "SELECT stored_name FROM project_documents",
            lambda v: v is None or (isinstance(v, str) and bool(_STORED.match(v))),
        ),
        ("SELECT note_path FROM project_documents", note),
        ("SELECT path FROM learned_memories", lambda v: v is not None and note(v)),
        ("SELECT target_path FROM improvement_proposals", lambda v: v is not None and note(v)),
        # Task cards link notes by vault path (M9 PR6).
        ("SELECT target FROM card_links WHERE kind = 'note'", lambda v: v is not None and note(v)),
    )
    for sql, ok in checks:
        if bad(sql, ok):
            raise UnsafeDatabaseError("the Brain database holds an unsafe file path")
