# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Export a Brain to one file and import it back as a new Brain (PR 2b-2, rounds 7 and 8).

Export
    ``knowledge`` ("Chỉ tri thức", the default): notes, "Eve đã học" and projects, as a plain
    .zip anyone can read. ``full`` ("Toàn bộ"): also the Brain's database (chats, tasks,
    reminders, inbox...) without any secret, sealed with a password (:mod:`eve.brains.sealed`)
    and only after a fresh TOTP code (round 7 B4, round 8 Z2). Files are packed in the
    background and downloaded once ready, so a large Brain never hits a proxy timeout. A ready
    file is deleted 30 minutes later. Files that no Brain file may carry (hidden files, programs,
    unknown types) stay behind, and the answer names them.

Import
    The browser sends the file in pieces of 32 MB (Cloudflare cuts bodies past ~100 MB), up to
    ``EVE_BRAIN_IMPORT_MAX_MB`` (2048 by default), and the disk must keep
    ``EVE_BRAIN_MIN_FREE_MB`` free (round 7 B5). The file always becomes a NEW Brain, built in
    a work folder and moved into place only when complete. Whatever could run by itself
    arrives switched off (round 8 Z4): plugins, MCP servers, schedules and reminders, loops,
    skills that carry code, goals, assistants on Auto, the work of teams, incoming webhooks,
    messaging channels; the owner turns each back on, and a notice lists them with a link to
    each (Trung's note on Z4).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import unicodedata
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from sqlalchemy import select

from eve.backup.archive import copy_sqlite
from eve.brains import bundle, dbcheck, sealed
from eve.brains.layout import brain_paths, new_brain_id
from eve.brains.registry import BrainInfo, BrainLimitError
from eve.core import hostos, migrate
from eve.core.config import Settings
from eve.core.errors import ConflictError, DiskFullError, EveError, NotFoundError
from eve.jobs.service import RUN_ERROR_CHARS, RUN_OUTPUT_CHARS
from eve.loops.store import switched_off
from eve.security.vault import init_master_key
from eve.skills.store import switch_off_with_code

if TYPE_CHECKING:
    from eve.state import AppState, CoreState

logger = logging.getLogger("eve.brains")

CHUNK = 32 * 1024 * 1024
#: A ready export waits this long for its download (a retry included), then is deleted.
EXPORT_KEEP_SECONDS = 30 * 60
#: An upload nobody finished is deleted after a day.
UPLOAD_KEEP_SECONDS = 24 * 3600
#: Most uploads open at once (each reserves disk).
MAX_UPLOADS = 2
#: The unpacked Brain may be this many times the upload limit (notes compress well).
UNPACK_FACTOR = 4
#: Passwords tried on one uploaded sealed file before it is deleted (no new upload needed
#: for a typo; scrypt makes each try slow, and only the signed-in owner can try).
PASSWORD_TRIES = 5
_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
_LEARNED_STATUS = ("active", "edited")


class TransferNotFoundError(NotFoundError):
    """No export or upload with this id (finished long ago, or the server restarted)."""

    code = "transfer_not_found"


class TransferBusyError(ConflictError):
    """Another export or too many uploads are running."""

    code = "transfer_busy"


class UploadOffsetError(ConflictError):
    """A piece did not start where the server stands; ``received`` says where to resume."""

    code = "upload_offset"


class UploadTooLargeError(EveError):
    """The file is larger than ``EVE_BRAIN_IMPORT_MAX_MB``."""

    status_code = 413
    code = "file_too_large"


class PasswordRequiredError(EveError):
    """A sealed "Toàn bộ" file needs its password."""

    status_code = 400
    code = "password_required"


# ------------------------------------------------------------------------------------ jobs
@dataclass
class ExportJob:
    id: str
    brain_id: str
    kind: str
    name: str
    state: str = "working"
    path: Path | None = None
    size: int = 0
    error: str | None = None
    finished: float | None = None
    #: Sessions that already fetched the file. A download manager asks for it many times
    #: (pieces, retries), and the audit trail should show one download, not a dozen.
    fetched_by: set[str] = field(default_factory=set)
    #: Files and hidden folders of the notes that are not in the file (QA2-18).
    left_out: list[str] = field(default_factory=list)


@dataclass
class ImportJob:
    id: str
    filename: str
    size: int
    path: Path
    received: int = 0
    state: str = "uploading"
    created: float = field(default_factory=time.time)
    brain_id: str | None = None
    label: str | None = None
    kind: str | None = None
    disabled: list[dict[str, Any]] = field(default_factory=list)
    skipped: int = 0
    error: str | None = None
    tries: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def tries_left(self) -> int:
        """Passwords that may still be tried before the file must be sent again."""
        return max(PASSWORD_TRIES - self.tries, 0)


def ascii_name(label: str, limit: int = 40) -> str:
    """File-name stem with ASCII letters, digits and hyphens ("Brain chính" -> brain-chinh)."""
    text = unicodedata.normalize("NFKD", label.replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:limit].strip("-") or "brain"


def _error_code(exc: BaseException) -> str:
    return exc.code if isinstance(exc, EveError) else "internal_error"


def _dropped(path: Path) -> bool:
    """Delete a file; False while Windows keeps it for a download that is still running."""
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        return False
    return True


class TransferService:
    """Export and import jobs of the server. Jobs live in memory; files in ``.brain-io/``."""

    def __init__(self, core: CoreState) -> None:
        self._core = core
        self._lock = threading.Lock()
        self._exports: dict[str, ExportJob] = {}
        self._imports: dict[str, ImportJob] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    # ---------------------------------------------------------------------------- helpers
    @property
    def settings(self) -> Settings:
        return self._core.settings

    def _dir(self, name: str) -> Path:
        base = self.settings.data_dir / ".brain-io"
        path = base / name
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(base, 0o700)  # nosemgrep  # owner-only folder, stricter than default
        return path

    def _need_space(self, need: int) -> None:
        settings = self.settings
        target = settings.data_dir if settings.data_dir.exists() else settings.data_dir.parent
        keep = settings.brain_min_free_mb * 1024 * 1024
        if shutil.disk_usage(target).free < keep + need:
            raise DiskFullError(
                f"not enough free disk: keep {settings.brain_min_free_mb} MB free after this"
            )

    @property
    def max_bytes(self) -> int:
        return int(self.settings.brain_import_max_mb) * 1024 * 1024

    def _spawn(self, work: Any) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def sweep_loop(self) -> None:
        """Background task of the server: an export nobody comes back for goes too, and so do
        the files a start finds (a whole Brain may be gigabytes)."""
        while True:
            try:
                await asyncio.to_thread(self.sweep)
            except Exception:  # pragma: no cover - logged, retried next round
                logger.exception("export and import files: sweep failed")
            await asyncio.sleep(EXPORT_KEEP_SECONDS)

    def sweep(self, now: float | None = None) -> None:
        """Delete exports past their 30 minutes and uploads left for a day."""
        moment = now or time.time()
        with self._lock:
            for jid, job in list(self._exports.items()):
                if job.finished and moment - job.finished > EXPORT_KEEP_SECONDS:
                    if job.path and not _dropped(job.path):
                        continue
                    del self._exports[jid]
            for uid, up in list(self._imports.items()):
                if (
                    up.state in {"uploading", "done", "failed"}
                    and (moment - up.created > UPLOAD_KEEP_SECONDS)
                    and _dropped(up.path)
                ):
                    del self._imports[uid]
        # Files of jobs this process does not know (the server restarted): old ones go.
        for folder in ("exports", "uploads"):
            base = self.settings.data_dir / ".brain-io" / folder
            if not base.is_dir():
                continue
            with self._lock:
                known = {j.path for j in self._exports.values()} | {
                    u.path for u in self._imports.values()
                }
                # Work folders (".<job id>-…") of jobs still running are not leftovers.
                busy = tuple(f".{jid}-" for jid in (*self._exports, *self._imports))
            for entry in base.iterdir():
                if entry in known or entry.name.startswith(busy):
                    continue
                with contextlib.suppress(OSError):
                    if moment - entry.stat().st_mtime > EXPORT_KEEP_SECONDS:
                        if entry.is_dir() and not entry.is_symlink():
                            hostos.rmtree(entry)
                        else:
                            entry.unlink()

    # ----------------------------------------------------------------------------- export
    def start_export(
        self, brain_id: str, kind: str, *, password: str | None, actor: str | None
    ) -> ExportJob:
        """Queue an export of an open Brain. The TOTP code is checked by the route first."""
        info = self._core.brains.info(brain_id)
        if kind == "full":
            sealed.check_password(password or "")
        self.sweep()
        with self._lock:
            if any(j.state == "working" for j in self._exports.values()):
                raise TransferBusyError("another export is running; try again when it is done")
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
            part = "toan-bo" if kind == "full" else "tri-thuc"
            suffix = sealed.SUFFIX if kind == "full" else ".zip"
            job = ExportJob(
                id=uuid.uuid4().hex,
                brain_id=brain_id,
                kind=kind,
                name=f"{ascii_name(info.label)}-{part}-{stamp}{suffix}",
            )
            self._exports[job.id] = job
        self._spawn(self._run_export(job, password or "", actor))
        return job

    async def _run_export(self, job: ExportJob, password: str, actor: str | None) -> None:
        audit = self._core.audit.for_brain(job.brain_id)
        try:
            await asyncio.to_thread(self._export, job, password)
            job.state = "ready"
            audit.record(
                "brain.export", "success", actor=actor, target=job.brain_id,
                details={"kind": job.kind, "bytes": job.size, "left_out": len(job.left_out)},
            )  # fmt: skip
        except Exception as exc:
            job.state, job.error = "failed", _error_code(exc)
            if not isinstance(exc, EveError):
                logger.exception("brain export failed", extra={"brain": job.brain_id})
            audit.record(
                "brain.export", "failure", actor=actor, target=job.brain_id,
                details={"kind": job.kind, "error": job.error},
            )  # fmt: skip
        finally:
            job.finished = time.time()

    def _export(self, job: ExportJob, password: str) -> None:
        state = self._core.brains.get(job.brain_id)
        info = self._core.brains.info(job.brain_id)
        projects, skip = state.projects.export_listing()
        files = list(
            bundle.vault_files(state.paths.vault_dir, skip_dirs=skip, left_out=job.left_out)
        )
        need = sum(f.stat().st_size for f, _ in files)
        db_size = state.paths.db_file.stat().st_size if job.kind == "full" else 0
        # Zip, plus the database copy and the sealed copy for a full export.
        self._need_space((need + db_size) * (3 if job.kind == "full" else 1))
        out = self._dir("exports")
        documents: dict[str, Any] = {
            bundle.PROJECTS: {"projects": projects},
            bundle.LEARNED: {"learned": self._learned(state)},
        }
        target = out / f"{job.id}{sealed.SUFFIX if job.kind == 'full' else '.zip'}"
        with tempfile.TemporaryDirectory(dir=out, prefix=f".{job.id}-") as tmp:
            work = Path(tmp)
            database: Path | None = None
            if job.kind == "full":
                database = work / bundle.DATABASE
                copy_sqlite(state.paths.db_file, database)
                _strip_secrets(database)
                documents[bundle.MCP_SERVERS] = {"servers": self._mcp_servers(state)}
            plain = work / "brain.zip" if job.kind == "full" else target
            bundle.write_zip(
                plain,
                kind=job.kind,
                label=info.label,
                vault=files,
                documents=documents,
                database=database,
            )
            if job.kind == "full":
                sealed.seal(plain, target, password)
        job.path = target
        job.size = target.stat().st_size

    @staticmethod
    def _learned(state: AppState) -> list[dict[str, Any]]:
        from eve.learning.models import LearnedMemory

        with state.db.session() as session:
            rows = session.scalars(
                select(LearnedMemory).where(LearnedMemory.status.in_(_LEARNED_STATUS))
            )
            return [
                {
                    "path": r.path,
                    "title": r.title,
                    "category": r.category,
                    "confidence": r.confidence,
                    "status": r.status,
                }
                for r in rows
            ]

    @staticmethod
    def _mcp_servers(state: AppState) -> list[dict[str, Any]]:
        """External MCP servers over HTTP: name and address, no env, header or query values.

        Servers that run a command (stdio) stay out: their arguments often hold tokens, and a
        file must never be able to make Eve run a command (security review H1, L4).
        """
        servers = state.tooling.servers
        out: list[dict[str, Any]] = []
        for view in servers.views():
            if view.transport != "http":
                continue
            cfg = servers.config_for_edit(view.id)
            if cfg.url:
                parts = urlsplit(cfg.url)
                # No query, fragment or user:password@: tokens often travel there.
                cfg.url = parts._replace(
                    netloc=parts.netloc.rpartition("@")[2], query="", fragment=""
                ).geturl()
            # Header names stay so the owner knows what to type again; never their values.
            cfg.headers = dict.fromkeys(cfg.headers or {}, "")
            cfg.env, cfg.args, cfg.command, cfg.cwd = {}, [], None, None
            out.append(
                {
                    "id": view.id,
                    "name": view.name,
                    "transport": view.transport,
                    "default_level": view.default_level,
                    "config": cfg.model_dump(),
                }
            )
        return out

    def export_status(self, job_id: str) -> ExportJob:
        self.sweep()
        job = self._exports.get(job_id) if _JOB_ID.match(job_id) else None
        if job is None:
            raise TransferNotFoundError("this export is gone; start it again")
        return job

    def export_file(self, job_id: str) -> ExportJob:
        job = self.export_status(job_id)
        if job.state != "ready" or job.path is None or not job.path.is_file():
            raise TransferNotFoundError("the file is not ready or has expired")
        return job

    def first_fetch(self, job: ExportJob, session_id: str) -> bool:
        """True the first time this session fetches the export (one audit event each)."""
        with self._lock:
            if session_id in job.fetched_by:
                return False
            job.fetched_by.add(session_id)
            return True

    # ----------------------------------------------------------------------------- import
    def start_upload(self, size: int, filename: str) -> ImportJob:
        """Open an upload of ``size`` bytes. Pieces follow with :meth:`put_chunk`."""
        if size <= 0:
            raise bundle.BadBundleError("the file is empty")
        if size > self.max_bytes:
            raise UploadTooLargeError(
                "the file is larger than EVE_BRAIN_IMPORT_MAX_MB",
                max_mb=self.settings.brain_import_max_mb,
            )
        self.sweep()
        # The upload, the opened .zip of a sealed file, and the unpacked Brain.
        self._need_space(size * 3)
        with self._lock:
            open_now = [u for u in self._imports.values() if u.state in {"uploading", "working"}]
            if len(open_now) >= MAX_UPLOADS:
                raise TransferBusyError("too many imports at once; finish or wait for one")
            uid = uuid.uuid4().hex
            path = self._dir("uploads") / f"{uid}.part"
            fd = hostos.open_fd(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)
            job = ImportJob(id=uid, filename=filename[:200], size=size, path=path)
            self._imports[uid] = job
        return job

    def import_status(self, upload_id: str) -> ImportJob:
        job = self._imports.get(upload_id) if _JOB_ID.match(upload_id) else None
        if job is None:
            raise TransferNotFoundError("this import is gone; send the file again")
        return job

    async def put_chunk(self, upload_id: str, offset: int, body: AsyncIterator[bytes]) -> int:
        """Append one piece (at most 32 MB) that starts at ``offset``. Returns bytes received."""
        job = self.import_status(upload_id)
        if job.lock.locked():
            raise TransferBusyError("a piece of this file is still being written")
        async with job.lock:
            if job.state != "uploading":
                raise TransferBusyError("this upload is already complete")
            if offset != job.received:
                raise UploadOffsetError("resume from the received size", received=job.received)
            got = 0
            try:
                with job.path.open("r+b") as out:
                    out.seek(job.received)
                    async for block in body:
                        got += len(block)
                        if got > CHUNK or job.received + got > job.size:
                            raise UploadTooLargeError("the piece is larger than allowed")
                        await asyncio.to_thread(out.write, block)
                    out.truncate()
            except BaseException:
                with contextlib.suppress(OSError), job.path.open("r+b") as out:
                    out.truncate(job.received)
                raise
            job.received += got
            return job.received

    def finish(
        self,
        upload_id: str,
        *,
        label: str | None,
        password: str | None,
        user_id: int,
        actor: str | None,
    ) -> ImportJob:
        """All pieces are in: build the new Brain in the background."""
        job = self.import_status(upload_id)
        if job.state != "uploading" or job.lock.locked():
            raise TransferBusyError("this import is already running or done")
        if job.received != job.size:
            raise UploadOffsetError("the file is not complete yet", received=job.received)
        if sealed.is_sealed(job.path) and not password:
            raise PasswordRequiredError("this Brain file is sealed: type its password")
        if len(self._core.brains.infos()) >= self.settings.max_brains:
            raise BrainLimitError(f"at most {self.settings.max_brains} Brains (EVE_MAX_BRAINS)")
        job.state = "working"
        self._spawn(self._run_import(job, label, password or "", user_id, actor))
        return job

    async def _run_import(
        self, job: ImportJob, label: str | None, password: str, user_id: int, actor: str | None
    ) -> None:
        try:
            info, notes = await asyncio.to_thread(self._build, job, label, password, actor)
            state = await asyncio.to_thread(self._populate, job, info, notes, user_id)
            await self._core.brains.adopt(info, state)
            self._notice(state, job)
            job.state, job.brain_id, job.label = "done", info.id, info.label
            self._core.audit.for_brain(info.id).record(
                "brain.import", "success", actor=actor, target=info.id,
                details={"kind": job.kind, "bytes": job.size, "skipped": job.skipped},
            )  # fmt: skip
        except Exception as exc:
            job.state, job.error = "failed", _error_code(exc)
            if not isinstance(exc, EveError):
                logger.exception("brain import failed")
            self._core.audit.record(
                "brain.import", "failure", actor=actor,
                details={"error": job.error, "bytes": job.size},
            )  # fmt: skip
            job.tries += 1
            if isinstance(exc, sealed.SealedError) and job.tries < PASSWORD_TRIES:
                job.state = "uploading"  # complete: finish again with another password
        finally:
            if job.state != "uploading":
                job.path.unlink(missing_ok=True)

    def _build(
        self, job: ImportJob, label: str | None, password: str, actor: str | None
    ) -> tuple[BrainInfo, dict[str, Any]]:
        """Check and unpack the file into a new Brain folder; register it last."""
        core = self._core
        settings = self.settings
        work = Path(tempfile.mkdtemp(dir=self._dir("uploads"), prefix=f".{job.id}-"))
        brain_id = new_brain_id()
        while brain_id in core.registry.known_ids():  # pragma: no cover - 1 in 2.8e12
            brain_id = new_brain_id()
        paths = brain_paths(settings, brain_id)
        staging = settings.brains_dir / f".import-{brain_id}"
        made_key = False
        try:
            plain = job.path
            is_sealed = sealed.is_sealed(job.path)
            if is_sealed:
                plain = work / "brain.zip"
                sealed.unseal(job.path, plain, password, max_bytes=self.max_bytes * UNPACK_FACTOR)
                job.path.unlink(missing_ok=True)
            report = bundle.inspect(
                plain, sealed=is_sealed, max_bytes=self.max_bytes * UNPACK_FACTOR
            )
            self._need_space(report.total)
            job.kind, job.skipped = report.kind, len(report.skipped)
            notes: dict[str, Any] = {"kind": report.kind}
            if report.kind != "notes":
                notes["projects"] = bundle.read_document(plain, report, bundle.PROJECTS).get(
                    "projects"
                )
                notes["learned"] = bundle.read_document(plain, report, bundle.LEARNED).get(
                    "learned"
                )
                notes["mcp"] = bundle.read_document(plain, report, bundle.MCP_SERVERS).get(
                    "servers"
                )
            staging.mkdir(mode=0o700, parents=True)
            database = staging / "brain.db" if report.kind == "full" else None
            bundle.extract(plain, report, staging / "vault", database)
            notes["disabled"] = _notes_off(staging / "vault")
            paths.key_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            init_master_key(paths.key_file)
            made_key = True
            if database is not None:
                notes["disabled"] |= _prepare_database(database, work)
            hostos.replace(staging, paths.root)
            name = label or report.label or Path(job.filename).stem or "Brain nhập"
            info = core.registry.create(
                core.registry.unique_label(name[:60]), actor=actor, brain_id=brain_id
            )
            if database is not None:
                # A second line behind the switches: nothing of the file runs before the
                # owner presses "Chạy lại" (security review H1).
                info = core.registry.set_paused(info.id, True, actor=actor)
            return info, notes
        except BaseException:
            for folder in (staging, paths.root):
                if folder.exists() and not folder.is_symlink():
                    hostos.rmtree(folder, ignore_errors=True)
            if made_key:
                paths.key_file.unlink(missing_ok=True)
            raise
        finally:
            hostos.rmtree(work, ignore_errors=True)

    def _populate(
        self, job: ImportJob, info: BrainInfo, notes: dict[str, Any], user_id: int
    ) -> AppState:
        """Open the new Brain and re-create what the file describes (not started yet)."""
        manager = self._core.brains
        state: AppState | None = None
        try:
            state = manager.open_new(info)
            disabled: dict[str, int] = dict(notes["disabled"])
            if notes["kind"] == "full":
                with state.db.session() as session:
                    from eve.chat.models import Conversation
                    from eve.projects.models import Project

                    session.query(Conversation).update({Conversation.user_id: user_id})
                    session.query(Project).update({Project.user_id: user_id})
                disabled["mcp_servers"] = _restore_mcp(state, notes.get("mcp"))
            elif notes["kind"] == "knowledge":
                state.projects.import_listing(user_id, notes.get("projects"), actor="import")
                _restore_learned(state, notes.get("learned"))
            job.disabled = _disabled_list(info.id, disabled)
            return state
        except BaseException:
            manager.discard(info.id, state)
            raise

    @staticmethod
    def _notice(state: AppState, job: ImportJob) -> None:
        """Inbox notice of the new Brain: what arrived switched off and where to turn it on."""
        from eve.jobs.inbox import InboxKind, Level

        lines = [
            f"- {item['label']}: {item['count']} — bật lại ở [{item['screen']}]({item['path']})"
            for item in job.disabled
        ]
        if job.skipped:
            lines.append(f"- {job.skipped} tệp không được nhập (tệp ẩn, chương trình, loại lạ).")
        if not lines:
            return
        body = (
            "Brain này được nhập từ một tệp. Để an toàn, những mục sau đã được tắt sẵn; hãy "
            "kiểm tra rồi bật lại mục cần dùng:\n\n" + "\n".join(lines)
        )
        with contextlib.suppress(EveError):
            state.jobs.inbox.add(
                InboxKind.SYSTEM, "Các mục đã tắt sau khi nhập Brain", body, level=Level.WARNING
            )


# --------------------------------------------------------------------- database handling
_STRIP_SQL = (
    "DELETE FROM secrets",
    "DELETE FROM tool_results",
    "DELETE FROM mcp_servers",
    # Cải tiến có kiểm chứng (5H): its cases, answers and version files are under the Brain's
    # key and its files stay on the server, so none of it travels; the imported Brain starts
    # with the feature empty ("Xuất gói" carries reviewed procedures on purpose).
    *(
        f"DELETE FROM {table}"  # noqa: S608  # nosec B608  # fixed names
        for table in (
            "improvement_policy",
            "improvement_targets",
            "improvement_revisions",
            "improvement_events",
            "improvement_cases",
            "improvement_experiments",
            "improvement_candidates",
            "improvement_trials",
            "improvement_reports",
            "improvement_activations",
            "improvement_routing_overlays",
            "improvement_agent_overlays",
            "improvement_bundle_activations",
            "improvement_exposures",
            "improvement_auto_scopes",
            "improvement_routing",
            "improvement_procedures",
            "improvement_team_pins",
            "improvement_team_trials",
            "improvement_transfers",
            "improvement_refinements",
        )
    ),
)


#: Meetings: the addresses of the members and the keys of the sound are under the Brain's key,
#: the sound itself never travels. What waited (hearing, reading, sending) goes on only when
#: the owner asks: an imported Brain sends nothing to a Model or to anybody by itself.
_MEETINGS_SQL = (
    "UPDATE meeting_members SET contact_enc = NULL",
    "UPDATE meeting_deliveries SET state = 'failed', error = 'stopped'"
    " WHERE state IN ('waiting', 'sending')",
    "DELETE FROM meeting_chunks WHERE state != 'failed'",
    "DELETE FROM meeting_parts",
    "DELETE FROM meeting_takes",
    "UPDATE meetings SET status = 'failed', error = 'expired'"
    " WHERE status IN ('recording', 'uploading', 'processing', 'failed')",
    "UPDATE meetings SET words_error = 'sound_gone', status = CASE"
    " WHEN id NOT IN (SELECT meeting_id FROM meeting_lines) THEN 'saved'"
    " WHEN id IN (SELECT meeting_id FROM meeting_voices WHERE state = '') THEN 'voices'"
    " ELSE 'text' END WHERE status = 'listening'",
    "UPDATE meetings SET status = 'text', review_error = NULL WHERE status = 'reading'",
    "UPDATE meetings SET audio_key_enc = NULL, audio_delete_at = NULL, audio_bytes = 0,"
    " keep_audio = 0, wait_until = NULL, wait_reason = NULL",
)


def _reset_channels(con: sqlite3.Connection) -> None:
    """Channels forget who they are paired with and get new webhook paths: a file must not
    carry, nor choose, who may talk to Eve as the owner (security review L4)."""
    for (cid,) in con.execute("SELECT id FROM channel_states").fetchall():
        con.execute(
            "UPDATE channel_states SET path_token = ?, owner_ref = NULL, owner_label = NULL,"
            " conversation_id = NULL, agent_slug = NULL, pair_code_hash = NULL,"
            " pair_expires_at = NULL,"
            " pair_attempts = 0 WHERE id = ?",
            (secrets.token_urlsafe(24), cid),
        )


def _strip_secrets(path: Path) -> None:
    """Remove every secret from the copy of a Brain database, then VACUUM it.

    Secrets, MCP connection configs and stored tool results are encrypted with the Brain's
    key, which never leaves the server; without it they are useless, so they are dropped
    rather than shipped (round 7 B4). VACUUM leaves no deleted page behind in the file.
    """
    con = sqlite3.connect(path)
    try:
        for sql in (*_STRIP_SQL, *_MEETINGS_SQL):
            con.execute(sql)
        _reset_channels(con)
        con.commit()
        con.execute("VACUUM")
    finally:
        con.close()


#: A card's jobs follow the card (M9 PR6), and the Eve tab has no switch for them. So before
#: counting what is on: a job whose card is missing goes; a card's reminder goes with the
#: card's "Nhắc tôi trước" (the owner sets it again on the card, which makes a new one);
#: Eve's job on a card stays for its history, switched off (handing the card over again
#: switches it on).
_CARD_JOB_GONE = (
    "card_id IS NOT NULL AND (action = 'remind' OR card_id NOT IN (SELECT id FROM kanban_cards))"
)
_CARD_JOBS_SQL: tuple[str, ...] = (
    f"DELETE FROM job_runs WHERE job_id IN (SELECT id FROM scheduled_jobs WHERE {_CARD_JOB_GONE})",  # noqa: S608  # nosec B608  # fixed text
    f"DELETE FROM scheduled_jobs WHERE {_CARD_JOB_GONE}",  # noqa: S608  # nosec B608  # fixed text
    "UPDATE kanban_cards SET remind_minutes = NULL",
    "UPDATE scheduled_jobs SET enabled = 0 WHERE card_id IS NOT NULL",
)


def _notes_off(vault: Path) -> dict[str, int]:
    """Switch off what runs from the notes of the file: loops, and skills with code. Returns
    how many were on. Windows finds folders and notes whatever the case of their names."""
    on = {"loops": 0, "skills": 0}
    for folder in vault.iterdir():
        kind = folder.name.casefold()
        if kind not in on or not folder.is_dir():
            continue
        for item in folder.iterdir():
            if kind == "skills" and item.is_dir():
                on[kind] += switch_off_with_code(item)
            elif kind == "loops" and item.suffix.casefold() == ".md" and item.is_file():
                text, was_on = switched_off(item.read_text(encoding="utf-8", errors="replace"))
                item.write_text(text, encoding="utf-8", newline="\n")
                on[kind] += was_on
    return on


#: More that a Brain does by itself: (table, what is on, the change, key in :data:`_SCREENS`).
#: "Toàn quyền" of a loop is confirmed again, whatever the note says (security review SEC3-01).
_AT_WORK: tuple[tuple[str, str, str, str], ...] = (
    ("goals", "status = 'open'", "status = 'paused'", "goals"),
    ("agent_pulse", "auto != 0", "auto = 0, auto_confirmed_at = NULL, next_wake_at = NULL", "auto"),
    ("team_mandates", "status = 'active'", "status = 'off'", "mandates"),
    (
        "team_jobs",
        "status IN ('queued', 'running')"
        " OR (status = 'blocked' AND blocked = 'acceptance_checking')",
        "status = 'blocked', blocked = 'restart',"
        " blocked_note = 'Việc đến từ tệp nhập bộ não; bấm Thử lại để chạy tiếp.'",
        "team_jobs",
    ),
)
_AT_WORK_SQL = (
    "UPDATE loop_state SET full_ok_hash = ''",
    "UPDATE team_steps SET status = 'pending' WHERE status = 'running'",
    "UPDATE team_turns SET status = 'interrupted', finished_at = CURRENT_TIMESTAMP"
    " WHERE status IN ('queued', 'running')",
)

#: What arrives switched off: (table, column, key in :data:`_SCREENS`).
_SWITCHES: tuple[tuple[str, str, str], ...] = (
    ("plugin_states", "enabled", "plugins"),
    ("scheduled_jobs", "enabled", "reminders"),
    ("webhook_endpoints", "enabled", "webhooks"),
    ("channel_states", "enabled", "channels"),
)
_SCREENS: dict[str, tuple[str, str, str]] = {
    "paused": (
        "Việc nền của bộ não (bộ não đang tạm dừng, bấm Chạy lại)",
        "Quản lý bộ não",
        "/settings/brains",
    ),
    "plugins": ("Plugin", "Công cụ", "/settings/tools"),
    "mcp_servers": (
        "Máy chủ MCP qua HTTP (nhập lại header); máy chủ chạy lệnh trên máy không được nhập",
        "Kết nối MCP",
        "/connections",
    ),
    "reminders": ("Nhắc hẹn và việc định kỳ", "Nhiệm vụ, thẻ Eve làm", "/tasks?tab=eve"),
    "loops": ("Việc lặp", "Việc định kỳ", "/recurring"),
    "skills": ("Kỹ năng có kèm tệp mã (đọc lại rồi bật)", "Kỹ năng", "/skills"),
    "auto": ("Trợ lý đang bật Auto", "Trợ lý", "/partners"),
    "goals": ("Mục tiêu đang làm (tạm dừng)", "Trợ lý", "/partners"),
    "mandates": ("Mục tiêu phòng ban của Team", "Team", "/teams"),
    "team_jobs": ("Việc Team đang làm dở (bấm Thử lại)", "Team", "/teams"),
    "webhooks": ("Webhook vào (tạo lại khoá bí mật)", "Webhook", "/connections/webhooks"),
    "channels": (
        "Kênh nhắn tin (nhập token, ghép đôi lại)",
        "Kênh nhắn tin",
        "/connections/channels",
    ),
    "meeting_members": (
        "Email và Zalo của thành viên cuộc họp (nhập lại)",
        "Cuộc họp, tab Thành viên",
        "/meetings?tab=members",
    ),
    "tool_settings": ("Cài đặt riêng của công cụ (về mặc định)", "Công cụ", "/settings/tools"),
}


def _prepare_database(path: Path, work: Path) -> dict[str, int]:
    """Migrate an imported database and switch off what could run by itself (round 8 Z4).

    Returns how many items of each kind were on. Also: no secret survives, tool levels go
    back to their defaults (a file must not raise a tool to "full" without the TOTP of round
    6), channels lose their pairing (a file must not choose who may talk as the owner),
    webhook URLs get new tokens, and every inbox item is marked as coming from outside.
    """
    url = f"sqlite:///{path.as_posix()}"
    dbcheck.check_schema(path, work)  # before Eve runs a single statement on it
    try:
        migrate.upgrade(url)
    except Exception as exc:
        raise bundle.BadBundleError("the Brain database cannot be opened by this Eve") from exc
    dbcheck.check_schema(path, work)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA trusted_schema=OFF")
        dbcheck.check_values(con)
        counts: dict[str, int] = {"paused": 1}
        for sql in _CARD_JOBS_SQL:
            con.execute(sql)
        for table, column, key in _SWITCHES:
            (on,) = con.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} = 1").fetchone()  # noqa: S608  # nosec B608  # fixed names
            counts[key] = int(on)
            con.execute(f"UPDATE {table} SET {column} = 0")  # noqa: S608  # nosec B608  # fixed names
        for table, on_now, change, key in _AT_WORK:
            changed = con.execute(f"UPDATE {table} SET {change} WHERE {on_now}")  # noqa: S608  # nosec B608  # fixed text
            counts[key] = changed.rowcount
        for sql in _AT_WORK_SQL:
            con.execute(sql)
        (tools,) = con.execute("SELECT COUNT(*) FROM tool_settings").fetchone()
        counts["tool_settings"] = int(tools)
        (people,) = con.execute("SELECT COUNT(*) FROM meeting_members").fetchone()
        counts["meeting_members"] = int(people)
        con.execute("UPDATE scheduled_jobs SET next_run_at = NULL")
        _reset_channels(con)
        cleanup = (
            *_STRIP_SQL,
            *_MEETINGS_SQL,
            "DELETE FROM tool_settings",
            # Learning (M9 PR8b security review): a file does not choose how sure Eve must
            # be or how often it writes to the vault. The pause switch is kept, and any
            # value that is not 0 counts as paused.
            "DELETE FROM learning_settings WHERE id != 1",
            "UPDATE learning_settings SET paused = CASE WHEN paused = 0 THEN 0 ELSE 1 END,"
            " idle_minutes = NULL, min_confidence = NULL, max_per_run = NULL,"
            " digest_on = NULL, updated_at = NULL, updated_by = NULL",
            # Writing web text into the wiki without review is the owner's own switch (v0.1.2).
            "UPDATE learning_settings SET wiki_direct = NULL",
            # "Toàn quyền" in a chat asks nothing (v0.1.2): a file does not choose it.
            "UPDATE projects SET tool_mode = NULL WHERE tool_mode = 'full'",
            "UPDATE inbox_items SET untrusted = 1",
            # Eve's work on a card arrives switched off with its job: the card is the owner's.
            "UPDATE kanban_cards SET assignee = 'me', eve_state = NULL"
            " WHERE eve_state IN ('queued', 'running')",
            # Run history is shown as Markdown: keep it to the size Eve itself writes.
            f"UPDATE job_runs SET output = substr(output, 1, {RUN_OUTPUT_CHARS}),"  # noqa: S608  # nosec B608  # fixed numbers
            f" error = substr(error, 1, {RUN_ERROR_CHARS})",
            "DELETE FROM card_links WHERE kind NOT IN ('note', 'chat')",
        )
        for sql in cleanup:
            con.execute(sql)
        con.commit()
        con.execute("VACUUM")
        return counts
    finally:
        con.close()


