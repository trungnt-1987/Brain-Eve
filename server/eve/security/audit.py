# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Security audit trail stored in the database and mirrored to the JSON log."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from eve.core.db import Database
from eve.core.log import redact
from eve.security.models import AuditEvent

logger = logging.getLogger("eve.audit")


class AuditLog:
    """Write and read audit events. Never pass raw secrets; details are redacted anyway."""

    def __init__(self, db: Database) -> None:
        self._db = db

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
        """Append one event."""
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
                )
            )
        logger.info(
            "audit %s %s",
            action,
            outcome,
            extra={"audit_actor": actor, "audit_target": target, "client_ip": ip},
        )

    def recent(self, limit: int = 100) -> list[AuditEvent]:
        """Newest events first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
            ).all()
            return list(rows)
