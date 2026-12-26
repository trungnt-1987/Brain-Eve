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
import re
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import ColumnElement, and_, delete, func, not_, or_, select, update

from eve.core.db import Database, fold_text, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.core.notify import CATEGORIES, category_of
from eve.core.notify_policy import GROUP_NAMES, Decision, group_of, priority_of, signature
from eve.jobs.models import InboxItem

logger = logging.getLogger("eve.jobs.inbox")

MAX_TITLE = 300
MAX_BODY = 20_000
#: How much of a body the search box looks through (the start of a long report).
SEARCH_BODY_CHARS = 2_000
MAX_QUERY = 100

#: The three lists of the Thông báo page (round 11, T3): unread, everything not archived, and
#: the archive.
View = Literal["unread", "all", "archived", "filtered"]
#: ``filtered``: what the notification filter kept from ringing, not archived ("Đã lọc", 2E).
VIEWS: tuple[str, ...] = ("unread", "all", "archived", "filtered")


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
    #: The filter's group and priority (2E); items stored before 2E read them from their kind.
    group: str = "other"
    priority: str = "important"
    #: Why it did not ring (``mode``, ``repeat``, ``muted``), None when it rang.
    filtered: str | None = None
    #: The owner's "Nên báo" (``needed``) or "Không cần báo" (``not_needed``).
    feedback: str | None = None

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
            group=row.notice_group or group_of(row.kind, row.level, row.source_ref),
            priority=row.priority
            or priority_of(group_of(row.kind, row.level, row.source_ref), row.level, row.kind),
            filtered=row.filtered,
            feedback=row.feedback,
        )


