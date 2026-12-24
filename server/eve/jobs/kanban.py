# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Kanban board for the owner's work items (EVE-038), the "Của tôi" tab of the Nhiệm vụ page.

Columns are fixed in v0 (backlog, todo, doing, done) to keep the board simple. Every change
must send the card's current ``version``; a stale version gets 409 so two open tabs cannot
silently overwrite each other.

PR6 (round 10) adds a checklist (C3), a due date without a time (C5), "remind me" minutes
(C5), who works on the card (G1) and links to notes and conversations (C4). A due date
without a time is stored as midnight UTC of that calendar date with ``due_all_day`` set, so
the date never shifts with the viewer's timezone.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.models import CardLink, KanbanCard
from eve.meetings.models import MeetingMember
from eve.projects.models import Project

MAX_LABELS = 10
MAX_LABEL_CHARS = 32
MAX_CARDS_PER_COLUMN = 500
MAX_SUBTASKS = 50
MAX_SUBTASK_CHARS = 300
MAX_LINKS = 10
MAX_REMIND_MINUTES = 7 * 24 * 60
#: Due dates are kept to years where time-zone and reminder arithmetic cannot overflow.
DUE_MIN_YEAR, DUE_MAX_YEAR = 1970, 9000
#: The "Xong" column shows cards finished in the last two weeks (round 10, C7).
DONE_DAYS = 14
_SUBTASK_ID = re.compile(r"^[a-z0-9]{1,16}$")


class Column(StrEnum):
    """Board columns, left to right."""

    BACKLOG = "backlog"
    TODO = "todo"
    DOING = "doing"
    DONE = "done"


