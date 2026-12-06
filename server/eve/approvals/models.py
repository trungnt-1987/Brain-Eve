# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Table of the approval queue ("Phê duyệt", v0.0.3 Đợt 3, 3A; Q3 of the Đợt 3 questions).

One row is one thing that waits for the owner: an action a chatbot or a Team step wants to take
(the exact tool call, held until the owner decides), a plan or a question. The arguments of a
held call are encrypted with the Brain's key (they may hold a customer's words).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Index, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Approval(Base):
    """One item of the "Phê duyệt" list."""

    __tablename__ = "approvals"
    __table_args__ = (
        Index("ix_approvals_status_created", "status", "created_at"),
        Index("ix_approvals_source_binding", "source", "binding"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: Who asked: ``chatbot``, ``team``... A source registers how its approved items run.
    source: Mapped[str] = mapped_column(String(32))
    #: ``action`` (one held tool call), ``plan`` or ``question``.
    kind: Mapped[str] = mapped_column(String(16))
    #: The asker inside its source (a bot id, a team id), for the list and for cancelling.
    ref: Mapped[str] = mapped_column(String(120), default="")
    #: What the item is bound to (a team job step); a newer revision supersedes older items.
    binding: Mapped[str] = mapped_column(String(200), default="")
    rev: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    #: The tool of an ``action`` and the SHA-256 of its name and exact arguments.
    tool: Mapped[str | None] = mapped_column(String(64), default=None)
    fingerprint: Mapped[str] = mapped_column(String(64), default="")
    #: The exact arguments (JSON), encrypted with the Brain's key.
    arguments_enc: Mapped[str | None] = mapped_column(Text, default=None)
    #: What the source needs to continue after the decision (JSON, no secrets).
    context: Mapped[str] = mapped_column(Text, default="{}")
    #: The request was written from third-party text (a customer's message).
    untrusted: Mapped[bool] = mapped_column(Boolean, default=True, server_default=false())
    #: pending, approved, running, done, failed, rejected, changes_requested, revoked,
    #: superseded, cancelled, expired.
    status: Mapped[str] = mapped_column(String(20), default="pending")
    #: The owner's note (request changes) or reason (reject).
    note: Mapped[str] = mapped_column(String(500), default="")
    #: What running the approved call answered (shortened).
    result: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str | None] = mapped_column(String(64), default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    #: The key of the click that decided, so the same click sent twice is answered the same.
    idempotency_key: Mapped[str | None] = mapped_column(String(64), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
