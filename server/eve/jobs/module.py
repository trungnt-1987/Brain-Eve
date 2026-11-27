# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Wires the background-work services together (one instance per app, on ``state.jobs``)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from concurrent.futures import Future

from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError
from eve.engines.registry import EngineRegistry
from eve.jobs.inbox import InboxHub, InboxService, InboxView
from eve.jobs.kanban import KanbanService
from eve.jobs.push import PushMessage, PushService
from eve.jobs.schedule import InvalidScheduleError, zone
from eve.jobs.service import JobsService
from eve.jobs.tasks import CardTasks
from eve.jobs.webhooks import WebhookService
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.web import RateLimiter

logger = logging.getLogger("eve.jobs")

GENERIC_PUSH_TITLE = "Eve One: có thông báo mới"


class JobsModule:
    """Inbox, live stream, push, Kanban, scheduler and webhooks."""

    def __init__(
        self,
        settings: Settings,
        *,
        inbox: InboxService,
        hub: InboxHub,
        push: PushService,
        kanban: KanbanService,
        jobs: JobsService,
        webhooks: WebhookService,
    ) -> None:
        self.settings = settings
        self.inbox = inbox
        self.hub = hub
        self.push = push
        self.kanban = kanban
        self.jobs = jobs
        self.webhooks = webhooks
        #: Card changes that also touch jobs, notes or conversations (M9 PR6).
        self.tasks = CardTasks(kanban, jobs)
        self.webhook_limiter = RateLimiter(settings.webhook_rate_per_minute)
        self._loop: asyncio.AbstractEventLoop | None = None
        self.pending_pushes: set[Future[int]] = set()
        inbox.listeners.append(self._on_new_item)

    @classmethod
    def build(
        cls,
        settings: Settings,
        db: Database,
        secrets: SecretStore,
        audit: AuditLog,
        *,
        push: PushService | None = None,
    ) -> JobsModule:
        """Create every service from settings.

        ``push`` is the server-wide Web Push service: devices are shared by every Brain
        (ADR 0012), so each Brain's inbox notifies the same phones.
        """
        try:
            zone(settings.timezone)
        except InvalidScheduleError as exc:
            raise ConfigurationError(f"EVE_TIMEZONE: {exc.message}") from exc
        inbox = InboxService(db)
        kanban = KanbanService(db)
        return cls(
            settings,
            inbox=inbox,
            hub=InboxHub(),
            push=push
            or PushService(
                db,
                secrets,
                subject=settings.push_subject,
                allowed_hosts=settings.push_allowed_hosts,
            ),
            kanban=kanban,
            jobs=JobsService(
                db,
                inbox,
                audit,
                default_timezone=settings.timezone,
                prompt_max_tokens=settings.jobs_prompt_max_tokens,
            ),
            webhooks=WebhookService(
                db,
                secrets,
                audit,
                inbox,
                kanban,
                tolerance_seconds=settings.webhook_tolerance_seconds,
            ),
        )

    def bind_engines(self, registry: EngineRegistry) -> None:
        """Give scheduled prompts access to the chat engines."""
        self.jobs.engines = registry

    async def start(self) -> None:
        """Called from the app lifespan on the server's event loop."""
        self._loop = asyncio.get_running_loop()
        # A card Eve was working on when the server stopped is marked failed, not "working".
        self.kanban.interrupted()
        if self.settings.jobs_scheduler_enabled:
            self.jobs.start()

    def shutdown(self) -> None:
        """Called when the app stops."""
        self.jobs.shutdown()
        self._loop = None

    def _on_new_item(self, item: InboxView) -> None:
        self.hub.publish(item)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if self.settings.push_show_body and not item.untrusted:
            message = PushMessage(item.title, item.body[:200], tag=f"inbox-{item.id}")
        elif item.untrusted:
            message = PushMessage(GENERIC_PUSH_TITLE, tag=f"inbox-{item.id}")
        else:
            message = PushMessage(item.title, tag=f"inbox-{item.id}")
        with contextlib.suppress(RuntimeError):
            future = asyncio.run_coroutine_threadsafe(self.push.send_all(message), loop)
            self.pending_pushes.add(future)
            future.add_done_callback(self._push_done)

    def _push_done(self, future: Future[int]) -> None:
        self.pending_pushes.discard(future)
        if not future.cancelled() and future.exception() is not None:
            logger.warning("push delivery failed", exc_info=future.exception())
