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

from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, Text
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
    #: ``auto`` (the background loop) or ``manual`` ("Học thêm") (v0.0.3 Đợt 5, H20).
    trigger: Mapped[str] = mapped_column(String(10), default="auto", server_default="auto")
    #: Tokens the extraction call used (the "Token" figure, H20 (j)).
    tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    #: {"rejected": {reason: n}, "proposed": [...], "tried": [titles]} for the daily log.
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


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
    #: The learning run that wrote it ("Hoàn tác lần học gần nhất", H20 (j)).
    run_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)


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
    #: ``auto``, ``suggest`` or ``dry_run`` (v0.0.3 Đợt 5, H20 (a)); empty = ``auto``.
    mode: Mapped[str | None] = mapped_column(String(10), default=None)
    #: Switches per kind learned (H20 (b)); missing keys follow the defaults.
    kinds: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    #: Owner messages a chat needs before an automatic batch (H20 (d)); empty = default.
    min_turns: Mapped[int | None] = mapped_column(Integer, default=None)
    #: 1/0 for the last automatic batches (did it learn something), newest last.
    yields: Mapped[list[int] | None] = mapped_column(JSON, default=None)
    #: The owner's advice on what to learn, at most 12 lines (v0.0.3 Đợt 5, H9).
    guidance: Mapped[str | None] = mapped_column(Text, default=None)
    #: Curator (H13): on/off (empty = off, like ma_nguon-mau) and when it last ran.
    curator_on: Mapped[bool | None] = mapped_column(Boolean, default=None)
    curator_at: Mapped[datetime | None] = mapped_column(default=None)
    #: Learning from mistakes (H8): on/off (empty = off, like ma_nguon-mau in practice).
    auto_fix: Mapped[bool | None] = mapped_column(Boolean, default=None)
    #: "Ghi thẳng vào wiki, không cần duyệt" (v0.1.2): empty = off.
    wiki_direct: Mapped[bool | None] = mapped_column(Boolean, default=None)
    updated_at: Mapped[datetime | None] = mapped_column(default=None)
    updated_by: Mapped[str | None] = mapped_column(String(64), default=None)


# ---------------------------------------------------------------------- 5G: H8
class AutoEpisode(Base):
    """One piece of the owner's work a skill, an assistant or a workflow did (H8): judged
    later with the owner's next message in that chat as its follow-up."""

    __tablename__ = "auto_episodes"
    __table_args__ = (
        Index("ix_auto_episodes_state", "state", "created_at"),
        Index("ix_auto_episodes_conv", "conversation_id", "state"),
    )

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    #: skill, agent or workflow.
    kind: Mapped[str] = mapped_column(String(10))
    slug: Mapped[str] = mapped_column(String(80))
    conversation_id: Mapped[str] = mapped_column(String(32))
    message_id: Mapped[int] = mapped_column(Integer, default=0)
    request: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    follow_up: Mapped[str | None] = mapped_column(Text, default=None)
    #: {"run_id": ...} for a workflow.
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: pending, judged, skipped or expired.
    state: Mapped[str] = mapped_column(String(10), default="pending")
    #: ok, mistake, unsure, or why it was skipped.
    verdict: Mapped[str] = mapped_column(String(40), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    judged_at: Mapped[datetime | None] = mapped_column(default=None)


class AutoMistake(Base):
    """A judged mistake with one test case that reproduces it without tools (H8)."""

    __tablename__ = "auto_mistakes"
    __table_args__ = (Index("ix_auto_mistakes_target", "target", "run_id"),)

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    #: kind:slug, or workflow:slug#step.
    target: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))
    slug: Mapped[str] = mapped_column(String(80))
    step: Mapped[int] = mapped_column(Integer, default=-1)
    episode_id: Mapped[str] = mapped_column(String(24))
    what: Mapped[str] = mapped_column(Text, default="")
    right_way: Mapped[str] = mapped_column(Text, default="")
    case_prompt: Mapped[str] = mapped_column(Text, default="")
    criteria: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    run_id: Mapped[str | None] = mapped_column(String(24), default=None)


class AutoRun(Base):
    """One learning run from mistakes (H8): its sealed verdict and the proposal it made."""

    __tablename__ = "auto_runs"
    __table_args__ = (Index("ix_auto_runs_target", "target", "started_at"),)

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    target: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))
    slug: Mapped[str] = mapped_column(String(80))
    step: Mapped[int] = mapped_column(Integer, default=-1)
    #: running, done, skipped or failed.
    state: Mapped[str] = mapped_column(String(10), default="running")
    verdict: Mapped[str] = mapped_column(String(20), default="")
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(String(300), default="")
    #: The improvement proposal ("Chờ duyệt") a helped run made.
    proposal_id: Mapped[str | None] = mapped_column(String(32), default=None)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class AutoSkip(Base):
    """A target that cannot be tested: left alone until ``until`` (H8)."""

    __tablename__ = "auto_skips"

    target: Mapped[str] = mapped_column(String(120), primary_key=True)
    until: Mapped[datetime] = mapped_column()
    reason: Mapped[str] = mapped_column(String(40), default="")


class AutoCounter(Base):
    """Judgements and runs per local day (H8 caps: 40 and 1)."""

    __tablename__ = "auto_counters"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    judged: Mapped[int] = mapped_column(Integer, default=0)
    runs: Mapped[int] = mapped_column(Integer, default=0)
