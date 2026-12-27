# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp

from eve import __version__
from eve.agents.routes import router as agents_router
from eve.approvals.routes import router as approvals_router
from eve.audit.routes import router as audit_router
from eve.auth.routes import router as auth_router
from eve.auth.routes import session_token
from eve.auth.setup_routes import router as setup_router
from eve.backup.cloud_routes import router as cloud_router
from eve.backup.github_routes import router as github_sync_router
from eve.backup.routes import router as backup_router
from eve.backup.setup_restore import router as setup_restore_router
from eve.brain.routes import router as brain_router
from eve.brains.manager import check_layout
from eve.brains.middleware import BrainPathMiddleware
from eve.brains.routes import router as brains_router
from eve.channels.routes import router as channels_router
from eve.chat.routes import router as chat_router
from eve.chatbots.inbox_routes import router as chatbot_inbox_router
from eve.chatbots.routes import router as chatbots_router
from eve.core.config import Settings, legacy_env_in_use
from eve.core.db import Database
from eve.core.errors import AuthenticationError, install_error_handlers
from eve.core.log import client_ip_var, configure_logging, request_id_var
from eve.desktop.routes import router as desktop_router
from eve.files.routes import router as files_router
from eve.github.routes import router as github_router
from eve.gworkspace.routes import router as google_router
from eve.improvement.routes import router as improvement_router
from eve.jobs.routes import router as jobs_router
from eve.learning.routes import router as learning_router
from eve.loops.routes import router as loops_router
from eve.mcp.routes import router as mcp_router
from eve.media.routes import router as images_router
from eve.meetings.routes import members_router, terms_router
from eve.meetings.routes import router as meetings_router
from eve.meta.routes import router as meta_router
from eve.models_api.routes import router as models_router
from eve.projects.routes import router as projects_router
from eve.providers import codex_run
from eve.remote.routes import router as remote_router
from eve.resonance.routes import router as resonance_router
from eve.secrets_api.routes import router as secrets_router
from eve.security.vault import Vault
from eve.security.web import client_ip, from_here, install_web_security
from eve.skills.routes import router as skills_router
from eve.state import AppState, CoreState
from eve.store.routes import router as store_router
from eve.system.routes import router as system_router
from eve.teams.routes import router as teams_router
from eve.usage.routes import router as usage_router
from eve.voice.routes import router as voice_router
from eve.webfiles import install_web_files

logger = logging.getLogger("eve.app")


