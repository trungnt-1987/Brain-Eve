# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Hệ thống > Cập nhật (M9 PR11a, round 13; ADR 0013).

Eve never runs git or Docker and has no rights on the host. A separate updater runs on the
host (``deploy/updater/eve_updater.py``, started by systemd) and is the only part that asks
GitHub. Two folders join them:

* the **state folder**, mounted read-only: the updater writes ``status.json`` there, with
  what it found and the release notes it took from ``CHANGELOG.md`` of each release tag;
* the **request folder**, the only place Eve writes: one small JSON file for each "check
  again". The updater treats every file there as untrusted input.

The page shows the version that runs and the releases out there, and the owner can ask for
a fresh check. "Update now" and "Back to the previous version" (PR11b) leave a request for
the updater's apply step the same way; see :mod:`eve.system.apply`.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import stat
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select

from eve import __version__
from eve.core import hostos
from eve.core.db import Database
from eve.core.errors import ConflictError, RateLimitedError
from eve.security.models import AuditEvent
from eve.system import about
from eve.system.apply import (
    APPLY_REQUEST_NAME,
    ApplyRead,
    ApplyView,
    Blocked,
    HistoryEntry,
    read_apply,
)

logger = logging.getLogger("eve.system.updates")

STATUS_NAME = "status.json"
#: A status file larger than this is not read at all.
MAX_STATUS_BYTES = 1_000_000
#: The request folder never holds more than this many files from Eve.
MAX_REQUEST_FILES = 20
#: Releases kept from the state file (the updater writes at most this many).
MAX_RELEASES = 10
#: The owner may ask for a fresh check this often.
CHECK_EVERY_SECONDS = 30.0

#: Stable release tags only (round 13 U6): no "-rc", no build suffix.
TAG_PATTERN = r"^eve-v(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$"
VERSION_PATTERN = r"^(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$"
COMMIT_PATTERN = r"^[0-9a-f]{7,40}$"
#: Used with fullmatch only: "$" would also accept a name ending in a newline (review N2).
REQUEST_NAME = re.compile(r"check-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.json")
_SEMVER = re.compile(
    r"^(\d{1,4})\.(\d{1,4})\.(\d{1,4})(?:-([0-9A-Za-z.-]{1,40}))?(?:\+[0-9A-Za-z.-]{1,40})?$"
)
SectionKind = Literal["features", "fixes", "security", "notes", "other"]
#: What the updater says went wrong in its last check. Anything else reads as "internal".
CHECK_ERRORS: tuple[str, ...] = (
    "fetch_failed",
    "no_branch",
    "git_failed",
    "changelog_unreadable",
    "tag_rejected",
    "tag_moved",
    "internal",
)


def _clean(text: str) -> str:
    """One line of text without control or format characters (bidi overrides that make text
    read differently from what it is, zero-width characters) or line separators: release notes
    come from repository files (security review PR11a, N1)."""
    text = re.sub(r"\s+", " ", text)
    return "".join(
        c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp")
    ).strip()


class _Model(BaseModel):
    # A newer updater may add fields; they are ignored, never shown.
    model_config = ConfigDict(extra="ignore", frozen=True)


class ReleaseItem(_Model):
    """One change: the bold title of a CHANGELOG bullet and its first sentence."""

    title: str = Field(max_length=200)
    summary: str = Field(default="", max_length=500)

    @field_validator("title", "summary")
    @classmethod
    def _safe(cls, value: str) -> str:
        return _clean(value)


class ReleaseSection(_Model):
    """A ``###`` heading of the release in CHANGELOG.md."""

    kind: SectionKind
    title: str = Field(max_length=80)
    items: list[ReleaseItem] = Field(default_factory=list, max_length=200)

    @field_validator("title")
    @classmethod
    def _safe(cls, value: str) -> str:
        return _clean(value)


