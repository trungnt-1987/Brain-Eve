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

import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from alembic.script import ScriptDirectory

from eve.brain.store import InvalidPathError, normalize_path
from eve.core import migrate

from .bundle import BadBundleError, NewerBundleError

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


def _is_newer(revision: str) -> bool:
    """Whether ``revision`` is a step after the last one of this Eve ("0046_..." after 0045)."""
    steps = ScriptDirectory.from_config(migrate.alembic_config("sqlite://"))
    last = steps.get_current_head() or ""
    return revision[:4].isdecimal() and revision[:4] > last[:4]


def _reference(work: Path, revision: str) -> dict[tuple[str, str], object]:
    if _is_newer(revision):
        raise NewerBundleError("the Brain database is from a newer Eve")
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


_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NO_NUMBER = "BB-2000-01-01-01"
_NUMBER = re.compile(r"BB-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{1,9}")


def _ints(value: object) -> bool:
    return isinstance(value, list) and all(type(one) is int for one in value)


def _words(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(one, str) for one in value)


def _dates(value: object) -> bool:
    return isinstance(value, list) and len(value) <= 1_000 and all(_due(one) for one in value)


def _due(value: object) -> bool:
    try:
        # The years a task may have (eve.jobs.kanban), written as Eve writes them.
        return (
            isinstance(value, str)
            and _DAY.fullmatch(value) is not None
            and 1970 <= date.fromisoformat(value).year <= 9000
        )
    except ValueError:
        return False


def _forms(value: object) -> bool:
    """The misheard forms of a term: the API takes 10 of 80 letters."""
    return _words(value) and len(value) <= 100 and all(len(f) <= 400 for f in value)  # type: ignore[arg-type, attr-defined]


def _paper(value: object) -> bool:
    """What the owner filled in for the minutes: texts, and where two names were given."""
    if not isinstance(value, dict):
        return False
    own = dict(value)
    names = own.pop("names", {"at": {}})
    if not isinstance(names, dict) or not isinstance(names.get("at"), dict):
        return False
    given, at = {k: v for k, v in names.items() if k != "at"}, names["at"]
    texts = [*own.values(), *given.values()]
    return (
        _words(texts)
        and not any(len(text) > 200 for text in texts)
        and bool(_NUMBER.fullmatch(own.get("auto") or _NO_NUMBER))
        and at.keys() <= given.keys()
        and all(place is None or isinstance(place, str) for place in at.values())
    )


def _people(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(one, list) and len(one) == 2 and _words(one) for one in value
    )


def _turns(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(turn, list)
        and len(turn) == 2
        and isinstance(turn[0], str)
        and isinstance(turn[1], list)
        and all(
            isinstance(word, list)
            and len(word) == 3
            and _ints(word[:2])
            and isinstance(word[2], str)
            for word in turn[1]
        )
        for turn in value
    )


#: JSON of the meetings, which Eve reads back without another look.
_JSON: dict[tuple[str, str], Callable[[object], bool]] = {
    ("meetings", "minutes"): _paper,
    ("meeting_terms", "heard"): _forms,
    ("meeting_steps", "people"): _people,
    ("meeting_chunks", "turns"): _turns,
    ("meeting_notes", "lines"): _ints,
    ("meeting_tasks", "lines"): _ints,
    ("meeting_tasks", "due_other"): _dates,
}
#: The longest text Eve keeps where the column sets no limit, with room to spare: a page of a
#: million letters without a space takes a PDF minutes.
_LONGEST = {("meeting_notes", "text"): 1_200, ("meeting_lines", "text"): 20_000}


def _check_meetings(con: sqlite3.Connection) -> None:
    """One row Eve cannot read would hide the whole list of meetings, with no way to delete it."""

    def moment(value: object) -> bool:
        try:
            # With room for the hours of a time zone and the days in the trash. A file without a
            # date says 1970, and the owner may write any due date.
            return isinstance(value, str) and 2 <= datetime.fromisoformat(value).year <= 9000
        except ValueError:
            return False

    def written(fits: Callable[[object], bool]) -> Callable[[object], bool]:
        def ok(value: object) -> bool:
            try:
                if not isinstance(value, str) or not fits(found := json.loads(value)):
                    return False
                # Half of a pair ("\ud83d") is JSON and no text: no page could send it.
                json.dumps(found, ensure_ascii=False).encode()
                return True
            except (ValueError, RecursionError):
                return False

        return ok

    def marks(value: object) -> bool:
        return written(lambda found: isinstance(found, list))(value) and all(
            isinstance(one, dict)
            and isinstance(one.get("at_ms"), int)
            and 0 <= one["at_ms"] <= 86_400_000
            and one.get("kind") in ("important", "decision", "task")
            for one in json.loads(str(value))
        )

    def text(most: int | None) -> Callable[[object], bool]:
        def ok(value: object) -> bool:
            return isinstance(value, str) and (most is None or len(value) <= most)

        return ok

    tables = con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name GLOB 'meeting*'"
    ).fetchall()
    for (table,) in tables:  # the schema was checked: these are the names Eve gave
        for _, column, declared, *_ in con.execute(f'PRAGMA table_info("{table}")').fetchall():
            kind = str(declared).upper()
            ok: Callable[[object], bool]
            if column == "marks":
                ok = marks
            elif (table, column) in _JSON:
                ok = written(_JSON[table, column])
            elif (table, column) == ("meeting_tasks", "due"):
                ok = _due
            elif kind.startswith("DATE"):
                ok = moment
            elif kind.startswith(("INT", "BOOL")):
                ok = lambda value: isinstance(value, int)  # noqa: E731
            else:
                size = re.search(r"\((\d+)\)", kind)
                # SQLite keeps longer values than a column declares: only the absurd is refused.
                most = 2 * int(size[1]) if size else _LONGEST.get((table, column))
                ok = text(most)
            # Fixed names: check_schema refused any table or column Eve did not make.
            sql = f'SELECT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL'  # noqa: S608  # nosec B608
            rows = con.execute(sql)
            if not all(ok(value) for (value,) in rows):
                raise UnsafeDatabaseError(f"the Brain database holds a broken value in {table}")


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
    _check_meetings(con)
