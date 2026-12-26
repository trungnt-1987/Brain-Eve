# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Restore a backup from the browser (v0.0.3 A5, owner decision C2).

Live data cannot be swapped while the server has it open, so a restore has two halves:

1. **Stage** (in the running server): verify a format-2 archive, extract it into
   ``<backups>/.khoi-phuc/<stamp>/``, put the keys from the recovery file beside it, and write
   ``<backups>/restore-pending.json``. Then the server stops; Docker starts it again.
2. **Apply** (``eve backup apply-restore``, run by the container entrypoint before migrations,
   and by ``eve serve``): move the current ``core.db`` and ``brains/`` into
   ``<data>/.truoc-khoi-phuc-<stamp>/`` and the current keys into
   ``<keys>/.truoc-khoi-phuc-<stamp>/``, then move the staged ones in. Nothing is deleted: the
   Backup screen offers "Quay lại dữ liệu trước khi khôi phục", which swaps them back the same
   way (``restore-undo.json``).

A swap can be cut off at any point (the power goes, a virus scanner holds a file on Windows).
Every part moves with one rename, and the request file says how far the swap got (``phase``), so
the next start goes on where this one stopped. Nothing may open the data in between.

Only the parts an archive holds are swapped; settings files beside them (GitHub sync, cloud
backup) stay as they are.
"""

from __future__ import annotations

import base64
import contextlib
import errno
import json
import logging
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from eve.auth.about import PROFILE_FILE
from eve.backup.archive import IMPROVEMENT_DIR, BackupError, extract_backup
from eve.brains.layout import valid_brain_id
from eve.core import hostos
from eve.core.config import Settings
from eve.core.errors import EveError

logger = logging.getLogger(__name__)

PENDING = "restore-pending.json"
UNDO = "restore-undo.json"
DONE = "restore-done.json"
STAGING = ".khoi-phuc"
BEFORE = ".truoc-khoi-phuc-"
MAX_RECOVERY_BYTES = 256 * 1024
#: What a restore replaces in the data folder.
PARTS = ("core.db", "core.db-wal", "core.db-shm", PROFILE_FILE, IMPROVEMENT_DIR, "brains")
#: How long a file another program holds is asked for again (Windows only).
HELD_TRIES, HELD_S = 20, 0.25
#: One restore is prepared at a time (owner screen and first setup alike).
_LOCK = threading.Lock()


class RestoreError(EveError):
    status_code = 422
    code = "restore_error"


@dataclass(frozen=True)
class RecoveryFile:
    """What the recovery file brings: the code and the keys of the machine that made it."""

    code: str
    master_key: str
    brain_keys: dict[str, str]


def read_recovery(raw: bytes) -> RecoveryFile:
    """Parse and check a "Tệp khoá khôi phục"."""
    from eve.backup.cloud import normalize_code

    if len(raw) > MAX_RECOVERY_BYTES:
        raise RestoreError("Tệp khoá khôi phục quá lớn.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise RestoreError("Đây không phải Tệp khoá khôi phục của Eve.") from exc
    if not isinstance(data, dict) or data.get("format") != "eve-recovery/1":
        raise RestoreError("Đây không phải Tệp khoá khôi phục của Eve.")
    code = normalize_code(str(data.get("code", "")))
    master = str(data.get("master_key", ""))
    keys = data.get("brain_keys") or {}
    if not code or not usable_key(master) or not isinstance(keys, dict):
        raise RestoreError("Tệp khoá khôi phục bị hỏng hoặc thiếu phần.")
    brain_keys = {}
    for brain_id, key in keys.items():
        if not valid_brain_id(str(brain_id)) or not usable_key(str(key)):
            raise RestoreError("Tệp khoá khôi phục có khoá bộ não không hợp lệ.")
        brain_keys[str(brain_id)] = str(key)
    return RecoveryFile(code=code, master_key=master, brain_keys=brain_keys)


def usable_key(text: str) -> bool:
    """One or more keys, as in ``master.key``."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or len(lines) > 10:
        return False
    try:
        for line in lines:
            Fernet(line.encode())
            base64.urlsafe_b64decode(line)
    except ValueError:
        return False
    return True


def has_key(path: Path) -> bool:
    """Whether the file is there and holds keys that can be used."""
    try:
        return usable_key(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return False


def _manifest(archive: Path) -> dict[str, Any]:
    with tarfile.open(archive, mode="r:gz") as tar:
        member = tar.extractfile("manifest.json")
        if member is None:
            raise RestoreError("Bản sao lưu thiếu manifest.")
        data = json.loads(member.read().decode("utf-8"))
    return data if isinstance(data, dict) else {}


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def pending(settings: Settings) -> dict[str, Any] | None:
    return _read(settings.resolved_backup_dir / PENDING)


def done(settings: Settings) -> dict[str, Any] | None:
    return _read(settings.resolved_backup_dir / DONE)


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(data, ensure_ascii=False))
        out.flush()
        os.fsync(out.fileno())  # the power may go: this file says where the data is
    os.chmod(tmp, 0o600)
    _held(lambda: os.replace(tmp, path))


