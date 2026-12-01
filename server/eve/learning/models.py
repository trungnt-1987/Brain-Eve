# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables for self-learning (EVE-042..045).

* ``learning_evidence``: append-only observations that learning decisions rest on.
* ``learning_runs``: one row per extraction attempt; the watermark per conversation.
* ``learned_memories``: memories Eve wrote to the vault, so the owner can review them.
* ``improvement_proposals``: changes tested in the sandbox and waiting for approval.
* ``learning_settings``: the owner's choices for this Brain (M9 PR8b, H6): one row.

Raw chat text is never copied here; rows point to conversations, messages and vault paths.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Evidence(Base):
    """One observation, e.g. ``memory.extracted`` or ``context.used`` for a vault path."""

    __tablename__ = "learning_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), index=True)
    subject: Mapped[str] = mapped_column(String(400), index=True)
    weight: Mapped[float] = mapped_column(Float, default=0.0)
    source: Mapped[str | None] = mapped_column(String(64), default=None)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class LearningRun(Base):
    """An extraction pass over one conversation, up to ``through_message_id``."""

    __tablename__ = "learning_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(32), index=True)
    through_message_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    candidates: Mapped[int] = mapped_column(Integer, default=0)
    written: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(64), default=None)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class LearnedMemory(Base):
    """A memory note Eve extracted. ``status``: active, edited, deleted, reverted."""

    __tablename__ = "learned_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path: Mapped[str] = mapped_column(String(400), index=True, unique=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float] = mapped_column(Float)
    conversation_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    message_ids: Mapped[list[int] | None] = mapped_column(JSON, default=None)
    commit: Mapped[str | None] = mapped_column(String(40), default=None)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Proposal(Base):
    """A change to the vault that must pass the sandbox and the owner before it applies."""

    __tablename__ = "improvement_proposals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    rationale: Mapped[str] = mapped_column(Text, default="")
    action: Mapped[str] = mapped_column(String(16))
    target_path: Mapped[str] = mapped_column(String(400))
    base_hash: Mapped[str] = mapped_column(String(64), default="")
    proposed_text: Mapped[str | None] = mapped_column(Text, default=None)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    tested_at: Mapped[datetime | None] = mapped_column(default=None)
    decided_by: Mapped[str | None] = mapped_column(String(64), default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    applied_commit: Mapped[str | None] = mapped_column(String(40), default=None)
    rollback_commit: Mapped[str | None] = mapped_column(String(40), default=None)


class LearningSettings(Base):
    """The owner's learning choices for this Brain (round 11, H6). One row, ``id`` 1.

    An empty number means "the server default" (``EVE_LEARNING_*``), so changing the
    environment still moves every Brain that never chose its own value.
    """

    __tablename__ = "learning_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    idle_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    min_confidence: Mapped[float | None] = mapped_column(Float, default=None)
    max_per_run: Mapped[int | None] = mapped_column(Integer, default=None)
    #: The local day (``YYYY-MM-DD``) the last "Eve đã nhớ N điều hôm nay" went out (H8).
    digest_on: Mapped[str | None] = mapped_column(String(10), default=None)
    updated_at: Mapped[datetime | None] = mapped_column(default=None)
    updated_by: Mapped[str | None] = mapped_column(String(64), default=None)
