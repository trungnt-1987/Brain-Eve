# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of Team (v0.0.3 A4), as in ma_nguon-mau's team store.

* ``teams``: one group chat of assistants with its settings ("Cài đặt Team"): approval mode,
  how far the coordinator ("Điều phối") may decide alone, and the limits (none by default).
* ``team_members``: the assistants in a team; removing one keeps the row (``removed_at``).
* ``team_messages``: the group chat: the owner ("Trưởng nhóm"), the assistants and the system.
* ``team_turns``: every Model turn of a team, as a ledger: a reply waits as ``queued``, runs,
  and is settled. ``engine_at`` marks the moment the Model was called, so a restart before it
  gives the turn back and one after it counts it once.
* ``team_jobs`` / ``team_steps``: work the team does in steps (plan, work, help, synthesize).
* ``team_approvals``: what waits for the owner (a plan, a step, an outside action, a question),
  with the exact calls held back; decided once (compare-and-set and an idempotency key).
* ``team_decisions``: decisions the owner pinned; every turn of the team reads them.
* ``team_docs``: files, folders and links the owner attached to a team (4C); every turn reads
  the list and the text of the files, like ma_nguon-mau's team documents.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    purpose: Mapped[str] = mapped_column(Text, default="")
    #: The coordinator's assistant slug ("Điều phối"); empty until the owner picks one.
    leader: Mapped[str] = mapped_column(String(80), default="")
    #: active or archived.
    status: Mapped[str] = mapped_column(String(16), default="active")
    #: outside (default), plan, step or auto ("Team tự làm, không hỏi").
    approval: Mapped[str] = mapped_column(String(16), default="outside")
    #: 1 Hỏi tôi trước, 2 Tự làm, báo tôi, 3 Tự quản cả team.
    level: Mapped[int] = mapped_column(Integer, default=1)
    #: Limits by name; a missing name or None is "Không giới hạn".
    caps: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: Bumped on every change of the settings (compare-and-set from the page).
    rev: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    #: The Brain folder pinned as the team's working folder (4C), relative to the Brain.
    folder: Mapped[str | None] = mapped_column(String(600), default=None)


