# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables for scheduled jobs, Kanban cards, the inbox, push subscriptions and webhooks
(EVE-037..040), plus card links and job run history (M9 PR6, round 10). Eve has a single
owner, so rows carry no user id.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class ScheduledJob(Base):
    """A reminder or recurring task. ``schedule_kind`` is once, cron or interval."""

    __tablename__ = "scheduled_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    schedule_kind: Mapped[str] = mapped_column(String(16))
    cron: Mapped[str | None] = mapped_column(String(120), default=None)
    run_at: Mapped[datetime | None] = mapped_column(default=None)
    interval_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    timezone: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))
    payload: Mapped[str] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(default=None)
    last_status: Mapped[str | None] = mapped_column(String(16), default=None)
    last_error: Mapped[str | None] = mapped_column(String(500), default=None)
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    # Project label (EVE-095, round 5 Y2); None when the row belongs to no project.
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), default=None, index=True
    )
    # The card this job belongs to (PR6): its "remind me" reminder or Eve working on it.
    # No foreign key (SQLite cannot add one to an existing table without a rebuild); the
    # card service deletes these jobs together with the card.
    card_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    # "Skip the next run" (PR6, E3): runs due up to this moment are skipped once.
    skip_until: Mapped[datetime | None] = mapped_column(default=None)
    #: "Tự làm rồi báo": what the run may do (readonly/safe/full) and whether it gets the last
    #: report back ("Nhớ kết quả lần trước"), v0.0.3 C8.
    tool_mode: Mapped[str] = mapped_column(String(8), default="readonly", server_default="readonly")
    remember_last: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class KanbanCard(Base):
    """A work item on the owner's board. ``version`` guards against lost updates."""

    __tablename__ = "kanban_cards"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    column: Mapped[str] = mapped_column(String(16), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[str] = mapped_column(String(8), default="normal")
    labels: Mapped[list[str]] = mapped_column(JSON, default=list)
    due_at: Mapped[datetime | None] = mapped_column(default=None)
    source: Mapped[str] = mapped_column(String(16), default="web")
    version: Mapped[int] = mapped_column(Integer, default=1)
    completed_at: Mapped[datetime | None] = mapped_column(default=None)
    # Project label (EVE-095, round 5 Y2); None when the row belongs to no project.
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), default=None, index=True
    )
    # PR6 (round 10): a checklist ([{"id", "text", "done"}], C3), a due date without a time
    # (C5), "remind me" minutes before the due time (C5), and who works on it (G1).
    subtasks: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    due_all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    remind_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    assignee: Mapped[str] = mapped_column(String(8), default="me")
    eve_state: Mapped[str | None] = mapped_column(String(12), default=None)
    # The person of the member directory it was given to and the meeting it comes from
    # (v0.1.30). No foreign keys: the card outlives both; the name stays when the person goes.
    member_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    member_name: Mapped[str] = mapped_column(String(120), default="", server_default="")
    meeting_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class CardLink(Base):
    """A note or a conversation of the same Brain attached to a card (PR6, C4)."""

    __tablename__ = "card_links"
    __table_args__ = (
        UniqueConstraint("card_id", "kind", "target", name="uq_card_links_target"),
        Index("ix_card_links_kind_target", "kind", "target"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    card_id: Mapped[str] = mapped_column(
        ForeignKey("kanban_cards.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    target: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class JobRun(Base):
    """One run of a scheduled job (PR6, E2): kept 30 days, at most 200 per job."""

    __tablename__ = "job_runs"
    __table_args__ = (
        Index("ix_job_runs_job_started", "job_id", "started_at"),
        Index("ix_job_runs_status_started", "status", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("scheduled_jobs.id", ondelete="CASCADE"))
    card_id: Mapped[str | None] = mapped_column(String(32), default=None)
    trigger: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(String(500), default=None)
    output: Mapped[str] = mapped_column(Text, default="")


class InboxItem(Base):
    """A result or notice for the owner. ``untrusted`` marks text that came from outside."""

    __tablename__ = "inbox_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    level: Mapped[str] = mapped_column(String(8), default="info")
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str | None] = mapped_column(String(64), default=None)
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False)
    read_at: Mapped[datetime | None] = mapped_column(default=None)
    archived_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    #: How the notification filter judged it (2E): group, priority and kind
    #: (``eve.core.notify_policy``); ``filtered`` says why it did not ring (``mode``,
    #: ``repeat``, ``muted``) and is None when it rang; ``feedback`` is the owner's
    #: "Nên báo" (``needed``) or "Không cần báo" (``not_needed``).
    notice_group: Mapped[str | None] = mapped_column(String(16), default=None)
    priority: Mapped[str | None] = mapped_column(String(10), default=None)
    sig: Mapped[str | None] = mapped_column(String(100), default=None)
    filtered: Mapped[str | None] = mapped_column(String(10), default=None, index=True)
    feedback: Mapped[str | None] = mapped_column(String(12), default=None)


class PushSubscription(Base):
    """A browser registered for Web Push. ``endpoint`` is checked against an allow-list."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(200), default=None)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(default=None)


class WebhookEndpoint(Base):
    """An incoming webhook. The HMAC secret lives in the secret store, never here."""

    __tablename__ = "webhook_endpoints"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    scheme: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    received_count: Mapped[int] = mapped_column(Integer, default=0)
    last_received_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
