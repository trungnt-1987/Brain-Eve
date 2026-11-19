# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Create, list, verify and extract backup archives (EVE-034, EVE-036).

An archive is ``eve-backup-<UTC timestamp>.tar.gz`` holding:

* ``db/eve.db``: a consistent copy made with SQLite's online backup API, safe while Eve runs;
* ``vault/``: the whole vault including ``.git`` (history is part of the backup);
* ``manifest.json``: format version, Eve version, time, and SHA-256 + size of every file.

Archives are written to a temporary name and renamed, so a half-written file never looks
like a valid backup. Files are created with mode 600.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sqlite3
import tarfile
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy.engine import make_url

from eve import __version__
from eve.core.errors import EveError, NotFoundError

FORMAT_VERSION = 1
PREFIX = "eve-backup-"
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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_sqlite(source: Path, target: Path) -> None:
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


def create_backup(
    database_url: str,
    vault_dir: Path,
    backup_dir: Path,
    *,
    now: datetime | None = None,
) -> BackupFile:
    """Write a new archive into ``backup_dir`` and return it."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_dir, 0o700)  # nosemgrep  # owner-only folder, stricter than default
    target = backup_dir / archive_name(now)
    if target.exists():
        raise BackupError("an archive with this timestamp already exists", path=str(target))
    entries: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="eve-bk-") as tmp:
        members: list[tuple[Path, str]] = []
        db_file = sqlite_path(database_url)
        if db_file is not None:
            if not db_file.is_file():
                raise BackupError("database file not found", path=str(db_file))
            snap = Path(tmp) / "eve.db"
            _copy_sqlite(db_file, snap)
            members.append((snap, "db/eve.db"))
        if vault_dir.is_dir():
            members += [
                (f, f"vault/{f.relative_to(vault_dir).as_posix()}") for f in _vault_files(vault_dir)
            ]
        for source, arcname in members:
            entries.append(
                {"path": arcname, "size": source.stat().st_size, "sha256": _sha256(source)}
            )
        manifest = {
            "format": FORMAT_VERSION,
            "eve_version": __version__,
            "created": (now or datetime.now(UTC)).astimezone(UTC).isoformat(),
            "database": "sqlite" if db_file else "external",
            "files": entries,
        }
        partial = backup_dir / f".{target.name}.partial"
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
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
            os.replace(partial, target)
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
    result = [
        BackupFile(path=p, created=_created(p.name), size=p.stat().st_size)
        for p in backup_dir.iterdir()
        if p.is_file() and _NAME.match(p.name)
    ]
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
    return (
        (member.isfile() or member.isdir())
        and not pure.is_absolute()
        and ".." not in pure.parts
        and (pure.parts[:1] in {("db",), ("vault",)} or member.name == "manifest.json")
    )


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
            if report.manifest.get("format") != FORMAT_VERSION:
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
    except (OSError, tarfile.TarError, ValueError, KeyError) as exc:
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
