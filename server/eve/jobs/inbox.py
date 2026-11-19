# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Inbox: where reminders, job results and webhooks land for the owner (EVE-039).

New items are announced to listeners (live web stream, Web Push). Text that arrived from
outside Eve (webhooks) is stored with ``untrusted=True`` so that later features, such as
handing an item to an engine, can treat it as data and never as instructions.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import func, select, update

from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.jobs.models import InboxItem

logger = logging.getLogger("eve.jobs.inbox")

MAX_TITLE = 300
MAX_BODY = 20_000


class InboxKind(StrEnum):
    """Where an item came from."""

    REMINDER = "reminder"
    JOB = "job"
    WEBHOOK = "webhook"
    KANBAN = "kanban"
    SYSTEM = "system"


class Level(StrEnum):
    """How much attention the item needs."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class InvalidInboxItemError(EveError):
    """Bad inbox input."""

    code = "invalid_inbox_item"


@dataclass(frozen=True)
class InboxView:
    """An inbox item as returned by the API."""

    id: int
    kind: str
    level: str
    title: str
    body: str
    source_ref: str | None
    untrusted: bool
    read: bool
    archived: bool
    created_at: datetime

    @classmethod
    def of(cls, row: InboxItem) -> InboxView:
        """Build from a row."""
        return cls(
            id=row.id,
            kind=row.kind,
            level=row.level,
            title=row.title,
            body=row.body,
            source_ref=row.source_ref,
            untrusted=row.untrusted,
            read=row.read_at is not None,
            archived=row.archived_at is not None,
            created_at=row.created_at,
        )


def _clip(text: str, limit: int) -> str:
    text = text.replace("\x00", "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


class InboxHub:
    """In-process fan-out of new items to open web streams (one Eve process in v0)."""

    def __init__(self, queue_size: int = 100) -> None:
        self._queue_size = queue_size
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[InboxView]]] = set()
        self._lock = threading.Lock()

    @property
    def subscriber_count(self) -> int:
        """Open streams (for tests and health)."""
        return len(self._subscribers)

    @contextlib.asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[InboxView]]:
        """Register a queue on the running loop; removed when the block exits."""
        entry = (asyncio.get_running_loop(), asyncio.Queue[InboxView](self._queue_size))
        with self._lock:
            self._subscribers.add(entry)
        try:
            yield entry[1]
        finally:
            with self._lock:
                self._subscribers.discard(entry)

    def publish(self, item: InboxView) -> None:
        """Thread-safe. A slow client loses events rather than blocking Eve."""
        with self._lock:
            targets = list(self._subscribers)
        for loop, queue in targets:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(_offer, queue, item)


def _offer(queue: asyncio.Queue[InboxView], item: InboxView) -> None:
    with contextlib.suppress(asyncio.QueueFull):
        queue.put_nowait(item)


class InboxService:
    """CRUD for inbox items plus change notification."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self.listeners: list[Callable[[InboxView], None]] = []

    def add(
        self,
        kind: InboxKind,
        title: str,
        body: str = "",
        *,
        level: Level = Level.INFO,
        source_ref: str | None = None,
        untrusted: bool = False,
    ) -> InboxView:
        """Store an item and notify listeners. Listener errors never fail the caller."""
        title = _clip(title.strip(), MAX_TITLE)
        if not title:
            raise InvalidInboxItemError("title is required")
        with self._db.session() as session:
            row = InboxItem(
                kind=kind.value,
                level=level.value,
                title=title,
                body=_clip(body, MAX_BODY),
                source_ref=source_ref,
                untrusted=untrusted,
            )
            session.add(row)
            session.flush()
            view = InboxView.of(row)
        for listener in list(self.listeners):
            try:
                listener(view)
            except Exception:
                logger.exception("inbox listener failed")
        return view

    def items(
        self,
        *,
        unread_only: bool = False,
        include_archived: bool = False,
        kind: str | None = None,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[InboxView]:
        """Newest first, paged by ``before_id``."""
        query = select(InboxItem).order_by(InboxItem.id.desc()).limit(min(max(limit, 1), 200))
        if unread_only:
            query = query.where(InboxItem.read_at.is_(None))
        if not include_archived:
            query = query.where(InboxItem.archived_at.is_(None))
        if kind:
            query = query.where(InboxItem.kind == kind)
        if before_id:
            query = query.where(InboxItem.id < before_id)
        with self._db.session() as session:
            return [InboxView.of(row) for row in session.scalars(query)]

    def unread_count(self) -> int:
        """Unread, not archived."""
        with self._db.session() as session:
            count = session.scalar(
                select(func.count(InboxItem.id)).where(
                    InboxItem.read_at.is_(None), InboxItem.archived_at.is_(None)
                )
            )
            return int(count or 0)

    def get(self, item_id: int) -> InboxView:
        """One item."""
        with self._db.session() as session:
            row = session.get(InboxItem, item_id)
            if row is None:
                raise NotFoundError("inbox item not found")
            return InboxView.of(row)

    def mark(
        self, item_id: int, *, read: bool | None = None, archived: bool | None = None
    ) -> InboxView:
        """Set or clear the read and archived flags."""
        now = utcnow()
        with self._db.session() as session:
            row = session.get(InboxItem, item_id)
            if row is None:
                raise NotFoundError("inbox item not found")
            if read is not None:
                row.read_at = now if read else None
            if archived is not None:
                row.archived_at = now if archived else None
            return InboxView.of(row)

    def mark_all_read(self) -> int:
        """Mark every unread, not archived item as read. Returns how many changed."""
        with self._db.session() as session:
            result = session.execute(
                update(InboxItem)
                .where(InboxItem.read_at.is_(None), InboxItem.archived_at.is_(None))
                .values(read_at=utcnow())
            )
            return int(getattr(result, "rowcount", 0) or 0)

    def delete(self, item_id: int) -> None:
        """Remove an item for good."""
        with self._db.session() as session:
            row = session.get(InboxItem, item_id)
            if row is None:
                raise NotFoundError("inbox item not found")
            session.delete(row)
