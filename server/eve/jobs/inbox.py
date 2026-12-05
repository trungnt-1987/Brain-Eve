# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Inbox: where reminders, job results and webhooks land for the owner (EVE-039).

New items are announced to listeners (live web stream, Web Push). Text that arrived from
outside Eve (webhooks) is stored with ``untrusted=True`` so that later features, such as
handing an item to a provider, can treat it as data and never as instructions.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal

from sqlalchemy import ColumnElement, and_, delete, func, not_, or_, select, update

from eve.core.db import Database, fold_text, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.core.notify import CATEGORIES, category_of
from eve.jobs.models import InboxItem

logger = logging.getLogger("eve.jobs.inbox")

MAX_TITLE = 300
MAX_BODY = 20_000
#: How much of a body the search box looks through (the start of a long report).
SEARCH_BODY_CHARS = 2_000
MAX_QUERY = 100

#: The three lists of the Thông báo page (round 11, T3): unread, everything not archived, and
#: the archive.
View = Literal["unread", "all", "archived"]
VIEWS: tuple[str, ...] = ("unread", "all", "archived")


class InboxKind(StrEnum):
    """Where an item came from."""

    REMINDER = "reminder"
    JOB = "job"
    WEBHOOK = "webhook"
    KANBAN = "kanban"
    SYSTEM = "system"
    #: Self-learning: a proposal waiting for the owner (M9 PR8b, H8).
    LEARNING = "learning"
    #: Once a day, "Eve đã nhớ N điều hôm nay" (M9 PR8b, H8).
    LEARNING_DIGEST = "learning_digest"
    #: The result of one loop round (v0.0.3 C8): on the bell and the messaging channels by
    #: default, as ma_nguon-mau sends every round to Telegram (2C table K4).
    LOOP = "loop"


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
    #: Nhắc hẹn, Kết quả việc, Việc lỗi, Webhook, Hệ thống or Tự học (round 11, T4).
    category: str = "system"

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
            category=category_of(row.kind, row.level),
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
        #: Whether a category rings the bell (Settings > Thông báo). An item whose bell is off
        #: is still stored, already read, so the page lists it but it never counts or pops up.
        self.bell: Callable[[str], bool] | None = None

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
        """Store an item and notify listeners. Listener errors never fail the caller.

        The same notice again (same source, kind, title and text) while the first one is still
        unread is not stored twice and does not ring again: the first one is returned (M12
        D2-35, as in ma_nguon-mau). A notice without a source is always stored."""
        title = _clip(title.strip(), MAX_TITLE)
        if not title:
            raise InvalidInboxItemError("title is required")
        body = _clip(body, MAX_BODY)
        quiet = not self._rings(category_of(kind.value, level.value))
        with self._db.session() as session:
            if source_ref is not None:
                same = session.scalars(
                    select(InboxItem)
                    .where(
                        InboxItem.source_ref == source_ref,
                        InboxItem.kind == kind.value,
                        InboxItem.title == title,
                        InboxItem.body == body,
                        InboxItem.read_at.is_(None),
                        InboxItem.archived_at.is_(None),
                    )
                    .order_by(InboxItem.id.desc())
                    .limit(1)
                ).first()
                if same is not None:
                    return InboxView.of(same)
            row = InboxItem(
                kind=kind.value,
                level=level.value,
                title=title,
                body=body,
                source_ref=source_ref,
                untrusted=untrusted,
                read_at=utcnow() if quiet else None,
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

    def _rings(self, category: str) -> bool:
        if self.bell is None:
            return True
        try:
            return self.bell(category)
        except Exception:
            # A preference that cannot be read must not silence a reminder.
            logger.warning("bell preference unreadable; ringing", exc_info=True)
            return True

    def items(
        self,
        *,
        unread_only: bool = False,
        include_archived: bool = False,
        kind: str | None = None,
        before_id: int | None = None,
        limit: int = 50,
        view: View | None = None,
        category: str | None = None,
        query: str | None = None,
    ) -> list[InboxView]:
        """Newest first, paged by ``before_id``.

        ``view`` picks one list of the Thông báo page (T3): ``unread``, ``all`` (everything not
        archived) or ``archived``; without it the older flags apply. ``category`` and
        ``query`` (words in the title or body) narrow it further.
        """
        stmt = select(InboxItem).order_by(InboxItem.id.desc()).limit(min(max(limit, 1), 200))
        if view is not None:
            stmt = stmt.where(*_view_filter(view))
        else:
            if unread_only:
                stmt = stmt.where(InboxItem.read_at.is_(None))
            if not include_archived:
                stmt = stmt.where(InboxItem.archived_at.is_(None))
        if kind:
            stmt = stmt.where(InboxItem.kind == kind)
        if category:
            stmt = stmt.where(_category_filter(category))
        if query and (words := " ".join(query.split())[:MAX_QUERY]):
            stmt = stmt.where(self._matches(words))
        if before_id:
            stmt = stmt.where(InboxItem.id < before_id)
        with self._db.session() as session:
            return [InboxView.of(row) for row in session.scalars(stmt)]

    def _matches(self, words: str) -> ColumnElement[bool]:
        """Title or body holds ``words``, whatever the case and accents ("hop" finds "Họp").
        SQLite has ``eve_fold`` (:func:`eve.core.db.fold_text`); another database falls back
        to a case-insensitive LIKE. Only the first ``SEARCH_BODY_CHARS`` of a body are folded:
        the fold runs in Python on every row, and a 20 KB report must not make each keystroke
        of the search box a heavy scan (security review)."""
        if self._db.engine.dialect.name == "sqlite":
            body = func.substr(InboxItem.body, 1, SEARCH_BODY_CHARS)
            text = func.eve_fold(InboxItem.title + " " + body)
            return func.instr(text, fold_text(words)) > 0
        pattern = "%" + _escape_like(words) + "%"
        return or_(
            InboxItem.title.ilike(pattern, escape="\\"),
            InboxItem.body.ilike(pattern, escape="\\"),
        )

    def counts(self, view: View = "unread") -> dict[str, Any]:
        """Numbers for the chips of the Thông báo page: each list, and each category in
        ``view``."""
        with self._db.session() as session:
            views = {
                name: int(
                    session.scalar(select(func.count(InboxItem.id)).where(*_view_filter(name))) or 0
                )
                for name in VIEWS
            }
            rows = session.execute(
                select(InboxItem.kind, InboxItem.level, func.count(InboxItem.id))
                .where(*_view_filter(view))
                .group_by(InboxItem.kind, InboxItem.level)
            ).all()
        categories = dict.fromkeys(CATEGORIES, 0)
        for kind, level, count in rows:
            name = category_of(kind, level)
            categories[name] = categories.get(name, 0) + int(count)
        return {"views": views, "categories": categories}

    def prune(self, *, read_days: int, archived_days: int) -> dict[str, int]:
        """Remove read items older than ``read_days`` and archived ones older than
        ``archived_days`` (round 11, T8). Unread items stay whatever their age, archived or
        not; ``0`` keeps everything of that kind. Returns how many of each were removed."""
        now = utcnow()
        removed = {"read": 0, "archived": 0}
        with self._db.session() as session:
            if read_days > 0:
                result = session.execute(
                    delete(InboxItem).where(
                        InboxItem.archived_at.is_(None),
                        InboxItem.read_at.is_not(None),
                        InboxItem.read_at < now - timedelta(days=read_days),
                    )
                )
                removed["read"] = int(getattr(result, "rowcount", 0) or 0)
            if archived_days > 0:
                # Archiving does not read an item: one archived unread stays (security review).
                result = session.execute(
                    delete(InboxItem).where(
                        InboxItem.archived_at.is_not(None),
                        InboxItem.read_at.is_not(None),
                        InboxItem.archived_at < now - timedelta(days=archived_days),
                    )
                )
                removed["archived"] = int(getattr(result, "rowcount", 0) or 0)
        return removed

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


def _view_filter(view: str) -> list[ColumnElement[bool]]:
    if view == "archived":
        return [InboxItem.archived_at.is_not(None)]
    if view == "all":
        return [InboxItem.archived_at.is_(None)]
    return [InboxItem.archived_at.is_(None), InboxItem.read_at.is_(None)]


_KNOWN_KINDS = ("reminder", "job", "webhook", "kanban", "learning", "learning_digest")


def _category_filter(category: str) -> ColumnElement[bool]:
    """SQL for :func:`eve.core.notify.category_of`."""
    if category == "reminder":
        return InboxItem.kind == "reminder"
    if category == "job":
        return and_(InboxItem.kind == "job", InboxItem.level != "error")
    if category == "job_error":
        return and_(InboxItem.kind == "job", InboxItem.level == "error")
    if category == "webhook":
        return InboxItem.kind.in_(("webhook", "kanban"))
    if category == "learning":
        return InboxItem.kind == "learning"
    if category == "learning_digest":
        return InboxItem.kind == "learning_digest"
    return not_(InboxItem.kind.in_(_KNOWN_KINDS))


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