def _clip(text: str, limit: int) -> str:
    text = text.replace("\x00", "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


class InboxHub:
    """In-process fan-out of new items to open web streams (one Eve process in v0)."""

    def __init__(self, queue_size: int = 100) -> None:
        self._queue_size = queue_size
        self._subscribers: set[
            tuple[asyncio.AbstractEventLoop, asyncio.Queue[InboxView | None]]
        ] = set()
        self._lock = threading.Lock()
        #: The server stops: open streams say goodbye now, or it would wait for them.
        self.ending = False

    @property
    def subscriber_count(self) -> int:
        """Open streams (for tests and health)."""
        return len(self._subscribers)

    @contextlib.asynccontextmanager
    async def subscribe(self) -> AsyncIterator[asyncio.Queue[InboxView | None]]:
        """Register a queue on the running loop; removed when the block exits."""
        entry = (asyncio.get_running_loop(), asyncio.Queue[InboxView | None](self._queue_size))
        with self._lock:
            self._subscribers.add(entry)
        try:
            yield entry[1]
        finally:
            with self._lock:
                self._subscribers.discard(entry)

    def end(self) -> None:
        self.ending = True
        with self._lock:
            targets = list(self._subscribers)
        for loop, queue in targets:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(_offer, queue, None)

    def publish(self, item: InboxView) -> None:
        """Thread-safe. A slow client loses events rather than blocking Eve."""
        with self._lock:
            targets = list(self._subscribers)
        for loop, queue in targets:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(_offer, queue, item)


def _offer(queue: asyncio.Queue[InboxView | None], item: InboxView | None) -> None:
    with contextlib.suppress(asyncio.QueueFull):
        queue.put_nowait(item)


#: What a model card answers when a call fails (eve/providers), said for the owner (QA3-010: the
#: English sentence went into the notice as it was).
_PROVIDER_ERRORS = {
    "the API key was rejected": "Khoá API bị từ chối.",
    "the account has no credit left": "Tài khoản của Model đã hết số dư.",
    "the API key is not allowed to use this model": "Khoá API không được phép dùng Model này.",
    "the model or endpoint was not found": "Không tìm thấy Model hoặc địa chỉ gọi.",
    "the provider rate limit was reached; try again later": (
        "Model đã chạm giới hạn số lần gọi. Thử lại sau."
    ),
    "the provider is overloaded; try again later": "Model đang quá tải. Thử lại sau.",
}
_PROVIDER_HTTP = re.compile(r"the provider returned HTTP (\d{3})")


def error_text(error: str | None) -> str:
    """The error of a failed run as a notice shows it: the known sentences of a model card in
    Vietnamese, anything else (the words of another system) as it is."""
    text = (error or "").strip()
    for english, vietnamese in _PROVIDER_ERRORS.items():
        text = text.replace(english, vietnamese)
    return _PROVIDER_HTTP.sub(r"Model trả về lỗi HTTP \1.", text)


class InboxService:
    """CRUD for inbox items plus change notification."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self.listeners: list[Callable[[InboxView], None]] = []
        #: The notification filter (2E, ``NotifyPolicy.decide``): whether a notice rings, is
        #: stored quietly (already read, under "Đã lọc") or, for a group turned off, dropped.
        self.decide: Callable[[str, str, str, str | None, str], Decision] | None = None

    def add(
        self,
        kind: InboxKind,
        title: str,
        body: str = "",
        *,
        level: Level = Level.INFO,
        source_ref: str | None = None,
        untrusted: bool = False,
        group: str | None = None,
        priority: str | None = None,
        repeat: bool = False,
    ) -> InboxView:
        """Store an item and notify listeners. Listener errors never fail the caller.

        The same notice again (same source, kind, title and text) while the first one is still
        unread is not stored twice and does not ring again: the first one is returned (M12
        D2-35, as in ma_nguon-mau). A notice without a source is always stored.

        ``repeat=True`` turns that rule off for a notice the owner asked for each time it is
        due: a reminder that comes round again, the report of a scheduled run. Without it a
        daily "Uống thuốc" stopped ringing from the second day while the first notice was
        unread (QA3-001). Alarms that may fire over and over (errors, incidents) keep the rule.

        ``group`` and ``priority`` name the notice's group and priority when its kind does not
        say enough (an assistant's suggestion, a soft goal report); the filter then decides
        whether it rings (2E). A notice of a group the owner turned off is not stored: the
        returned view has id 0."""
        title = _clip(title.strip(), MAX_TITLE)
        if not title:
            raise InvalidInboxItemError("title is required")
        body = _clip(body, MAX_BODY)
        group = group or group_of(kind.value, level.value, source_ref)
        priority = priority or priority_of(group, level.value, kind.value)
        with self._db.session() as session:
            if source_ref is not None and not repeat:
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
        decision = self._decide(group, priority, title, source_ref, body)
        if decision.verdict == "drop":
            return InboxView(
                id=0,
                kind=kind.value,
                level=level.value,
                title=title,
                body="",
                source_ref=source_ref,
                untrusted=untrusted,
                read=True,
                archived=True,
                created_at=utcnow(),
                category=category_of(kind.value, level.value),
                group=decision.group,
                priority=decision.priority,
                filtered="off",
            )
        with self._db.session() as session:
            row = InboxItem(
                kind=kind.value,
                level=level.value,
                title=title,
                body=body,
                source_ref=source_ref,
                untrusted=untrusted,
                read_at=utcnow() if decision.filtered else None,
                notice_group=decision.group,
                priority=decision.priority,
                sig=decision.sig,
                filtered=decision.filtered,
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

    def _decide(
        self, group: str, priority: str, title: str, source: str | None, body: str
    ) -> Decision:
        if self.decide is None:
            return Decision(group, priority, signature(title))
        try:
            return self.decide(group, priority, title, source, body)
        except Exception:
            # A filter that cannot be read must not silence a reminder.
            logger.warning("notification filter unreadable; ringing", exc_info=True)
            return Decision(group, priority, signature(title))

    def set_feedback(self, item_id: int, value: str | None) -> InboxView:
        """Record the owner's "Nên báo" / "Không cần báo" on one item (None clears it)."""
        with self._db.session() as session:
            row = session.get(InboxItem, item_id)
            if row is None:
                raise NotFoundError("inbox item not found")
            row.feedback = value
            return InboxView.of(row)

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
    if view == "filtered":
        return [InboxItem.archived_at.is_(None), InboxItem.filtered.is_not(None)]
    if view == "archived":
        return [InboxItem.archived_at.is_not(None)]
    if view == "all":
        return [InboxItem.archived_at.is_(None)]
    return [InboxItem.archived_at.is_(None), InboxItem.read_at.is_(None)]


_KNOWN_KINDS = ("reminder", "job", "webhook", "kanban", "learning", "learning_digest", "loop")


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
    if category == "loop":
        return InboxItem.kind == "loop"
    return not_(InboxItem.kind.in_(_KNOWN_KINDS))


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


CITE_NOTE = (
    "Nội dung tại thời điểm thông báo, không phải trạng thái hiện tại. Hỏi gì tiếp cứ nhắn ở đây."
)


def cite_text(item: InboxView, *, brain: str = "", zone: str = "UTC") -> str:
    """A notice put into the Eve Core chat to ask about it (2E table N1, as ma_nguon-mau's
    "Javis Core" cite): its group, Brain and time, then the notice itself, said to be a
    snapshot so Eve checks the live state before talking about "now"."""
    try:
        tz = ZoneInfo(zone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    created = item.created_at if item.created_at.tzinfo else item.created_at.replace(tzinfo=UTC)
    when = created.astimezone(tz).strftime("%d/%m/%Y %H:%M")
    head = "Thông báo hệ thống" if item.kind == "system" else "Thông báo"
    meta = " · ".join(x for x in (GROUP_NAMES.get(item.group, ""), brain, when) if x)
    title = item.title.strip()
    body = item.body.strip()
    if title and body.startswith(title):
        body = body[len(title) :].strip()
    notice = f"**{title}**" + (f"\n{body}" if body else "")
    return "\n\n".join((f"**{head}** · {meta}", notice, f"_{CITE_NOTE}_"))