class Priority(StrEnum):
    """Card priority."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class Assignee(StrEnum):
    """Who works on the card (round 10, G1)."""

    ME = "me"
    EVE = "eve"


class EveState(StrEnum):
    """Where Eve is with a card handed to her."""

    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class LinkKind(StrEnum):
    """What a card link points at."""

    NOTE = "note"
    CHAT = "chat"


class InvalidCardError(EveError):
    """Bad card input."""

    code = "invalid_card"


class TooManyLinksError(InvalidCardError):
    """The card already has the most links allowed; details carry ``max``."""

    code = "too_many_links"


@dataclass(frozen=True)
class CardView:
    """A card as returned by the API."""

    id: str
    title: str
    description: str
    column: str
    position: int
    priority: str
    labels: list[str]
    due_at: datetime | None
    source: str
    version: int
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    project_id: str | None = None
    subtasks: list[dict[str, Any]] = field(default_factory=list)
    due_all_day: bool = False
    remind_minutes: int | None = None
    assignee: str = Assignee.ME.value
    eve_state: str | None = None
    link_count: int = 0
    #: The person it was given to and the meeting it comes from (v0.1.30).
    member_id: str | None = None
    member_name: str = ""
    meeting_id: str | None = None

    @classmethod
    def of(cls, row: KanbanCard, *, link_count: int = 0) -> CardView:
        """Build from a row."""
        return cls(
            id=row.id,
            title=row.title,
            description=row.description,
            column=row.column,
            position=row.position,
            priority=row.priority,
            labels=list(row.labels or []),
            due_at=row.due_at,
            source=row.source,
            version=row.version,
            completed_at=row.completed_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
            project_id=row.project_id,
            subtasks=_stored_subtasks(row.subtasks),
            due_all_day=bool(row.due_all_day),
            remind_minutes=row.remind_minutes,
            assignee=row.assignee or Assignee.ME.value,
            eve_state=row.eve_state,
            link_count=link_count,
            member_id=row.member_id,
            member_name=row.member_name,
            meeting_id=row.meeting_id,
        )


@dataclass(frozen=True)
class LinkView:
    """A card link; ``title`` and ``missing`` are filled in by the caller that can see notes
    and conversations."""

    id: int
    card_id: str
    kind: str
    target: str
    created_at: datetime
    title: str = ""
    missing: bool = False


@dataclass(frozen=True)
class Rescheduled:
    """A card moved to today by "Dời tất cả sang hôm nay", with what it had before (undo)."""

    id: str
    version: int
    due_at: datetime | None
    due_all_day: bool


def _labels(labels: list[str] | None) -> list[str]:
    clean: list[str] = []
    for label in labels or []:
        text = " ".join(label.split())[:MAX_LABEL_CHARS]
        if text and text not in clean:
            clean.append(text)
    if len(clean) > MAX_LABELS:
        raise InvalidCardError(f"at most {MAX_LABELS} labels")
    return clean


def _subtasks(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """A clean checklist: at most 50 items, text 1..300 characters, ids kept or made."""
    clean: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items or []:
        text = " ".join(str(item.get("text", "")).split())[:MAX_SUBTASK_CHARS]
        if not text:
            continue
        sid = str(item.get("id") or "")
        if not _SUBTASK_ID.match(sid) or sid in seen:
            sid = secrets.token_hex(4)
        seen.add(sid)
        clean.append({"id": sid, "text": text, "done": bool(item.get("done"))})
    if len(clean) > MAX_SUBTASKS:
        raise InvalidCardError(f"at most {MAX_SUBTASKS} subtasks", max=MAX_SUBTASKS)
    return clean


def _stored_subtasks(value: Any) -> list[dict[str, Any]]:
    """The checklist as stored, read defensively: a Brain imported from a file may hold
    anything in the JSON column, and one bad card must not stop the whole board loading."""
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value[:MAX_SUBTASKS]:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "id": str(item.get("id") or "")[:16],
                "text": str(item.get("text") or "")[:MAX_SUBTASK_CHARS],
                "done": bool(item.get("done")),
            }
        )
    return out


def _remind(minutes: int | None) -> int | None:
    if minutes is None:
        return None
    if not 0 <= minutes <= MAX_REMIND_MINUTES:
        raise InvalidCardError(f"remind_minutes must be 0..{MAX_REMIND_MINUTES}")
    return minutes


def _due(due_at: datetime | None, all_day: bool) -> datetime | None:
    """An aware UTC moment; a date without a time is midnight UTC of its calendar date."""
    if due_at is None:
        return None
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=UTC)
    due_at = due_at.astimezone(UTC)
    if not DUE_MIN_YEAR <= due_at.year <= DUE_MAX_YEAR:
        raise InvalidCardError(f"due_at must be in the years {DUE_MIN_YEAR}..{DUE_MAX_YEAR}")
    if all_day:
        return datetime.combine(due_at.date(), time(0, 0), tzinfo=UTC)
    return due_at


def due_moment(due_at: datetime, all_day: bool, tz: ZoneInfo, at: time = time(8, 0)) -> datetime:
    """The moment a due date stands for in ``tz``: the time itself, or ``at`` on that day for a
    date without a time (used to place "remind me" reminders)."""
    if not all_day:
        return due_at
    return datetime.combine(due_at.astimezone(UTC).date(), at, tzinfo=tz).astimezone(UTC)


def is_overdue(card: CardView, now: datetime, tz: ZoneInfo) -> bool:
    """Due before now (a date without a time: before today in ``tz``) and not done."""
    if card.due_at is None or card.column == Column.DONE:
        return False
    if card.due_all_day:
        return card.due_at.astimezone(UTC).date() < now.astimezone(tz).date()
    return card.due_at < now


_UNSET: Any = object()


def check_project(session: Session, project_id: str) -> str:
    """A live (not trashed) project id, or :class:`InvalidCardError` (round 5, Y2)."""
    row = session.get(Project, project_id)
    if row is None or row.deleted_at is not None:
        raise InvalidCardError("unknown project")
    return row.id


def _title(title: str) -> str:
    text = " ".join(title.split())
    if not text:
        raise InvalidCardError("title is required")
    return text[:300]


def add_card(
    session: Session,
    title: str,
    *,
    description: str = "",
    column: Column = Column.BACKLOG,
    priority: Priority = Priority.NORMAL,
    labels: list[str] | None = None,
    due_at: datetime | None = None,
    due_all_day: bool = False,
    remind_minutes: int | None = None,
    subtasks: list[dict[str, Any]] | None = None,
    source: str = "web",
    project_id: str | None = None,
) -> KanbanCard:
    """A card at the bottom of ``column``, in the caller's transaction."""
    project = check_project(session, project_id) if project_id else None
    count = session.scalar(
        select(func.count(KanbanCard.id)).where(KanbanCard.column == column.value)
    )
    if (count or 0) >= MAX_CARDS_PER_COLUMN:
        raise InvalidCardError("column is full; archive or delete done cards first")
    top = session.scalar(
        select(func.max(KanbanCard.position)).where(KanbanCard.column == column.value)
    )
    all_day = bool(due_all_day and due_at is not None)
    row = KanbanCard(
        id=secrets.token_hex(8),
        title=_title(title),
        description=description[:20_000],
        column=column.value,
        position=(top + 1) if top is not None else 0,
        priority=priority.value,
        labels=_labels(labels),
        due_at=_due(due_at, all_day),
        due_all_day=all_day,
        remind_minutes=_remind(remind_minutes),
        subtasks=_subtasks(subtasks),
        assignee=Assignee.ME.value,
        source=source[:16],
        project_id=project,
        version=1,
        completed_at=utcnow() if column is Column.DONE else None,
    )
    session.add(row)
    session.flush()
    return row


