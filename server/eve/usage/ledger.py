# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Writes ``usage_events`` (v0.1.0, B7). Never raises: counting must not break an answer."""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import delete

from eve.core.db import Database, utcnow
from eve.usage.models import UsageEvent

logger = logging.getLogger(__name__)

#: What the ledger accepts; the Usage page names each.
SOURCES = ("chatbot", "background", "workflow", "image")
KEEP = timedelta(days=366)
#: Prune about once per this many writes (cheap and enough).
PRUNE_EVERY = 500


class UsageLedger:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._writes = 0

    def record(
        self,
        source: str,
        provider: str | None,
        model: str | None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        estimated: bool = False,
    ) -> None:
        if source not in SOURCES:
            return
        try:
            with self._db.session() as session:
                session.add(
                    UsageEvent(
                        source=source,
                        provider=(provider or "")[:32],
                        model=(model or "")[:100],
                        tokens_in=max(0, int(tokens_in or 0)),
                        tokens_out=max(0, int(tokens_out or 0)),
                        estimated=bool(estimated),
                    )
                )
            self._writes += 1
            if self._writes % PRUNE_EVERY == 1:  # the first of a run too: many end before 500
                self.prune()
        except Exception:
            logger.warning("could not count a Model call", exc_info=True)

    def prune(self) -> None:
        with self._db.session() as session:
            session.execute(delete(UsageEvent).where(UsageEvent.at < utcnow() - KEEP))
