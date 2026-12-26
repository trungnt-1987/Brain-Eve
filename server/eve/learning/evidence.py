# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Evidence store (EVE-043, LRN-03), written clean-room for Eve.

Every learning decision leaves a row: a memory was extracted, a candidate was refused, a
memory was loaded into a prompt, the owner edited, deleted or undid it, a proposal was
tested or applied. ``weight`` is a signed signal: positive when the subject proved useful,
negative when the owner rejected it. :meth:`EvidenceStore.signal` sums the weights with an
exponential time decay so old feedback fades.

Rows hold ids, paths and counts only, never chat text (privacy, A.8.11).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select

from eve.core.db import Database, utcnow
from eve.learning.models import Evidence

#: Weight per kind when the caller does not give one.
DEFAULT_WEIGHTS: dict[str, float] = {
    "memory.extracted": 0.0,
    "memory.duplicate": 0.0,
    "memory.refused": 0.0,
    "context.used": 0.1,
    "memory.edited": 0.5,
    "memory.deleted": -2.0,
    "memory.reverted": -2.0,
    "proposal.tested": 0.0,
    "proposal.applied": 1.0,
    "proposal.rolled_back": -1.0,
}
HALF_LIFE_DAYS = 30.0
RETENTION_DAYS = 365
#: That the memories moved to the new kinds once, and that the owner undid it (N4): kept for good.
MIGRATION_MARKS = ("memory.migrated", "memory.migration_undone")


@dataclass(frozen=True)
class EvidenceView:
    """One row as the API returns it."""

    id: int
    kind: str
    subject: str
    weight: float
    source: str | None
    data: dict[str, Any] | None
    created_at: datetime


def _view(row: Evidence) -> EvidenceView:
    return EvidenceView(
        id=row.id,
        kind=row.kind,
        subject=row.subject,
        weight=row.weight,
        source=row.source,
        data=row.data,
        created_at=row.created_at,
    )


class EvidenceStore:
    """Append and query evidence rows."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def record(
        self,
        kind: str,
        subject: str,
        *,
        weight: float | None = None,
        source: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> int:
        """Add one row and return its id."""
        row = Evidence(
            kind=kind,
            subject=subject[:400],
            weight=DEFAULT_WEIGHTS.get(kind, 0.0) if weight is None else weight,
            source=source,
            data=data,
        )
        with self._db.session() as session:
            session.add(row)
            session.flush()
            return row.id

    def record_many(self, kind: str, subjects: Iterable[str], *, source: str | None) -> None:
        """Same kind for several subjects in one transaction (e.g. ``context.used``)."""
        weight = DEFAULT_WEIGHTS.get(kind, 0.0)
        with self._db.session() as session:
            session.add_all(
                Evidence(kind=kind, subject=s[:400], weight=weight, source=source) for s in subjects
            )

    def list(
        self, *, subject: str | None = None, kind: str | None = None, limit: int = 100
    ) -> list[EvidenceView]:
        """Newest first."""
        query = select(Evidence).order_by(Evidence.id.desc()).limit(max(1, min(limit, 500)))
        if subject:
            query = query.where(Evidence.subject == subject)
        if kind:
            query = query.where(Evidence.kind == kind)
        with self._db.session() as session:
            return [_view(r) for r in session.scalars(query)]

    def signal(self, subject: str, *, now: datetime | None = None) -> float:
        """Decayed sum of weights for one subject."""
        return self.signals([subject], now=now).get(subject, 0.0)

    def signals(self, subjects: Iterable[str], *, now: datetime | None = None) -> dict[str, float]:
        """Decayed sum of weights for many subjects (one query)."""
        wanted = list(dict.fromkeys(subjects))
        if not wanted:
            return {}
        now = now or utcnow()
        result = dict.fromkeys(wanted, 0.0)
        # One row per subject and day (at most ~365 per subject after pruning) instead of one
        # per event: ``context.used`` is recorded on every chat turn. Each day's sum decays
        # from that day's latest event, which is within 2.3% of exact (half-life 30 days).
        day = func.date(Evidence.created_at)
        query = (
            select(Evidence.subject, func.sum(Evidence.weight), func.max(Evidence.created_at))
            .where(Evidence.subject.in_(wanted), Evidence.weight != 0)
            .group_by(Evidence.subject, day)
        )
        with self._db.session() as session:
            for subject, weight, created in session.execute(query):
                age_days = max(0.0, (now - created).total_seconds() / 86400)
                result[subject] += float(weight) * math.pow(0.5, age_days / HALF_LIFE_DAYS)
        return result

    def counts(self) -> dict[str, int]:
        """Rows per kind (for the status page)."""
        query = select(Evidence.kind, func.count()).group_by(Evidence.kind)
        with self._db.session() as session:
            return {kind: int(n) for kind, n in session.execute(query)}

    def prune(self, *, older_than_days: int = RETENTION_DAYS) -> int:
        """Delete rows past retention (A.8.10). Returns the number removed. The marks of the
        memory migration stay: without them it would run again, also where the owner undid it."""
        cutoff = utcnow() - timedelta(days=older_than_days)
        with self._db.session() as session:
            result = session.execute(
                delete(Evidence).where(
                    Evidence.created_at < cutoff, Evidence.kind.not_in(MIGRATION_MARKS)
                )
            )
            return int(getattr(result, "rowcount", 0) or 0)