class TeamMember(Base):
    __tablename__ = "team_members"
    __table_args__ = (Index("ix_team_members_team", "team_id", "agent"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str] = mapped_column(String(80))
    joined_at: Mapped[datetime] = mapped_column(default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(default=None)


class TeamMessage(Base):
    __tablename__ = "team_messages"
    __table_args__ = (
        Index("ix_team_messages_team", "team_id", "id"),
        # The same message sent twice (a double click, a retried request) is stored once.
        Index("uq_team_messages_client", "team_id", "client_msg_id", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    #: owner, agent:<slug> or system.
    author: Mapped[str] = mapped_column(String(90))
    #: chat, job (the owner handed a job), result, system, proposal or approval.
    kind: Mapped[str] = mapped_column(String(16), default="chat")
    text: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    client_msg_id: Mapped[str | None] = mapped_column(String(64), default=None)
    job_id: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamTurn(Base):
    __tablename__ = "team_turns"
    __table_args__ = (Index("ix_team_turns_team", "team_id", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str] = mapped_column(String(80))
    #: leader_reply, member_reply, plan, work, help or synthesize.
    role: Mapped[str] = mapped_column(String(16))
    #: queued, running, done, error, refunded, interrupted or cancelled.
    status: Mapped[str] = mapped_column(String(16), default="queued")
    #: The owner's message a reply answers.
    message_id: Mapped[int | None] = mapped_column(Integer, default=None)
    job_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    step_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: When the Model was called; None means nothing was spent yet.
    engine_at: Mapped[datetime | None] = mapped_column(default=None)
    resumes: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class TeamJob(Base):
    __tablename__ = "team_jobs"
    __table_args__ = (Index("ix_team_jobs_team", "team_id", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    brief: Mapped[str] = mapped_column(Text, default="")
    #: queued, running, blocked, done, cancelled or failed.
    status: Mapped[str] = mapped_column(String(16), default="queued")
    #: Why a job waits: approval, limit, no_tools, error, restart or no_member.
    blocked: Mapped[str] = mapped_column(String(24), default="")
    blocked_note: Mapped[str] = mapped_column(String(1000), default="")
    #: Higher runs first ("Ưu tiên"); then the oldest.
    prio: Mapped[int] = mapped_column(Integer, default=0)
    #: Bumped when the request is edited: steps and approvals of an older revision are void.
    rev: Mapped[int] = mapped_column(Integer, default=1)
    source_message_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: owner or agent:<slug>.
    opened_by: Mapped[str] = mapped_column(String(90), default="owner")
    result: Mapped[str] = mapped_column(Text, default="")
    #: Limits of this job on top of the team's ("Cho thêm lượt", a coordinator's own job).
    caps: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    turns: Mapped[int] = mapped_column(Integer, default=0)
    steps: Mapped[int] = mapped_column(Integer, default=0)
    #: The job has seen third-party text (a tainted chat, a web page in a step): kept on the
    #: row so every later step, and an approved call, runs as untrusted after a restart too.
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False)
    #: A job given from the main chat or a channel (4B, F2): ``{"report_to", "correlation",
    #: "said"}``; the chat it reports back to comes from the turn, never from the model.
    origin: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class TeamStep(Base):
    __tablename__ = "team_steps"
    __table_args__ = (Index("ix_team_steps_job", "job_id", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(Integer)
    team_id: Mapped[str] = mapped_column(String(32))
    #: plan, work, help or synthesize.
    kind: Mapped[str] = mapped_column(String(16))
    agent: Mapped[str] = mapped_column(String(80))
    brief: Mapped[str] = mapped_column(Text, default="")
    #: pending, running, done, error, blocked or cancelled.
    status: Mapped[str] = mapped_column(String(16), default="pending")
    output: Mapped[str] = mapped_column(Text, default="")
    #: Order in the job; a help step takes the seq of the step that asked, so it runs next.
    seq: Mapped[int] = mapped_column(Integer, default=0)
    job_rev: Mapped[int] = mapped_column(Integer, default=1)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    parent_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: The owner's answer or the results of approved calls, read by the step's next run.
    feedback: Mapped[str] = mapped_column(Text, default="")
    #: Tools the step used, and the outside calls it already ran (``{tool, fp, text}``).
    used: Mapped[list[Any]] = mapped_column(JSON, default=list)
    resumes: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class TeamApproval(Base):
    __tablename__ = "team_approvals"
    __table_args__ = (
        Index("ix_team_approvals_team", "team_id", "status"),
        Index("uq_team_approvals_key", "decision_key", unique=True),
        Index("ix_team_approvals_queue", "queue_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    job_id: Mapped[int] = mapped_column(Integer)
    step_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: plan, step, action (calls held back by the gate) or question (ask_approval).
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str] = mapped_column(Text, default="")
    #: The exact calls held back: ``[{"tool", "arguments", "fingerprint"}]``.
    held_ops: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    job_rev: Mapped[int] = mapped_column(Integer, default=1)
    #: pending, approved, consumed, rejected, changes, superseded or cancelled.
    status: Mapped[str] = mapped_column(String(16), default="pending")
    note: Mapped[str] = mapped_column(String(1000), default="")
    decided_by: Mapped[str] = mapped_column(String(40), default="")
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    #: The click that decided it: the same click again gets the same answer, nothing more.
    decision_key: Mapped[str | None] = mapped_column(String(64), default=None)
    #: What the approved calls returned, once.
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    #: The item of the shared "Phê duyệt" queue that mirrors this card (4B).
    queue_id: Mapped[str | None] = mapped_column(String(32), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamDecision(Base):
    __tablename__ = "team_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32), index=True)
    text: Mapped[str] = mapped_column(String(500))
    message_id: Mapped[int | None] = mapped_column(Integer, default=None)
    by: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(default=None)


class TeamDoc(Base):
    __tablename__ = "team_docs"
    __table_args__ = (Index("ix_team_docs_team", "team_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    #: file, folder, image or link.
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(200))
    #: Relative to the Brain (file, folder, image); empty for a link.
    path: Mapped[str] = mapped_column(String(600), default="")
    url: Mapped[str] = mapped_column(String(2000), default="")
    #: What a turn reads of a file (a PDF, Word or Excel file is read once, when attached).
    text: Mapped[str] = mapped_column(Text, default="")
    truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    #: The text came from outside the Brain's own notes (an upload, a PDF): third-party data.
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False)
    added_by: Mapped[str] = mapped_column(String(90), default="")
    added_at: Mapped[datetime] = mapped_column(default=utcnow)
