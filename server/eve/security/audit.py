# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Security audit trail stored in the database and mirrored to the JSON log."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import or_, select

from eve.core.db import Database
from eve.core.log import client_ip_var, redact
from eve.security.models import AuditEvent

logger = logging.getLogger("eve.audit")


class AuditLog:
    """Write and read audit events. Never pass raw secrets; details are redacted anyway."""

    def __init__(self, db: Database, brain_id: str | None = None) -> None:
        self._db = db
        self.brain_id = brain_id

    def for_brain(self, brain_id: str) -> AuditLog:
        """The same trail, tagging every event with ``brain_id`` (one log for all Brains, B3)."""
        return AuditLog(self._db, brain_id)

    def record(
        self,
        action: str,
        outcome: str,
        *,
        actor: str | None = None,
        target: str | None = None,
        ip: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Append one event. Without ``ip``, the address of the request being served is used."""
        ip = ip if ip is not None else client_ip_var.get()
        clean = redact(details) if details else None
        with self._db.session() as session:
            session.add(
                AuditEvent(
                    action=action,
                    outcome=outcome,
                    actor=actor,
                    target=target,
                    ip=ip,
                    details=clean,
                    brain_id=self.brain_id,
                )
            )
        logger.info(
            "audit %s %s",
            action,
            outcome,
            extra={
                "audit_actor": actor,
                "audit_target": target,
                "client_ip": ip,
                "brain": self.brain_id,
            },
        )

    def recent(self, limit: int = 100) -> list[AuditEvent]:
        """Newest events first.

        A Brain's log shows that Brain's events and the server-wide ones (sign-in, PIN, keys),
        never another Brain's.
        """
        stmt = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
        if self.brain_id is not None:
            stmt = stmt.where(
                or_(AuditEvent.brain_id == self.brain_id, AuditEvent.brain_id.is_(None))
            )
        with self._db.session() as session:
            return list(session.scalars(stmt).all())

    def latest(self, actions: tuple[str, ...], limit: int = 200) -> list[AuditEvent]:
        """Newest events of the given actions first (Backup screen history)."""
        stmt = (
            select(AuditEvent)
            .where(AuditEvent.action.in_(actions))
            .order_by(AuditEvent.id.desc())
            .limit(limit)
        )
        if self.brain_id is not None:
            stmt = stmt.where(
                or_(AuditEvent.brain_id == self.brain_id, AuditEvent.brain_id.is_(None))
            )
        with self._db.session() as session:
            return list(session.scalars(stmt).all())
