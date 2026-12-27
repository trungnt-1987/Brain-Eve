# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""High-level backup operations used by the CLI, the daily timer and the Backup screen."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

from eve.backup.archive import (
    BackupFile,
    BrainSource,
    create_backup,
    create_full_backup,
    drop_work_folders,
    latest_backup,
    prune,
)
from eve.backup.rclone import PushResult, Rclone
from eve.backup.restore_test import RestoreTestReport, run_restore_test
from eve.core import hostos
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError, ConflictError
from eve.security.audit import AuditLog

LOCK_NAME = ".eve-backup.lock"


class BackupBusyError(ConflictError):
    """Another backup or restore test is running (Backup screen, CLI or the daily timer)."""

    code = "backup_busy"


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

    def _audit(self, action: str, ok: bool, actor: str, **details: object) -> None:
        if self.audit:
            self.audit.record(action, "success" if ok else "failure", actor=actor, details=details)

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """One backup job at a time across processes: the CLI runs in its own process.

        A non-blocking ``flock`` on a file in the backup folder; the kernel drops it when the
        process ends, so a crash never leaves a stale lock.
        """
        self.backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = hostos.open_fd(self.backup_dir / LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                hostos.lock(fd, wait=False)
            except BlockingIOError:
                raise BackupBusyError("another backup job is running") from None
            yield
        finally:
            os.close(fd)

    @property
    def _places(self) -> tuple[Path, Path]:
        """Where a run may unpack or copy what it needs for a moment."""
        return self.backup_dir, self.settings.data_dir

    def _drop_partials(self) -> None:
        """Remove what a run that was killed (e.g. ``docker stop``) left: half written archives,
        folders with copied databases or an unpacked archive.

        The callers of :meth:`create` and :meth:`restore_test` hold :meth:`lock`, so no other
        run is writing.
        """
        drop_work_folders(*self._places)
        if not self.backup_dir.is_dir():
            return
        for path in self.backup_dir.glob(".eve-backup-*.partial"):
            path.unlink(missing_ok=True)

    def brain_sources(self) -> list[BrainSource]:
        """Database and notes folder of every Brain in the core database's list, trash included."""
        from eve.brains.layout import brain_paths
        from eve.brains.registry import BrainRegistry

        db = self.core_db or Database(self.settings.resolved_database_url)
        try:
            registry = BrainRegistry(db, AuditLog(db), max_brains=self.settings.max_brains)
            # Brains in the trash too: they can be restored for 30 days, so a lost disk must
            # not lose them earlier (EVE-106, Trung 29/11).
            infos = registry.listing() + registry.trashed()
        finally:
            if self.core_db is None:
                db.dispose()
        sources = []
        for info in infos:
            paths = brain_paths(self.settings, info.id, info.vault_dir)
            sources.append(BrainSource(info.id, paths.db_url, paths.vault_dir, paths.outside_git))
        return sources

    def create(self, actor: str = "cli") -> tuple[BackupFile, list[Path]]:
        """Make an archive, then prune old local ones.

        Before the split of eve.db the data is still the single database of v0.0.x, and the
        archive has format 1; afterwards it holds the core database and every Brain (format 2).
        """
        self._drop_partials()
        try:
            legacy = self.settings.legacy_database_path
            if legacy.exists():
                backup = create_backup(
                    f"sqlite:///{legacy.as_posix()}",
                    self.settings.resolved_brain_dir,
                    self.backup_dir,
                )
            else:
                backup = create_full_backup(
                    self.settings.resolved_database_url, self.brain_sources(), self.backup_dir
                )
        except Exception as exc:
            # The screen shows a failed night too, not only the last good one.
            self._audit("backup.create", False, actor, error=type(exc).__name__)
            raise
        removed = prune(self.backup_dir, self.settings.backup_keep)
        self._audit("backup.create", True, actor, file=backup.path.name, size=backup.size)
        return backup, removed

    def push(self, actor: str = "cli") -> list[PushResult]:
        """Copy archives to the primary remote, then the standby (each even if one fails)."""
        targets = self.settings.backup_targets
        if not targets:
            raise ConfigurationError(
                "no backup remote configured: set EVE_BACKUP_PRIMARY_REMOTE"
                " (and optionally EVE_BACKUP_STANDBY_REMOTE)"
            )
        results = self.rclone.push(
            self.backup_dir,
            [remote for _, remote in targets],
            keep_days=self.settings.backup_remote_keep_days,
        )
        for (role, _), result in zip(targets, results, strict=True):
            result.role = role
            self._audit(
                "backup.push",
                result.ok,
                actor,
                remote=result.remote,
                role=role,
                message=result.message,
            )
        return results

    def restore_test(self, archive: Path | None = None, actor: str = "cli") -> RestoreTestReport:
        """Restore test of ``archive`` or the newest local archive."""
        path = archive or latest_backup(self.backup_dir).path
        self._drop_partials()
        report = run_restore_test(path, places=self._places)
        self._audit(
            "backup.restore_test", report.ok, actor, file=path.name, errors=report.errors[:5]
        )
        return report
