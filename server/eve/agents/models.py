# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the Cộng sự page (v0.0.3 A1): lessons, list state and workflow runs.

The assistants and workflows themselves are notes in the Brain (``agents/<slug>.md``,
``workflows/<slug>.md``); only what changes on every turn lives here, so chatting makes no
git commit:

* ``agent_lessons`` and ``agent_lesson_events``: what an assistant learned, each lesson with a
  scope (``dm:<slug>`` private chat with the owner, ``team:<id>`` one team, ``customers`` the
  chatbot, ``*`` everywhere), as in ma_nguon-mau's lesson store. Revoking keeps the row and the
  history, so the same words are not learned again.
* ``persona_state``: per assistant (and Eve Core) whether it is pinned or muted on the list,
  and Eve Core's own Model.
* ``workflow_runs``: every run of a workflow with its steps, for the run history.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class AgentLesson(Base):
    """One lesson of one assistant, loaded into its prompt where its scope applies."""

    __tablename__ = "agent_lessons"
    __table_args__ = (Index("ix_agent_lessons_scope", "agent", "scope", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    agent: Mapped[str] = mapped_column(String(80))
    scope: Mapped[str] = mapped_column(String(80))
    #: speak, method, presentation or collab (ma_nguon-mau's kinds).
    kind: Mapped[str] = mapped_column(String(16), default="method")
    text: Mapped[str] = mapped_column(String(400))
    #: The text without accents, case or punctuation: one active lesson per wording and scope.
    text_norm: Mapped[str] = mapped_column(String(400))
    #: owner, self, teammate, leader or review.
    source: Mapped[str] = mapped_column(String(16))
    #: The chats or runs the lesson came from (``chat:<id>``, ``run:<id>``).
    source_refs: Mapped[list[str]] = mapped_column(JSON, default=list)
    #: active, revoked or superseded (pushed out by the cap of the scope).
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(default=None)
    revoked_by: Mapped[str] = mapped_column(String(40), default="")


class AgentLessonEvent(Base):
    """What happened to a lesson (added, learned again, revoked, edited, restored)."""

    __tablename__ = "agent_lesson_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lesson_id: Mapped[int] = mapped_column(Integer, index=True)
    agent: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))
    by: Mapped[str] = mapped_column(String(40), default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PersonaState(Base):
    """List state of one assistant (``agent:<slug>``) or of Eve Core (``core``)."""

    __tablename__ = "persona_state"

    persona: Mapped[str] = mapped_column(String(80), primary_key=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Notices are silent until then; ``mute_forever`` until the owner opens it again.
    muted_until: Mapped[datetime | None] = mapped_column(default=None)
    mute_forever: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Eve Core's Model for all its chats; None follows the main chat (ma_nguon-mau 0.402.0).
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    model: Mapped[str | None] = mapped_column(String(128), default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class WorkflowRun(Base):
    """One run of a workflow: input, each step, result. Kept for the run history."""

    __tablename__ = "workflow_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    conversation_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    #: chat (the Cộng sự page), task or schedule.
    source: Mapped[str] = mapped_column(String(16), default="chat")
    input: Mapped[str] = mapped_column(Text, default="")
    #: running, done, error or stopped.
    status: Mapped[str] = mapped_column(String(16), default="running")
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(String(1000), default="")
    #: Number of the run among the runs of this workflow ("Lần chạy #3").
    number: Mapped[int] = mapped_column(Integer, default=1)
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
