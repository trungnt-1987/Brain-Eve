# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""High-level backup operations used by the CLI (and later by scheduled jobs, M3)."""

from __future__ import annotations

from pathlib import Path

from eve.backup.archive import BackupFile, create_backup, latest_backup, prune
from eve.backup.rclone import PushResult, Rclone
from eve.backup.restore_test import RestoreTestReport, run_restore_test
from eve.core.config import Settings
from eve.core.errors import ConfigurationError
from eve.security.audit import AuditLog


class BackupService:
    """Glue between settings, archives, remotes and the audit log."""

    def __init__(
        self, settings: Settings, audit: AuditLog | None = None, rclone: Rclone | None = None
    ) -> None:
        self.settings = settings
        self.audit = audit
        self.rclone = rclone or Rclone(settings.rclone_bin, settings.resolved_rclone_config)

    @property
    def backup_dir(self) -> Path:
        """Where archives are written."""
        return self.settings.resolved_backup_dir

    def _audit(self, action: str, ok: bool, **details: object) -> None:
        if self.audit:
            self.audit.record(action, "success" if ok else "failure", actor="cli", details=details)

    def create(self) -> tuple[BackupFile, list[Path]]:
        """Make an archive, then prune old local ones."""
        backup = create_backup(
            self.settings.resolved_database_url, self.settings.resolved_brain_dir, self.backup_dir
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
