# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Backup archives, restore test, rclone push and the backup service."""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from eve.backup import archive
from eve.backup.rclone import Rclone
from eve.backup.restore_test import run_restore_test
from eve.backup.service import BackupService
from eve.brain.store import BrainStore
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError, EveError, NotFoundError
from eve.security.audit import AuditLog

NOW = datetime(2026, 11, 18, 20, 0, tzinfo=UTC)


@pytest.fixture
def vault(settings: Settings) -> BrainStore:
    store = BrainStore(settings.resolved_brain_dir)
    store.init()
    store.write("memory/a.md", "Ký ức", actor="t")
    return store


def test_sqlite_path() -> None:
    assert archive.sqlite_path("sqlite:///x/eve.db") == Path("x/eve.db")
    assert archive.sqlite_path("sqlite://") is None
    assert archive.sqlite_path("postgresql://u@h/db") is None


def test_create_verify_list_prune(settings: Settings, db: Database, vault: BrainStore) -> None:
    out = settings.resolved_backup_dir
    first = archive.create_backup(settings.resolved_database_url, vault.root, out, now=NOW)
    assert first.path.name == "eve-backup-20261118T200000Z.tar.gz"
    if os.name == "posix":  # Windows: the folder says who may open it
        assert oct(first.path.stat().st_mode & 0o777) == "0o600"
    with pytest.raises(EveError):
        archive.create_backup(settings.resolved_database_url, vault.root, out, now=NOW)
    report = archive.verify_backup(first.path)
    assert report.ok, report.errors
    names = {f["path"] for f in report.manifest["files"]}
    assert "db/eve.db" in names
    assert "vault/memory/a.md" in names
    assert any(n.startswith("vault/.git/") for n in names)
    for i in range(1, 4):
        archive.create_backup(
            settings.resolved_database_url, vault.root, out, now=NOW + timedelta(hours=i)
        )
    (out / "unrelated.txt").write_text("x")
    assert len(archive.list_backups(out)) == 4
    assert archive.latest_backup(out).created == NOW + timedelta(hours=3)
    removed = archive.prune(out, 2)
    assert [p.name for p in removed] == [
        "eve-backup-20261118T210000Z.tar.gz",
        "eve-backup-20261118T200000Z.tar.gz",
    ]
    assert archive.list_backups(settings.data_dir / "nope") == []
    with pytest.raises(NotFoundError):
        archive.latest_backup(settings.data_dir / "nope")


def test_missing_database_file(settings: Settings, tmp_path: Path) -> None:
    with pytest.raises(EveError):
        archive.create_backup("sqlite:///" + str(tmp_path / "no.db"), tmp_path, tmp_path / "o")


def _tamper(src: Path, dst: Path, *, change: str | None = None, extra: str | None = None) -> None:
    with tarfile.open(src) as old, tarfile.open(dst, "w:gz") as new:
        for member in old.getmembers():
            data = old.extractfile(member)
            content = data.read() if data else b""
            if member.name == change:
                content = b"tampered"
                member.size = len(content)
            new.addfile(member, io.BytesIO(content))
        if extra:
            info = tarfile.TarInfo(extra)
            info.size = 1
            new.addfile(info, io.BytesIO(b"x"))


def test_verify_detects_problems(settings: Settings, db: Database, vault: BrainStore) -> None:
    good = archive.create_backup(
        settings.resolved_database_url, vault.root, settings.resolved_backup_dir, now=NOW
    ).path
    bad = settings.data_dir / "bad.tar.gz"
    _tamper(good, bad, change="vault/memory/a.md", extra="../escape")
    report = archive.verify_backup(bad)
    assert not report.ok
    joined = " ".join(report.errors)
    assert "checksum mismatch vault/memory/a.md" in joined
    assert "unsafe member ../escape" in joined
    assert "not in manifest ../escape" in joined
    with pytest.raises(EveError):
        archive.extract_backup(bad, settings.data_dir / "r")

    (settings.data_dir / "junk.tar.gz").write_bytes(b"not a tar")
    assert not archive.verify_backup(settings.data_dir / "junk.tar.gz").ok
    empty = settings.data_dir / "empty.tar.gz"
    with tarfile.open(empty, "w:gz"):
        pass
    assert archive.verify_backup(empty).errors == ["manifest.json missing"]


def test_extract_needs_empty_target(settings: Settings, db: Database, vault: BrainStore) -> None:
    path = archive.create_backup(
        settings.resolved_database_url, vault.root, settings.resolved_backup_dir, now=NOW
    ).path
    target = settings.data_dir / "restore"
    target.mkdir()
    (target / "x").write_text("x")
    with pytest.raises(EveError):
        archive.extract_backup(path, target)
    fresh = settings.data_dir / "restore2"
    archive.extract_backup(path, fresh)
    assert (fresh / "vault" / "memory" / "a.md").read_text(encoding="utf-8") == "Ký ức\n"


