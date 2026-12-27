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
* ``team_judge_*`` (4D): who speaks up by themselves on a message nobody addressed to them
  (decisions, waits, the owner's labels as cases and threshold offsets, each assistant's
  eagerness) and ``team_reactions``: the emoji assistants put on messages, like ma_nguon-mau's
  team judge.
* ``team_mandates`` and the rows that hang on them (4D): the team's department goal ("Mục tiêu
  phòng ban"), what it watches, what it saw and the opportunities it found.
* ``team_peer_feedback`` (v0.0.3 Đợt 5, 5G): a written note one assistant left on a
  teammate's message (``peer_feedback``), shown once in the receiver's next turn in this team,
  like ma_nguon-mau's peer feedback.
* ``team_acceptance`` (4E): the owner's acceptance criteria of a job ("Nghiệm thu"), every
  check round in ``team_acceptance_checks`` and the owner's decisions, once per key, in
  ``team_acceptance_decisions``, like ma_nguon-mau's team acceptance.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, Text, text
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
    #: 1 Chỉ mở việc bạn nhờ, 2 Tự làm, báo tôi, 3 Tự quản cả team.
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
    __table_args__ = (
        Index("ix_team_turns_team", "team_id", "status"),
        Index("ix_team_turns_status", "status", "job_id"),
    )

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
    #: The judge decision a ``member_volunteer`` turn carries out (4D).
    judge_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: Model usage of the turn (4E usage view): calls made and tokens the Models reported;
    #: ``estimated`` when a Model gave none and Eve guessed.
    requests: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    estimated: Mapped[bool] = mapped_column(Boolean, default=False)
    #: The Model that answered last in this turn (NULL: from before v0.1.34).
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    model: Mapped[str | None] = mapped_column(String(128), default=None)


class TeamJob(Base):
    __tablename__ = "team_jobs"
    __table_args__ = (
        Index("ix_team_jobs_team", "team_id", "status"),
        Index("ix_team_jobs_status", "status", "blocked"),
    )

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
    #: ``scope`` is the chat (or job) it was given from: the team reads the notes that one may
    #: read (:mod:`eve.projects.scope`).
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


