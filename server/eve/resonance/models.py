# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of Auto and Cộng hưởng (v0.0.3 Q4, as in ma_nguon-mau's pulse and resonance stores).

* ``message_reactions``: the owner's emoji (👍 ❤️ 😂 😮 😢 😡) on an answer, and on a message an
  assistant sent by itself "Đáng lẽ nên nói" / "Nên im".
* ``pulse_signals``: what a reaction (or an Auto message left without one) tells an assistant's
  rhythm; one row per (source, assistant), replaced when the reaction changes.
* ``agent_pulse``: per assistant the Auto switch, its rhythm tier and the wakes of the day.
* ``agent_checkbacks``: "Sẽ tự kiểm lại": a moment an assistant set to look again.
* ``proactive_messages``: messages an assistant sent by itself (to count the ones ignored).
* ``goals`` / ``goal_events``: a goal handed to an assistant, its criteria and its log.
* ``message_feedback`` / ``presentation_lessons``: "Tin này thế nào?" under a goal report and
  the presentation changes proposed from it ("Bài học").
* ``goal_revisions``, ``goal_submissions``, ``goal_confirmations``, ``goal_reviews``,
  ``method_trials``, ``review_pairs``, ``pulse_opportunities``: the goal frame, product receipts,
  the owner's confirmations, the reviewer assistant, the method lane and Auto's opportunities
  (2C K7, migration 0020).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    delete,
    false,
    select,
    update,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from eve.core.db import Base, utcnow


