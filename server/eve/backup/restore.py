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

Only the parts an archive holds are swapped; settings files beside them (GitHub sync, cloud
backup) stay as they are.
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import shutil
import sqlite3
import tarfile
import threading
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
    except (UnicodeDecodeError, ValueError) as exc:
        raise RestoreError("Đây không phải Tệp khoá khôi phục của Eve.") from exc
    if not isinstance(data, dict) or data.get("format") != "eve-recovery/1":
        raise RestoreError("Đây không phải Tệp khoá khôi phục của Eve.")
    code = normalize_code(str(data.get("code", "")))
    master = str(data.get("master_key", ""))
    keys = data.get("brain_keys") or {}
    if not code or not _fernet_lines(master) or not isinstance(keys, dict):
        raise RestoreError("Tệp khoá khôi phục bị hỏng hoặc thiếu phần.")
    brain_keys = {}
    for brain_id, key in keys.items():
        if not valid_brain_id(str(brain_id)) or not _fernet_lines(str(key)):
            raise RestoreError("Tệp khoá khôi phục có khoá bộ não không hợp lệ.")
        brain_keys[str(brain_id)] = str(key)
    return RecoveryFile(code=code, master_key=master, brain_keys=brain_keys)


def _fernet_lines(text: str) -> bool:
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
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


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
    stamp = _stamp()
    folder = backups / STAGING / stamp
    hostos.rmtree(backups / STAGING, ignore_errors=True)
    try:
        extract_backup(archive, folder / "data")
    except BackupError as exc:
        hostos.rmtree(folder, ignore_errors=True)
        raise RestoreError("Bản sao lưu không qua được kiểm tra toàn vẹn.") from exc
    if not (folder / "data" / "core" / "core.db").is_file():
        hostos.rmtree(folder, ignore_errors=True)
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
        # Same machine: its keys stay; every Brain of the archive must have one here.
        missing = [b for b in brains if not (settings.brain_keys_dir / f"{b}.key").is_file()]
    if missing:
        hostos.rmtree(folder, ignore_errors=True)
        raise RestoreError(
            f"Thiếu khoá của {len(missing)} bộ não trong bản sao lưu: cần Tệp khoá khôi phục "
            "tải sau khi các bộ não đó được tạo."
        )
    info = {
        "stamp": stamp,
        "archive": archive.name,
        "keys": recovery is not None,
        "brains": len(brains),
        "actor": actor,
        "source": source,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    _write(backups / PENDING, info)
    return info


def _move(src: Path, dst: Path) -> None:
    if src.exists() or src.is_symlink():
        dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.move(str(src), str(dst))


def _swap_out(settings: Settings, stamp: str) -> tuple[Path, Path]:
    """Move the live data and keys aside; return where they went."""
    data, keys = settings.data_dir, settings.resolved_master_key_file.parent
    old_data, old_keys = data / f"{BEFORE}{stamp}", keys / f"{BEFORE}{stamp}"
    for name in ("core.db", "core.db-wal", "core.db-shm", PROFILE_FILE, IMPROVEMENT_DIR, "brains"):
        _move(data / name, old_data / name)
    _move(settings.resolved_master_key_file, old_keys / "master.key")
    _move(settings.brain_keys_dir, old_keys / "brains")
    return old_data, old_keys


def apply_pending(settings: Settings) -> str | None:
    """Swap staged data in (or back out). Runs before anything opens a database."""
    backups = settings.resolved_backup_dir
    undo = _read(backups / UNDO)
    if undo is not None:
        if not undo.get("asked_at"):
            # Written by v0.1.27 or older, where asking always ended in an error answer and
            # left this file behind (QA1-002). The owner was told that nothing happened, so
            # nothing is swapped now; the Backup screen still offers going back.
            (backups / UNDO).unlink(missing_ok=True)
            logger.warning("restore undo: dropped a request left by an older version")
            return None
        return _undo(settings, undo)
    info = pending(settings)
    if info is None:
        return None
    stamp = str(info.get("stamp", ""))
    folder = backups / STAGING / stamp
    if not stamp or not (folder / "data" / "core" / "core.db").is_file():
        (backups / PENDING).unlink(missing_ok=True)
        logger.error("restore: staged files are gone, nothing swapped")
        return None
    same_machine = not (folder / "keys").is_dir()
    if same_machine and not settings.resolved_master_key_file.is_file():
        (backups / PENDING).unlink(missing_ok=True)
        logger.error("restore: this machine has no master key to keep, nothing swapped")
        return None
    old_data, old_keys = _swap_out(settings, stamp)
    data = settings.data_dir
    _move(folder / "data" / "core" / "core.db", data / "core.db")
    _move(folder / "data" / "core" / PROFILE_FILE, data / PROFILE_FILE)
    _move(folder / "data" / "core" / IMPROVEMENT_DIR, data / IMPROVEMENT_DIR)
    _move(folder / "data" / "brains", data / "brains")
    if (folder / "keys").is_dir():
        _move(folder / "keys" / "master.key", settings.resolved_master_key_file)
        _move(folder / "keys" / "brains", settings.brain_keys_dir)
    else:
        # Same machine: the keys come back as they were.
        settings.brain_keys_dir.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copy2(old_keys / "master.key", settings.resolved_master_key_file)
        if (old_keys / "brains").is_dir():
            shutil.copytree(old_keys / "brains", settings.brain_keys_dir, dirs_exist_ok=True)
        else:
            settings.brain_keys_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    _end_sessions(data / "core.db")
    hostos.rmtree(backups / STAGING, ignore_errors=True)
    result = {**info, "old_data": old_data.name, "old_keys": old_keys.name}
    _write(backups / DONE, result)
    (backups / PENDING).unlink(missing_ok=True)
    logger.warning("restore applied", extra={"archive": info.get("archive")})
    return str(info.get("archive"))


def _end_sessions(db: Path) -> None:
    """Sign every device out of the restored data: a session revoked after the archive was made
    must not come back (security review 2E, finding 3)."""
    try:
        with contextlib.closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("DELETE FROM auth_sessions")
    except sqlite3.Error:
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
    the data from before a finished restore stays where it is, so the undo can be asked again."""
    backups = settings.resolved_backup_dir
    (backups / UNDO).unlink(missing_ok=True)
    if (backups / PENDING).is_file():
        (backups / PENDING).unlink(missing_ok=True)
        hostos.rmtree(backups / STAGING, ignore_errors=True)


def _undo(settings: Settings, info: dict[str, Any]) -> str | None:
    backups = settings.resolved_backup_dir
    old_data = settings.data_dir / str(info.get("old_data", ""))
    old_keys = settings.resolved_master_key_file.parent / str(info.get("old_keys", ""))
    (backups / UNDO).unlink(missing_ok=True)
    if not old_data.name.startswith(BEFORE) or not (old_data / "core.db").is_file():
        logger.error("restore undo: the data from before is gone")
        return None
    # What the restore brought is kept aside too, never deleted.
    _swap_out(settings, f"{_stamp()}-da-khoi-phuc")
    _move(old_data / "core.db", settings.data_dir / "core.db")
    _move(old_data / PROFILE_FILE, settings.data_dir / PROFILE_FILE)
    _move(old_data / IMPROVEMENT_DIR, settings.data_dir / IMPROVEMENT_DIR)
    _move(old_data / "brains", settings.data_dir / "brains")
    _move(old_keys / "master.key", settings.resolved_master_key_file)
    _move(old_keys / "brains", settings.brain_keys_dir)
    with contextlib.suppress(OSError):
        old_data.rmdir()
        old_keys.rmdir()
    _end_sessions(settings.data_dir / "core.db")
    (backups / DONE).unlink(missing_ok=True)
    logger.warning("restore taken back")
    return "undo"
