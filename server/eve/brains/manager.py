# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Open Brains, their background work, and which Brain a request is for (ADR 0012).

Every open Brain has its own :class:`eve.state.AppState`. Requests find theirs through the id
that :class:`eve.brains.middleware.BrainPathMiddleware` put in the ASGI scope; the list of
Brains is kept in memory, so routing a request never queries the database.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import threading
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from eve.brains.layout import BrainPaths, brain_paths, valid_brain_id
from eve.brains.registry import BrainInfo, BrainNotFoundError
from eve.core import hostos, migrate
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError, DiskFullError
from eve.improvement.blobs import brain_folder
from eve.security.vault import Vault, init_master_key

if TYPE_CHECKING:
    from eve.state import AppState, CoreState

logger = logging.getLogger("eve.brains")

DEFAULT_LABEL = "Bộ não chính"  # F5 (M9.2 review, M12a): one word for one thing

#: ASGI scope keys set by the middleware.
SCOPE_BRAIN = "eve_brain"
SCOPE_LEGACY_WEBHOOK = "eve_legacy_webhook"

StateFactory = Callable[["CoreState", BrainPaths, Database, Vault], "AppState"]


class LegacyLayoutError(ConfigurationError):
    """The single database of v0.0.x is still there and has not been split yet."""

    code = "legacy_layout"


def legacy_pending(core: CoreState) -> bool:
    """``eve.db`` of v0.0.x exists and no Brain has been made from it yet."""
    return core.settings.legacy_database_path.exists() and core.registry.count() == 0


LEGACY_HELP = (
    "This data folder still has the single database of Eve v0.0.x (eve.db). "
    "Start Eve once ('eve serve', or 'docker compose up -d'): it backs up eve.db and splits it "
    "by itself (docs/ops/van-hanh.md section 5.4, ADR 0012)."
)


def check_layout(settings: Settings) -> None:
    """Refuse to open a data folder that still has ``eve.db`` of v0.0.x (the CLI exits 78).

    Checked before the core database is opened, so nothing leaves an empty ``core.db`` beside
    the data that still has to be split. ``eve serve`` and ``eve db upgrade`` split it first
    (``eve.brains.split.split_on_start``); other commands only refuse.
    """
    if settings.legacy_database_path.exists():
        raise LegacyLayoutError(LEGACY_HELP)


@dataclass(frozen=True)
class BrainTies:
    """What stops when a Brain goes to the trash (round 8 X2): shown before the TOTP code."""

    reminders: int = 0
    webhooks: int = 0
    channels: list[str] = field(default_factory=list)
    mcp_servers: int = 0
    plugins: int = 0
    projects: int = 0
    conversations: int = 0
    learning: bool = False


