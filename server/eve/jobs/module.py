# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Wires the background-work services together (one instance per app, on ``state.jobs``)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from urllib.parse import quote

from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import ConfigurationError
from eve.core.notify import NotifyPrefs
from eve.core.notify_policy import RANK, Decision, NotifyPolicy, signature
from eve.jobs.inbox import InboxHub, InboxService, InboxView
from eve.jobs.kanban import KanbanService
from eve.jobs.push import PushMessage, PushService
from eve.jobs.schedule import InvalidScheduleError, zone
from eve.jobs.service import JobsService
from eve.jobs.tasks import CardTasks
from eve.jobs.webhooks import WebhookService
from eve.providers.registry import ProviderRegistry
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.web import RateLimiter

logger = logging.getLogger("eve.jobs")

GENERIC_PUSH_TITLE = "Eve: có thông báo mới"
#: What the messaging channels get for text that came from outside Eve: never the text itself
#: under Eve's name (M9 PR6, G8).
UNTRUSTED_CARD_NOTICE = "Eve: có lời nhắc của một thẻ tạo từ webhook. Mở Eve để xem."
UNTRUSTED_NOTICE = "Eve: có thông báo mới từ bên ngoài (webhook). Mở Eve để xem."
#: Characters of an item's body repeated on a messaging channel.
CHANNEL_BODY_CHARS = 500
#: Categories whose body stays on Eve's own notification page, even with
#: ``EVE_PUSH_SHOW_BODY`` (M9 PR8b security review): a learned instruction's title and the
#: names of learned memories are written from chats, and a chat may have read a web page or
#: a channel. Lock screens and messaging apps get only the fixed title.
INBOX_ONLY_BODY = frozenset({"learning", "learning_digest"})
#: Old read and archived items are removed this often (round 11, T8).
PRUNE_EVERY_SECONDS = 6 * 3600
PRUNE_FIRST_SECONDS = 120
#: Notices the owner scheduled (a reminder, a job, a loop round) reach the paired channels as
#: set, even when the filter kept them off the bell (as ma_nguon-mau: the filter only decides
#: whether the bell rings for what the owner asked to be sent).
SCHEDULED_REFS = ("job", "loop")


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
        self._pruner: asyncio.Task[None] | None = None
        self.pending_pushes: set[Future[int]] = set()
        #: The owner's choices in Settings > Thông báo (wired to the account in AppState).
        self.prefs: Callable[[], NotifyPrefs] = NotifyPrefs
        #: Sends a text to the owner on this Brain's paired messaging channels (AppState).
        self.notify_owner: Callable[[str], Awaitable[int]] | None = None
        #: The Brain's part of page URLs (``/b/<id>``): a click on a phone notice opens the
        #: Brain the notice belongs to, whichever Brain the phone showed last.
        self.url_prefix = ""
        #: The account's notification filter (2E), shared by every Brain (AppState).
        self.policy: NotifyPolicy | None = None
        inbox.decide = self._decide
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

    def bind_providers(self, registry: ProviderRegistry) -> None:
        """Give scheduled prompts access to the chat providers."""
        self.jobs.providers = registry

    async def start(self) -> None:
        """Called from the app lifespan on the server's event loop."""
        self._loop = asyncio.get_running_loop()
        # A card Eve was working on when the server stopped is marked failed, not "working".
        self.kanban.interrupted()
        if self.settings.jobs_scheduler_enabled:
            self.jobs.start()
            self._pruner = asyncio.create_task(self._prune_loop())

    def shutdown(self) -> None:
        """Called when the app stops."""
        self.jobs.shutdown()
        if self._pruner is not None:
            self._pruner.cancel()
            self._pruner = None
        self._loop = None

    # -- notices -----------------------------------------------------------------------------

    def _prefs(self) -> NotifyPrefs:
        try:
            return self.prefs()
        except Exception:
            logger.warning("notification choices unreadable; using the defaults", exc_info=True)
            return NotifyPrefs()

    def _decide(self, group: str, priority: str, title: str, source: str | None) -> Decision:
        if self.policy is None:
            return Decision(group, priority, signature(title))
        return self.policy.decide(group, priority, title, source)

    def prune(self) -> int:
        """Remove old read and archived items as the owner chose (round 11, T8). Audited when
        anything goes, with the counts and the days that applied (ISO 27001 A.8.10)."""
        prefs = self._prefs()
        removed = self.inbox.prune(read_days=prefs.read_days, archived_days=prefs.archived_days)
        total = removed["read"] + removed["archived"]
        if total:
            logger.info("old notices removed", extra={"count": total})
            self.jobs.audit.record(
                "inbox.prune",
                "success",
                actor="system",
                details={
                    **removed,
                    "read_days": prefs.read_days,
                    "archived_days": prefs.archived_days,
                },
            )
        return total

    async def _prune_loop(self) -> None:
        await asyncio.sleep(PRUNE_FIRST_SECONDS)
        while True:
            try:
                await asyncio.to_thread(self.prune)
            except Exception:
                logger.warning("removing old notices failed", exc_info=True)
            await asyncio.sleep(PRUNE_EVERY_SECONDS)

    async def drain(self) -> None:
        """Wait for the pushes and channel messages already started (tests, shutdown)."""
        while self.pending_pushes:
            await asyncio.gather(
                *(asyncio.wrap_future(f) for f in list(self.pending_pushes)),
                return_exceptions=True,
            )

    def _on_new_item(self, item: InboxView) -> None:
        """Every new item reaches the open pages; the phone and the messaging channels only
        when the owner turned them on for its category (round 11, T4).

        The filter (2E) comes first: a notice that did not ring never buzzes the phone (one
        worth a look waits for the digest), and reaches the channels only when the owner
        scheduled it. Past the day's push budget a notice that is not urgent waits for the
        digest too (N12)."""
        if not item.id:
            return  # dropped: its group is off
        self.hub.publish(item)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        prefs = self._prefs()
        route = prefs.route(item.category)
        if route.push:
            if item.filtered is None:
                if self._push_allowed(item, prefs):
                    self._start(self.push.send_all(self._push_message(item)), loop)
                else:
                    self._hold(item, prefs)
            elif RANK.get(item.priority, 1) >= RANK["important"]:
                self._hold(item, prefs)
        scheduled = (
            item.kind == "reminder" or (item.source_ref or "").split(":", 1)[0] in SCHEDULED_REFS
        )
        if route.channel and self.notify_owner is not None and (item.filtered is None or scheduled):
            self._start(self._to_channels(item), loop)

    def _push_allowed(self, item: InboxView, prefs: NotifyPrefs) -> bool:
        if self.policy is None:
            return True
        return self.policy.push_gate(item.priority, prefs.push_daily)

    def _hold(self, item: InboxView, prefs: NotifyPrefs) -> None:
        """Keep a notice for the next digest (N12), when the owner wants digests."""
        if self.policy is None or not prefs.digest:
            return
        try:
            self.policy.queue_digest(item.group, item.title, item.id, self.url_prefix)
        except Exception:
            logger.warning("notice not queued for the digest", exc_info=True)

    def _push_message(self, item: InboxView) -> PushMessage:
        url = self.url_prefix + notice_url(item)
        if item.untrusted:
            return PushMessage(GENERIC_PUSH_TITLE, tag=f"inbox-{item.id}", url=url)
        if self.settings.push_show_body and item.category not in INBOX_ONLY_BODY:
            return PushMessage(item.title, item.body[:200], tag=f"inbox-{item.id}", url=url)
        return PushMessage(item.title, tag=f"inbox-{item.id}", url=url)

    async def _to_channels(self, item: InboxView) -> int:
        if self.notify_owner is None:
            return 0
        try:
            return await self.notify_owner(channel_text(item, self.settings.push_show_body))
        except Exception:
            # The inbox already has it; a channel that is down must not fail anything.
            logger.warning("notice not sent to channels", exc_info=True)
            return 0

    def _start(self, work: Awaitable[int], loop: asyncio.AbstractEventLoop) -> None:
        async def run() -> int:
            return await work

        try:
            future = asyncio.run_coroutine_threadsafe(run(), loop)
        except RuntimeError:
            close = getattr(work, "close", None)
            if close is not None:
                close()
            return
        self.pending_pushes.add(future)
        future.add_done_callback(self._push_done)

    def _push_done(self, future: Future[int]) -> None:
        self.pending_pushes.discard(future)
        if not future.cancelled() and future.exception() is not None:
            logger.warning("push delivery failed", exc_info=future.exception())


