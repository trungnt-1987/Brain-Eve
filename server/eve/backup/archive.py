# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Create, list, verify and extract backup archives (EVE-034, EVE-036, ADR 0012).

An archive is ``eve-backup-<UTC timestamp>.tar.gz``. Format 2 (several Brains) holds:

* ``core/core.db``: the shared database (accounts, sessions, audit, Brain list);
* ``core/user_profile.md`` when the owner wrote a profile (5F, like ma_nguon-mau);
* ``core/improvement/`` the encrypted version files of "Cải tiến có kiểm chứng" (5H);
* ``brains/<id>/brain.db`` and ``brains/<id>/vault/`` for every Brain;
* ``manifest.json``: format version, Eve version, time, the Brain ids and SHA-256 + size of
  every file.

Format 1 (v0.0.x, one database) holds ``db/eve.db`` and ``vault/``; it is still read, and
the split of eve.db writes one before it changes anything. Databases are copied with SQLite's
online backup API, safe while Eve runs; vaults include ``.git`` (history is part of the
backup). Keys are never in an archive: they are backed up separately (ADR 0006).

Archives are written to a temporary name and renamed, so a half-written file never looks
like a valid backup. Files are created with mode 600.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy.engine import make_url

from eve import __version__
from eve.auth.about import PROFILE_FILE
from eve.core import hostos
from eve.core.errors import EveError, NotFoundError

#: Server folder of the 5H version files (``<data>/improvement``).
IMPROVEMENT_DIR = "improvement"
FORMAT_VERSION = 2
FORMATS = frozenset({1, 2})
PREFIX = "eve-backup-"
_BRAIN_DIR = re.compile(r"^[a-z0-9]{8}$")
_NAME = re.compile(r"^eve-backup-(\d{8}T\d{6}Z)\.tar\.gz$")
_CHUNK = 1 << 20


class BackupError(EveError):
    """A backup is missing, corrupt or could not be made."""

    status_code = 500
    code = "backup_error"


@dataclass(frozen=True)
class BackupFile:
    """An archive on disk."""

    path: Path
    created: datetime
    size: int


@dataclass
class VerifyReport:
    """Result of checking an archive against its manifest."""

    path: Path
    ok: bool
    files: int = 0
    errors: list[str] = field(default_factory=list)
    manifest: dict[str, Any] = field(default_factory=dict)


def sqlite_path(database_url: str) -> Path | None:
    """File of a SQLite URL, or ``None`` for other databases or in-memory SQLite."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    return Path(url.database)


def core_file_dir(core_url: str) -> Path:
    """Folder of the core database (the data folder)."""
    path = sqlite_path(core_url)
    return path.parent if path is not None else Path("/nonexistent")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def copy_sqlite(source: Path, target: Path) -> None:
    """Consistent snapshot of a live SQLite database."""
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _vault_files(root: Path) -> Iterator[Path]:
    """Regular files under the vault, not following symlinks; temp files skipped."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(filenames):
            full = Path(dirpath) / name
            if full.is_file() and not full.is_symlink() and not name.endswith(".tmp"):
                yield full


def archive_name(now: datetime | None = None) -> str:
    """File name for an archive made at ``now`` (UTC)."""
    stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{PREFIX}{stamp}.tar.gz"


@dataclass(frozen=True)
class BrainSource:
    """One Brain to put in a format-2 archive."""

    id: str
    database_url: str
    vault_dir: Path
    #: Git history kept outside the notes (a server folder opened in place, PR 2b-2).
    git_dir: Path | None = None


def create_backup(
    database_url: str,
    vault_dir: Path,
    backup_dir: Path,
    *,
    now: datetime | None = None,
) -> BackupFile:
    """Write a format-1 archive (one database and one vault): v0.0.x data before the split."""
    with tempfile.TemporaryDirectory(prefix="eve-bk-") as tmp:
        members: list[tuple[Path, str]] = []
        db_file = _snapshot(database_url, Path(tmp) / "eve.db")
        if db_file is not None:
            members.append((db_file, "db/eve.db"))
        members += _vault_members(vault_dir, "vault")
        manifest = {"format": 1, "database": "sqlite" if db_file else "external"}
        return _write_archive(members, manifest, backup_dir, now)