def test_restore_test_ok_and_failures(settings: Settings, db: Database, vault: BrainStore) -> None:
    path = archive.create_backup(
        settings.resolved_database_url, vault.root, settings.resolved_backup_dir, now=NOW
    ).path
    report = run_restore_test(path)
    assert report.ok, report.errors
    assert report.notes >= 2
    assert report.vault_commits == 2
    assert report.db_revision
    assert report.tables > 0

    bad = settings.data_dir / "bad.tar.gz"
    _tamper(path, bad, change="db/eve.db")
    failed = run_restore_test(bad)
    assert not failed.ok
    assert any("checksum" in e for e in failed.errors)

    no_db = archive.create_backup("sqlite://", vault.root, settings.data_dir / "nodb", now=NOW).path
    assert "archive has no database" in run_restore_test(no_db).errors


def _completed(code: int = 0, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


class FakeRunner:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.fail = fail or set()

    def __call__(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        sub = args[3]
        if sub == "listremotes" and sub not in self.fail:
            return _completed(out="nas-crypt:  crypt\ngdrive:      drive\nbad-crypt: crypt\n")
        if sub in self.fail or (sub != "delete" and "bad-crypt:eve" in args):
            return _completed(1, err=f"{sub} boom")
        return _completed()


def test_rclone_push(tmp_path: Path) -> None:
    config = tmp_path / "rclone.conf"
    config.write_text("[x]\n")
    runner = FakeRunner()
    rclone = Rclone("rclone", config, runner)
    results = rclone.push(tmp_path, ["nas-crypt:eve", "gdrive:eve", "bad-crypt:eve"], keep_days=90)
    assert [(r.remote, r.ok) for r in results] == [
        ("nas-crypt:eve", True),
        ("gdrive:eve", False),
        ("bad-crypt:eve", False),
    ]
    assert "must be type crypt" in results[1].message
    assert results[0].pruned
    subs = [c[3] for c in runner.calls]
    assert subs == ["listremotes", "copy", "cryptcheck", "delete", "copy"]
    assert runner.calls[0][1:3] == ["--config", str(config)]

    failing = Rclone("rclone", config, FakeRunner(fail={"cryptcheck"}))
    assert failing.push(tmp_path, ["nas-crypt:eve"])[0].message == "check failed"
    prune_fail = Rclone("rclone", config, FakeRunner(fail={"delete"}))
    result = prune_fail.push(tmp_path, ["nas-crypt:eve"], keep_days=30)[0]
    assert result.ok
    assert not result.pruned
    with pytest.raises(EveError):
        Rclone("rclone", config, FakeRunner(fail={"listremotes"})).remote_types()


def test_rclone_missing_binary_or_config(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        Rclone("definitely-not-rclone-xyz", tmp_path / "rclone.conf").remote_types()
    with pytest.raises(ConfigurationError):
        Rclone("rclone", tmp_path / "missing.conf", FakeRunner()).remote_types()


def test_service(settings: Settings, db: Database, vault: BrainStore, tmp_path: Path) -> None:
    config = tmp_path / "rclone.conf"
    config.write_text("[x]\n")
    audit = AuditLog(db)
    service = BackupService(settings, audit, Rclone("rclone", config, FakeRunner()))
    backup, removed = service.create()
    assert backup.path.parent == settings.resolved_backup_dir
    assert removed == []
    with pytest.raises(ConfigurationError):
        service.push()
    settings.backup_remotes = ["nas-crypt:eve"]
    assert service.push()[0].ok
    assert service.restore_test().ok
    actions = [e.action for e in audit.recent()]
    assert actions[:3] == ["backup.restore_test", "backup.push", "backup.create"]


def test_settings_paths_and_remote_validation(tmp_path: Path) -> None:
    s = Settings(data_dir=tmp_path / "data", backup_remotes="a-crypt:eve, b:x/y")
    assert s.backup_remotes == ["a-crypt:eve", "b:x/y"]
    assert s.resolved_brain_dir == tmp_path / "data" / "brain"
    assert s.resolved_backup_dir == tmp_path / "backups"
    assert s.resolved_rclone_config == tmp_path / "keys" / "rclone.conf"
    for bad in ["-x:eve", "noremote", "a:../b", "a: b"]:
        with pytest.raises(ValueError, match="backup remote"):
            Settings(data_dir=tmp_path, backup_remotes=[bad])


def test_a_cut_off_archive_fails_the_check_without_a_crash(
    settings: Settings, db: Database, vault: BrainStore
) -> None:
    """R2-N01: gzip raises EOFError at the early end of a copy that did not finish."""
    out = settings.resolved_backup_dir
    whole = archive.create_backup(settings.resolved_database_url, vault.root, out, now=NOW)
    cut = whole.path.with_name("eve-backup-20261223T000000Z.tar.gz")
    cut.write_bytes(whole.path.read_bytes()[:300])
    report = archive.verify_backup(cut)
    assert not report.ok
    assert report.errors
