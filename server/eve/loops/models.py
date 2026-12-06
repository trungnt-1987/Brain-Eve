# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the Việc định kỳ page (v0.0.3 C8): loop run state, loop runs and incidents.

The loops themselves are notes in the Brain (``loops/<slug>.md``), as in ma_nguon-mau, so the
owner edits them like any note. What changes on every round lives here and never makes a git
commit:

* ``loop_state``: per loop the last round, the streak of failed rounds, the automatic pause,
  the rounds counted today, and whether the owner confirmed "Toàn quyền" (V2: once).
* ``loop_runs``: the log of rounds (the "Nhật ký" tab), the newest 500 kept.
* ``incidents``: background work that failed (a loop paused, a reminder or a card that failed),
  what Eve Core decided (run again once, tell the owner, stay quiet) and whether the owner
  closed it (the "Sự cố" tab).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Index, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class LoopState(Base):
    """Runtime state of one loop, owned by the server (never by the note)."""

    __tablename__ = "loop_state"

    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(default=None)
    last_status: Mapped[str | None] = mapped_column(String(16), default=None)
    last_summary: Mapped[str] = mapped_column(String(600), default="")
    #: pass, fail or None when the round was not checked.
    last_verify: Mapped[str | None] = mapped_column(String(8), default=None)
    last_verify_reason: Mapped[str] = mapped_column(String(300), default="")
    fail_streak: Mapped[int] = mapped_column(Integer, default=0)
    paused_at: Mapped[datetime | None] = mapped_column(default=None)
    paused_reason: Mapped[str] = mapped_column(String(300), default="")
    #: The local day ``runs_today`` counts (YYYY-MM-DD).
    day: Mapped[str] = mapped_column(String(10), default="")
    runs_today: Mapped[int] = mapped_column(Integer, default=0)
    #: Hash of the loop note when the owner confirmed "Toàn quyền" on the page; a note edited
    #: outside the page (or written by a chat) asks again.
    full_ok_hash: Mapped[str] = mapped_column(String(80), default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class LoopRun(Base):
    """One round of one loop."""

    __tablename__ = "loop_runs"
    __table_args__ = (Index("ix_loop_runs_slug_started", "slug", "started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    #: schedule or manual.
    trigger: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(16))
    #: running, ok, error, stopped.
    status: Mapped[str] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text, default="")
    verify: Mapped[str | None] = mapped_column(String(8), default=None)
    verify_reason: Mapped[str] = mapped_column(String(300), default="")
    error: Mapped[str] = mapped_column(String(500), default="")
    #: Tools the round asked for but was not allowed (shown as "Cần thêm quyền").
    refused: Mapped[str] = mapped_column(String(500), default="")
    #: This round made the loop pause itself (three failed rounds in a row).
    paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class Incident(Base):
    """Background work that went wrong, and what Eve Core decided about it."""

    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incidents_status", "status", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: loop, job or card.
    source: Mapped[str] = mapped_column(String(16))
    ref: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(200))
    error: Mapped[str] = mapped_column(String(500), default="")
    #: auth, quota, network, timeout, config, off, content or other.
    cause: Mapped[str] = mapped_column(String(16), default="other")
    #: retry, notify or quiet.
    decision: Mapped[str] = mapped_column(String(16), default="notify")
    #: Whether the decision came from the model (else from Eve's own rules).
    by_model: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    retried: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: open or closed.
    status: Mapped[str] = mapped_column(String(16), default="open")
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(default=None)
