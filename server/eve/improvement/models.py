# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of "Cải tiến có kiểm chứng" (v0.0.3 Đợt 5, part 5H, M0-M8, like ma_nguon-mau).

One Brain database holds them all. Source and candidate bytes never sit in a row: rows keep
SHA-256 hashes and the bytes live encrypted under ``<brain data>/improvement/`` (see
:mod:`eve.improvement.blobs`). Case inputs, contracts and trial answers are Fernet text.

* M0 ``improvement_policy`` (one row), ``improvement_targets``, ``improvement_revisions``,
  ``improvement_events`` (every owner change, idempotent by ``event_key``).
* M1 ``improvement_cases``, ``improvement_trials``.
* M2 ``improvement_experiments``, ``improvement_candidates``, ``improvement_reports``.
* M2E-M6: one table per kind of applied overlay, like ma_nguon-mau:
  ``improvement_activations`` (skill body for one assistant), ``improvement_routing_overlays``
  (description for the main chat), ``improvement_agent_overlays`` (assistant procedure),
  ``improvement_bundle_activations``. M3 canaries live on the skill activation; exposures and
  the owner's verdicts in ``improvement_exposures``; grants in ``improvement_auto_scopes``.
* M4 ``improvement_routing``, M5 ``improvement_procedures``.
* M7 ``improvement_team_pins``, ``improvement_team_trials``, ``improvement_transfers``.
* M8 ``improvement_refinements``; imported procedures are procedures with source "import".
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class ImprovementPolicy(Base):
    """``off`` or ``suggest`` (like ma_nguon-mau, the only two it supports)."""

    __tablename__ = "improvement_policy"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(10), default="suggest")
    version: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementTarget(Base):
    """A skill or an assistant under evidence-based improvement. A file deleted and made
    again (a new file identity) is a new target; history stays with the old one."""

    __tablename__ = "improvement_targets"
    __table_args__ = (Index("ix_improvement_targets_ref", "kind", "canonical_ref", "status"),)

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    #: skill or agent.
    kind: Mapped[str] = mapped_column(String(8))
    slug: Mapped[str] = mapped_column(String(80))
    #: ``skills/<slug>/SKILL.md`` or ``agents/<slug>.md``.
    canonical_ref: Mapped[str] = mapped_column(String(200))
    identity: Mapped[str] = mapped_column(String(64))
    source_hash: Mapped[str] = mapped_column(String(64))
    #: live or retired.
    status: Mapped[str] = mapped_column(String(8), default="live")
    generation: Mapped[int] = mapped_column(Integer, default=1)
    current_revision_id: Mapped[str | None] = mapped_column(String(28), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementRevision(Base):
    """Immutable exact bytes of a target at one moment (the blob is content-addressed)."""

    __tablename__ = "improvement_revisions"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    target_id: Mapped[str] = mapped_column(String(28), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(28), default=None)
    content_hash: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementEvent(Base):
    """One owner change. The same ``event_key`` with the same payload returns the first
    result (a retried click); with another payload it is refused."""

    __tablename__ = "improvement_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class ImprovementCase(Base):
    """One task a skill is judged on. ``input_enc`` and ``contract_enc`` are Fernet text;
    a qualification case's contract (its answer) never reaches the writer of a candidate."""

    __tablename__ = "improvement_cases"
    __table_args__ = (Index("ix_improvement_cases_target", "target_id", "split"),)

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    target_id: Mapped[str] = mapped_column(String(28))
    #: tuning, qualification or regression.
    split: Mapped[str] = mapped_column(String(14))
    #: The owner's family key (where the case comes from): one case per family.
    family: Mapped[str] = mapped_column(String(500), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    input_enc: Mapped[str] = mapped_column(Text)
    contract_enc: Mapped[str] = mapped_column(Text)
    #: unseen, reserved or consumed (qualification only).
    seal: Mapped[str] = mapped_column(String(10), default="unseen")
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementExperiment(Base):
    """Propose, try and judge one family of changes to one skill revision."""

    __tablename__ = "improvement_experiments"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    target_id: Mapped[str] = mapped_column(String(28), index=True)
    base_revision_id: Mapped[str] = mapped_column(String(28))
    base_hash: Mapped[str] = mapped_column(String(64))
    base_generation: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200), default="")
    #: What keeps going wrong, in the owner's words.
    failure: Mapped[str] = mapped_column(Text, default="")
    #: Byte range of the body the owner lets a candidate change: {"start": int, "end": int}.
    region: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    #: open, running, closed.
    status: Mapped[str] = mapped_column(String(10), default="open")
    #: keep_base or the chosen candidate id, once the owner settles it.
    choice: Mapped[str] = mapped_column(String(28), default="")
    #: The Model both arms run on, pinned when the first comparison starts.
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    generation: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementCandidate(Base):
    """One proposed skill text (at most two per experiment). The owner's exact-diff
    authority is what lets it be applied; revoking it stops it everywhere."""

    __tablename__ = "improvement_candidates"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(String(28), index=True)
    target_id: Mapped[str] = mapped_column(String(28))
    ordinal: Mapped[int] = mapped_column(Integer)
    base_hash: Mapped[str] = mapped_column(String(64))
    content_hash: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer, default=0)
    #: owner, eve or compose.
    source: Mapped[str] = mapped_column(String(10), default="owner")
    #: "cách thực hiện" or "quy trình nghiệp vụ" when Eve wrote it.
    angle: Mapped[str] = mapped_column(String(40), default="")
    hypothesis: Mapped[str] = mapped_column(Text, default="")
    #: none, active or revoked.
    authority: Mapped[str] = mapped_column(String(8), default="none")
    authority_generation: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementTrial(Base):
    """One arm run on one case (one repeat): the answer, the code verdict and what ran it."""

    __tablename__ = "improvement_trials"
    __table_args__ = (Index("ix_improvement_trials_exp", "experiment_id", "phase"),)

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(String(28))
    #: tuning, final or regression.
    phase: Mapped[str] = mapped_column(String(12))
    #: "base" or a candidate id.
    arm: Mapped[str] = mapped_column(String(28))
    case_id: Mapped[str] = mapped_column(String(28))
    repeat: Mapped[int] = mapped_column(Integer, default=1)
    #: running, done, failed (infrastructure), cancelled.
    status: Mapped[str] = mapped_column(String(10), default="running")
    #: pass, fail or unknown (an owner-confirm criterion still waiting, or no answer).
    verdict: Mapped[str] = mapped_column(String(8), default="unknown")
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    view_hash: Mapped[str] = mapped_column(String(64), default="")
    output_enc: Mapped[str] = mapped_column(Text, default="")
    output_hash: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class ImprovementReport(Base):
    """A comparison of the baseline and one candidate over complete case pairs."""

    __tablename__ = "improvement_reports"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(String(28), index=True)
    candidate_id: Mapped[str] = mapped_column(String(28))
    #: tuning or final.
    kind: Mapped[str] = mapped_column(String(8))
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PointerColumns:
    """Columns every applied overlay has. Like ma_nguon-mau, each kind has its own table:
    ``improvement_activations`` (skill, M2E/M3), ``improvement_routing_overlays`` (M4),
    ``improvement_agent_overlays`` (procedure, M5) and ``improvement_bundle_activations``
    (M6). Read time serves a row only while every condition still holds; ``reconcile`` then
    records why it stopped. A row is never deleted."""

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    #: skill, routing, procedure or bundle: always the kind of the table.
    kind: Mapped[str] = mapped_column(String(10))
    target_id: Mapped[str] = mapped_column(String(28), default="")
    #: The candidate, routing candidate or procedure served.
    ref_id: Mapped[str] = mapped_column(String(28), default="")
    #: The assistant (skill, procedure, bundle); "" for the main chat (routing).
    agent_slug: Mapped[str] = mapped_column(String(80), default="")
    agent_hash: Mapped[str] = mapped_column(String(64), default="")
    #: {"surfaces": [...]} for a procedure; {"members": {...}} for a bundle.
    scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    base_hash: Mapped[str] = mapped_column(String(64), default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    #: qualified or manual_trial.
    evidence_level: Mapped[str] = mapped_column(String(14), default="manual_trial")
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    bundle_id: Mapped[str] = mapped_column(String(28), default="")
    #: applying (bundle), active, reverted, suspended or failed.
    state: Mapped[str] = mapped_column(String(10), default="active")
    reason: Mapped[str] = mapped_column(String(40), default="")
    generation: Mapped[int] = mapped_column(Integer, default=1)
    #: M3 canary on a skill activation: 1..99, None = every chat of the assistant.
    allocation_pct: Mapped[int | None] = mapped_column(Integer, default=None)
    salt: Mapped[str] = mapped_column(String(32), default="")
    #: "", canary, promoted or ended.
    canary_state: Mapped[str] = mapped_column(String(10), default="")
    #: Last sign of life of a bundle being applied (M6).
    heartbeat: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementActivation(PointerColumns, Base):
    """A skill candidate applied to one assistant's own chats (M2E), maybe as a canary (M3)."""

    __tablename__ = "improvement_activations"
    __table_args__ = (Index("ix_improvement_activations_state", "state"),)


class ImprovementRoutingOverlay(PointerColumns, Base):
    """A new skill description used by the main chat's skill selector (M4)."""

    __tablename__ = "improvement_routing_overlays"
    __table_args__ = (Index("ix_improvement_routing_overlays_state", "state"),)


class ImprovementAgentOverlay(PointerColumns, Base):
    """An approved procedure added to one assistant's prompt on chosen surfaces (M5)."""

    __tablename__ = "improvement_agent_overlays"
    __table_args__ = (Index("ix_improvement_agent_overlays_state", "state"),)


class ImprovementBundleActivation(PointerColumns, Base):
    """A skill candidate and a procedure of one assistant, on and off together (M6)."""

    __tablename__ = "improvement_bundle_activations"
    __table_args__ = (Index("ix_improvement_bundle_activations_state", "state"),)


#: The table of each kind, and the id prefix that names it.
POINTER_MODELS: dict[str, Any] = {
    "skill": ImprovementActivation,
    "routing": ImprovementRoutingOverlay,
    "procedure": ImprovementAgentOverlay,
    "bundle": ImprovementBundleActivation,
}
POINTER_PREFIX: dict[str, str] = {
    "iac": "skill",
    "iro": "routing",
    "iao": "procedure",
    "ibd": "bundle",
}


def pointer_model(pointer_id: str) -> Any:
    """The table of a pointer id (its prefix), or None for anything else."""
    kind = POINTER_PREFIX.get(str(pointer_id or "").split("_", 1)[0])
    return POINTER_MODELS.get(kind) if kind else None


def get_pointer(session: Any, pointer_id: str) -> PointerColumns | None:
    model = pointer_model(pointer_id)
    if model is None:
        return None
    row: PointerColumns | None = session.get(model, pointer_id)
    return row


class ImprovementExposure(Base):
    """A canary skill read in one chat message, for either arm, and the owner's verdict."""

    __tablename__ = "improvement_exposures"
    __table_args__ = (Index("ix_improvement_exposures_ptr", "pointer_id", "conversation_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pointer_id: Mapped[str] = mapped_column(String(28))
    conversation_id: Mapped[str] = mapped_column(String(32))
    #: new or base.
    arm: Mapped[str] = mapped_column(String(4))
    #: "", pass or fail (emoji never count).
    verdict: Mapped[str] = mapped_column(String(4), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementAutoScope(Base):
    """Owner grant: a final report that passes the numeric gate opens a canary at this
    share for this skill and assistant (never 100 %)."""

    __tablename__ = "improvement_auto_scopes"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    target_id: Mapped[str] = mapped_column(String(28), index=True)
    agent_slug: Mapped[str] = mapped_column(String(80))
    allocation_pct: Mapped[int] = mapped_column(Integer)
    #: active or revoked.
    status: Mapped[str] = mapped_column(String(8), default="active")
    generation: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementRouting(Base):
    """A new description for one skill and how the real selector scores it (M4)."""

    __tablename__ = "improvement_routing"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    target_id: Mapped[str] = mapped_column(String(28), index=True)
    base_hash: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    #: eligible, inconclusive or rejected.
    verdict: Mapped[str] = mapped_column(String(14))
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementProcedure(Base):
    """Owner-approved working method for one assistant (M5); text is immutable."""

    __tablename__ = "improvement_procedures"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    agent_slug: Mapped[str] = mapped_column(String(80), index=True)
    text: Mapped[str] = mapped_column(Text)
    text_hash: Mapped[str] = mapped_column(String(64))
    #: owner, learn, review or import.
    source: Mapped[str] = mapped_column(String(10), default="owner")
    #: untested for an import or a transfer.
    status: Mapped[str] = mapped_column(String(10), default="draft")
    origin: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementTeamPin(Base):
    """What a team really is at one moment (M7): roster, roles, modes, per member files,
    procedure, granted skills and the Model the runner would pick."""

    __tablename__ = "improvement_team_pins"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32), index=True)
    task_id: Mapped[str] = mapped_column(String(40), default="")
    manifest_hash: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementTeamTrial(Base):
    """An owner-recorded comparison of two pins of one team that differ in one change."""

    __tablename__ = "improvement_team_trials"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    team_id: Mapped[str] = mapped_column(String(32), index=True)
    baseline_pin_id: Mapped[str] = mapped_column(String(28))
    candidate_pin_id: Mapped[str] = mapped_column(String(28))
    change: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementTransfer(Base):
    """A procedure offered to another assistant, team or Model: always untested there."""

    __tablename__ = "improvement_transfers"

    id: Mapped[str] = mapped_column(String(28), primary_key=True)
    procedure_id: Mapped[str] = mapped_column(String(28))
    target_kind: Mapped[str] = mapped_column(String(8))
    target_ref: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), default="untested")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ImprovementRefinement(Base):
    """One tuning step of one failure family in one cycle (M8): at most two in a row."""

    __tablename__ = "improvement_refinements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    family: Mapped[str] = mapped_column(String(80))
    cycle: Mapped[str] = mapped_column(String(80))
    changed: Mapped[bool] = mapped_column(Boolean, default=False)
    evidence_ref: Mapped[str] = mapped_column(String(80), default="")
    owner_assigned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