def _restore_mcp(state: AppState, servers: object) -> int:
    """Re-create external MCP servers, switched off and without secret values."""
    from eve.mcp.external import ServerConfig, ServerInput
    from eve.mcp.types import Level

    made = 0
    for item in servers[:50] if isinstance(servers, list) else []:
        if not isinstance(item, dict) or item.get("transport") != "http":
            continue  # never a command from a file (security review H1)
        with contextlib.suppress(EveError, ValueError, TypeError):
            cfg = dict(item.get("config") or {})
            for key in ("command", "args", "cwd"):
                cfg.pop(key, None)
            cfg["env"] = dict.fromkeys(cfg.get("env") or {}, "")
            cfg["headers"] = dict.fromkeys(cfg.get("headers") or {}, "")
            data = ServerInput(
                id=str(item.get("id")),
                name=str(item.get("name")),
                transport=item.get("transport"),
                enabled=False,
                # Least privilege until the owner raises it (round 6 asks TOTP for "full").
                default_level=Level.READONLY,
                config=ServerConfig.model_validate(cfg),
            )
            state.tooling.servers.create(data, actor="import")
            made += 1
    return made


def _restore_learned(state: AppState, items: object) -> None:
    """Rows of "Eve đã học" for memory notes that arrived in the vault."""
    from eve.brain.store import InvalidPathError, normalize_path
    from eve.learning.models import LearnedMemory

    rows: list[LearnedMemory] = []
    seen: set[str] = set()
    for item in items[:5000] if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            path = normalize_path(str(item.get("path") or ""))
            confidence = min(max(float(item.get("confidence") or 0.5), 0.0), 1.0)
        except (InvalidPathError, ValueError, TypeError):
            continue
        if path in seen or not state.brain.exists(path):
            continue
        seen.add(path)
        status = item.get("status") if item.get("status") in _LEARNED_STATUS else "active"
        rows.append(
            LearnedMemory(
                path=path,
                title=str(item.get("title") or path)[:200],
                category=str(item.get("category") or "fact")[:32],
                confidence=confidence,
                status=status,
            )
        )
    if rows:
        with state.db.session() as session:
            session.add_all(rows)


def _disabled_list(brain_id: str, counts: dict[str, int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, (label, screen, path) in _SCREENS.items():
        count = counts.get(key, 0)
        if count:
            out.append(
                {"key": key, "label": label, "count": count, "screen": screen,
                 "path": f"/b/{brain_id}{path}"}
            )  # fmt: skip
    return out
