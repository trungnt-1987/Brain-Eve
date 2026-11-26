# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from starlette.types import ASGIApp

from eve import __version__
from eve.auth.routes import router as auth_router
from eve.brain.routes import router as brain_router
from eve.channels.routes import router as channels_router
from eve.chat.routes import router as chat_router
from eve.core.config import Environment, Settings, get_settings
from eve.core.db import Database
from eve.core.errors import EveError, install_error_handlers
from eve.core.log import configure_logging, request_id_var
from eve.jobs.routes import router as jobs_router
from eve.learning.routes import router as learning_router
from eve.mcp.routes import router as mcp_router
from eve.projects.routes import router as projects_router
from eve.secrets_api.routes import router as secrets_router
from eve.security.vault import Vault
from eve.security.web import install_web_security
from eve.state import AppState

logger = logging.getLogger("eve.app")


def create_fastapi(state: AppState) -> FastAPI:
    """Build the FastAPI app (without the outer security middleware)."""
    settings = state.settings

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info("eve started", extra={"version": __version__, "env": settings.env.value})
        try:
            if state.brain.init():
                logger.info("vault initialised", extra={"path": str(state.brain.root)})
        except EveError as exc:
            logger.warning("vault not ready: %s", exc.message)
        mcp_refresh = asyncio.create_task(state.tooling.servers.refresh_all())
        learner = (
            asyncio.create_task(state.learning.loop(), name="eve-learning")
            if settings.learning_enabled
            else None
        )
        await state.jobs.start()
        purger = asyncio.create_task(state.projects.purge_loop(), name="eve-project-trash")
        # Telegram / Zalo Bot without a public address: Eve asks for new messages itself.
        pollers = [
            asyncio.create_task(state.channels.poll_loop(cid), name=f"eve-poll-{cid}")
            for cid in state.channels.pollable()
        ]
        yield
        for poller in pollers:
            poller.cancel()
        state.channels.cancel_pending()
        purger.cancel()
        state.jobs.shutdown()
        mcp_refresh.cancel()
        if learner is not None:
            learner.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await learner
        await state.tooling.servers.close()
        state.db.dispose()

    docs = settings.env is not Environment.PROD
    app = FastAPI(
        title="Eve One",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.state.eve = state
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        return response

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        """Liveness probe for Docker and monitoring. Reveals no configuration."""
        return {"status": "ok", "version": __version__}

    app.include_router(auth_router)
    app.include_router(brain_router)
    app.include_router(chat_router)
    app.include_router(mcp_router)
    app.include_router(learning_router)
    app.include_router(jobs_router)
    app.include_router(channels_router)
    app.include_router(projects_router)
    app.include_router(secrets_router)
    return app


def build_app(
    settings: Settings, db: Database | None = None, vault: Vault | None = None
) -> tuple[ASGIApp, AppState]:
    """Full ASGI app: FastAPI wrapped in Host, header, rate and Origin protections."""
    configure_logging(settings)
    database = db or Database(settings.resolved_database_url)
    key_vault = vault or Vault.from_file(settings.resolved_master_key_file)
    state = AppState.build(settings, database, key_vault)
    app = create_fastapi(state)
    return install_web_security(app, settings, state.api_limiter), state


def create_app() -> ASGIApp:
    """Uvicorn factory: ``uvicorn eve.app:create_app --factory``."""
    app, _ = build_app(get_settings())
    return app
