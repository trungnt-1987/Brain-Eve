# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Move the single database of v0.0.x into ``core.db`` and "Brain chính" (ADR 0012 section 7).

It runs by itself the first time Eve starts on a data folder that still has ``eve.db``:
``eve serve`` and ``eve db upgrade`` (which the container runs first) call
:func:`split_on_start` before anything opens the data (owner's choice S1, 27/11). It:

1. checks the revision of ``eve.db``, the master key and free space (``EVE_BRAIN_MIN_FREE_MB``
   plus three times the size of ``eve.db`` plus the notes folder);
2. writes a format-1 backup of ``eve.db`` and the notes folder and verifies it;
3. builds everything in ``data/.split-tmp/``: a copy of ``eve.db`` (SQLite backup API) brought
   to ``0011_chat_list``, a new ``core.db`` holding accounts, sessions, audit trail, push
   devices and server-wide secrets (still under the master key), then ``0012_split_core`` on
   the copy, a new key ``keys/brains/<id>.key`` and every Brain token re-encrypted with it;
4. moves the files into place. ``core.db`` goes first: from that moment the split counts as
   done and the next start finishes the remaining moves. ``eve.db`` is kept as
   ``eve.db.truoc-tach``; nothing deletes it.

A failure before step 4 removes ``.split-tmp``, the new key and the backup of that attempt;
``eve.db`` and the notes folder are not touched, so the next start tries again from the
beginning. It refuses while another process has ``eve.db`` open and runs one at a time
(``data/.split.lock``). The comparisons after the copy (rows per table, every token,
``integrity_check``, foreign keys, full-text indexes) were dropped at the owner's request
(choice S2, 27/11).
Rollback after a split: docs/ops/van-hanh.md section 5.4.

ISO/IEC 27001:2022 A.8.13 (backup before change), A.8.24 (one key per Brain), A.8.32.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import shutil
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.pool import NullPool

from eve.backup.archive import (
    copy_sqlite,
    create_backup,
    sqlite_path,
    verify_backup,
)
from eve.brains.layout import MOVED_TO_CORE, brain_paths, new_brain_id, valid_brain_id
from eve.brains.manager import DEFAULT_LABEL, LegacyLayoutError
from eve.brains.registry import BrainRegistry
from eve.core import hostos, migrate
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import EveError
from eve.security.audit import AuditLog
from eve.security.columns import BRAIN_ENCRYPTED, reencrypt
from eve.security.secrets import is_core_secret, renamed_secret
from eve.security.vault import Vault, VaultError, init_master_key

logger = logging.getLogger("eve.brains.split")

#: Last revision of the single database; the copy is brought here before it is split.
LAST_SINGLE = "0011_chat_list"
KEPT_SUFFIX = ".truoc-tach"
TMP_NAME = ".split-tmp"
LOCK_NAME = ".split.lock"
_ATTEMPT = "attempt.json"
_SIDECARS = ("-wal", "-shm", "-journal")
_MB = 1024 * 1024


class SplitError(EveError):
    """The split cannot run or a check failed."""

    status_code = 500
    code = "split_error"


@dataclass
class SplitReport:
    """What the split found and did. ``action`` says which case it was."""

    action: str = "split"
    ok: bool = False
    committed: bool = False
    revision: str | None = None
    tables: dict[str, int] = field(default_factory=dict)
    database_bytes: int = 0
    vault_bytes: int = 0
    free_bytes: int = 0
    needed_bytes: int = 0
    core_secrets: list[str] = field(default_factory=list)
    brain_secrets: list[str] = field(default_factory=list)
    vault_dir: str | None = None
    vault_moves: bool = False
    backup: str | None = None
    brain_id: str | None = None
    key_file: str | None = None
    reencrypted: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Layout:
    data: Path
    legacy: Path
    core: Path
    tmp: Path
    vault: Path
    vault_inside: bool


# --------------------------------------------------------------------------- small helpers
def _engine(path: Path, *, query_only: bool = False) -> Engine:
    """An engine on one SQLite file; ``query_only`` refuses every write statement.

    Not ``mode=ro``: a read-only connection cannot remove the ``-wal`` and ``-shm`` files of a
    WAL database when it closes, so even a read would leave files behind.
    """
    uri = path.resolve().as_uri()

    def connect() -> sqlite3.Connection:
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        if query_only:
            conn.execute("PRAGMA query_only=ON")
        return conn

    return sa.create_engine("sqlite://", creator=connect, poolclass=NullPool)


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _sidecars(path: Path) -> list[Path]:
    return [path.with_name(path.name + suffix) for suffix in _SIDECARS]


def _size(path: Path) -> int:
    """Bytes of a file (with its SQLite side files) or of every file under a folder."""
    if path.is_file():
        return path.stat().st_size + sum(s.stat().st_size for s in _sidecars(path) if s.exists())
    total = 0
    for dirpath, _, filenames in os.walk(path, followlinks=False):
        for name in filenames:
            full = Path(dirpath) / name
            if full.is_file() and not full.is_symlink():
                total += full.stat().st_size
    return total


def _inside(path: Path, parent: Path) -> bool:
    return path.resolve().is_relative_to(parent.resolve())


def _tables(conn: Connection, schema: str = "main") -> dict[str, bool]:
    """Table names mapped to whether they are virtual (FTS5); FTS5 shadow tables left out."""
    master = sa.table(
        "sqlite_master", sa.column("type"), sa.column("name"), sa.column("sql"), schema=schema
    )
    rows = conn.execute(sa.select(master.c.name, master.c.sql).where(master.c.type == "table"))
    found: dict[str, bool] = {}
    for name, sql in rows:
        if name.startswith("sqlite_") or name == "alembic_version" or "_fts_" in name:
            continue
        found[name] = (sql or "").upper().startswith("CREATE VIRTUAL TABLE")
    return found


def _counts(conn: Connection, schema: str = "main") -> dict[str, int]:
    """Rows in every ordinary table."""
    counts: dict[str, int] = {}
    for name, virtual in sorted(_tables(conn, schema).items()):
        if not virtual:
            stmt = sa.select(sa.func.count()).select_from(sa.table(name, schema=schema))
            counts[name] = int(conn.execute(stmt).scalar_one())
    return counts


def _single_revisions() -> set[str]:
    """Revisions of the brain tree up to and including ``LAST_SINGLE``."""
    script = ScriptDirectory.from_config(migrate.alembic_config("sqlite://"))
    return {rev.revision for rev in script.iterate_revisions(LAST_SINGLE, "base")}


def _in_use(path: Path) -> bool:
    """Whether another connection has ``path`` open (security review 27/11, M1).

    In WAL mode the last connection to close removes ``-wal`` and ``-shm``; if they are still
    there after this process opened and closed the database, someone else (Eve) holds it.
    """
    conn = sqlite3.connect(path.resolve().as_uri(), uri=True)
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    finally:
        conn.close()
    return any(side.exists() for side in _sidecars(path)[:2])


def _compact(path: Path) -> None:
    """Rebuild ``path`` so the rows the split removed (accounts, sessions, audit, core secrets)
    leave nothing behind in free pages: the Brain folder may later be exported on its own."""
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=DELETE").fetchone()
        conn.execute("VACUUM")
    finally:
        conn.close()


def _journal_off(path: Path) -> None:
    """Leave ``path`` in rollback-journal mode so no ``-wal`` file has to move with it."""
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=DELETE").fetchone()
    finally:
        conn.close()
    if any(side.exists() for side in _sidecars(path)):
        raise SplitError(f"{path.name} still has a write-ahead log after closing")


@contextlib.contextmanager
def _exclusive(data: Path) -> Iterator[None]:
    """One split at a time on this data folder (security review 27/11, L1)."""
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = data / LOCK_NAME
    fd = hostos.open_fd(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            hostos.lock(fd, wait=False)
        except OSError as exc:
            raise SplitError("another split of eve.db is running") from exc
        yield
    finally:
        if hostos.WINDOWS:  # an open file cannot be removed there
            os.close(fd)
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        else:
            path.unlink(missing_ok=True)
            os.close(fd)


def _fsync_dir(path: Path) -> None:
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- finding the state
def _layout(settings: Settings) -> _Layout:
    core = sqlite_path(settings.resolved_database_url)
    if core is None:
        raise SplitError("the split needs SQLite (EVE_DATABASE_URL is another database)")
    legacy = settings.legacy_database_path
    if core.resolve() == legacy.resolve():
        raise SplitError("EVE_DATABASE_URL points at eve.db; remove it from .env and run again")
    vault = settings.resolved_brain_dir
    return _Layout(
        data=settings.data_dir,
        legacy=legacy,
        core=core,
        tmp=settings.data_dir / TMP_NAME,
        vault=vault,
        vault_inside=_inside(vault, settings.data_dir),
    )


def _core_rows(core: Path) -> tuple[int, list[tuple[str, bool, str | None]]]:
    """Users and Brains (id, legacy_webhooks, vault_dir) in an existing ``core.db``."""
    engine = _engine(core, query_only=True)
    try:
        with engine.connect() as conn:
            tables = _tables(conn)
            users = 0
            if "users" in tables:
                stmt = sa.select(sa.func.count()).select_from(sa.table("users"))
                users = int(conn.execute(stmt).scalar_one())
            brains: list[tuple[str, bool, str | None]] = []
            if "brains" in tables:
                t = sa.table(
                    "brains", sa.column("id"), sa.column("legacy_webhooks"), sa.column("vault_dir")
                )
                brains = [
                    (str(r[0]), bool(r[1]), r[2])
                    for r in conn.execute(sa.select(t.c.id, t.c.legacy_webhooks, t.c.vault_dir))
                ]
            return users, brains
    finally:
        engine.dispose()


def _state(layout: _Layout) -> tuple[str, str | None, str | None]:
    """("nothing" | "done" | "legacy" | "unfinished", Brain id, its vault_dir)."""
    if not layout.legacy.exists():
        return ("done" if layout.core.exists() else "nothing"), None, None
    if not layout.core.exists():
        return "legacy", None, None
    users, brains = _core_rows(layout.core)
    marked = [b for b in brains if b[1]]
    if len(marked) == 1 and len(brains) == 1:
        return "unfinished", marked[0][0], marked[0][2]
    if not users and not brains:
        return "legacy", None, None  # an empty core.db left by a server start: replaced
    raise SplitError(
        "core.db already holds data but no Brain made from eve.db; move core.db or eve.db "
        "aside (docs/ops/van-hanh.md) before splitting"
    )


# --------------------------------------------------------------------------- survey (read only)
def _survey(settings: Settings, layout: _Layout, report: SplitReport) -> None:
    engine = _engine(layout.legacy, query_only=True)
    try:
        with engine.connect() as conn:
            report.revision = MigrationContext.configure(conn).get_current_revision()
            report.tables = _counts(conn)
            names: list[str] = []
            if "secrets" in report.tables:
                t = sa.table("secrets", sa.column("name"))
                found: list[object] = list(conn.execute(sa.select(t.c.name)).scalars())
                names = sorted(str(n) for n in found)
    finally:
        engine.dispose()
    report.core_secrets = [renamed_secret(n) for n in names if is_core_secret(n)]
    report.brain_secrets = [n for n in names if not is_core_secret(n)]
    report.database_bytes = _size(layout.legacy)
    report.vault_dir = str(layout.vault)
    report.vault_moves = layout.vault_inside and layout.vault.is_dir()
    report.vault_bytes = _size(layout.vault) if layout.vault.is_dir() else 0
    report.free_bytes = shutil.disk_usage(layout.data).free
    # Space for the copy and core.db, plus at most the size of the backup archive.
    report.needed_bytes = (
        settings.brain_min_free_mb * _MB + 2 * report.database_bytes + report.database_bytes
    ) + report.vault_bytes
    if report.revision is None:
        report.errors.append("eve.db has no schema (no Alembic revision)")
    elif report.revision not in _single_revisions():
        report.errors.append(
            f"eve.db is at revision {report.revision}, expected one up to {LAST_SINGLE}"
        )
    if report.free_bytes < report.needed_bytes:
        report.errors.append(
            f"not enough free space: {report.free_bytes // _MB} MB free, "
            f"{report.needed_bytes // _MB} MB needed"
        )
    if not settings.resolved_master_key_file.exists():
        report.errors.append(f"master key not found at {settings.resolved_master_key_file}")
    brains = settings.brains_dir
    if brains.exists() and any(brains.iterdir()):
        report.errors.append(f"{brains} already exists and is not empty")
    if layout.core.exists():
        report.notes.append("an empty core.db (from a server start) will be replaced")
    if not layout.vault_inside:
        report.notes.append(f"the notes folder is outside {layout.data} and stays where it is")


# --------------------------------------------------------------------------- the split itself
def _copy_rows(conn: Connection, table: str) -> None:
    """``INSERT INTO main.table SELECT ... FROM old.table`` over the columns both have."""
    inspector = sa.inspect(conn)
    target = {c["name"] for c in inspector.get_columns(table, schema="main")}
    source = [c["name"] for c in inspector.get_columns(table, schema="old")]
    names = [n for n in source if n in target]
    src = sa.table(table, *(sa.column(n) for n in names), schema="old")
    dst = sa.table(table, *(sa.column(n) for n in names), schema="main")
    conn.execute(sa.insert(dst).from_select(names, sa.select(*(src.c[n] for n in names))))


def _move_core_rows(core: Path, copy: Path) -> list[str]:
    """Copy the moved tables and server-wide secrets to ``core``; drop those secrets in ``copy``.

    Returns the names of the secrets moved.
    """
    engine = _engine(core)
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.exec_driver_sql("ATTACH DATABASE ? AS old", (str(copy.resolve()),))
            for table in MOVED_TO_CORE:
                _copy_rows(conn, table)
            old = sa.table("secrets", sa.column("name"), schema="old")
            rows: list[object] = list(conn.execute(sa.select(old.c.name)).scalars())
            stored = [str(n) for n in rows]
            names = [n for n in stored if is_core_secret(n)]
            cols = ("name", "ciphertext", "description", "created_at", "updated_at")
            src = sa.table("secrets", *(sa.column(c) for c in cols), schema="old")
            dst = sa.table("secrets", *(sa.column(c) for c in cols), schema="main")
            if names:
                pick = sa.select(*(src.c[c] for c in cols)).where(src.c.name.in_(names))
                conn.execute(sa.insert(dst).from_select(list(cols), pick))
                conn.execute(sa.delete(src).where(src.c.name.in_(names)))
                # AI keys from before the Models rename take their new name (ADR 0014).
                for name in names:
                    if (new := renamed_secret(name)) != name:
                        conn.execute(sa.update(dst).where(dst.c.name == name).values(name=new))
                names = [renamed_secret(n) for n in names]
            conn.commit()
            conn.exec_driver_sql("DETACH DATABASE old")
            return names
    finally:
        engine.dispose()


def _clean_tmp(settings: Settings, layout: _Layout) -> None:
    """Remove what an interrupted run left in ``.split-tmp`` (and its key, never registered)."""
    if not layout.tmp.exists():
        return
    attempt = layout.tmp / _ATTEMPT
    with contextlib.suppress(OSError, ValueError):
        brain_id = json.loads(attempt.read_text(encoding="utf-8")).get("brain_id", "")
        if isinstance(brain_id, str) and valid_brain_id(brain_id):
            key = brain_paths(settings, brain_id).key_file
            if key.exists():
                key.unlink()
                logger.info("removed key of an interrupted split", extra={"brain": brain_id})
    hostos.rmtree(layout.tmp)


def _build(
    settings: Settings, layout: _Layout, report: SplitReport, brain_id: str, actor: str | None
) -> None:
    """Everything up to (not including) the moves into place, inside ``.split-tmp``."""
    staged = layout.tmp / "brains" / brain_id
    staged.mkdir(mode=0o700, parents=True)
    copy, core = staged / "brain.db", layout.tmp / "core.db"
    copy_sqlite(layout.legacy, copy)
    migrate.upgrade(_url(copy), LAST_SINGLE)
    migrate.upgrade(_url(core), tree="core")
    moved = _move_core_rows(core, copy)
    migrate.upgrade(_url(copy))  # 0012_split_core: the moved tables leave brain.db

    key_file = brain_paths(settings, brain_id).key_file
    init_master_key(key_file)
    report.key_file = str(key_file)
    master = Vault.from_file(settings.resolved_master_key_file)
    brain_vault = Vault.from_file(key_file)
    brain_db = Database(_url(copy))
    try:
        report.reencrypted = reencrypt(
            brain_db, BRAIN_ENCRYPTED, lambda token: brain_vault.encrypt(master.decrypt(token))
        )
    except VaultError as exc:
        raise SplitError(f"re-encrypting with the Brain key failed: {exc.message}") from exc
    finally:
        brain_db.dispose()
    _compact(copy)

    core_db = Database(_url(core))
    try:
        audit = AuditLog(core_db)
        registry = BrainRegistry(core_db, audit, max_brains=max(1, settings.max_brains))
        registry.create(
            DEFAULT_LABEL,
            actor=actor,
            legacy_webhooks=True,
            vault_dir=None if layout.vault_inside else str(layout.vault.resolve()),
            brain_id=brain_id,
        )
        audit.record(
            "backup.create",
            "success",
            actor=actor,
            target=Path(report.backup or "").name,
            details={"reason": "brains.split", "format": 1},
        )
        audit.for_brain(brain_id).record(
            "brains.split",
            "success",
            actor=actor,
            target=brain_id,
            details={
                "from_revision": report.revision,
                "core_secrets": len(moved),
                "reencrypted": report.reencrypted,
            },
        )
    finally:
        core_db.dispose()

    _journal_off(core)
    _journal_off(copy)


def _keep_legacy(legacy: Path) -> Path:
    """Rename ``eve.db`` (side files first) to ``eve.db.truoc-tach``; never overwrite one."""
    kept = legacy.with_name(legacy.name + KEPT_SUFFIX)
    if kept.exists():
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        kept = legacy.with_name(f"{legacy.name}{KEPT_SUFFIX}-{stamp}")
    for side, suffix in zip(_sidecars(legacy), _SIDECARS, strict=True):
        if side.exists():
            os.rename(side, kept.with_name(kept.name + suffix))
    os.rename(legacy, kept)
    return kept


def _finish(
    settings: Settings, layout: _Layout, brain_id: str, vault_dir: str | None, report: SplitReport
) -> None:
    """The moves after ``core.db`` is in place. Each one is skipped when already done."""
    target = settings.brains_dir / brain_id
    staged = layout.tmp / "brains" / brain_id
    settings.brains_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if staged.exists():
        if target.exists():
            raise SplitError(f"both {staged} and {target} exist; check them by hand")
        os.rename(staged, target)
    if not (target / "brain.db").exists():
        raise SplitError(f"{target / 'brain.db'} is missing: restore the backup taken before")
    if vault_dir is None and layout.vault_inside and layout.vault.is_dir():
        dest = target / "vault"
        if dest.exists():
            raise SplitError(f"both {layout.vault} and {dest} exist; check them by hand")
        try:
            os.rename(layout.vault, dest)
        except OSError as exc:
            raise SplitError(f"cannot move the notes folder to {dest}: {exc}") from exc
    if layout.legacy.exists():
        report.notes.append(f"eve.db kept as {_keep_legacy(layout.legacy).name}")
    _fsync_dir(layout.data)
    hostos.rmtree(layout.tmp, ignore_errors=True)


def _run(settings: Settings, layout: _Layout, report: SplitReport, actor: str | None) -> None:
    if _in_use(layout.legacy):
        raise SplitError("eve.db is open in another process: stop the old Eve first")
    backup = create_backup(_url(layout.legacy), layout.vault, settings.resolved_backup_dir)
    report.backup = str(backup.path)
    try:
        if not verify_backup(backup.path).ok:
            raise SplitError("the backup taken before the split failed verification")
        free = shutil.disk_usage(layout.data).free
        need = settings.brain_min_free_mb * _MB + 2 * report.database_bytes
        if free < need:
            raise SplitError(f"not enough free space after the backup: {free // _MB} MB free")
        _clean_tmp(settings, layout)
        layout.tmp.mkdir(mode=0o700)
        brain_id = new_brain_id()
        while brain_paths(settings, brain_id).key_file.exists():  # pragma: no cover - 1 in 2.8e12
            brain_id = new_brain_id()
        (layout.tmp / _ATTEMPT).write_text(
            json.dumps({"brain_id": brain_id}), encoding="utf-8", newline="\n"
        )
        report.brain_id = brain_id
        try:
            _build(settings, layout, report, brain_id, actor)
        except BaseException:
            _clean_tmp(settings, layout)
            raise
    except BaseException:
        # Nothing changed yet: the copy would only pile up when every start tries again.
        backup.path.unlink(missing_ok=True)
        report.backup = None
        report.notes.append("the backup of this attempt was removed")
        raise

    for side in _sidecars(layout.core):  # of an empty core.db replaced below
        side.unlink(missing_ok=True)
    hostos.replace(layout.tmp / "core.db", layout.core)
    _fsync_dir(layout.data)
    report.committed = True
    _finish(settings, layout, brain_id, None if layout.vault_inside else str(layout.vault), report)


def split(settings: Settings, *, actor: str | None = "system") -> SplitReport:
    """Run the split. Never raises for expected failures: the report lists them."""
    report = SplitReport()
    try:
        layout = _layout(settings)
        state, brain_id, vault_dir = _state(layout)
        if state == "nothing":
            report.action = "nothing-to-split"
            report.notes.append("no eve.db: a new install, the server creates " + DEFAULT_LABEL)
        elif state == "done":
            report.action = "already-split"
        elif state == "unfinished":
            report.action = "finish"
            report.brain_id = brain_id
            report.committed = True  # core.db is already in place
            with _exclusive(layout.data):
                _finish(settings, layout, str(brain_id), vault_dir, report)
        else:
            _survey(settings, layout, report)
            if not report.errors:
                with _exclusive(layout.data):
                    _run(settings, layout, report, actor)
    except EveError as exc:
        report.errors.append(exc.message)
    except (OSError, sqlite3.Error) as exc:
        report.errors.append(f"{type(exc).__name__}: {exc}")
    except sa.exc.SQLAlchemyError as exc:
        # Only the driver's message: the statement parameters may hold ciphertext.
        cause = getattr(exc, "orig", None)
        report.errors.append(f"{type(cause or exc).__name__}: {cause or type(exc).__name__}")
    except Exception as exc:  # e.g. Alembic: still a report and exit 78, not a traceback
        logger.exception("split of eve.db stopped")
        report.errors.append(f"{type(exc).__name__}: {str(exc)[:300]}")
    report.ok = not report.errors
    if not report.ok and not report.committed:
        report.notes.append("eve.db and the notes folder were not changed")
    if report.errors and report.committed:
        report.notes.append("core.db is in place: start Eve again to finish")
    return report


def split_on_start(settings: Settings) -> None:
    """Split ``eve.db`` of v0.0.x the first time Eve starts on it.

    Called by ``eve serve`` and ``eve db upgrade`` before the core database is opened. Does
    nothing when there is no ``eve.db``. Raises :class:`LegacyLayoutError` (the CLI exits 78)
    when the split cannot run or stops; the next start tries again.
    """
    if not settings.legacy_database_path.exists():
        return
    print("eve.db of Eve v0.0.x found: backing it up and splitting it (ADR 0012)", flush=True)
    report = split(settings)
    print_report(report)
    if not report.ok:
        raise LegacyLayoutError(
            "the split of eve.db did not finish: "
            + "; ".join(report.errors)
            + ". Fix the cause and start Eve again (docs/ops/van-hanh.md section 5.4)."
        )


# --------------------------------------------------------------------------- output
def _mb(value: int) -> str:
    return f"{value / _MB:.1f} MB"


def print_report(report: SplitReport) -> None:
    """Human-readable summary for the server log."""
    print(f"split of eve.db: {report.action}")
    if report.revision:
        print(f"eve.db revision: {report.revision}")
    if report.tables:
        print("rows per table (* = moves to core.db):")
        for table, rows in sorted(report.tables.items()):
            mark = "*" if table in MOVED_TO_CORE else " "
            print(f"  {mark} {table}: {rows}")
    if report.database_bytes:
        print(
            f"eve.db {_mb(report.database_bytes)}, notes {_mb(report.vault_bytes)}, "
            f"free {_mb(report.free_bytes)}, needed {_mb(report.needed_bytes)}"
        )
    if report.tables:
        print(f"server-wide secrets -> core.db: {', '.join(report.core_secrets) or '(none)'}")
        print(f"Brain secrets -> {DEFAULT_LABEL}: {', '.join(report.brain_secrets) or '(none)'}")
    if report.vault_dir:
        where = "moves into the Brain folder" if report.vault_moves else "stays where it is"
        print(f"notes folder {report.vault_dir}: {where}")
    if report.backup:
        print(f"backup: {report.backup}")
    if report.brain_id:
        print(f"{DEFAULT_LABEL}: {report.brain_id}")
    if report.reencrypted:
        done = ", ".join(f"{k} {v}" for k, v in sorted(report.reencrypted.items()))
        print(f"re-encrypted with the Brain key: {done}")
    if report.key_file and report.ok:
        print(f"NEW KEY {report.key_file}: back it up with master.key now (ADR 0006)")
    for note in report.notes:
        print(f"note: {note}")
    for error in report.errors:
        print(f"error: {error}")
    print("OK" if report.ok else "FAILED")