def stage(
    settings: Settings,
    archive: Path,
    recovery: RecoveryFile | None,
    *,
    actor: str,
    source: str,
) -> dict[str, Any]:
    """Check and unpack ``archive`` beside the backups and mark it for the next start."""
    if not _LOCK.acquire(blocking=False):
        raise RestoreError("Đang có một lần khôi phục khác được chuẩn bị.")
    try:
        return _stage(settings, archive, recovery, actor=actor, source=source)
    finally:
        _LOCK.release()


def _stage(
    settings: Settings,
    archive: Path,
    recovery: RecoveryFile | None,
    *,
    actor: str,
    source: str,
) -> dict[str, Any]:
    backups = settings.resolved_backup_dir
    if pending(settings) is not None:
        raise RestoreError("Đã có một lần khôi phục đang chờ khởi động lại.")
    if _read(backups / UNDO) is not None:
        raise RestoreError("Đang chờ khởi động lại để quay lại dữ liệu trước khôi phục.")
    try:
        manifest = _manifest(archive)
    except (OSError, tarfile.TarError, ValueError, EOFError) as exc:
        # EOFError: gzip met the end of a cut-off file (a copy that did not finish, RB-N01).
        raise RestoreError("Không đọc được bản sao lưu.") from exc
    if manifest.get("format") != 2 or manifest.get("database") != "sqlite":
        raise RestoreError("Chỉ khôi phục được bản sao lưu từ v0.0.2 trở đi (định dạng 2).")
    brains = [str(b) for b in manifest.get("brains") or []]
    if not all(valid_brain_id(b) for b in brains):
        raise RestoreError("Bản sao lưu có mã bộ não không hợp lệ.")
    hostos.rmtree(backups / STAGING, ignore_errors=True)
    try:
        info = _unpack(settings, archive, recovery, brains)
        info |= {"actor": actor, "source": source}
        _to_disk(backups / STAGING)
        _write(backups / PENDING, info)
    except BaseException:
        # Also when the disk is full: half an archive would keep it full.
        hostos.rmtree(backups / STAGING, ignore_errors=True)
        raise
    return info


