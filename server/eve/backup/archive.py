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

Eve keeps writing while an archive is made (chat notes, commits), so every file is read once: the
manifest holds the hash of exactly the bytes that went into the archive, and is its last member.

Archives are written to a temporary name and renamed, so a half-written file never looks
like a valid backup. Files are created with mode 600.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from sqlalchemy.engine import make_url

from eve import __version__
from eve.auth.about import PROFILE_FILE
from eve.core import hostos
from eve.core.errors import EveError, NotFoundError

logger = logging.getLogger(__name__)

#: Server folder of the 5H version files (``<data>/improvement``).
IMPROVEMENT_DIR = "improvement"
FORMAT_VERSION = 2
FORMATS = frozenset({1, 2})
PREFIX = "eve-backup-"
_BRAIN_DIR = re.compile(r"^[a-z0-9]{8}$")
_NAME = re.compile(r"^eve-backup-(\d{8}T\d{6}Z)\.tar\.gz$")
_CHUNK = 1 << 20
#: Most of the saving at about half the time of tarfile's own default (9).
_GZIP_LEVEL = 6
#: Throw-away folders of a backup or a restore test (see :func:`work_folder`).
WORK_PREFIX = ".eve-tmp-"
#: A live file that is not (or no longer) a file to copy when its turn comes.
_GONE = frozenset({errno.ENOENT, errno.ENOTDIR, errno.ELOOP})
#: How often a repository is looked through again for objects that came meanwhile.
_GIT_PASSES = 5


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


@contextlib.contextmanager
def work_folder(*places: Path, need: int = 0) -> Iterator[Path]:
    """A throw-away folder for database copies or an unpacked archive.

    It is made in the first of ``places`` that takes it, has ``need`` bytes free and can hold a
    database and a git repository (a network share often cannot); otherwise in the usual
    temporary folder. In Docker that one is memory, so it is only the last resort; on Windows it
    is a folder on the disk. A killed process leaves its folder: see :func:`drop_work_folders`.
    """
    tmp = None
    for place in () if hostos.WINDOWS else places:
        try:
            if shutil.disk_usage(place).free < need:
                continue
            tmp = tempfile.TemporaryDirectory(prefix=WORK_PREFIX, dir=place)
        except OSError:
            continue
        if _holds_data(Path(tmp.name)):
            break
        tmp.cleanup()
        tmp = None
    if tmp is None:
        tmp = tempfile.TemporaryDirectory(prefix="eve-bk-", dir=hostos.private_temp)
    with tmp as name:
        yield Path(name)


def _holds_data(folder: Path) -> bool:
    """Whether SQLite works in ``folder`` and git will take a repository there as its own."""
    probe = folder / "probe.db"
    try:
        if os.name == "posix" and folder.stat().st_uid != os.geteuid():
            return False
        with contextlib.closing(sqlite3.connect(probe, timeout=1)) as conn:
            conn.execute("CREATE TABLE t (x)")
            conn.commit()
        address = f"file:{probe.as_posix()}?mode=ro"
        with contextlib.closing(sqlite3.connect(address, uri=True)) as conn:
            conn.execute("SELECT * FROM t").fetchall()
        probe.unlink()
    except (OSError, sqlite3.Error):
        return False
    return True


def drop_work_folders(*places: Path) -> None:
    """Remove what a killed run left in ``places`` (call it only while no other run works)."""
    for place in places:
        if place.is_dir():
            for left in place.glob(f"{WORK_PREFIX}*"):
                hostos.rmtree(left, ignore_errors=True)