def create_fastapi(core: CoreState) -> FastAPI:
    """Build the FastAPI app (without the outer security middleware)."""
    settings = core.settings

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "eve started",
            extra={
                "version": __version__,
                "env": settings.env.value,
                "brains": len(core.brains.infos()),
            },
        )
        # Names of failed sign-ins that no account has, stored as typed by older versions,
        # keep only their first character and length (SEC1-004).
        try:
            masked = await asyncio.to_thread(core.auth.mask_unknown_names)
            if masked:
                logger.info("audit: masked old sign-in names", extra={"count": masked})
        except Exception:
            logger.exception("audit: could not mask old sign-in names")
        # Each Brain runs its own schedules, self-learning, project trash, channel polling and
        # MCP connections; a paused Brain runs none of them (ADR 0012, round 7 B6).
        await core.brains.start_all()
        # Brains whose 30 days in the trash are over are deleted for good (PR 2b-2).
        sweeper = asyncio.create_task(core.brains.purge_loop(), name="eve-brain-trash")
        # Finished exports and uploads left half way do not stay on the disk.
        files = asyncio.create_task(core.transfers.sweep_loop(), name="eve-brain-files")
        # Automatic background model: MAIN picks a light and a middle model (EVE-100).
        picks = asyncio.create_task(core.models.auto_loop(), name="eve-models-auto")
        # A local card (Ollama) a chat failed on is tried again until it answers (B2).
        local = asyncio.create_task(core.models.local_loop(), name="eve-models-local")
        # Claude plan tokens that run out within a week are reminded about (part (c)).
        tokens = asyncio.create_task(core.models.remind_loop(), name="eve-models-tokens")
        # A new release the host updater found rings the bell once (M9 PR11a, round 13 U3).
        announcer = asyncio.create_task(core.update_loop(), name="eve-update-notice")
        # The phone's digest at 11:30 and 17:30 (v0.0.3 Đợt 2, 2E N12).
        digest = asyncio.create_task(core.digest_loop(), name="eve-notify-digest")
        # Automatic two-way sync with GitHub, when the owner switched it on (2E).
        github = asyncio.create_task(core.github_sync.loop(), name="eve-github-sync")
        # The daily backup at the time chosen on the Backup screen, when switched on (A5).
        daily = asyncio.create_task(core.backup_loop(), name="eve-backup-schedule")
        # Remote access (v0.1.0): webhooks follow the tunnel's address when it changes.
        remote = asyncio.create_task(core.remote_loop(), name="eve-remote-access")
        # Meetings (v0.1.30): converts recordings, removes sound older than 30 days.
        meetings = asyncio.create_task(core.meetings.loop(), name="eve-meetings")
        tasks = [sweeper, files, announcer, picks, local, tokens, digest, github, daily, remote]
        tasks.append(meetings)
        if core.helpers is not None:  # Eve for Windows: no containers to do this
            tasks.append(asyncio.create_task(core.helpers.run(), name="eve-helpers"))
        if core.desktop is not None and core.desktop.claude is not None:
            tasks.append(asyncio.create_task(core.desktop.claude.run(), name="eve-claude-code"))
        if core.desktop is not None and core.desktop.updates is not None:
            tasks.append(asyncio.create_task(core.desktop.updates.run(), name="eve-windows-update"))
        yield
        core.meetings.stop()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        # A "Kết nối Claude" left open stops with the server.
        core.models.signin.stop()
        core.models.login.stop()
        # A "Back up now" still running gets a few seconds; if it is cut off, the next run
        # removes its half-written file (EVE-106 review L2).
        await core.backup.wait(timeout=8)
        await core.brains.shutdown()
        await codex_run.close_pool()
        core.db.dispose()
        logger.info("eve stopped")

    # The API reference is opt-in (EVE_API_DOCS), whatever the environment: a default install
    # copies .env.example, so "not prod" would publish it on every install (SEC1-001).
    docs = settings.api_docs
    app = FastAPI(
        title="Eve",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.state.eve = core
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        ip = client_ip_var.set(client_ip(request.scope, settings.trusted_proxy_header))
        try:
            response = await call_next(request)
        finally:
            client_ip_var.reset(ip)
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        return response

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        """Liveness probe for Docker and monitoring. Reveals no configuration."""
        return {"status": "ok", "version": __version__}

    app.include_router(auth_router)
    app.include_router(setup_router)
    app.include_router(setup_restore_router)
    app.include_router(brains_router)
    app.include_router(brain_router)
    app.include_router(files_router)
    app.include_router(models_router)
    app.include_router(chat_router)
    app.include_router(mcp_router)
    app.include_router(learning_router)
    app.include_router(improvement_router)
    app.include_router(jobs_router)
    app.include_router(loops_router)
    app.include_router(resonance_router)
    app.include_router(channels_router)
    app.include_router(projects_router)
    app.include_router(meetings_router)
    app.include_router(members_router)
    app.include_router(terms_router)
    app.include_router(secrets_router)
    app.include_router(skills_router)
    app.include_router(agents_router)
    app.include_router(approvals_router)
    app.include_router(chatbots_router)
    app.include_router(chatbot_inbox_router)
    app.include_router(teams_router)
    app.include_router(usage_router)
    app.include_router(github_router)
    app.include_router(google_router)
    app.include_router(meta_router)
    app.include_router(store_router)
    app.include_router(system_router)
    app.include_router(backup_router)
    app.include_router(github_sync_router)
    app.include_router(cloud_router)
    app.include_router(remote_router)
    app.include_router(audit_router)
    app.include_router(voice_router)
    app.include_router(images_router)
    app.include_router(desktop_router)
    if settings.web_dir is not None:
        install_web_files(app, settings.web_dir)  # last: it answers what no route took
    return app


def build_core(
    settings: Settings, db: Database | None = None, vault: Vault | None = None
) -> CoreState:
    """Shared services with every Brain open (but no background work yet)."""
    check_layout(settings)
    database = db or Database(settings.resolved_database_url)
    key_vault = vault or Vault.from_file(settings.resolved_master_key_file)
    core = CoreState.build(settings, database, key_vault)
    core.brains.open_all()
    return core


def build_app(
    settings: Settings, db: Database | None = None, vault: Vault | None = None
) -> tuple[ASGIApp, AppState]:
    """Full ASGI app: FastAPI wrapped in Host, header, rate and Origin protections.

    Returns the default Brain's services as well, for tests and the CLI; the app itself keeps
    the :class:`CoreState` on ``app.state.eve``.
    """
    configure_logging(settings)
    for old, new in legacy_env_in_use(dict(os.environ)):
        logger.warning(
            "environment variable %s is no longer read: rename it to %s in .env", old, new
        )
    core = build_core(settings, db, vault)

    def signed_in(request: HTTPConnection) -> bool:
        """A live session, locked or not: the route itself still answers 423 to a locked one."""
        try:
            core.auth.validate(session_token(request, settings), allow_locked=True, touch=False)
        except AuthenticationError:
            return False
        return True

    app: ASGIApp = BrainPathMiddleware(create_fastapi(core), core.brains.is_open, signed_in)
    secured = install_web_security(
        app,
        settings,
        core.api_limiter,
        extra_hosts=core.remote.hosts,
        extra_origins=core.remote.origins,
        unlimited=lambda scope: core.desktop is not None and core.desktop.is_own(scope),
        direct=lambda scope: from_here(scope) if core.desktop is not None else None,
    )
    return secured, core.brains.default()
