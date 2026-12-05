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
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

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
    #: What the owner confirmed Auto for (:func:`eve.resonance.auto.fingerprint`): a changed
    #: assistant does not keep full tools until the owner confirms again.
    auto_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")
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
    criteria: Mapped[list[str]] = mapped_column(JSON, default=list)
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
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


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