class MessageReaction(Base):
    __tablename__ = "message_reactions"

    message_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(32), index=True)
    persona: Mapped[str | None] = mapped_column(String(80), default=None)
    emoji: Mapped[str | None] = mapped_column(String(8), default=None)
    #: On an Auto message: "speak" (đáng lẽ nên nói) or "silent" (nên im).
    speak: Mapped[str | None] = mapped_column(String(8), default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class PulseSignal(Base):
    __tablename__ = "pulse_signals"
    __table_args__ = (UniqueConstraint("source_ref", "agent", name="uq_pulse_signal_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    source_ref: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))
    value: Mapped[float] = mapped_column(Float)
    weight: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AgentPulse(Base):
    __tablename__ = "agent_pulse"

    agent: Mapped[str] = mapped_column(String(80), primary_key=True)
    auto: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    auto_confirmed_at: Mapped[datetime | None] = mapped_column(default=None)
    tier: Mapped[int] = mapped_column(Integer, default=3)
    last_change_at: Mapped[datetime] = mapped_column(default=utcnow)
    resumed_at: Mapped[datetime] = mapped_column(default=utcnow)
    #: "up", "down" or "hold": the last decision (a turn needs one hold in between).
    last_decision: Mapped[str] = mapped_column(String(8), default="hold")
    last_reason: Mapped[str] = mapped_column(String(32), default="")
    next_wake_at: Mapped[datetime | None] = mapped_column(default=None)
    last_wake_at: Mapped[datetime | None] = mapped_column(default=None)
    last_result: Mapped[str] = mapped_column(String(300), default="")
    day: Mapped[str] = mapped_column(String(10), default="")
    turns_today: Mapped[int] = mapped_column(Integer, default=0)


class AgentCheckback(Base):
    __tablename__ = "agent_checkbacks"
    __table_args__ = (Index("ix_agent_checkbacks_due", "status", "due_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    due_at: Mapped[datetime] = mapped_column()
    note: Mapped[str] = mapped_column(String(300))
    #: waiting, done or cancelled.
    status: Mapped[str] = mapped_column(String(12), default="waiting")
    #: Set from a chat that held third-party text: the wake that reads it is untrusted too.
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The project of the chat it was set in; None outside every project (H5).
    project_id: Mapped[str | None] = mapped_column(String(32), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    done_at: Mapped[datetime | None] = mapped_column(default=None)


class ProactiveMessage(Base):
    __tablename__ = "proactive_messages"

    message_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    #: "remind" (Nhắc lịch) or "suggest" (Gợi ý của trợ lý).
    kind: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    #: The 24 hours passed: an ignored message became a signal (or a reaction came first).
    settled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (Index("ix_goals_status_wake", "status", "next_wake_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(200))
    #: [{id, description, evaluator, params}] (see :mod:`eve.resonance.frame`).
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    #: The note the product goes to (inside the Brain), or "" for a goal answered in chat.
    target_path: Mapped[str] = mapped_column(String(300), default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    #: open, waiting (needs the owner), paused, succeeded, blocked, cancelled.
    status: Mapped[str] = mapped_column(String(12), default="open")
    #: none, pending, granted, denied, revoked: may Eve write the target note?
    scope: Mapped[str] = mapped_column(String(10), default="none")
    budget: Mapped[int] = mapped_column(Integer, default=6)
    calls_used: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    no_progress: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    last_score: Mapped[float] = mapped_column(Float, default=0.0)
    last_reason: Mapped[str] = mapped_column(String(300), default="")
    deadline: Mapped[datetime | None] = mapped_column(default=None)
    deadline_told: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    next_wake_at: Mapped[datetime | None] = mapped_column(default=None)
    wake_reason: Mapped[str] = mapped_column(String(16), default="new")
    review_hours: Mapped[int] = mapped_column(Integer, default=6)
    #: The owner's note waiting for the next turn ("góp ý").
    feedback: Mapped[str] = mapped_column(Text, default="")
    #: The last product while Eve may not write the target (a draft).
    draft: Mapped[str] = mapped_column(Text, default="")
    #: What Eve last wrote to the target; another hash there means the owner edited it.
    written_hash: Mapped[str] = mapped_column(String(80), default="")
    outside_told_hash: Mapped[str] = mapped_column(String(80), default="")
    conversation_id: Mapped[str | None] = mapped_column(String(32), default=None)
    #: The project of the chat the goal was given in; None outside every project (H5).
    project_id: Mapped[str | None] = mapped_column(String(32), default=None)
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # --- 2C K7: frame, guards, maker/reviewer pair, method lane (as in ma_nguon-mau A2-A5) ---
    #: understanding, relevant_quote, horizon, stage, mode, assumptions, constraints, targets,
    #: open_questions.
    frame: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: The owner's words this revision rests on (his message or the form's title).
    intent: Mapped[str] = mapped_column(Text, default="")
    guards: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    guard_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: guard id -> last verdict told to the owner (a change rings once).
    guard_state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: Why the goal waits or is blocked (guard, confirm, source_drift, review_rounds, ...).
    block_reason: Mapped[str] = mapped_column(String(24), default="", server_default="")
    #: maintain mode: "" until first met, then healthy or drifted.
    health: Mapped[str] = mapped_column(String(10), default="", server_default="")
    #: sha256 of the product Eve accepted last (published, or kept as a draft).
    accepted_sha: Mapped[str] = mapped_column(String(80), default="", server_default="")
    reviewer: Mapped[str] = mapped_column(String(80), default="", server_default="")
    #: "" (no pair), active, detached.
    team: Mapped[str] = mapped_column(String(10), default="", server_default="")
    maker_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reviewer_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    review_rounds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    review_errors: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: sha of the product the last decisive review saw, and its verdict.
    review_sha: Mapped[str] = mapped_column(String(80), default="", server_default="")
    review_verdict: Mapped[str] = mapped_column(String(14), default="", server_default="")
    review_fixes: Mapped[str] = mapped_column(Text, default="")
    #: The method in use and the revision it was tested on (method lane, A3).
    method: Mapped[str] = mapped_column(String(24), default="work.v1", server_default="work.v1")
    method_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    explore_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: A call kept to redo the product once a new method won.
    held_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: The owner's chat message the goal was formed from ("Theo đuổi tin này"): one goal
    #: per message (bảng 2C B5, as ma_nguon-mau /goal-requests).
    source_message_id: Mapped[int | None] = mapped_column(
        Integer, default=None, unique=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class GoalRevision(Base):
    """The frame, criteria and owner's words of each revision (the method lane compares two)."""

    __tablename__ = "goal_revisions"
    __table_args__ = (UniqueConstraint("goal_id", "revision", name="uq_goal_revisions"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    revision: Mapped[int] = mapped_column(Integer)
    frame: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    intent: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class GoalSubmission(Base):
    """A product version with its receipt (A4): from a background turn, a chat
    (``eve_submit_deliverable``) or a republish of a deleted note."""

    __tablename__ = "goal_submissions"
    __table_args__ = (UniqueConstraint("goal_id", "idem_key", name="uq_goal_submissions_idem"),)

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    revision: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    #: background, chat, republish.
    source: Mapped[str] = mapped_column(String(12))
    #: candidate, awaiting_scope, published, conflict, superseded.
    status: Mapped[str] = mapped_column(String(16))
    idem_key: Mapped[str | None] = mapped_column(String(160), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(default=None)


class GoalConfirmation(Base):
    """The owner's word on a ``human_confirmation`` criterion, bound to one product version."""

    __tablename__ = "goal_confirmations"
    __table_args__ = (
        UniqueConstraint("goal_id", "revision", "criterion", name="uq_goal_confirmations"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    revision: Mapped[int] = mapped_column(Integer)
    criterion: Mapped[str] = mapped_column(String(8))
    artifact_sha: Mapped[str] = mapped_column(String(80))
    #: met or not_met.
    verdict: Mapped[str] = mapped_column(String(8))
    comment: Mapped[str] = mapped_column(String(600), default="")
    actor: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class GoalReview(Base):
    """One review turn of the reviewer assistant (A5)."""

    __tablename__ = "goal_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    revision: Mapped[int] = mapped_column(Integer)
    reviewer: Mapped[str] = mapped_column(String(80))
    artifact_sha: Mapped[str] = mapped_column(String(80))
    #: pass, needs_changes, unknown, failed.
    verdict: Mapped[str] = mapped_column(String(14))
    reason_code: Mapped[str] = mapped_column(String(24), default="")
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MethodTrial(Base):
    """A trial of another way of working when a goal is stuck (A3 method lane)."""

    __tablename__ = "method_trials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    from_method: Mapped[str] = mapped_column(String(24))
    to_method: Mapped[str] = mapped_column(String(24))
    #: pending, running, won, lost, inconclusive, skipped, reverted.
    status: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(40), default="")
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)


class ReviewPair(Base):
    """The owner's choice: goals of ``maker`` are reviewed by ``reviewer`` (A5)."""

    __tablename__ = "review_pairs"

    maker: Mapped[str] = mapped_column(String(80), primary_key=True)
    reviewer: Mapped[str] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class PulseOpportunity(Base):
    """Something waiting that an Auto wake may raise (ma_nguon-mau pulse 5.5); keyed by
    (source, version) so it is raised once until the source changes."""

    __tablename__ = "pulse_opportunities"
    __table_args__ = (
        UniqueConstraint("agent", "source_ref", "version", name="uq_pulse_opportunities"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    source_ref: Mapped[str] = mapped_column(String(80))
    version: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(24))
    summary: Mapped[str] = mapped_column(String(300), default="")
    first_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    consumed_at: Mapped[datetime | None] = mapped_column(default=None)


class GoalEvent(Base):
    __tablename__ = "goal_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    kind: Mapped[str] = mapped_column(String(24))
    detail: Mapped[str] = mapped_column(String(600), default="")
    model_called: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MessageFeedback(Base):
    __tablename__ = "message_feedback"

    message_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(Integer, index=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    #: useful or not_ok; not_ok carries a reason: too_long, too_many, unclear.
    verdict: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str | None] = mapped_column(String(10), default=None)
    #: The kind of report it was (succeeded, update, ...): what a lesson would change.
    report: Mapped[str] = mapped_column(String(12), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PresentationLesson(Base):
    __tablename__ = "presentation_lessons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), index=True)
    #: compact (báo gọn tin đã đạt và tin cập nhật) or quiet (không rung chuông tin cập nhật).
    rule: Mapped[str] = mapped_column(String(10))
    #: proposed, applied, dismissed, expired, revoked.
    status: Mapped[str] = mapped_column(String(10), default="proposed")
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)


def forget_project(session: Session, project_id: str) -> None:
    """A project deleted for good takes its goals (drafts, products, log) and its check-backs
    with it: they hold what was written about the project (H5)."""
    goals = list(session.scalars(select(Goal.id).where(Goal.project_id == project_id)))
    if goals:
        for table in (
            GoalRevision,
            GoalSubmission,
            GoalConfirmation,
            GoalReview,
            MethodTrial,
            GoalEvent,
            MessageFeedback,
        ):
            session.execute(delete(table).where(table.goal_id.in_(goals)))
        refs = [f"goal:{g}" for g in goals]
        session.execute(delete(PulseOpportunity).where(PulseOpportunity.source_ref.in_(refs)))
        session.execute(delete(Goal).where(Goal.id.in_(goals)))
    session.execute(delete(AgentCheckback).where(AgentCheckback.project_id == project_id))


def leave_project(session: Session, project_id: str, agent: str) -> None:
    """The chats of ``agent`` were taken out of the project: its goals and check-backs go with
    them, outside every project."""
    for table in (Goal, AgentCheckback):
        session.execute(
            update(table)
            .where(table.project_id == project_id, table.agent == agent)
            .values(project_id=None)
            .execution_options(synchronize_session=False)
        )