def _unpack(
    settings: Settings, archive: Path, recovery: RecoveryFile | None, brains: list[str]
) -> dict[str, Any]:
    stamp = _stamp()
    folder = settings.resolved_backup_dir / STAGING / stamp
    try:
        extract_backup(archive, folder / "data")
    except BackupError as exc:
        raise RestoreError("Bản sao lưu không qua được kiểm tra toàn vẹn.") from exc
    if not (folder / "data" / "core" / "core.db").is_file():
        raise RestoreError("Bản sao lưu thiếu cơ sở dữ liệu chung.")
    missing: list[str] = []
    if recovery is not None:
        keys = folder / "keys"
        (keys / "brains").mkdir(parents=True, mode=0o700)
        (keys / "master.key").write_text(recovery.master_key, encoding="utf-8", newline="\n")
        for brain_id, key in recovery.brain_keys.items():
            (keys / "brains" / f"{brain_id}.key").write_text(key, encoding="utf-8", newline="\n")
        for path in keys.rglob("*.key"):
            os.chmod(path, 0o600)
        missing = [b for b in brains if b not in recovery.brain_keys]
    else:
        # Same machine: its keys stay; every Brain of the archive must have a good one here.
        missing = [b for b in brains if not has_key(settings.brain_keys_dir / f"{b}.key")]
    if missing:
        raise RestoreError(
            f"Thiếu khoá của {len(missing)} bộ não trong bản sao lưu: cần Tệp khoá khôi phục "
            "tải sau khi các bộ não đó được tạo."
        )
    return {
        "stamp": stamp,
        "archive": archive.name,
        "keys": recovery is not None,
        "brains": len(brains),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _held(work: Callable[[], object]) -> None:
    """Do it, asking again for a file that another program holds for a moment."""
    for left in reversed(range(HELD_TRIES if hostos.WINDOWS else 1)):
        try:
            work()
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(HELD_S)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        hostos.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _to_disk(path: Path) -> None:
    """A copy is on the disk itself before the only other one goes away. On Windows, where that
    is asked file by file, the databases and the keys."""
    if sys.platform != "win32":
        os.sync()
        return
    for item in [path] if path.is_file() else path.rglob("*"):
        if item.suffix in (".db", ".key") and item.is_file():
            with contextlib.suppress(PermissionError), item.open("rb+") as handle:
                os.fsync(handle.fileno())  # the read-only files of git refuse


def _put(src: Path, dst: Path, *, keep: bool = False) -> None:
    """Move ``src`` to ``dst`` (or copy it, with ``keep``). ``dst`` appears whole or not at all,
    so one that is there already was put there before this swap was cut off."""
    if dst.exists() or not (src.exists() or src.is_symlink()):
        return
    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not keep:
        try:
            _held(lambda: os.replace(src, dst))
            return
        except OSError as exc:
            if exc.errno != errno.EXDEV:  # Docker: data and backups are two volumes
                raise
    part = dst.with_name(f".{dst.name}.dang-chep")
    _remove(part)
    if src.is_dir():
        shutil.copytree(src, part, symlinks=True)
    else:
        shutil.copy2(src, part)
    _to_disk(part)
    _held(lambda: os.replace(part, dst))
    if not keep:
        # All of it is at ``dst`` by now: what stays here is only in the way.
        with contextlib.suppress(OSError):
            _remove(src)


def _swap(
    settings: Settings,
    marker: Path,
    info: dict[str, Any],
    *,
    new_data: dict[str, Path],
    new_keys: Path | None,
    aside: str,
) -> tuple[Path, Path] | None:
    """Live data and keys go aside, the new ones come in; returns where the old ones went.
    ``marker`` is the request file: it keeps how far this got. Without ``new_keys`` the keys of
    this machine stay, with a copy beside the data they belong to. ``None``: the new data is
    gone, and what was there before is back."""
    data, key, brain_keys = (
        settings.data_dir,
        settings.resolved_master_key_file,
        settings.brain_keys_dir,
    )
    if not info.get("phase"):
        while any((place / f"{BEFORE}{aside}").exists() for place in (data, key.parent)):
            aside += "x"
        info |= {"phase": "out", "aside": aside}
        _write(marker, info)
    name = f"{BEFORE}{info['aside']}"
    old_data, old_keys = data / name, key.parent / name
    keys = ((key, old_keys / "master.key"), (brain_keys, old_keys / "brains"))
    arrived = info["phase"] == "in" and (data / "core.db").exists()
    if info["phase"] == "back" or (not arrived and not new_data["core.db"].exists()):
        info["phase"] = "back"  # cut off here, the next start must not take it for the new data
        _write(marker, info)
        for part in PARTS:
            _put(old_data / part, data / part)
        for live, old in keys:
            _put(old, live, keep=True)
        marker.unlink(missing_ok=True)
        logger.error("restore: the staged files are gone, the data from before is back")
        return None
    if info["phase"] == "out":
        for part in PARTS:
            _put(data / part, old_data / part)
        for live, old in keys:
            _put(live, old, keep=new_keys is None)
        info["phase"] = "in"
        _write(marker, info)
    for part, source in new_data.items():
        _put(source, data / part)
    if new_keys is not None:
        _put(new_keys / "master.key", key)
        _put(new_keys / "brains", brain_keys)
    else:
        brain_keys.mkdir(parents=True, exist_ok=True, mode=0o700)
    _end_sessions(data / "core.db")
    return old_data, old_keys


def _plain(name: str) -> bool:
    """A name Eve gives a folder of its own here: never a way out of it."""
    return re.fullmatch(r"\.?[A-Za-z0-9-]{1,120}", name) is not None


def swapping(settings: Settings) -> bool:
    """A swap was cut off: the data is in two places, and only a start may touch it."""
    backups = settings.resolved_backup_dir
    return any((_read(backups / name) or {}).get("phase") for name in (PENDING, UNDO))


def apply_pending(settings: Settings) -> str | None:
    """Swap staged data in (or back out). Runs before anything opens a database."""
    backups = settings.resolved_backup_dir
    for name in (PENDING, UNDO):
        if (backups / name).exists():
            _held((backups / name).read_bytes)  # held by another program is not "no request"
    info = pending(settings)
    undo = _read(backups / UNDO)
    if undo is not None and not (info or {}).get("phase"):
        if not undo.get("asked_at"):
            # Written by v0.1.27 or older, where asking always ended in an error answer and
            # left this file behind (QA1-002). The owner was told that nothing happened, so
            # nothing is swapped now; the Backup screen still offers going back.
            (backups / UNDO).unlink(missing_ok=True)
            logger.warning("restore undo: dropped a request left by an older version")
            return None
        return _undo(settings, undo)
    if info is None:
        # What a restore left that was cut off, or ran out of room, while it was prepared.
        hostos.rmtree(backups / STAGING, ignore_errors=True)
        return None
    stamp = str(info.get("stamp", ""))
    if not _plain(stamp) or not _plain(str(info.get("aside", stamp))):
        (backups / PENDING).unlink(missing_ok=True)
        logger.error("restore: this request was not written by Eve, nothing swapped")
        return None
    folder = backups / STAGING / stamp
    core = folder / "data" / "core"
    with_keys = info.get("keys") is True
    if not info.get("phase"):
        if not (core / "core.db").is_file():
            (backups / PENDING).unlink(missing_ok=True)
            logger.error("restore: staged files are gone, nothing swapped")
            return None
        if not with_keys and not settings.resolved_master_key_file.is_file():
            (backups / PENDING).unlink(missing_ok=True)
            logger.error("restore: this machine has no master key to keep, nothing swapped")
            return None
    old = _swap(
        settings,
        backups / PENDING,
        info,
        new_data={
            "core.db": core / "core.db",
            PROFILE_FILE: core / PROFILE_FILE,
            IMPROVEMENT_DIR: core / IMPROVEMENT_DIR,
            "brains": folder / "data" / "brains",
        },
        new_keys=folder / "keys" if with_keys else None,
        aside=stamp,
    )
    if old is None:
        return None
    result = {k: v for k, v in info.items() if k not in ("phase", "aside")}
    _write(backups / DONE, {**result, "old_data": old[0].name, "old_keys": old[1].name})
    (backups / PENDING).unlink(missing_ok=True)
    hostos.rmtree(backups / STAGING, ignore_errors=True)
    logger.warning("restore applied", extra={"archive": info.get("archive")})
    return str(info.get("archive"))


def _end_sessions(db: Path) -> None:
    """Sign every device out of the restored data: a session revoked after the archive was made
    must not come back (security review 2E, finding 3)."""
    try:
        with contextlib.closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("DELETE FROM auth_sessions")
    except (sqlite3.Error, ValueError):  # ValueError: a damaged name that is not UTF-8
        logger.exception("restore: could not end the restored sessions")


def ask_undo(settings: Settings, *, actor: str) -> dict[str, Any]:
    """Mark the last restore to be taken back at the next start."""
    if pending(settings) is not None:
        raise RestoreError("Đang có một lần khôi phục chờ khởi động lại.")
    info = done(settings)
    if info is None or not (settings.data_dir / str(info.get("old_data", "-"))).is_dir():
        raise RestoreError("Không còn dữ liệu trước lần khôi phục để quay lại.")
    asked = datetime.now(UTC).isoformat(timespec="seconds")
    _write(settings.resolved_backup_dir / UNDO, {**info, "undo_actor": actor, "asked_at": asked})
    return info


def unstage(settings: Settings) -> None:
    """Forget a restore or an undo that waits for a restart which is not coming: nothing may
    be swapped at some later start without the owner knowing (QA1-002). Live data is untouched;
    the data from before a finished restore stays where it is, so the undo can be asked again.
    One that was cut off half way cannot be forgotten: the next start finishes it."""
    if swapping(settings):
        return
    backups = settings.resolved_backup_dir
    (backups / UNDO).unlink(missing_ok=True)
    if (backups / PENDING).is_file():
        (backups / PENDING).unlink(missing_ok=True)
        hostos.rmtree(backups / STAGING, ignore_errors=True)


def _undo(settings: Settings, info: dict[str, Any]) -> str | None:
    backups = settings.resolved_backup_dir
    old_data = settings.data_dir / str(info.get("old_data", ""))
    old_keys = settings.resolved_master_key_file.parent / str(info.get("old_keys", ""))
    names = [str(info.get(key, "")) for key in ("old_data", "old_keys", "aside") if key in info]
    if (
        not all(_plain(name) for name in names)
        or not old_data.name.startswith(BEFORE)
        or not (info.get("phase") or (old_data / "core.db").is_file())
    ):
        (backups / UNDO).unlink(missing_ok=True)
        logger.error("restore undo: the data from before is gone")
        return None
    # What the restore brought is kept aside too, never deleted.
    swapped = _swap(
        settings,
        backups / UNDO,
        info,
        new_data={
            name: old_data / name for name in ("core.db", PROFILE_FILE, IMPROVEMENT_DIR, "brains")
        },
        new_keys=old_keys
        if (old_keys / "master.key").exists() or info.get("phase") == "in"
        else None,
        aside=f"{_stamp()}-da-khoi-phuc",
    )
    if swapped is None:
        return None
    with contextlib.suppress(OSError):
        old_data.rmdir()
        old_keys.rmdir()
    (backups / DONE).unlink(missing_ok=True)
    (backups / UNDO).unlink(missing_ok=True)
    logger.warning("restore taken back")
    return "undo"