def create_full_backup(
    core_url: str,
    brains: list[BrainSource],
    backup_dir: Path,
    *,
    now: datetime | None = None,
) -> BackupFile:
    """Write a format-2 archive: the core database and every Brain (database + vault)."""
    with tempfile.TemporaryDirectory(prefix="eve-bk-") as tmp:
        members: list[tuple[Path, str]] = []
        core_file = _snapshot(core_url, Path(tmp) / "core.db")
        if core_file is not None:
            members.append((core_file, "core/core.db"))
            # the user profile every Brain reads (v0.0.3 Đợt 5, 5F table F1)
            profile = core_file_dir(core_url) / PROFILE_FILE
            if profile.is_file() and not profile.is_symlink():
                copy = Path(tmp) / PROFILE_FILE
                shutil.copyfile(profile, copy)
                members.append((copy, f"core/{PROFILE_FILE}"))
            # version files of "Cải tiến có kiểm chứng" (5H), one server folder like
            # ma_nguon-mau: the database rows alone cannot read them back
            members += [
                (f, n)
                for f, n in _vault_members(
                    core_file_dir(core_url) / IMPROVEMENT_DIR, f"core/{IMPROVEMENT_DIR}"
                )
                if f.name.endswith(".enc") and not f.name.startswith(".")
            ]
        for brain in brains:
            if not _BRAIN_DIR.fullmatch(brain.id):
                raise BackupError("invalid Brain id", brain=brain.id)
            snap = _snapshot(brain.database_url, Path(tmp) / f"{brain.id}.db")
            if snap is not None:
                members.append((snap, f"brains/{brain.id}/brain.db"))
            members += _vault_members(brain.vault_dir, f"brains/{brain.id}/vault")
            if brain.git_dir is not None:
                members += _vault_members(brain.git_dir, f"brains/{brain.id}/vault.git")
        manifest = {
            "format": 2,
            "database": "sqlite" if core_file else "external",
            "brains": [b.id for b in brains],
        }
        return _write_archive(members, manifest, backup_dir, now)


def _snapshot(database_url: str, target: Path) -> Path | None:
    db_file = sqlite_path(database_url)
    if db_file is None:
        return None
    if not db_file.is_file():
        raise BackupError("database file not found", path=str(db_file))
    copy_sqlite(db_file, target)
    return target


def _vault_members(vault_dir: Path, prefix: str) -> list[tuple[Path, str]]:
    if not vault_dir.is_dir():
        return []
    return [(f, f"{prefix}/{f.relative_to(vault_dir).as_posix()}") for f in _vault_files(vault_dir)]


