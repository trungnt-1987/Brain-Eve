# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Kanban board for the owner's work items (EVE-038).

Columns are fixed in v0 (backlog, todo, doing, done) to keep the board simple. Every change
must send the card's current ``version``; a stale version gets 409 so two open tabs cannot
silently overwrite each other.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.models import KanbanCard
from eve.projects.models import Project

MAX_LABELS = 10
MAX_LABEL_CHARS = 32
MAX_CARDS_PER_COLUMN = 500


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


class InvalidCardError(EveError):
    """Bad card input."""

    code = "invalid_card"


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

    @classmethod
    def of(cls, row: KanbanCard) -> CardView:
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
        )


def _labels(labels: list[str] | None) -> list[str]:
    clean: list[str] = []
    for label in labels or []:
        text = " ".join(label.split())[:MAX_LABEL_CHARS]
        if text and text not in clean:
            clean.append(text)
    if len(clean) > MAX_LABELS:
        raise InvalidCardError(f"at most {MAX_LABELS} labels")
    return clean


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


class KanbanService:
    """Create, edit, move and delete cards."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def board(self, project_id: str | None = None) -> dict[str, list[CardView]]:
        """Every column with its cards in order, optionally of one project. Cards of a
        project in the trash are hidden until it is restored."""
        result: dict[str, list[CardView]] = {c.value: [] for c in Column}
        with self._db.session() as session:
            stmt = (
                select(KanbanCard)
                .outerjoin(Project, Project.id == KanbanCard.project_id)
                .where(Project.deleted_at.is_(None))
            )
            if project_id:
                stmt = stmt.where(KanbanCard.project_id == project_id)
            rows = session.scalars(
                stmt.order_by(KanbanCard.column, KanbanCard.position, KanbanCard.created_at)
            )
            for row in rows:
                result.setdefault(row.column, []).append(CardView.of(row))
        return result

    def get(self, card_id: str) -> CardView:
        """One card."""
        with self._db.session() as session:
            return CardView.of(self._load(session, card_id))

    def create(
        self,
        title: str,
        *,
        description: str = "",
        column: Column = Column.BACKLOG,
        priority: Priority = Priority.NORMAL,
        labels: list[str] | None = None,
        due_at: datetime | None = None,
        source: str = "web",
        project_id: str | None = None,
    ) -> CardView:
        """Add a card at the bottom of ``column``."""
        with self._db.session() as session:
            project = check_project(session, project_id) if project_id else None
            count = session.scalar(
                select(func.count(KanbanCard.id)).where(KanbanCard.column == column.value)
            )
            if (count or 0) >= MAX_CARDS_PER_COLUMN:
                raise InvalidCardError("column is full; archive or delete done cards first")
            top = session.scalar(
                select(func.max(KanbanCard.position)).where(KanbanCard.column == column.value)
            )
            row = KanbanCard(
                id=secrets.token_hex(8),
                title=_title(title),
                description=description[:20_000],
                column=column.value,
                position=(top + 1) if top is not None else 0,
                priority=priority.value,
                labels=_labels(labels),
                due_at=due_at,
                source=source[:16],
                project_id=project,
                version=1,
                completed_at=utcnow() if column is Column.DONE else None,
            )
            session.add(row)
            session.flush()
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
        clear_due: bool = False,
        project_id: str | None = _UNSET,
    ) -> CardView:
        """Edit fields. Fields left as None keep their value; ``project_id=None`` takes the
        card out of its project."""
        with self._db.session() as session:
            row = self._load(session, card_id, version)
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
            if clear_due:
                row.due_at = None
            elif due_at is not None:
                row.due_at = due_at
            row.version += 1
            session.flush()
            return CardView.of(row)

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
            return CardView.of(row)

    def delete(self, card_id: str, version: int) -> None:
        """Remove a card."""
        with self._db.session() as session:
            session.delete(self._load(session, card_id, version))

    @staticmethod
    def _load(session: Session, card_id: str, version: int | None = None) -> KanbanCard:
        row = session.get(KanbanCard, card_id)
        if row is None:
            raise NotFoundError("card not found")
        if version is not None and row.version != version:
            raise ConflictError("card was changed elsewhere; reload", current_version=row.version)
        return row
