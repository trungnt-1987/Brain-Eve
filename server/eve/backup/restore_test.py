# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Periodic restore test (EVE-036): prove the newest archive can actually be restored.

Steps: verify checksums, extract into a temporary folder, run ``PRAGMA integrity_check``
on every database, check the Alembic revision table exists, check each vault's git history
with ``git fsck`` and count notes. Nothing touches the live data. Format 2 archives (ADR
0012) hold a core database and one database + vault per Brain; each is checked.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from eve.backup.archive import extract_backup, work_folder
from eve.brain.git import GitRepo, find_git
from eve.core.errors import EveError


@dataclass
class RestoreTestReport:
    """Outcome of one restore test."""

    archive: str
    ok: bool = False
    files: int = 0
    notes: int = 0
    tables: int = 0
    db_revision: str | None = None
    vault_commits: int = 0
    brains: int = 0
    checks: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _check_db(db_file: Path, report: RestoreTestReport, label: str = "database") -> None:
    conn = sqlite3.connect(f"file:{db_file.as_posix()}?mode=ro", uri=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            report.errors.append(f"{label} integrity_check: {result}")
        else:
            report.checks.append(f"{label} integrity_check ok")
        report.tables += conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0]
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            revision = row[0] if row else None
            report.db_revision = report.db_revision or revision
            report.checks.append(f"{label} revision {revision}")
        except sqlite3.DatabaseError:
            report.errors.append(f"{label} has no alembic_version table")
    finally:
        conn.close()


def _check_vault(
    vault: Path, report: RestoreTestReport, label: str = "vault", git_dir: Path | None = None
) -> None:
    report.notes += sum(1 for p in vault.rglob("*.md") if ".git" not in p.parts)
    if not (git_dir or vault / ".git").is_dir():
        report.errors.append(f"{label} has no git history")
        return
    if not find_git():
        report.checks.append("git not installed: skipped git fsck")
        return
    repo = GitRepo(vault, git_dir=git_dir)
    try:
        repo.run("fsck", "--no-progress")
        commits = int(repo.run("rev-list", "--count", "HEAD").strip() or 0)
        report.vault_commits += commits
        report.checks.append(f"{label} git fsck ok, {commits} commits")
    except EveError as exc:
        report.errors.append(f"{label} git check failed: {exc.message} {exc.details}")


def run_restore_test(
    archive: Path, *, expect_db: bool = True, places: Sequence[Path] = ()
) -> RestoreTestReport:
    """Restore ``archive`` into a throw-away folder in one of ``places`` and check it."""
    report = RestoreTestReport(archive=archive.name)
    # Unpacked it takes at least its own size, mostly more: how much is known only at the end.
    need = 2 * archive.stat().st_size if archive.is_file() else 0
    with work_folder(*places, need=need) as tmp:
        target = tmp / "restore"
        try:
            verify = extract_backup(archive, target)
        except EveError as exc:
            report.errors.append(exc.message)
            report.errors += [str(e) for e in exc.details.get("errors", [])]
            return report
        report.files = verify.files
        report.checks.append(f"checksums ok for {verify.files} files")
        if verify.manifest.get("format") == 2:
            _check_brains(target, verify.manifest, report, expect_db=expect_db)
            report.ok = not report.errors
            return report
        db_file = target / "db" / "eve.db"
        if db_file.is_file():
            _check_db(db_file, report)
        elif expect_db:
            report.errors.append("archive has no database")
        vault = target / "vault"
        if vault.is_dir():
            _check_vault(vault, report)
        else:
            report.checks.append("archive has no vault")
    report.ok = not report.errors
    return report


def _check_brains(
    target: Path, manifest: dict[str, object], report: RestoreTestReport, *, expect_db: bool
) -> None:
    core = target / "core" / "core.db"
    if core.is_file():
        _check_db(core, report, "core database")
    elif expect_db:
        report.errors.append("archive has no core database")
    listed = manifest.get("brains")
    ids = [str(i) for i in listed] if isinstance(listed, list) else []
    for brain_id in ids:
        folder = target / "brains" / brain_id
        db_file = folder / "brain.db"
        if db_file.is_file():
            _check_db(db_file, report, f"Brain {brain_id} database")
        elif expect_db:
            report.errors.append(f"Brain {brain_id} has no database")
        vault = folder / "vault"
        if vault.is_dir():
            outside = folder / "vault.git"
            _check_vault(
                vault, report, f"Brain {brain_id} vault", outside if outside.is_dir() else None
            )
        else:
            report.checks.append(f"Brain {brain_id} has no vault")
        report.brains += 1
