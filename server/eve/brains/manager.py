# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Open Brains, their background work, and which Brain a request is for (ADR 0012).

Every open Brain has its own :class:`eve.state.AppState`. Requests find theirs through the id
that :class:`eve.brains.middleware.BrainPathMiddleware` put in the ASGI scope; the list of
Brains is kept in memory, so routing a request never queries the database.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import threading
from collections.abc import Callable, MutableMapping
from typing import TYPE_CHECKING, Any

from eve.brains.layout import BrainPaths, brain_paths
from eve.brains.registry import BrainInfo, BrainNotFoundError
from eve.core import migrate
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError, EveError
from eve.security.vault import Vault, init_master_key

if TYPE_CHECKING:
    from eve.state import AppState, CoreState

logger = logging.getLogger("eve.brains")

DEFAULT_LABEL = "Brain chính"

#: ASGI scope keys set by the middleware.
SCOPE_BRAIN = "eve_brain"
SCOPE_LEGACY_WEBHOOK = "eve_legacy_webhook"

StateFactory = Callable[["CoreState", BrainPaths, Database, Vault], "AppState"]


class LegacyLayoutError(ConfigurationError):
    """The single database of v0.0.x is still there and has not been split yet."""

    code = "legacy_layout"


class DiskFullError(EveError):
    """Less free space than ``EVE_BRAIN_MIN_FREE_MB`` (round 7 B5)."""

    status_code = 507
    code = "disk_full"


def legacy_pending(core: CoreState) -> bool:
    """``eve.db`` of v0.0.x exists and no Brain has been made from it yet."""
    return core.settings.legacy_database_path.exists() and core.registry.count() == 0


LEGACY_HELP = (
    "This data folder still has the single database of Eve One v0.0.x (eve.db). "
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


class BrainManager:
    """Opens, starts, pauses and finds Brains."""

    def __init__(self, core: CoreState, factory: StateFactory) -> None:
        self._core = core
        self._factory = factory
        self._lock = threading.RLock()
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
        with self._lock:
            for info in infos:
                if info.id not in self._open:
                    self._open[info.id] = self._open_one(info)
                self._infos[info.id] = info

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

    async def create(self, label: str, *, actor: str | None) -> BrainInfo:
        """Add a Brain, open it and start its background work."""
        self._check_disk()
        info = await asyncio.to_thread(self._core.registry.create, label, actor=actor)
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
