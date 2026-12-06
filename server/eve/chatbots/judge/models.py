# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the Bộ phán xử nhóm (v0.0.3 Đợt 3, 3C), in the Brain's own database.

The judge decides only whether a bot speaks or stays silent on a group message (ma_nguon-mau
``chatbot_reply_policy``); what it keeps is per bot and per chat. Message text, sender names,
the model's reasons, learned cases, lessons and the role profile are what outside people wrote
or what was written about them: they are encrypted with the Brain's key (ISO/IEC 27001:2022
A.5.34, A.8.24). Unlabelled decisions are kept 14 days; labelled ones, learned cases and the
change log 180 days.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class JudgeDecision(Base):
    """One time a bot weighed a group message (spoke or stayed silent)."""

    __tablename__ = "chatbot_judge_decisions"
    __table_args__ = (
        Index("ix_judge_decision_chat", "bot_id", "account_id", "chat_id", "at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16), index=True)
    account_id: Mapped[str] = mapped_column(String(16))
    chat_id: Mapped[str] = mapped_column(String(128))
    msg_id: Mapped[str] = mapped_column(String(128), default="")
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    #: The message (at most 400 characters) and the sender's name, encrypted.
    text_enc: Mapped[str] = mapped_column(Text, default="")
    sender_enc: Mapped[str] = mapped_column(Text, default="")
    sender_id: Mapped[str] = mapped_column(String(128), default="")
    #: owner (a "chủ bot" of this bot), known (the bot answered them before), new.
    sender_role: Mapped[str] = mapped_column(String(8), default="new")
    #: certain, possible, none (was the bot called).
    level: Mapped[str] = mapped_column(String(8), default="none")
    #: The computed signals (numbers and flags only, never words), JSON.
    signals: Mapped[str] = mapped_column(Text, default="{}")
    candidate: Mapped[bool] = mapped_column(Boolean, default=False)
    #: reply or silent.
    verdict: Mapped[str] = mapped_column(String(8), default="silent")
    score: Mapped[float | None] = mapped_column(Float, default=None)
    threshold: Mapped[float | None] = mapped_column(Float, default=None)
    reason_enc: Mapped[str] = mapped_column(Text, default="")
    #: Why the bot stayed silent (no_signal, junk, addressed_other, no_grounding, judge_silent,
    #: below_threshold, policy_error, owner_typing, rate_limited, taken_over, agent_silent), or
    #: "" / called.
    code: Mapped[str] = mapped_column(String(24), default="")
    #: correct, missed, intruded (learning), None until labelled.
    label: Mapped[str | None] = mapped_column(String(10), default=None)
    label_weight: Mapped[float] = mapped_column(Float, default=0.0)
    label_at: Mapped[datetime | None] = mapped_column(default=None)
    #: The emoji reaction the judge chose (Zalo), or "".
    reaction: Mapped[str] = mapped_column(String(8), default="")


class JudgeCase(Base):
    """A learned example: a message and whether the bot should have spoken."""

    __tablename__ = "chatbot_judge_cases"
    __table_args__ = (
        Index("ix_judge_case_bot", "bot_id", "at"),
        Index("ix_judge_case_sender", "account_id", "sender_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16))
    #: "" for cases that hold for every chat of the bot (bootstrap, review).
    account_id: Mapped[str] = mapped_column(String(16), default="")
    chat_id: Mapped[str] = mapped_column(String(128), default="")
    #: Who wrote the message ("" for bootstrap cases): a customer's erasure finds their cases.
    sender_id: Mapped[str] = mapped_column(String(128), default="")
    at: Mapped[datetime] = mapped_column(default=utcnow)
    text_enc: Mapped[str] = mapped_column(Text, default="")
    #: {"level": ..., "follow_up": bool, "question": bool}, JSON.
    features: Mapped[str] = mapped_column(Text, default="{}")
    verdict: Mapped[str] = mapped_column(String(8))
    reason_enc: Mapped[str] = mapped_column(Text, default="")
    #: auto, owner, bootstrap, review.
    source: Mapped[str] = mapped_column(String(10), default="auto")
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    decision_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)


class JudgeWatch(Base):
    """A decision whose effect is still being watched (10 minutes or 8 messages)."""

    __tablename__ = "chatbot_judge_watches"

    decision_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16))
    account_id: Mapped[str] = mapped_column(String(16))
    chat_id: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column()
    left: Mapped[int] = mapped_column(Integer, default=8)


class JudgeProfile(Base):
    """The bot's role profile, drafted by a model from its Cộng sự."""

    __tablename__ = "chatbot_judge_profiles"

    bot_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    text_enc: Mapped[str] = mapped_column(Text, default="")
    #: Hash of the Cộng sự's text and document titles the profile was written from.
    agent_hash: Mapped[str] = mapped_column(String(16), default="")
    #: True once the owner wrote it by hand (a changed Cộng sự then does not overwrite it).
    by_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class JudgeOffset(Base):
    """How much more (or less) willing to speak the bot is in one chat."""

    __tablename__ = "chatbot_judge_offsets"

    bot_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    offset: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class JudgeLesson(Base):
    """A rule about speaking or staying silent (taught by a chủ bot, the owner, or the review)."""

    __tablename__ = "chatbot_judge_lessons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16), index=True)
    text_enc: Mapped[str] = mapped_column(Text, default="")
    #: owner (taught in the group or the panel), owner_chat (Eve's chat tool), review.
    source: Mapped[str] = mapped_column(String(12), default="owner")
    at: Mapped[datetime] = mapped_column(default=utcnow)


class JudgeTuning(Base):
    """Two knobs the owner or the review may turn: eagerness, consider_tagged."""

    __tablename__ = "chatbot_judge_tuning"

    bot_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    key: Mapped[str] = mapped_column(String(24), primary_key=True)
    value: Mapped[str] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class JudgeChange(Base):
    """One change to what the judge learned, kept so it can be undone."""

    __tablename__ = "chatbot_judge_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16), index=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)
    #: review or owner.
    actor: Mapped[str] = mapped_column(String(8))
    review_id: Mapped[str] = mapped_column(String(16), default="")
    op: Mapped[str] = mapped_column(String(24))
    #: What it changed (an id, a chat, a knob).
    target: Mapped[str] = mapped_column(String(200), default="")
    before_enc: Mapped[str] = mapped_column(Text, default="")
    after_enc: Mapped[str] = mapped_column(Text, default="")
    reason_enc: Mapped[str] = mapped_column(Text, default="")
    #: Decision ids the change cites, JSON.
    evidence: Mapped[str] = mapped_column(Text, default="[]")
    #: applied, kept, reverted, auto_reverted, superseded, noted.
    status: Mapped[str] = mapped_column(String(16), default="applied")
    status_at: Mapped[datetime | None] = mapped_column(default=None)


class JudgeReview(Base):
    """When the bot's judge last reviewed itself."""

    __tablename__ = "chatbot_judge_reviews"

    bot_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_at: Mapped[datetime] = mapped_column(default=utcnow)


class JudgeQuestion(Base):
    """A question the bot (or the owner by hand) asked one person in a group: their next message
    there is a follow-up. Ids and times only, never words."""

    __tablename__ = "chatbot_judge_questions"

    bot_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    addressee: Mapped[str] = mapped_column(String(128), primary_key=True)
    asked_at: Mapped[datetime] = mapped_column(default=utcnow)
    #: bot or staff.
    asked_by: Mapped[str] = mapped_column(String(8), default="bot")
    #: The message that answered it ("" while open).
    answer_key: Mapped[str] = mapped_column(String(160), default="")


class JudgeCount(Base):
    """Learning limits that survive a restart: labels per stranger per hour, new cases per day."""

    __tablename__ = "chatbot_judge_counts"

    bot_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    #: The hour or day the count is for (``2026-12-06T13`` or ``2026-12-06``).
    bucket: Mapped[str] = mapped_column(String(16), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)
