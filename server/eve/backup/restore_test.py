# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Periodic restore test (EVE-036): prove the newest archive can actually be restored.

Steps: verify checksums, extract into a temporary folder, run ``PRAGMA integrity_check``
on the database, check the Alembic revision table exists, check the vault git history
with ``git fsck`` and count notes. Nothing touches the live data.
"""

from __future__ import annotations

import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from eve.backup.archive import extract_backup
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
    checks: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _check_db(db_file: Path, report: RestoreTestReport) -> None:
    conn = sqlite3.connect(f"file:{db_file.as_posix()}?mode=ro", uri=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            report.errors.append(f"database integrity_check: {result}")
        else:
            report.checks.append("database integrity_check ok")
        report.tables = conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0]
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            report.db_revision = row[0] if row else None
            report.checks.append(f"database revision {report.db_revision}")
        except sqlite3.DatabaseError:
            report.errors.append("database has no alembic_version table")
    finally:
        conn.close()


def _check_vault(vault: Path, report: RestoreTestReport) -> None:
    report.notes = sum(1 for p in vault.rglob("*.md") if ".git" not in p.parts)
    if not (vault / ".git").is_dir():
        report.errors.append("vault has no git history")
        return
    if not find_git():
        report.checks.append("git not installed: skipped git fsck")
        return
    repo = GitRepo(vault)
    try:
        repo.run("fsck", "--no-progress")
        report.vault_commits = int(repo.run("rev-list", "--count", "HEAD").strip() or 0)
        report.checks.append(f"vault git fsck ok, {report.vault_commits} commits")
    except EveError as exc:
        report.errors.append(f"vault git check failed: {exc.message} {exc.details}")


def run_restore_test(archive: Path, *, expect_db: bool = True) -> RestoreTestReport:
    """Restore ``archive`` into a throw-away folder and check it."""
    report = RestoreTestReport(archive=archive.name)
    with tempfile.TemporaryDirectory(prefix="eve-restore-test-") as tmp:
        target = Path(tmp) / "restore"
        try:
            verify = extract_backup(archive, target)
        except EveError as exc:
            report.errors.append(exc.message)
            report.errors += [str(e) for e in exc.details.get("errors", [])]
            return report
        report.files = verify.files
        report.checks.append(f"checksums ok for {verify.files} files")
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