def _write_archive(
    members: list[tuple[Path, str]],
    manifest_extra: dict[str, Any],
    backup_dir: Path,
    now: datetime | None,
) -> BackupFile:
    backup_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_dir, 0o700)  # nosemgrep  # owner-only folder, stricter than default
    when = now or datetime.now(UTC)
    target = backup_dir / archive_name(when)
    while now is None and target.exists():  # two archives in one second: take the next one
        when += timedelta(seconds=1)
        target = backup_dir / archive_name(when)
    if target.exists():
        raise BackupError("an archive with this timestamp already exists", path=str(target))
    entries = [
        {"path": arcname, "size": source.stat().st_size, "sha256": _sha256(source)}
        for source, arcname in members
    ]
    manifest = {
        "format": manifest_extra["format"],
        "eve_version": __version__,
        "created": when.astimezone(UTC).isoformat(),
        **{k: v for k, v in manifest_extra.items() if k != "format"},
        "files": entries,
    }
    partial = backup_dir / f".{target.name}.partial"
    fd = hostos.open_fd(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
            data = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
            info = tarfile.TarInfo("manifest.json")
            info.size = len(data)
            info.mode = 0o600
            tar.addfile(info, io.BytesIO(data))
            for source, arcname in members:
                tar.add(source, arcname=arcname, recursive=False)
            raw.flush()
            os.fsync(raw.fileno())
        hostos.replace(partial, target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    stat = target.stat()
    return BackupFile(path=target, created=_created(target.name), size=stat.st_size)


def _created(name: str) -> datetime:
    match = _NAME.match(name)
    if not match:
        raise BackupError("not an Eve backup file name", name=name)
    return datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


def list_backups(backup_dir: Path) -> list[BackupFile]:
    """Archives in ``backup_dir``, newest first."""
    if not backup_dir.is_dir():
        return []
    result = []
    for p in backup_dir.iterdir():
        if not _NAME.match(p.name):
            continue
        try:
            if p.is_file():
                result.append(BackupFile(path=p, created=_created(p.name), size=p.stat().st_size))
        except FileNotFoundError:  # pruned by the CLI or the timer meanwhile
            continue
    return sorted(result, key=lambda b: b.created, reverse=True)


def latest_backup(backup_dir: Path) -> BackupFile:
    """Newest archive or :class:`NotFoundError`."""
    found = list_backups(backup_dir)
    if not found:
        raise NotFoundError("no backup archive found", path=str(backup_dir))
    return found[0]


def prune(backup_dir: Path, keep: int) -> list[Path]:
    """Delete all but the newest ``keep`` archives. Returns the removed paths."""
    removed = []
    for old in list_backups(backup_dir)[max(1, keep) :]:
        old.path.unlink()
        removed.append(old.path)
    return removed


def _safe_member(member: tarfile.TarInfo) -> bool:
    pure = PurePosixPath(member.name)
    parts = pure.parts
    if not (member.isfile() or member.isdir()) or pure.is_absolute() or ".." in parts:
        return False
    if member.name == "manifest.json" or parts[:1] in {("db",), ("vault",), ("core",)}:
        return True
    # brains/<id>/... with a real Brain id: the folder name comes from the archive.
    return parts[:1] == ("brains",) and (len(parts) == 1 or bool(_BRAIN_DIR.fullmatch(parts[1])))


def verify_backup(path: Path) -> VerifyReport:
    """Check every file in the archive against the manifest hashes, without extracting."""
    report = VerifyReport(path=path, ok=False)
    try:
        with tarfile.open(path, mode="r:gz") as tar:
            members = {m.name: m for m in tar.getmembers()}
            if "manifest.json" not in members:
                report.errors.append("manifest.json missing")
                return report
            manifest_file = tar.extractfile(members["manifest.json"])
            if manifest_file is None:
                report.errors.append("manifest.json unreadable")
                return report
            report.manifest = json.loads(manifest_file.read().decode("utf-8"))
            if report.manifest.get("format") not in FORMATS:
                report.errors.append(f"unknown format {report.manifest.get('format')}")
            for name, member in members.items():
                if not _safe_member(member):
                    report.errors.append(f"unsafe member {name}")
            listed = {entry["path"] for entry in report.manifest.get("files", [])}
            extra = [n for n, m in members.items() if m.isfile() and n != "manifest.json"]
            report.errors += [f"not in manifest {n}" for n in extra if n not in listed]
            for entry in report.manifest.get("files", []):
                found = members.get(entry["path"])
                handle = tar.extractfile(found) if found else None
                if handle is None:
                    report.errors.append(f"missing {entry['path']}")
                    continue
                digest = hashlib.sha256()
                while chunk := handle.read(_CHUNK):
                    digest.update(chunk)
                if digest.hexdigest() != entry["sha256"]:
                    report.errors.append(f"checksum mismatch {entry['path']}")
                report.files += 1
    except (OSError, tarfile.TarError, ValueError, KeyError, EOFError) as exc:
        # EOFError: the file ends early (a copy that did not finish, RB-N01, R2-N01).
        report.errors.append(f"cannot read archive: {exc}")
    report.ok = not report.errors
    return report


def extract_backup(path: Path, target: Path) -> VerifyReport:
    """Verify, then extract into an empty ``target`` folder (never over live data)."""
    report = verify_backup(path)
    if not report.ok:
        raise BackupError("archive failed verification", errors=report.errors[:20])
    if target.exists() and any(target.iterdir()):
        raise BackupError("restore target must be empty", path=str(target))
    target.mkdir(parents=True, exist_ok=True)
    os.chmod(target, 0o700)  # nosemgrep  # owner-only folder, stricter than default
    with tarfile.open(path, mode="r:gz") as tar:
        members = [m for m in tar.getmembers() if _safe_member(m)]
        tar.extractall(target, members=members, filter="data")  # nosec B202
    return report