# ---------------------------------------------------------------------- 4D: judge and emoji
class TeamJudgeProfile(Base):
    """How readily an assistant speaks up by itself (``low``, ``medium`` or ``high``)."""

    __tablename__ = "team_judge_profiles"

    agent: Mapped[str] = mapped_column(String(80), primary_key=True)
    eagerness: Mapped[str] = mapped_column(String(8), default="medium")
    source: Mapped[str] = mapped_column(String(40), default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamJudgeDecision(Base):
    """One speak / wait / silent decision for one assistant on one message, with the reason
    and the owner's label ("Đáng lẽ nên nói" / "Nên im")."""

    __tablename__ = "team_judge_decisions"
    __table_args__ = (
        Index("ix_team_judge_team", "team_id", "agent", "id"),
        Index("ix_team_judge_message", "team_id", "message_id"),
        Index("ix_team_judge_root", "team_id", "root_id", "kind"),
        # One decision per assistant, message and kind (a retried batch never doubles one).
        Index(
            "uq_team_judge_once",
            "team_id",
            "agent",
            "message_id",
            "kind",
            unique=True,
            sqlite_where=text("kind IN ('direct', 'message', 'related')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str] = mapped_column(String(80))
    #: The message judged.
    message_id: Mapped[int] = mapped_column(Integer)
    #: The owner's message the chain started from (related reviews stop at depth 2).
    root_id: Mapped[int] = mapped_column(Integer)
    #: direct (called by "@"), message, related, wait (judged again) or clarify.
    kind: Mapped[str] = mapped_column(String(10), default="message")
    #: speak, wait or silent.
    verdict: Mapped[str] = mapped_column(String(8))
    score: Mapped[float | None] = mapped_column(Float, default=None)
    threshold: Mapped[float | None] = mapped_column(Float, default=None)
    reason: Mapped[str] = mapped_column(String(300), default="")
    #: Why silent: no_signal, below_threshold, model_silent, not_selected, judge_cap ...
    code: Mapped[str] = mapped_column(String(24), default="")
    volunteer: Mapped[bool] = mapped_column(Boolean, default=False)
    #: The message the assistant posted when it spoke up.
    reply_id: Mapped[int | None] = mapped_column(Integer, default=None)
    ask_clarify: Mapped[str] = mapped_column(String(300), default="")
    #: The emoji the judge picked for it, and what became of it (placed, own_message ...).
    react: Mapped[str] = mapped_column(String(8), default="")
    react_note: Mapped[str] = mapped_column(String(16), default="")
    features: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    excerpt: Mapped[str] = mapped_column(String(600), default="")
    label: Mapped[str] = mapped_column(String(16), default="")
    label_effect: Mapped[str] = mapped_column(String(24), default="")
    label_delta: Mapped[float] = mapped_column(Float, default=0.0)
    label_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamJudgeOffset(Base):
    """How much an assistant's threshold moved in one team from the owner's labels."""

    __tablename__ = "team_judge_offsets"

    team_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    agent: Mapped[str] = mapped_column(String(80), primary_key=True)
    offset: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamJudgeCase(Base):
    """A labelled example the judge reads next time, only in the team it came from."""

    __tablename__ = "team_judge_cases"
    __table_args__ = (Index("ix_team_judge_cases", "team_id", "agent", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str] = mapped_column(String(80))
    decision_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: speak or silent.
    label: Mapped[str] = mapped_column(String(8))
    excerpt: Mapped[str] = mapped_column(String(600), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamJudgeWait(Base):
    """A decision to wait, released once (owner's next message, the speaker done, the job
    changed) or expired after 30 minutes."""

    __tablename__ = "team_judge_waits"
    __table_args__ = (Index("ix_team_judge_waits", "status", "team_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    decision_id: Mapped[int] = mapped_column(Integer, unique=True)
    team_id: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str] = mapped_column(String(80))
    message_id: Mapped[int] = mapped_column(Integer)
    root_id: Mapped[int] = mapped_column(Integer)
    #: owner_message, speaker_done, job_change.
    kinds: Mapped[list[str]] = mapped_column(JSON, default=list)
    #: [{"id", "status"}]: the jobs whose change releases the wait, as they were.
    job_ids: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    until_at: Mapped[datetime] = mapped_column()
    #: waiting, released, judged, expired or cancelled.
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    release_event: Mapped[str] = mapped_column(String(16), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamReaction(Base):
    """An emoji an assistant put on a message (the owner's own emoji come in v0.1.0)."""

    __tablename__ = "team_reactions"
    __table_args__ = (
        Index("uq_team_reactions", "message_id", "reactor", unique=True),
        Index("ix_team_reactions_team", "team_id", "message_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    message_id: Mapped[int] = mapped_column(Integer)
    #: agent:<slug>.
    reactor: Mapped[str] = mapped_column(String(90))
    #: like, love, haha, wow, sad or angry.
    value: Mapped[str] = mapped_column(String(8))
    #: judge (picked by the judge batch) or op (the assistant's own command in a turn).
    source: Mapped[str] = mapped_column(String(8), default="op")
    decision_id: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamPeerFeedback(Base):
    """A teammate's written note on an assistant's message (5G, like ma_nguon-mau).

    The runner sets who wrote it and in what role; the note is advice for the receiver, never
    the owner's request. ``status`` is ``active`` until shown, or ``evidence`` when its job
    was cancelled or edited meanwhile (kept, never shown)."""

    __tablename__ = "team_peer_feedback"
    __table_args__ = (
        Index("ix_team_peer_feedback_rx", "team_id", "receiver", "status", "id"),
        Index("uq_team_peer_feedback_nonce", "nonce", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    #: The assistant the note is for (slug) and who wrote it (slug).
    receiver: Mapped[str] = mapped_column(String(80))
    author: Mapped[str] = mapped_column(String(80))
    #: leader (the team's coordinator) or teammate.
    author_role: Mapped[str] = mapped_column(String(10), default="teammate")
    message_id: Mapped[int] = mapped_column(Integer)
    job_id: Mapped[int | None] = mapped_column(Integer, default=None)
    job_rev: Mapped[int | None] = mapped_column(Integer, default=None)
    note: Mapped[str] = mapped_column(Text, default="")
    #: Written in a turn that read third-party text: the receiver's turn is guarded too.
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="active")
    evidence_reason: Mapped[str] = mapped_column(String(40), default="")
    #: One note per command of one turn.
    nonce: Mapped[str] = mapped_column(String(80))
    #: The team turn it came from, and the one that showed it.
    turn_ref: Mapped[str] = mapped_column(String(40), default="")
    delivered_turn: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(default=None)


# ---------------------------------------------------------------------- 4D: department goal
class TeamMandate(Base):
    """The department goal of a team ("Mục tiêu phòng ban"), set only by the owner."""

    __tablename__ = "team_mandates"

    team_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    #: off, active, paused or revoked.
    status: Mapped[str] = mapped_column(String(10), default="off")
    outcome: Mapped[str] = mapped_column(Text, default="")
    metrics: Mapped[list[str]] = mapped_column(JSON, default=list)
    #: folder:<path>, kanban, mcp:<id>, test:<command>.
    sources: Mapped[list[str]] = mapped_column(JSON, default=list)
    scope: Mapped[str] = mapped_column(Text, default="")
    budget: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    cadence_min: Mapped[int] = mapped_column(Integer, default=60)
    #: {"act": [kinds], "approve": [kinds], "propose": [kinds]}.
    autonomy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    stop: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_by: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    observed_at: Mapped[datetime | None] = mapped_column(default=None)


class TeamMandateVersion(Base):
    __tablename__ = "team_mandate_versions"
    __table_args__ = (Index("uq_team_mandate_versions", "team_id", "version", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    by: Mapped[str] = mapped_column(String(40), default="")
    at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamObservation(Base):
    """What one watched source looked like at one moment (code only, no Model)."""

    __tablename__ = "team_observations"
    __table_args__ = (
        Index("ix_team_observations_src", "team_id", "source", "ref", "id"),
        Index("ix_team_observations_day", "team_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(8))
    ref: Mapped[str] = mapped_column(String(400))
    version_key: Mapped[str] = mapped_column(String(120))
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    observed_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamOpportunity(Base):
    """A change of a watched source worth acting on, and what became of it."""

    __tablename__ = "team_opportunities"
    __table_args__ = (
        Index("uq_team_opportunities", "team_id", "source", "ref", "version_key", unique=True),
        Index("ix_team_opportunities_team", "team_id", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(8))
    ref: Mapped[str] = mapped_column(String(400))
    version_key: Mapped[str] = mapped_column(String(120))
    #: file_changed, job_failed, test_failing or connection_down.
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text, default="")
    benefit: Mapped[str] = mapped_column(String(300), default="")
    evidence: Mapped[list[str]] = mapped_column(JSON, default=list)
    observation_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: none, watch, propose, ask or enqueue.
    decision: Mapped[str] = mapped_column(String(8), default="none")
    #: open, watched, proposed, accepting, asked, enqueued, rejected, dismissed or expired.
    status: Mapped[str] = mapped_column(String(10), default="open")
    job_id: Mapped[int | None] = mapped_column(Integer, default=None)
    message_id: Mapped[int | None] = mapped_column(Integer, default=None)
    decided_by: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamAcceptance(Base):
    """The acceptance criteria the owner set on a job, and where its check stands (4E)."""

    __tablename__ = "team_acceptance"
    __table_args__ = (Index("ix_team_acceptance_team", "team_id", "status"),)

    job_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    #: [{"kind", "label", "path", "min_chars", "must_contain", "keys", "command", "target"}]
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    #: Fix rounds the team gets after a failed check (0..5, 2 by default).
    fix_rounds: Mapped[int] = mapped_column(Integer, default=2)
    rounds_used: Mapped[int] = mapped_column(Integer, default=0)
    #: pending, checking, fixing, review, passed, accepted or failed.
    status: Mapped[str] = mapped_column(String(12), default="pending")
    #: The job revision ("Sửa yêu cầu") the last check was for.
    revision: Mapped[int] = mapped_column(Integer, default=0)
    #: The team's result message the check is about.
    result_message_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: The "waits for your acceptance" card in the team chat.
    card_message_id: Mapped[int | None] = mapped_column(Integer, default=None)
    #: What the last round checked: [{"target", "path", "sha256"}] (files, checker, message).
    manifest: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    confirmed_by: Mapped[str] = mapped_column(String(40), default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(default=None)
    #: path -> sha256 of the files as they were when the owner accepted.
    confirmed_hashes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    set_by: Mapped[str] = mapped_column(String(40), default="")
    set_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    #: owner (set by hand), template (the team's template) or fallback (policy on, no template).
    origin: Mapped[str] = mapped_column(String(12), default="owner")
    template_version: Mapped[int | None] = mapped_column(Integer, default=None)
    #: Bumped on every new set of the criteria; a card is bound to it.
    contract_version: Mapped[int] = mapped_column(Integer, default=1)
    contract_hash: Mapped[str] = mapped_column(String(64), default="")
    #: [{"target": "file"|"message", "path", "label", "required"}] the job must hand in.
    expected_outputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    #: [{"path", "sha256", "label"}] source files pinned when the contract was set.
    source_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)


class TeamAcceptanceCheck(Base):
    """One criterion of one check round, with its evidence."""

    __tablename__ = "team_acceptance_checks"
    __table_args__ = (Index("ix_team_acceptance_checks", "job_id", "round", "idx"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(Integer)
    team_id: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    round: Mapped[int] = mapped_column(Integer, default=1)
    idx: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(16))
    #: pass, fail or unknown.
    verdict: Mapped[str] = mapped_column(String(8))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamAcceptanceDecision(Base):
    """The owner's decision on an acceptance card, kept by its idempotency key: the same key
    answers the same result again, and a different request under it is refused."""

    __tablename__ = "team_acceptance_decisions"

    job_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    decision_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32))
    payload_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamQualityPolicy(Base):
    """A team's quality policy (4E, owner table 7 E4, like ma_nguon-mau): off by default."""

    __tablename__ = "team_quality_policy"

    team_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: {"enabled", "cost_behavior", "limit_migration", "reference_usd", ...}
    body: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamQualityPolicyHistory(Base):
    __tablename__ = "team_quality_policy_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32), index=True)
    body: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor: Mapped[str] = mapped_column(String(90), default="")
    at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamQualityTemplate(Base):
    """One version of a team's default acceptance template; versions are never changed."""

    __tablename__ = "team_quality_templates"

    team_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    #: {"criteria", "fix_rounds", "expected_outputs", "source_refs"}
    body: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor: Mapped[str] = mapped_column(String(90), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