def channel_text(item: InboxView, show_body: bool = False) -> str:
    """The message a paired channel gets for one item. Text from outside Eve is never
    repeated there under Eve's name (G8): a fixed notice says to open Eve instead.

    The body (a job's result or its error text) goes along only when the operator lets item
    text onto lock screens (``EVE_PUSH_SHOW_BODY``): a messaging app is a server outside Eve and
    shows previews too, so it follows the same choice as the phone (security review)."""
    if item.untrusted:
        if (item.source_ref or "").startswith("card:"):
            return UNTRUSTED_CARD_NOTICE
        return UNTRUSTED_NOTICE
    body = item.body.strip()
    if not show_body or item.category == "reminder" or item.category in INBOX_ONLY_BODY or not body:
        return item.title
    if len(body) > CHANNEL_BODY_CHARS:
        body = body[: CHANNEL_BODY_CHARS - 1] + "…"
    return f"{item.title}\n\n{body}"


def notice_url(item: InboxView) -> str:
    """Where a click on the notice opens (round 11, T2): the card, the job of the Eve tab, a
    learning proposal or the learned memories (H8), a chat, the Models page, the Update page
    (M9 PR11a), or the notification page."""
    ref = item.source_ref or ""
    kind, _, ident = ref.partition(":")
    if kind == "card" and ident:
        return f"/tasks?card={quote(ident, safe='')}"
    if kind == "loop" and ident:
        return f"/recurring?loop={quote(ident, safe='')}"
    if kind == "incident" and ident:
        return "/recurring?tab=incidents"
    # An assistant spoke by itself or a goal reports (Auto, Cộng hưởng, v0.0.3 Q4).
    if kind == "persona" and ident:
        return f"/partners?p={quote(ident, safe='')}"
    if kind == "job" and ident:
        return f"/tasks?tab=eve&job={quote(ident, safe='')}"
    if kind == "proposal" and ident:
        return f"/learning?proposal={quote(ident, safe='')}"
    if kind == "learning" and ident == "memories":
        return "/learning?tab=memories"
    # A chat that can go back to a local card (EVE-100, table (a) B2).
    if kind == "chat" and ident:
        return f"/chat?c={quote(ident, safe='')}"
    # A Claude plan token about to run out (EVE-100 part (c)): Settings > Models (M9.2).
    if kind == "models" and ident:
        return "/settings/models"
    # A new release found by the host updater (M9 PR11a).
    if kind == "update" and ident:
        return "/settings/update"
    return f"/notifications?item={item.id}"