class Release(_Model):
    """A stable release tag on the ``eve`` branch, with its notes."""

    tag: str = Field(pattern=TAG_PATTERN)
    version: str = Field(pattern=VERSION_PATTERN)
    commit: str = Field(pattern=COMMIT_PATTERN)
    released_on: date | None = Field(default=None, alias="date")
    sections: list[ReleaseSection] = Field(default_factory=list, max_length=12)
    #: Database changes (new migration files) between the host's checkout and this tag;
    #: ``None`` when the tag is not newer or the updater could not tell.
    migrations: int | None = Field(default=None, ge=0, le=999)
    #: The tag is signed with a key pinned on the host (PR11b). The apply step checks it again.
    signed: bool = False

    @model_validator(mode="after")
    def _same_number(self) -> Release:
        if self.tag != f"eve-v{self.version}":
            raise ValueError("tag and version differ")
        return self


class CheckOutcome(_Model):
    ok: bool
    error: str | None = Field(default=None, max_length=40)

    @field_validator("error")
    @classmethod
    def _known(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value if value in CHECK_ERRORS else "internal"


class UpdaterStatus(_Model):
    """``status.json``, as the updater writes it (schema 1, ADR 0013)."""

    schema_version: Literal[1] = Field(alias="schema")
    updater: str = Field(default="", max_length=40, pattern=r"^[0-9A-Za-z.+-]*$")
    checked_at: datetime
    check: CheckOutcome
    host_commit: str | None = Field(default=None, pattern=COMMIT_PATTERN)
    releases: list[Release] = Field(default_factory=list, max_length=MAX_RELEASES)

    @field_validator("releases", mode="before")
    @classmethod
    def _each(cls, value: Any) -> Any:
        """One release that does not fit is left out, not the whole file (review L4)."""
        if not isinstance(value, list):
            return value
        kept: list[Release] = []
        for raw in value[: 4 * MAX_RELEASES]:
            try:
                kept.append(Release.model_validate(raw))
            except ValidationError:
                logger.warning("updater status file: a release does not fit and is left out")
            if len(kept) == MAX_RELEASES:
                break
        return kept

    @field_validator("checked_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)


Problem = Literal["unreadable", "too_large"]


@dataclass(frozen=True)
class StatusRead:
    """What the state folder holds: nothing (updater not installed), a status, or a problem."""

    installed: bool
    status: UpdaterStatus | None = None
    problem: Problem | None = None


def version_key(text: str) -> tuple[int, int, int, int] | None:
    """Order of versions: ``0.0.1-dev`` comes before ``0.0.1``, which comes before ``0.0.2``."""
    match = _SEMVER.match(text.strip())
    if match is None:
        return None
    major, minor, patch, pre = match.groups()
    return int(major), int(minor), int(patch), 0 if pre else 1


def _order(release: Release) -> tuple[int, int, int, int]:
    # A release always parses: its version is checked against VERSION_PATTERN.
    return version_key(release.version) or (0, 0, 0, 0)


def read_status(folder: Path | None) -> StatusRead:
    """Read ``status.json`` from the state folder without following a link or blocking on a
    pipe. Nothing of the file's content is logged or echoed when it does not fit."""
    if folder is None:
        return StatusRead(installed=False)
    path = folder / STATUS_NAME
    flags = os.O_RDONLY | hostos.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = hostos.open_fd(path, flags)
    except FileNotFoundError:
        return StatusRead(installed=False)
    except OSError:
        logger.warning("updater status file cannot be opened")
        return StatusRead(installed=True, problem="unreadable")
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        logger.warning("updater status file is not a regular file")
        return StatusRead(installed=True, problem="unreadable")
    if info.st_size > MAX_STATUS_BYTES:
        os.close(fd)
        logger.warning("updater status file is too large")
        return StatusRead(installed=True, problem="too_large")
    with os.fdopen(fd, "rb") as handle:
        raw = handle.read(MAX_STATUS_BYTES + 1)
    if len(raw) > MAX_STATUS_BYTES:
        return StatusRead(installed=True, problem="too_large")
    try:
        status = UpdaterStatus.model_validate_json(raw)
    except ValidationError:
        logger.warning("updater status file does not match schema 1")
        return StatusRead(installed=True, problem="unreadable")
    return StatusRead(installed=True, status=status)


@dataclass(frozen=True)
class Running:
    """The server that answers: its version, commit and build time."""

    version: str
    commit: str | None
    built_at: datetime | None
    #: The release tag whose commit this build was made from, if any.
    tag: str | None


@dataclass(frozen=True)
class UpdateView:
    """Everything the Update page shows."""

    installed: bool
    problem: Problem | None
    running: Running
    checked_at: datetime | None
    check_ok: bool | None
    check_error: str | None
    latest: Release | None
    available: bool
    #: Releases newer than the running version, newest first ("what the update brings").
    newer: list[Release]
    #: Releases up to the running version, newest first ("earlier versions").
    earlier: list[Release]
    #: Every release in the list is newer and the list is full: the server is more than
    #: MAX_RELEASES behind, so the notes of the oldest new releases are not in it (B4).
    more_newer: bool
    pending_check: bool
    can_check: bool
    apply: ApplyView


class UpdaterNotInstalledError(ConflictError):
    """The request folder is missing or Eve cannot write to it."""

    code = "updater_not_installed"


class UpdaterBusyError(ConflictError):
    """The request folder is full: the updater does not take the requests."""

    code = "updater_busy"


class UpdateBlockedError(ConflictError):
    """ "Cập nhật ngay" or "Quay lại bản trước" cannot be asked for now; ``reason`` says why
    (one of :data:`eve.system.apply.Blocked`, or ``not_latest`` / ``no_rollback``)."""

    code = "update_blocked"

    def __init__(self, reason: str) -> None:
        super().__init__(f"the update cannot be asked for now: {reason}", reason=reason)
        self.reason = reason


#: A run whose progress has not moved for this long is taken as cut short (the service's own
#: limit is 2 h); the apply step records it as "interrupted" at its next start.
RUN_STALE_SECONDS = 2 * 3600 + 600
#: The apply step drops requests older than this; Eve removes its own after the same time.
APPLY_REQUEST_MAX_AGE = 15 * 60


@dataclass
class UpdateService:
    """Reads the updater's state and leaves "check again" requests for it."""

    state_dir: Path | None
    requests_dir: Path | None
    build: Callable[[], about.Build] = about.build_stamp
    clock: Callable[[], float] = time.monotonic
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _last_check: float | None = field(default=None, repr=False)
    _cache: tuple[tuple[int, int, int], StatusRead] | None = field(default=None, repr=False)
    _apply_cache: tuple[tuple[int, int, int], ApplyRead] | None = field(default=None, repr=False)
    wall: Callable[[], datetime] = field(default=lambda: datetime.now(UTC), repr=False)

    # ------------------------------------------------------------------ reading
    def read(self) -> StatusRead:
        """``status.json``, parsed again only when the file changed."""
        if self.state_dir is None:
            return StatusRead(installed=False)
        try:
            info = os.stat(self.state_dir / STATUS_NAME, follow_symlinks=False)
            key = (info.st_ino, info.st_size, info.st_mtime_ns)
        except OSError:
            key = None
        with self._lock:
            if key is not None and self._cache is not None and self._cache[0] == key:
                return self._cache[1]
        result = read_status(self.state_dir)
        with self._lock:
            self._cache = (key, result) if key is not None else None
        return result

    def read_apply(self) -> ApplyRead:
        """``apply.json``, parsed again only when the file changed."""
        if self.state_dir is None:
            return ApplyRead(installed=False)
        try:
            info = os.stat(self.state_dir / "apply.json", follow_symlinks=False)
            key = (info.st_ino, info.st_size, info.st_mtime_ns)
        except OSError:
            key = None
        with self._lock:
            if key is not None and self._apply_cache is not None and self._apply_cache[0] == key:
                return self._apply_cache[1]
        result = read_apply(self.state_dir)
        with self._lock:
            self._apply_cache = (key, result) if key is not None else None
        return result

    def _apply_requests(self) -> list[tuple[str, float]]:
        """Eve's update and rollback requests waiting in the folder, with their age."""
        if self.requests_dir is None:
            return []
        found: list[tuple[str, float]] = []
        now = time.time()
        try:
            with os.scandir(self.requests_dir) as entries:
                for entry in entries:
                    if APPLY_REQUEST_NAME.fullmatch(entry.name):
                        try:
                            age = now - entry.stat(follow_symlinks=False).st_mtime
                        except OSError:
                            continue
                        found.append((entry.name, age))
        except OSError:
            return []
        return found

    def pending_apply(self) -> bool:
        """An update or rollback request of Eve waits, young enough for the apply step."""
        return any(age <= APPLY_REQUEST_MAX_AGE for _, age in self._apply_requests())

    def _drop_stale_apply(self) -> None:
        """Requests the apply step would ignore anyway (it did not run in 15 minutes)."""
        if self.requests_dir is None:
            return
        for name, age in self._apply_requests():
            if age > APPLY_REQUEST_MAX_AGE:
                with contextlib.suppress(OSError):
                    os.unlink(self.requests_dir / name)

    def apply_view(self, newest: Release | None) -> ApplyView:
        """Whether "Cập nhật ngay" (to ``newest``) and "Quay lại bản trước" can be used now."""
        read = self.read_apply()
        status = read.status
        now = self.wall()
        run = status.run if status else None
        running = bool(
            run is not None
            and run.state == "running"
            and (moved := run.updated_at or run.started_at) is not None
            and now - moved < timedelta(seconds=RUN_STALE_SECONDS)
        )
        pending = self.pending_apply()
        cooldown = status.cooldown_until if status else None
        common: Blocked | None = None
        if not read.installed:
            common = "apply_missing"
        elif status is None:
            common = "apply_unreadable"
        elif not self.can_check():
            common = "no_folder"
        elif not status.ready:
            common = cast(Blocked, status.problem or "docker")
        elif running:
            common = "running"
        elif pending:
            common = "pending"
        elif cooldown is not None and now < cooldown:
            common = "cooldown"
        update_blocked: Blocked | None
        if newest is None:
            update_blocked = "no_update"
        elif common is not None:
            update_blocked = common
        elif not newest.signed:
            update_blocked = "not_signed"
        else:
            update_blocked = None
        offer = status.rollback if status else None
        if offer is not None and offer.until <= now:
            offer = None
        return ApplyView(
            installed=read.installed,
            ready=bool(status and status.ready),
            update_blocked=update_blocked,
            rollback_blocked=common if offer is not None else None,
            pending=pending,
            cooldown_until=cooldown,
            run=run if run is None or run.state == "done" or running else None,
            history=list(status.history) if status else [],
            rollback=offer,
            warnings=list(status.warnings) if status else [],
        )

    def pending_check(self) -> bool:
        """A request of Eve still waits in the request folder."""
        if self.requests_dir is None:
            return False
        try:
            return any(
                REQUEST_NAME.fullmatch(entry.name) for entry in os.scandir(self.requests_dir)
            )
        except OSError:
            return False

    def can_check(self) -> bool:
        """The request folder exists and Eve may write there."""
        folder = self.requests_dir
        return folder is not None and folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)

    def view(self) -> UpdateView:
        read = self.read()
        build = self.build()
        status = read.status
        releases = sorted(status.releases if status else [], key=_order, reverse=True)
        running_key = version_key(__version__)
        newer = [r for r in releases if running_key is not None and _order(r) > running_key]
        earlier = [r for r in releases if r not in newer]
        tag = None
        if build.commit:
            tag = next((r.tag for r in releases if r.commit.startswith(build.commit)), None)
        latest = releases[0] if releases else None
        return UpdateView(
            installed=read.installed,
            problem=read.problem,
            running=Running(__version__, build.commit, build.built_at, tag),
            checked_at=status.checked_at if status else None,
            check_ok=status.check.ok if status else None,
            check_error=status.check.error if status else None,
            latest=latest,
            available=bool(newer),
            newer=newer,
            earlier=earlier,
            more_newer=bool(newer) and not earlier and len(releases) >= MAX_RELEASES,
            pending_check=self.pending_check(),
            can_check=self.can_check(),
            apply=self.apply_view(newer[0] if newer else None),
        )

    # ------------------------------------------------------------------ requests
    def request_check(self, actor: str) -> tuple[str, bool]:
        """Leave a "check again" request for the updater; ``(id, made)``.

        A request that already waits is reused (``made`` false). Requests come at most every
        :data:`CHECK_EVERY_SECONDS`, and the folder never holds more than
        :data:`MAX_REQUEST_FILES` files, whatever happens on the host side.
        """
        folder = self.requests_dir
        if folder is None or not self.can_check():
            raise UpdaterNotInstalledError("the updater is not installed on this server")
        with self._lock:
            try:
                names = [entry.name for entry in os.scandir(folder)]
            except OSError as exc:
                raise UpdaterNotInstalledError("the request folder cannot be read") from exc
            waiting = sorted(n for n in names if REQUEST_NAME.fullmatch(n))
            if waiting:
                return waiting[0][len("check-") : -len(".json")], False
            now = self.clock()
            if self._last_check is not None and now - self._last_check < CHECK_EVERY_SECONDS:
                raise RateLimitedError("a check was asked for a moment ago")
            # Folders the updater set aside (".bad-*") wait for the owner; they do not count.
            if sum(1 for n in names if not n.startswith(".bad-")) >= MAX_REQUEST_FILES:
                raise UpdaterBusyError("the request folder is full")
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            ident = f"{stamp}-{secrets.token_hex(4)}"
            body = json.dumps(
                {
                    "schema": 1,
                    "action": "check",
                    "id": ident,
                    "requested_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "by": actor[:64],
                },
                ensure_ascii=True,
            ).encode("ascii")
            self._write(folder, f"check-{ident}.json", body)
            self._last_check = now
        return ident, True

    def request_update(self, actor: str, tag: str, commit: str) -> str:
        """Leave "Cập nhật ngay" for the apply step, to the newest release; its id.

        Checked here so the owner hears at once why not; the apply step checks it all again
        from the repository and the host, never from this request."""
        self.check_update(tag, commit)
        return self._leave("update", actor, {"tag": tag, "commit": commit})

    def request_rollback(self, actor: str, update_id: str) -> str:
        """Leave "Quay lại bản trước" for the apply step; its id."""
        self.check_rollback(update_id)
        return self._leave("rollback", actor, {"update_id": update_id})

    def check_update(self, tag: str, commit: str) -> None:
        """The checks of :meth:`request_update` alone, before the TOTP code is spent."""
        view = self.view()
        newest = view.newer[0] if view.newer else None
        if newest is None or newest.tag != tag or newest.commit != commit:
            raise UpdateBlockedError("not_latest")
        if view.apply.update_blocked is not None:
            raise UpdateBlockedError(view.apply.update_blocked)

    def check_rollback(self, update_id: str) -> None:
        """The checks of :meth:`request_rollback` alone, before the TOTP code is spent."""
        apply = self.view().apply
        if apply.rollback is None or apply.rollback.update_id != update_id:
            raise UpdateBlockedError("no_rollback")
        if apply.rollback_blocked is not None:
            raise UpdateBlockedError(apply.rollback_blocked)

    def _leave(self, action: str, actor: str, fields: dict[str, str]) -> str:
        folder = self.requests_dir
        if folder is None or not self.can_check():
            raise UpdaterNotInstalledError("the updater is not installed on this server")
        with self._lock:
            self._drop_stale_apply()
            try:
                names = [entry.name for entry in os.scandir(folder)]
            except OSError as exc:
                raise UpdaterNotInstalledError("the request folder cannot be read") from exc
            if any(APPLY_REQUEST_NAME.fullmatch(n) for n in names):
                raise UpdateBlockedError("pending")  # two owners' tabs pressing at once
            if sum(1 for n in names if not n.startswith(".bad-")) >= MAX_REQUEST_FILES:
                raise UpdaterBusyError("the request folder is full")
            now = self.wall()
            ident = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
            body = json.dumps(
                {
                    "schema": 1,
                    "action": action,
                    "id": ident,
                    "requested_at": now.isoformat(timespec="seconds"),
                    "by": actor[:64],
                    **fields,
                },
                ensure_ascii=True,
            ).encode("ascii")
            self._write(folder, f"{action}-{ident}.json", body)
        return ident

    @staticmethod
    def _write(folder: Path, name: str, body: bytes) -> None:
        """Write next to the target under a dot name, then rename: the updater only ever sees a
        whole file. Mode 0644: the updater runs as another user and only needs to read it."""
        temp = folder / f".{name}.{secrets.token_hex(4)}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | hostos.O_NOFOLLOW
        try:
            fd = hostos.open_fd(temp, flags, 0o644)
            try:
                os.write(fd, body)
                if not hostos.WINDOWS:  # files take the folder's access list there
                    os.fchmod(fd, 0o644)
                os.fsync(fd)
            finally:
                os.close(fd)
            hostos.replace(temp, folder / name)
        except OSError as exc:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise UpdaterNotInstalledError("Eve cannot write to the request folder") from exc


def announced(db: Database, tag: str) -> bool:
    """A notice about this release was sent already (the audit trail is the record)."""
    stmt = (
        select(AuditEvent.id)
        .where(AuditEvent.action == "system.update_available", AuditEvent.target == tag)
        .limit(1)
    )
    with db.session() as session:
        return session.scalars(stmt).first() is not None


#: Fixed words of the bell notice: no text of the repository goes into a notice under Eve's
#: name, which may also reach the phone or a messaging channel (security review PR11a, L5).
NOTICE_KINDS: tuple[tuple[str, str], ...] = (
    ("features", "Tính năng"),
    ("fixes", "Sửa lỗi"),
    ("security", "Bảo mật"),
)


def notice_text(release: Release, count: int, *, on_windows: bool = False) -> tuple[str, str]:
    """Title and body of the bell notice for a new release (round 13 U3, U8)."""
    title = f"Eve có bản mới v{release.version}"
    lines = []
    if count > 1:
        lines.append(f"Có {count} bản mới kể từ bản đang chạy.")
    for kind, label in NOTICE_KINDS:
        items = sum(len(s.items) for s in release.sections if s.kind == kind)
        if items:
            lines.append(f"- {label}: {items} mục")
    where = "Cài đặt > Eve trên Windows" if on_windows else "Hệ thống > Cập nhật"
    lines.append(f"Xem chi tiết và cập nhật ở {where}.")
    return title, "\n".join(lines)


def result_announced(db: Database, run_id: str) -> bool:
    """The end of this update or rollback was told already."""
    stmt = (
        select(AuditEvent.id)
        .where(AuditEvent.action == "system.update_result", AuditEvent.target == run_id)
        .limit(1)
    )
    with db.session() as session:
        return session.scalars(stmt).first() is not None


#: Fixed words for how a run ended (no text from the host goes into a notice, review L5).
_RESULT_WORDS: dict[str, str] = {
    "success": "đã xong",
    "refused": "không được thực hiện",
    "failed": "không thành công, Eve vẫn chạy bản cũ",
    "reverted": "không thành công, Eve đã tự quay lại bản cũ và dữ liệu cũ",
    "revert_failed": "không thành công và chưa tự quay lại được",
    "interrupted": "bị dừng giữa chừng",
}


def result_text(entry: HistoryEntry) -> tuple[str, str]:
    """Title and body of the bell notice once a run ended."""
    what = "Cập nhật" if entry.action == "update" else "Quay lại bản trước"
    words = _RESULT_WORDS.get(entry.result, "đã kết thúc")
    version = entry.target.version
    title = (
        f"{what} lên v{version} {words}"
        if version and entry.action == "update"
        else (f"{what} {words}")
    )
    lines: list[str] = []
    if entry.action == "rollback" and version:
        lines.append(f"Bản đích: v{version}.")
    if entry.result in ("revert_failed", "interrupted"):
        lines.append("Cần xử lý trên máy chủ theo sổ tay vận hành (mục khôi phục sau cập nhật).")
    elif entry.result != "success":
        lines.append("Xem lý do ở Hệ thống > Cập nhật.")
    else:
        lines.append("Xem lịch sử ở Hệ thống > Cập nhật.")
    return title[:200], "\n".join(lines)
