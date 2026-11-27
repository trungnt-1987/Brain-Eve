# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""High-level backup operations used by the CLI (and later by scheduled jobs, M3)."""

from __future__ import annotations

from pathlib import Path

from eve.backup.archive import (
    BackupFile,
    BrainSource,
    create_backup,
    create_full_backup,
    latest_backup,
    prune,
)
from eve.backup.rclone import PushResult, Rclone
from eve.backup.restore_test import RestoreTestReport, run_restore_test
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError
from eve.security.audit import AuditLog


class BackupService:
    """Glue between settings, archives, remotes and the audit log."""

    def __init__(
        self,
        settings: Settings,
        audit: AuditLog | None = None,
        rclone: Rclone | None = None,
        *,
        core_db: Database | None = None,
    ) -> None:
        self.settings = settings
        self.audit = audit
        self.core_db = core_db
        self.rclone = rclone or Rclone(settings.rclone_bin, settings.resolved_rclone_config)

    @property
    def backup_dir(self) -> Path:
        """Where archives are written."""
        return self.settings.resolved_backup_dir

    def _audit(self, action: str, ok: bool, **details: object) -> None:
        if self.audit:
            self.audit.record(action, "success" if ok else "failure", actor="cli", details=details)

    def brain_sources(self) -> list[BrainSource]:
        """Database and notes folder of every Brain in the core database's list."""
        from eve.brains.layout import brain_paths
        from eve.brains.registry import BrainRegistry

        db = self.core_db or Database(self.settings.resolved_database_url)
        try:
            registry = BrainRegistry(db, AuditLog(db), max_brains=self.settings.max_brains)
            infos = registry.listing()
        finally:
            if self.core_db is None:
                db.dispose()
        sources = []
        for info in infos:
            paths = brain_paths(self.settings, info.id, info.vault_dir)
            sources.append(BrainSource(info.id, paths.db_url, paths.vault_dir, paths.outside_git))
        return sources

    def create(self) -> tuple[BackupFile, list[Path]]:
        """Make an archive, then prune old local ones.

        Before the split of eve.db the data is still the single database of v0.0.x, and the
        archive has format 1; afterwards it holds the core database and every Brain (format 2).
        """
        legacy = self.settings.legacy_database_path
        if legacy.exists():
            backup = create_backup(
                f"sqlite:///{legacy.as_posix()}", self.settings.resolved_brain_dir, self.backup_dir
            )
        else:
            backup = create_full_backup(
                self.settings.resolved_database_url, self.brain_sources(), self.backup_dir
            )
        removed = prune(self.backup_dir, self.settings.backup_keep)
        self._audit("backup.create", True, file=backup.path.name, size=backup.size)
        return backup, removed

    def push(self) -> list[PushResult]:
        """Copy archives to every configured crypt remote."""
        if not self.settings.backup_remotes:
            raise ConfigurationError("no EVE_BACKUP_REMOTES configured")
        results = self.rclone.push(
            self.backup_dir,
            self.settings.backup_remotes,
            keep_days=self.settings.backup_remote_keep_days,
        )
        for result in results:
            self._audit("backup.push", result.ok, remote=result.remote, message=result.message)
        return results

    def restore_test(self, archive: Path | None = None) -> RestoreTestReport:
        """Restore test of ``archive`` or the newest local archive."""
        path = archive or latest_backup(self.backup_dir).path
        report = run_restore_test(path)
        self._audit("backup.restore_test", report.ok, file=path.name, errors=report.errors[:5])
        return report