class BrainManager:
    """Opens, starts, pauses and finds Brains."""

    def __init__(self, core: CoreState, factory: StateFactory) -> None:
        self._core = core
        self._factory = factory
        self._lock = threading.RLock()
        # Held while a Brain's row and its folders change together (purge, restore, open
        # folder), so two of them never act on the same Brain or folder at once.
        self._files = threading.Lock()
        self._infos: dict[str, BrainInfo] = {}
        self._open: dict[str, AppState] = {}
        self._running = False

    # --------------------------------------------------------------------------- opening
    def paths(self, info: BrainInfo) -> BrainPaths:
        """Folders and files of ``info``."""
        return brain_paths(self._core.settings, info.id, info.vault_dir)

    def prepare(self, paths: BrainPaths) -> tuple[Database, Vault]:
        """Create the folders and key of a new Brain and migrate the database to head.

        A Brain whose database exists but whose key file is gone is refused: a new key would
        silently make its secrets unreadable. The key comes back from the key backup.
        """
        if paths.db_file.exists() and not paths.key_file.exists():
            raise ConfigurationError(
                f"key file of Brain {paths.id} is missing ({paths.key_file}); restore it from "
                "the key backup"
            )
        paths.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        paths.key_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not paths.key_file.exists():
            init_master_key(paths.key_file)
        migrate.upgrade(paths.db_url)
        return Database(paths.db_url), Vault.from_file(paths.key_file)

    def _open_one(self, info: BrainInfo) -> AppState:
        paths = self.paths(info)
        if paths.outside_git is not None:
            if paths.vault_dir.resolve() != paths.vault_dir or not paths.vault_dir.is_dir():
                # A server folder opened in place must still be the folder that was checked
                # when it was opened: a link put in its path later would point Eve elsewhere.
                from eve.brains.folders import FolderRefusedError

                raise FolderRefusedError(f"the notes folder of Brain {info.id} has moved")
            # Never the folder's own .git: a lost vault.git starts a new history instead.
            paths.git_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        db, vault = self.prepare(paths)
        state = self._factory(self._core, paths, db, vault)
        state.init_vault()
        return state

    def open_all(self) -> None:
        """Open every Brain in the list; make "Brain chính" on a fresh install."""
        if legacy_pending(self._core):
            raise LegacyLayoutError(LEGACY_HELP)
        infos = self._core.registry.listing()
        if not infos and self._core.registry.count() == 0:
            infos = [self._core.registry.create(DEFAULT_LABEL, actor="system")]
        from eve.brains.folders import FolderRefusedError

        refused: list[BrainInfo] = []
        with self._lock:
            for info in infos:
                if info.id not in self._open:
                    try:
                        self._open[info.id] = self._open_one(info)
                    except FolderRefusedError:
                        # One Brain whose folder is not safe any more must not stop the others.
                        logger.exception("brain not opened", extra={"brain": info.id})
                        refused.append(info)
                        continue
                self._infos[info.id] = info
            for info in refused:
                self._set_aside(info)

    def _set_aside(self, info: BrainInfo) -> None:
        """Move a Brain that may not open to the trash, where the owner sees it (and its error
        on "Khôi phục"). If it was the default, another Brain takes that place first."""
        registry = self._core.registry
        if info.is_default:
            others = sorted(self._infos.values(), key=lambda i: i.position)
            if not others:
                made = registry.create(DEFAULT_LABEL, actor="system")
                self._open[made.id] = self._open_one(made)
                others = [made]
            registry.set_default(others[0].id, actor="system")
            self._infos[others[0].id] = registry.get(others[0].id)
        registry.trash(info.id, actor="system")
        self._core.audit.for_brain(info.id).record(
            "brain.folder_refused", "denied", actor="system", target=info.id
        )

    def upgrade_all(self) -> list[tuple[str, str | None]]:
        """Migrate every Brain database to head (``eve db upgrade``); return (id, revision)."""
        done: list[tuple[str, str | None]] = []
        for info in self._core.registry.listing():
            paths = self.paths(info)
            db, _ = self.prepare(paths)
            db.dispose()
            done.append((info.id, migrate.current(paths.db_url)))
        return done

    # --------------------------------------------------------------------------- finding
    def infos(self) -> list[BrainInfo]:
        """Open Brains in the owner's order."""
        with self._lock:
            return sorted(self._infos.values(), key=lambda i: (i.position, i.created_at))

    def info(self, brain_id: str) -> BrainInfo:
        """One open Brain's details, or :class:`BrainNotFoundError`."""
        with self._lock:
            found = self._infos.get(brain_id)
        if found is None:
            raise BrainNotFoundError("Brain not found")
        return found

    def get(self, brain_id: str) -> AppState:
        """The services of one open Brain, or :class:`BrainNotFoundError`."""
        with self._lock:
            state = self._open.get(brain_id) if brain_id in self._infos else None
        if state is None:
            raise BrainNotFoundError("Brain not found")
        return state

    def all(self) -> list[AppState]:
        """Every open Brain's services, in the owner's order."""
        return [self.get(info.id) for info in self.infos()]

    def default(self) -> AppState:
        """The Brain that opens first and that paths without a Brain id use."""
        brains = self.infos()
        if not brains:
            raise BrainNotFoundError("no Brain is open")
        chosen = next((b for b in brains if b.is_default), brains[0])
        return self.get(chosen.id)

    def legacy(self) -> AppState:
        """Where webhook URLs made before the split go; the default Brain when none is marked."""
        marked = next((b for b in self.infos() if b.legacy_webhooks), None)
        return self.get(marked.id) if marked else self.default()

    def for_scope(self, scope: MutableMapping[str, Any]) -> AppState:
        """The Brain of a request, from what the middleware stored in its scope."""
        state = scope.get("state") or {}
        brain_id = state.get(SCOPE_BRAIN)
        if brain_id is not None:
            return self.get(str(brain_id))
        if state.get(SCOPE_LEGACY_WEBHOOK):
            return self.legacy()
        return self.default()

    def is_open(self, brain_id: str) -> bool:
        """Whether ``brain_id`` names an open Brain (used by the middleware)."""
        with self._lock:
            return brain_id in self._infos

    # --------------------------------------------------------------------------- changing
    def _check_disk(self) -> None:
        settings = self._core.settings
        target = settings.data_dir if settings.data_dir.exists() else settings.data_dir.parent
        free = shutil.disk_usage(target).free
        if free < settings.brain_min_free_mb * 1024 * 1024:
            raise DiskFullError(f"less than {settings.brain_min_free_mb} MB free on the data disk")

    async def create(
        self, label: str, *, actor: str | None, brain_id: str | None = None
    ) -> BrainInfo:
        """Add a Brain, open it and start its background work.

        ``brain_id`` is given only by the GitHub sync (2E): a Brain another machine made keeps
        its id here, so both machines name the same folder of the repository.
        """
        self._check_disk()
        info = await asyncio.to_thread(
            self._core.registry.create, label, actor=actor, brain_id=brain_id
        )
        state = await asyncio.to_thread(self._open_one, info)
        with self._lock:
            self._open[info.id] = state
            self._infos[info.id] = info
        if self._running:
            await state.start()
        return info

    def rename(self, brain_id: str, label: str, *, actor: str | None) -> BrainInfo:
        """Change a Brain's label."""
        self.info(brain_id)
        return self._refresh(self._core.registry.rename(brain_id, label, actor=actor))

    def reorder(self, ids: list[str], *, actor: str | None) -> list[BrainInfo]:
        """Save the owner's order."""
        self._core.registry.reorder(ids, actor=actor)
        self._reload()
        return self.infos()

    def set_default(self, brain_id: str, *, actor: str | None) -> BrainInfo:
        """Choose the Brain that opens first."""
        self.info(brain_id)
        self._core.registry.set_default(brain_id, actor=actor)
        self._reload()
        return self.info(brain_id)

    async def set_paused(self, brain_id: str, paused: bool, *, actor: str | None) -> BrainInfo:
        """Stop or resume a Brain's background work."""
        state = self.get(brain_id)
        info = self._refresh(
            await asyncio.to_thread(self._core.registry.set_paused, brain_id, paused, actor=actor)
        )
        if paused:
            await state.stop()
        elif self._running:
            await state.start()
        return info

    # ---------------------------------------------------------------- trash (PR 2b-2)
    def ties(self, brain_id: str) -> BrainTies:
        """Background work and data that stop with the Brain (round 8 X2)."""
        from eve.chat.models import Conversation
        from eve.jobs.models import ScheduledJob, WebhookEndpoint
        from eve.mcp.models import McpServer, PluginState
        from eve.projects.models import Project

        state = self.get(brain_id)

        def count(session: Any, model: Any, *where: Any) -> int:
            return int(session.scalar(select(func.count()).select_from(model).where(*where)) or 0)

        with state.db.session() as session:
            ties = BrainTies(
                reminders=count(session, ScheduledJob, ScheduledJob.enabled.is_(True)),
                webhooks=count(session, WebhookEndpoint, WebhookEndpoint.enabled.is_(True)),
                mcp_servers=count(session, McpServer, McpServer.enabled.is_(True)),
                plugins=count(session, PluginState, PluginState.enabled.is_(True)),
                projects=count(session, Project, Project.deleted_at.is_(None)),
                conversations=count(session, Conversation),
                channels=[c.label for c in state.channels.all() if c.enabled],
                learning=self._core.settings.learning_enabled,
            )
        return ties

    async def trash(self, brain_id: str, *, actor: str | None) -> BrainInfo:
        """Close a Brain and move it to the trash. Its files stay until it is purged."""
        state = self.get(brain_id)
        info = await asyncio.to_thread(self._core.registry.trash, brain_id, actor=actor)
        with self._lock:
            self._infos.pop(brain_id, None)
            self._open.pop(brain_id, None)
        try:
            await state.stop()
        finally:
            state.close()
        logger.info("brain moved to the trash", extra={"brain": brain_id})
        return info

    async def restore(self, brain_id: str, *, actor: str | None) -> BrainInfo:
        """Open a Brain from the trash again, paused (round 8 X4): nothing runs by itself."""
        info, state = await asyncio.to_thread(self._restore, brain_id, actor)
        with self._lock:
            self._open[info.id] = state
            self._infos[info.id] = info
        return info

    def _restore(self, brain_id: str, actor: str | None) -> tuple[BrainInfo, AppState]:
        with self._files:
            before = self._core.registry.trashed_one(brain_id)
            info = self._core.registry.restore(brain_id, actor=actor)
            try:
                return info, self._open_one(info)
            except Exception:
                # The row is open again but its files will not open: back to the trash as it
                # was, so the owner still sees it there and the error explains why.
                self._core.registry.back_to_trash(before)
                raise

    def purge(self, brain_id: str, *, actor: str | None, action: str = "brain.purge") -> None:
        """Delete a Brain in the trash for good: its folder, its key and its row.

        A notes folder outside ``brains/<id>/`` (opened from the server, round 8 M3) is left
        where it is: Eve only borrowed it.
        """
        # Not while a backup reads the Brain's files (they are in it until purged): the backup
        # lock is shared with the CLI and the timer; busy means try again later (409).
        with self._files, self._core.backup.service.lock():
            info = self._core.registry.trashed_one(brain_id)
            self.remove_files(self.paths(info))
            self._core.registry.forget(brain_id, actor=actor, action=action)
        logger.info("brain deleted for good", extra={"brain": brain_id})

    def remove_files(self, paths: BrainPaths) -> None:
        """Delete ``brains/<id>/``, the Brain's key and its 5H version files. Refuses anything
        else."""
        settings = self._core.settings
        if not valid_brain_id(paths.id):  # pragma: no cover - BrainPaths checks it too
            raise ValueError("invalid Brain id")
        root = settings.brains_dir / paths.id
        key = settings.brain_keys_dir / f"{paths.id}.key"
        if root.is_symlink():
            root.unlink()
        elif root.exists():
            hostos.rmtree(root)
        key.unlink(missing_ok=True)
        # The Brain's 5H version files in the shared server folder (like ma_nguon-mau).
        blobs = brain_folder(settings.data_dir / "improvement", paths.id)
        if blobs.is_symlink():
            blobs.unlink()
        elif blobs.is_dir():
            hostos.rmtree(blobs)

    def purge_due(self, *, now: datetime | None = None) -> int:
        """Purge every Brain whose 30 days in the trash are over. Returns how many."""
        moment = now or datetime.now(UTC)
        done = 0
        for info in self._core.registry.trashed():
            due = info.purge_at
            if due is None or due > moment:
                continue
            try:
                self.purge(info.id, actor="system", action="brain.purge_due")
                done += 1
            except Exception:  # one bad folder must not stop the others
                logger.exception("could not purge brain", extra={"brain": info.id})
        return done

    async def purge_loop(self, every: timedelta = timedelta(hours=6)) -> None:
        """Background task of the server: empty the Brain trash when its time comes."""
        while True:
            try:
                await asyncio.to_thread(self.purge_due)
            except Exception:  # pragma: no cover - logged, retried next round
                logger.exception("brain trash sweep failed")
            await asyncio.sleep(every.total_seconds())

    async def open_folder(self, root: int, rel: str, label: str, *, actor: str | None) -> BrainInfo:
        """Make a new Brain whose notes are an existing server folder (round 8 M1-M2)."""
        from eve.brains import folders

        settings = self._core.settings
        if not rel.strip("/ "):
            raise folders.FolderRefusedError("choose a folder inside the allowed folder")
        folder = folders.resolve(settings, root, rel)
        registry = self._core.registry
        self._check_disk()

        def claim() -> BrainInfo:
            # Checked and claimed under one lock: two requests for the same folder cannot both
            # pass the check before either is in the list.
            with self._files:
                others = [Path(v) for v in registry.vault_dirs().values()]
                others += [settings.brains_dir]
                folders.check_free(settings, folder, others)
                made = registry.create(
                    registry.unique_label(label), actor=actor, vault_dir=str(folder)
                )
                # The notes' history lives in brains/<id>/vault.git, never in the folder: a
                # .git already there (its config, its hooks) is not Eve's to run. The marker
                # keeps it so even if vault.git is lost.
                paths = self.paths(made)
                paths.git_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                paths.folder_marker.touch(mode=0o600)
                return made

        info = await asyncio.to_thread(claim)
        state: AppState | None = None
        try:
            state = await asyncio.to_thread(self.open_new, info)
        except Exception:
            await asyncio.to_thread(self.discard, info.id, state)
            raise
        await self.adopt(info, state)
        self._core.audit.for_brain(info.id).record(
            "brain.open_folder", "success", actor=actor, target=info.id
        )
        return info

    def open_new(self, info: BrainInfo) -> AppState:
        """Open a Brain just registered by an import or "Mở thư mục", not yet reachable."""
        return self._open_one(info)

    def discard(self, brain_id: str, state: AppState | None = None) -> None:
        """Undo a Brain whose import failed after it was registered: files, key and row."""
        with self._lock:
            self._infos.pop(brain_id, None)
            opened = self._open.pop(brain_id, None)
        for one in {id(s): s for s in (state, opened) if s is not None}.values():
            with contextlib.suppress(Exception):
                one.close()
        try:
            self._core.registry.trash(brain_id, actor="system")
            self.purge(brain_id, actor="system", action="brain.import_undo")
        except Exception:  # pragma: no cover - logged; the row stays visible in the trash
            logger.exception("could not undo a failed import", extra={"brain": brain_id})

    async def adopt(self, info: BrainInfo, state: AppState, *, start: bool = True) -> None:
        """Make a Brain opened outside :meth:`create` (import, open folder) reachable."""
        with self._lock:
            self._open[info.id] = state
            self._infos[info.id] = info
        if start and self._running and not info.paused:
            await state.start()

    def _refresh(self, info: BrainInfo) -> BrainInfo:
        with self._lock:
            self._infos[info.id] = info
        return info

    def _reload(self) -> None:
        infos = {i.id: i for i in self._core.registry.listing()}
        with self._lock:
            self._infos = {k: v for k, v in infos.items() if k in self._open}

    # ------------------------------------------------------------------------ lifecycle
    async def start_all(self) -> None:
        """App startup: start background work of every Brain that is not paused."""
        self._running = True
        for info in self.infos():
            if info.paused:
                logger.info("brain paused, no background work", extra={"brain": info.id})
                continue
            await self.get(info.id).start()

    def ending(self) -> None:
        """The server was told to stop: no schedule starts any more and the pages' live streams
        say goodbye, or the server would wait for them (QA3-01)."""
        self._running = False
        for state in self.all():
            state.jobs.ending()

    async def shutdown(self) -> None:
        """App shutdown: stop every Brain and close its database."""
        self._running = False
        for state in self.all():
            try:
                await state.stop()
            finally:
                state.close()

    def close(self) -> None:
        """Close every Brain database without an event loop (CLI)."""
        for state in self.all():
            state.close()
