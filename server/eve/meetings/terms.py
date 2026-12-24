# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The dictionary: names and terms the listening service should spell right (v0.1.30).

A term belongs to every meeting or to one project only, so the words of one project are never
sent along with a meeting of another (H2).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, or_, select

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.meetings.models import MeetingTerm
from eve.meetings.speech import clean
from eve.projects.models import Project
from eve.security.audit import AuditLog

MAX_TERMS = 1000
MAX_HEARD = 10
MAX_CHARS = 80


class InvalidTermError(EveError):
    """A term cannot be used. ``field`` names what is wrong."""

    status_code = 422
    code = "invalid_term"


@dataclass(frozen=True)
class TermView:
    """One term. ``heard`` are the forms it is often misheard as."""

    id: int
    word: str
    heard: list[str]
    project_id: str | None


class TermStore:
    """The dictionary of one Brain."""

    def __init__(
        self, db: Database, audit: AuditLog, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self._db = db
        self._audit = audit
        self._clock = clock

    @staticmethod
    def _view(row: MeetingTerm) -> TermView:
        return TermView(row.id, row.word, json.loads(row.heard), row.project_id)

    def all(self) -> list[TermView]:
        """Every term, by name. Those of a project in the trash are left out."""
        live = select(Project.id).where(Project.deleted_at.is_(None))
        with self._db.session() as session:
            rows = session.scalars(
                select(MeetingTerm).where(
                    or_(MeetingTerm.project_id.is_(None), MeetingTerm.project_id.in_(live))
                )
            )
            views = [self._view(r) for r in rows]
        return sorted(views, key=lambda t: (t.word.casefold(), t.id))

    def for_meeting(self, project_id: str | None) -> list[TermView]:
        """The terms of one meeting: its project's first, then the common ones."""
        usable = [t for t in self.all() if t.project_id in (None, project_id)]
        return sorted(usable, key=lambda t: t.project_id is None)

    def add(
        self, *, word: str, heard: Sequence[str], project_id: str | None, actor: str
    ) -> TermView:
        """Add a term."""
        word = clean(word)
        if not word or len(word) > MAX_CHARS:
            raise InvalidTermError("a term is needed", field="word")
        forms = list(dict.fromkeys(f for f in (clean(h) for h in heard) if f))
        forms = [f for f in forms if f.casefold() != word.casefold()]
        # One letter would be "corrected" all over the meeting.
        if len(forms) > MAX_HEARD or any(not 2 <= len(f) <= MAX_CHARS for f in forms):
            raise InvalidTermError("invalid misheard forms", field="heard")
        with self._db.session() as session:
            if project_id is not None:
                project = session.get(Project, project_id)
                if project is None or project.deleted_at is not None:
                    raise NotFoundError("project not found")
            if (session.scalar(select(func.count()).select_from(MeetingTerm)) or 0) >= MAX_TERMS:
                raise InvalidTermError(f"at most {MAX_TERMS} terms", field="limit")
            same = session.scalars(select(MeetingTerm).where(MeetingTerm.project_id == project_id))
            if any(t.word.casefold() == word.casefold() for t in same):
                raise ConflictError("this term is there already", reason="same_term")
            row = MeetingTerm(
                word=word,
                heard=json.dumps(forms, ensure_ascii=False),
                project_id=project_id,
                created_at=self._clock(),
            )
            session.add(row)
            session.flush()
            view = self._view(row)
        self._audit.record("meeting.term_add", "success", actor=actor, target=str(view.id))
        return view

    def remove(self, term_id: int, *, actor: str) -> None:
        """Remove a term. Meetings already heard stay as they are."""
        with self._db.session() as session:
            row = session.get(MeetingTerm, term_id)
            if row is None:
                raise NotFoundError("term not found")
            session.delete(row)
        self._audit.record("meeting.term_delete", "success", actor=actor, target=str(term_id))

    def forget_project(self, project_id: str) -> None:
        """A project was purged: its words go with it."""
        with self._db.session() as session:
            session.execute(delete(MeetingTerm).where(MeetingTerm.project_id == project_id))