def _files(root: Path, *, skip: str = "") -> Iterator[Path]:
    """Regular files under ``root``, not following symlinks; temp files skipped. ``skip``: a
    folder directly in ``root`` to leave out."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        if skip and Path(dirpath) == root and skip in dirnames:
            dirnames.remove(skip)
        dirnames.sort()
        for name in sorted(filenames):
            full = Path(dirpath) / name
            if full.is_file() and not full.is_symlink() and not name.endswith(".tmp"):
                yield full


def _git_files(repo: Path) -> Iterator[Path]:
    """A repository that Eve may be committing to while it is read.

    What names a commit (branches, index, logs) comes before the commits themselves, so the
    copy never names one it does not hold. ``packed-refs`` comes after the loose branches, and
    objects are looked for again until none is new: git may move both into packs meanwhile.
    A ``.lock`` belongs to a git that is running and would stop every commit after a restore.
    """
    packed = repo / "packed-refs"
    for file in _files(repo, skip="objects"):
        if file != packed and file.suffix != ".lock":
            yield file
    if packed.is_file() and not packed.is_symlink():
        yield packed
    seen: set[Path] = set()
    for _ in range(_GIT_PASSES):
        new = [f for f in _files(repo / "objects") if f not in seen]
        if not new:
            return
        seen.update(new)
        yield from (f for f in new if not f.name.startswith("tmp_") and f.suffix != ".lock")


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
    _ready(backup_dir)
    db_file = sqlite_path(database_url)
    with work_folder(*_places(backup_dir, database_url), need=_size(db_file)) as tmp:
        snap = _snapshot(database_url, tmp / "eve.db")
        return _write_archive(
            [(snap, "db/eve.db")] if snap else [],
            _vault_members(vault_dir, "vault"),
            {"format": 1, "database": "sqlite" if snap else "external"},
            backup_dir,
            now,
        )


def create_full_backup(
    core_url: str,
    brains: list[BrainSource],
    backup_dir: Path,
    *,
    now: datetime | None = None,
) -> BackupFile:
    """Write a format-2 archive: the core database and every Brain (database + vault)."""
    for brain in brains:
        if not _BRAIN_DIR.fullmatch(brain.id):
            raise BackupError("invalid Brain id", brain=brain.id)
    _ready(backup_dir)
    need = sum(_size(sqlite_path(url)) for url in (core_url, *(b.database_url for b in brains)))
    with work_folder(*_places(backup_dir, core_url), need=need) as tmp:
        databases: list[tuple[Path, str]] = []
        core_file = _snapshot(core_url, tmp / "core.db")
        if core_file is not None:
            databases.append((core_file, "core/core.db"))
        for brain in brains:
            snap = _snapshot(brain.database_url, tmp / f"{brain.id}.db")
            if snap is not None:
                databases.append((snap, f"brains/{brain.id}/brain.db"))
        manifest = {
            "format": 2,
            "database": "sqlite" if core_file else "external",
            "brains": [b.id for b in brains],
        }
        live = _live_members(core_file_dir(core_url) if core_file else None, brains)
        return _write_archive(databases, live, manifest, backup_dir, now)


def _live_members(data_dir: Path | None, brains: list[BrainSource]) -> Iterator[tuple[Path, str]]:
    """What a format-2 archive holds beside the databases, found while it is written."""
    if data_dir is not None:
        # the user profile every Brain reads (v0.0.3 Đợt 5, 5F table F1)
        profile = data_dir / PROFILE_FILE
        if profile.is_file() and not profile.is_symlink():
            yield profile, f"core/{PROFILE_FILE}"
        # version files of "Cải tiến có kiểm chứng" (5H), one server folder like
        # ma_nguon-mau: the database rows alone cannot read them back
        for file, name in _members(
            _files(data_dir / IMPROVEMENT_DIR),
            data_dir / IMPROVEMENT_DIR,
            f"core/{IMPROVEMENT_DIR}",
        ):
            if file.name.endswith(".enc") and not file.name.startswith("."):
                yield file, name
    for brain in brains:
        yield from _vault_members(brain.vault_dir, f"brains/{brain.id}/vault")
        if brain.git_dir is not None:
            yield from _members(
                _git_files(brain.git_dir), brain.git_dir, f"brains/{brain.id}/vault.git"
            )


def _ready(backup_dir: Path) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_dir, 0o700)  # nosemgrep  # owner-only folder, stricter than default


def _places(backup_dir: Path, database_url: str) -> list[Path]:
    """Where a backup puts its copies of the databases: on a disk, see :func:`work_folder`."""
    db_file = sqlite_path(database_url)
    return [backup_dir] if db_file is None else [backup_dir, db_file.parent]


def _size(db_file: Path | None) -> int:
    """Room a copy of the database takes at most (what its WAL holds included)."""
    total = 0
    for path in () if db_file is None else (db_file, Path(f"{db_file}-wal")):
        with contextlib.suppress(OSError):
            total += path.stat().st_size
    return total


def _snapshot(database_url: str, target: Path) -> Path | None:
    db_file = sqlite_path(database_url)
    if db_file is None:
        return None
    if not db_file.is_file():
        raise BackupError("database file not found", path=str(db_file))
    copy_sqlite(db_file, target)
    return target


def _members(files: Iterable[Path], root: Path, prefix: str) -> Iterator[tuple[Path, str]]:
    return ((f, f"{prefix}/{f.relative_to(root).as_posix()}") for f in files)


def _vault_members(vault_dir: Path, prefix: str) -> Iterator[tuple[Path, str]]:
    repo = vault_dir / ".git"
    if repo.is_symlink() or not repo.is_dir():
        yield from _members(_files(vault_dir), vault_dir, prefix)
        return
    yield from _members(_files(vault_dir, skip=".git"), vault_dir, prefix)
    yield from _members(_git_files(repo), vault_dir, prefix)


class _Reader:
    """Hands ``tarfile`` exactly the ``size`` bytes it was told and hashes them on the way. A
    file that grew ends where it did when it was opened; one that shrank is filled with zeros."""

    def __init__(self, handle: BinaryIO) -> None:
        self._handle = handle
        self.digest = hashlib.sha256()
        self.short = False

    def read(self, count: int = 0, /) -> bytes:
        data = self._handle.read(count)
        if len(data) < count:
            self.short = True
            data += bytes(count - len(data))
        self.digest.update(data)
        return data


def _add(tar: tarfile.TarFile, source: Path, arcname: str) -> dict[str, Any]:
    """Put ``source`` in the archive; returns its manifest entry, for the bytes that went in."""
    fd = hostos.open_fd(source, os.O_RDONLY | hostos.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        info = tar.gettarinfo(arcname=arcname, fileobj=handle)
        reader = _Reader(handle)
        tar.addfile(info, reader)
    if reader.short:
        logger.warning("backup: %s was cut short while it was read", arcname)
    return {"path": arcname, "size": info.size, "sha256": reader.digest.hexdigest()}


def _fill(
    raw: BinaryIO,
    databases: list[tuple[Path, str]],
    live: Iterable[tuple[Path, str]],
    manifest_extra: dict[str, Any],
    when: datetime,
) -> None:
    # dereference: two names of one file (hard links) are two files in the archive.
    with tarfile.open(fileobj=raw, mode="w:gz", compresslevel=_GZIP_LEVEL, dereference=True) as tar:
        entries = [_add(tar, source, arcname) for source, arcname in databases]
        for source, arcname in live:
            try:
                entries.append(_add(tar, source, arcname))
            except OSError as exc:
                if exc.errno not in _GONE:
                    raise
        manifest = {
            "format": manifest_extra["format"],
            "eve_version": __version__,
            "created": when.astimezone(UTC).isoformat(),
            **{k: v for k, v in manifest_extra.items() if k != "format"},
            "files": entries,
        }
        data = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
        info = tarfile.TarInfo("manifest.json")
        info.size = len(data)
        info.mode = 0o600
        tar.addfile(info, io.BytesIO(data))


def _write_archive(
    databases: list[tuple[Path, str]],
    live: Iterable[tuple[Path, str]],
    manifest_extra: dict[str, Any],
    backup_dir: Path,
    now: datetime | None,
) -> BackupFile:
    """``databases`` are copies of our own and must be there; a ``live`` file may be gone by the
    time its turn comes (a note was deleted, git packed its objects) and is then left out."""
    when = now or datetime.now(UTC)
    target = backup_dir / archive_name(when)
    while now is None and target.exists():  # two archives in one second: take the next one
        when += timedelta(seconds=1)
        target = backup_dir / archive_name(when)
    if target.exists():
        raise BackupError("an archive with this timestamp already exists", path=str(target))
    partial = backup_dir / f".{target.name}.partial"
    fd = hostos.open_fd(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as raw:
            _fill(raw, databases, live, manifest_extra, when)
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