class KanbanService:
    """Create, edit, move and delete cards, and keep their links."""

    def __init__(self, db: Database, *, clock: Any = utcnow) -> None:
        self._db = db
        self._clock = clock

    def board(
        self, project_id: str | None = None, *, done_days: int | None = DONE_DAYS
    ) -> dict[str, list[CardView]]:
        """Every column with its cards in order, optionally of one project. Cards of a
        project in the trash are hidden until it is restored. The "Xong" column only holds
        cards finished in the last ``done_days`` days (``None``: all of them)."""
        result: dict[str, list[CardView]] = {c.value: [] for c in Column}
        with self._db.session() as session:
            stmt = (
                select(KanbanCard)
                .outerjoin(Project, Project.id == KanbanCard.project_id)
                .where(Project.deleted_at.is_(None))
            )
            if project_id:
                stmt = stmt.where(KanbanCard.project_id == project_id)
            if done_days is not None:
                since = self._clock() - timedelta(days=done_days)
                stmt = stmt.where(
                    (KanbanCard.column != Column.DONE.value)
                    | KanbanCard.completed_at.is_(None)
                    | (KanbanCard.completed_at >= since)
                )
            rows = list(
                session.scalars(
                    stmt.order_by(KanbanCard.column, KanbanCard.position, KanbanCard.created_at)
                )
            )
            counts = self._link_counts(session, [r.id for r in rows])
            for row in rows:
                result.setdefault(row.column, []).append(
                    CardView.of(row, link_count=counts.get(row.id, 0))
                )
        return result

    def done(self, project_id: str | None = None, limit: int = 500) -> list[CardView]:
        """Finished cards, newest first, older ones included (the "Đã xong" filter)."""
        with self._db.session() as session:
            stmt = (
                select(KanbanCard)
                .outerjoin(Project, Project.id == KanbanCard.project_id)
                .where(Project.deleted_at.is_(None), KanbanCard.column == Column.DONE.value)
            )
            if project_id:
                stmt = stmt.where(KanbanCard.project_id == project_id)
            rows = list(
                session.scalars(
                    stmt.order_by(
                        KanbanCard.completed_at.desc(), KanbanCard.created_at.desc()
                    ).limit(limit)
                )
            )
            counts = self._link_counts(session, [r.id for r in rows])
            return [CardView.of(r, link_count=counts.get(r.id, 0)) for r in rows]

    def get(self, card_id: str) -> CardView:
        """One card."""
        with self._db.session() as session:
            row = self._load(session, card_id)
            return CardView.of(row, link_count=self._link_counts(session, [row.id]).get(row.id, 0))

    def create(
        self,
        title: str,
        *,
        description: str = "",
        column: Column = Column.BACKLOG,
        priority: Priority = Priority.NORMAL,
        labels: list[str] | None = None,
        due_at: datetime | None = None,
        due_all_day: bool = False,
        remind_minutes: int | None = None,
        subtasks: list[dict[str, Any]] | None = None,
        source: str = "web",
        project_id: str | None = None,
    ) -> CardView:
        """Add a card at the bottom of ``column``."""
        with self._db.session() as session:
            row = add_card(
                session,
                title,
                description=description,
                column=column,
                priority=priority,
                labels=labels,
                due_at=due_at,
                due_all_day=due_all_day,
                remind_minutes=remind_minutes,
                subtasks=subtasks,
                source=source,
                project_id=project_id,
            )
            return CardView.of(row)

    def update(
        self,
        card_id: str,
        version: int,
        *,
        title: str | None = None,
        description: str | None = None,
        priority: Priority | None = None,
        labels: list[str] | None = None,
        due_at: datetime | None = None,
        due_all_day: bool | None = None,
        clear_due: bool = False,
        remind_minutes: int | None = _UNSET,
        subtasks: list[dict[str, Any]] | None = None,
        project_id: str | None = _UNSET,
        member_id: str | None = _UNSET,
    ) -> CardView:
        """Edit fields. Fields left as None keep their value; ``project_id=None`` takes the
        card out of its project, ``remind_minutes=None`` turns "remind me" off and
        ``member_id=None`` takes it back from the person it was given to."""
        with self._db.session() as session:
            row = self._load(session, card_id, version)
            if member_id is not _UNSET:
                person = session.get(MeetingMember, member_id) if member_id else None
                if member_id and person is None:
                    raise InvalidCardError("unknown member")
                row.member_id = person.id if person else None
                row.member_name = person.name if person else ""
            if project_id is not _UNSET:
                row.project_id = check_project(session, project_id) if project_id else None
            if title is not None:
                row.title = _title(title)
            if description is not None:
                row.description = description[:20_000]
            if priority is not None:
                row.priority = priority.value
            if labels is not None:
                row.labels = _labels(labels)
            if subtasks is not None:
                row.subtasks = _subtasks(subtasks)
            if remind_minutes is not _UNSET:
                row.remind_minutes = _remind(remind_minutes)
            if clear_due:
                row.due_at, row.due_all_day = None, False
            elif due_at is not None:
                all_day = row.due_all_day if due_all_day is None else due_all_day
                row.due_at, row.due_all_day = _due(due_at, all_day), all_day
            elif due_all_day is not None and row.due_at is not None:
                row.due_at, row.due_all_day = _due(row.due_at, due_all_day), due_all_day
            row.version += 1
            session.flush()
            return CardView.of(row, link_count=self._link_counts(session, [row.id]).get(row.id, 0))

    def move(self, card_id: str, version: int, column: Column, index: int) -> CardView:
        """Put the card at ``index`` in ``column`` and renumber that column."""
        with self._db.session() as session:
            row = self._load(session, card_id, version)
            siblings = list(
                session.scalars(
                    select(KanbanCard)
                    .where(KanbanCard.column == column.value, KanbanCard.id != card_id)
                    .order_by(KanbanCard.position, KanbanCard.created_at)
                )
            )
            index = max(0, min(index, len(siblings)))
            siblings.insert(index, row)
            if row.column != column.value:
                row.completed_at = utcnow() if column is Column.DONE else None
            row.column = column.value
            for position, card in enumerate(siblings):
                card.position = position
            row.version += 1
            session.flush()
            return CardView.of(row, link_count=self._link_counts(session, [row.id]).get(row.id, 0))

    def delete(self, card_id: str, version: int) -> None:
        """Remove a card (its links go with it)."""
        with self._db.session() as session:
            row = self._load(session, card_id, version)
            session.execute(delete(CardLink).where(CardLink.card_id == card_id))
            session.delete(row)

    def reschedule_overdue(self, tz: ZoneInfo, project_id: str | None = None) -> list[Rescheduled]:
        """Move every overdue card that is not done to today in ``tz``, keeping its time of
        day (round 10, B1). Returns what each card had before, for "Hoàn tác"."""
        now = self._clock()
        today = now.astimezone(tz).date()
        changed: list[Rescheduled] = []
        with self._db.session() as session:
            # Cards of a project in the trash are hidden, so they are left alone too.
            stmt = (
                select(KanbanCard)
                .outerjoin(Project, Project.id == KanbanCard.project_id)
                .where(
                    Project.deleted_at.is_(None),
                    KanbanCard.column != Column.DONE.value,
                    KanbanCard.due_at.is_not(None),
                )
            )
            if project_id:
                stmt = stmt.where(KanbanCard.project_id == project_id)
            for row in session.scalars(stmt):
                view = CardView.of(row)
                if row.due_at is None or not is_overdue(view, now, tz):
                    continue
                before = (row.due_at, row.due_all_day)
                if row.due_all_day:
                    row.due_at = datetime.combine(today, time(0, 0), tzinfo=UTC)
                else:
                    local = row.due_at.astimezone(tz)
                    moved = datetime.combine(today, local.timetz().replace(tzinfo=None), tzinfo=tz)
                    row.due_at = moved.astimezone(UTC)
                row.version += 1
                changed.append(Rescheduled(row.id, row.version, *before))
        return changed

    def restore_due(self, items: list[Rescheduled]) -> list[CardView]:
        """ "Hoàn tác" of :meth:`reschedule_overdue`: put each card's due date back. A card
        changed again since (its version moved on) or deleted is left as it is."""
        restored: list[CardView] = []
        with self._db.session() as session:
            for item in items:
                row = session.get(KanbanCard, item.id)
                if row is None or row.version != item.version:
                    continue
                row.due_at = _due(item.due_at, item.due_all_day)
                row.due_all_day = bool(item.due_all_day and item.due_at is not None)
                row.version += 1
                session.flush()
                restored.append(CardView.of(row))
        return restored

    def set_eve(self, card_id: str, assignee: Assignee, state: EveState | None) -> CardView:
        """Record who works on the card and where Eve is with it (no version check: the
        scheduler and the owner may both touch it; the version still moves on)."""
        with self._db.session() as session:
            row = self._load(session, card_id)
            row.assignee = assignee.value
            row.eve_state = state.value if state else None
            row.version += 1
            session.flush()
            return CardView.of(row, link_count=self._link_counts(session, [row.id]).get(row.id, 0))

    def finish_by_eve(self, card_id: str, ok: bool) -> CardView | None:
        """Eve's run of the card ended: done goes to the "Xong" column, a failure stays put."""
        with self._db.session() as session:
            row = session.get(KanbanCard, card_id)
            if row is None:
                return None
            row.eve_state = EveState.DONE.value if ok else EveState.FAILED.value
            if ok and row.column != Column.DONE.value:
                top = session.scalar(
                    select(func.max(KanbanCard.position)).where(
                        KanbanCard.column == Column.DONE.value
                    )
                )
                row.column = Column.DONE.value
                row.position = (top + 1) if top is not None else 0
                row.completed_at = utcnow()
            row.version += 1
            session.flush()
            return CardView.of(row)

    def interrupted(self) -> int:
        """At start-up: Eve was working on a card when the server stopped."""
        with self._db.session() as session:
            rows = list(
                session.scalars(
                    select(KanbanCard).where(KanbanCard.eve_state == EveState.RUNNING.value)
                )
            )
            for row in rows:
                row.eve_state = EveState.FAILED.value
                row.version += 1
            return len(rows)

    # -- links -------------------------------------------------------------------------------

    def links(self, card_id: str) -> list[LinkView]:
        """The card's links, oldest first."""
        with self._db.session() as session:
            self._load(session, card_id)
            rows = session.scalars(
                select(CardLink).where(CardLink.card_id == card_id).order_by(CardLink.id)
            )
            return [LinkView(r.id, r.card_id, r.kind, r.target, r.created_at) for r in rows]

    def add_link(self, card_id: str, kind: LinkKind, target: str) -> LinkView:
        """Attach a note path or a conversation id (checked by the caller); the same target
        twice returns the existing link."""
        try:
            return self._add_link(card_id, kind, target)
        except IntegrityError:
            # The same link was added at the same moment from elsewhere: it is there now.
            return self._add_link(card_id, kind, target)

    def _add_link(self, card_id: str, kind: LinkKind, target: str) -> LinkView:
        with self._db.session() as session:
            self._load(session, card_id)
            existing = session.scalar(
                select(CardLink).where(
                    CardLink.card_id == card_id,
                    CardLink.kind == kind.value,
                    CardLink.target == target,
                )
            )
            if existing is not None:
                return LinkView(
                    existing.id, card_id, existing.kind, existing.target, existing.created_at
                )
            total = session.scalar(
                select(func.count(CardLink.id)).where(CardLink.card_id == card_id)
            )
            if (total or 0) >= MAX_LINKS:
                raise TooManyLinksError(f"at most {MAX_LINKS} links", max=MAX_LINKS)
            row = CardLink(card_id=card_id, kind=kind.value, target=target[:500])
            session.add(row)
            session.flush()
            return LinkView(row.id, card_id, row.kind, row.target, row.created_at)

    def remove_link(self, card_id: str, link_id: int) -> None:
        """Detach one link."""
        with self._db.session() as session:
            row = session.get(CardLink, link_id)
            if row is None or row.card_id != card_id:
                raise NotFoundError("link not found")
            session.delete(row)

    def cards_for(self, kind: LinkKind, target: str) -> list[CardView]:
        """Cards linked to a note or a conversation ("Công việc liên quan")."""
        with self._db.session() as session:
            rows = list(
                session.scalars(
                    select(KanbanCard)
                    .join(CardLink, CardLink.card_id == KanbanCard.id)
                    .outerjoin(Project, Project.id == KanbanCard.project_id)
                    .where(
                        CardLink.kind == kind.value,
                        CardLink.target == target,
                        Project.deleted_at.is_(None),
                    )
                    .order_by(KanbanCard.column, KanbanCard.position)
                    .limit(100)
                )
            )
            return [CardView.of(r) for r in rows]

    @staticmethod
    def _link_counts(session: Session, card_ids: list[str]) -> dict[str, int]:
        if not card_ids:
            return {}
        counts: dict[str, int] = {}
        for start in range(0, len(card_ids), 500):
            chunk = card_ids[start : start + 500]
            rows = session.execute(
                select(CardLink.card_id, func.count(CardLink.id))
                .where(CardLink.card_id.in_(chunk))
                .group_by(CardLink.card_id)
            )
            counts.update({cid: int(n) for cid, n in rows})
        return counts

    @staticmethod
    def _load(session: Session, card_id: str, version: int | None = None) -> KanbanCard:
        row = session.get(KanbanCard, card_id)
        if row is None:
            raise NotFoundError("card not found")
        if version is not None and row.version != version:
            raise ConflictError("card was changed elsewhere; reload", current_version=row.version)
        return row
