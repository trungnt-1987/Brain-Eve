# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cải tiến có kiểm chứng (v0.0.3 Đợt 5, part 5H, M0-M8, like ma_nguon-mau).

Adds the ``improvement_*`` tables of :mod:`eve.improvement.models`: policy, targets and
immutable revisions, owner events, cases and trials, experiments, candidates and reports,
applied overlays (pointers) with canary exposures and grants, routing descriptions,
assistant procedures, team pins/trials/transfers and refinement steps. Nothing is filled in:
the policy row appears on the first owner change ("suggest" until then).

Downgrade drops the tables (encrypted blobs under ``<brain data>/improvement/`` stay).

Revision ID: 0034_improvement
Revises: 0033_learning_l2
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034_improvement"
down_revision: str | None = "0033_learning_l2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "improvement_policy",
    "improvement_targets",
    "improvement_revisions",
    "improvement_events",
    "improvement_cases",
    "improvement_experiments",
    "improvement_candidates",
    "improvement_trials",
    "improvement_reports",
    "improvement_activations",
    "improvement_routing_overlays",
    "improvement_agent_overlays",
    "improvement_bundle_activations",
    "improvement_exposures",
    "improvement_auto_scopes",
    "improvement_routing",
    "improvement_procedures",
    "improvement_team_pins",
    "improvement_team_trials",
    "improvement_transfers",
    "improvement_refinements",
)


#: One table per kind of applied overlay, like ma_nguon-mau (same columns).
POINTER_TABLES = (
    "improvement_activations",
    "improvement_routing_overlays",
    "improvement_agent_overlays",
    "improvement_bundle_activations",
)


def _pointer_table(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("ref_id", sa.String(length=28), nullable=False),
        sa.Column("agent_slug", sa.String(length=80), nullable=False),
        sa.Column("agent_hash", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("evidence_level", sa.String(length=14), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("bundle_id", sa.String(length=28), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("allocation_pct", sa.Integer(), nullable=True),
        sa.Column("salt", sa.String(length=32), nullable=False),
        sa.Column("canary_state", sa.String(length=10), nullable=False),
        sa.Column("heartbeat", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
    )


def upgrade() -> None:
    op.create_table(
        "improvement_policy",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_policy")),
    )
    op.create_table(
        "improvement_targets",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("canonical_ref", sa.String(length=200), nullable=False),
        sa.Column("identity", sa.String(length=64), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("current_revision_id", sa.String(length=28), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_targets")),
    )
    op.create_table(
        "improvement_revisions",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("parent_id", sa.String(length=28), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_revisions")),
    )
    op.create_table(
        "improvement_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_key", sa.String(length=100), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("actor", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_events")),
        sa.UniqueConstraint("event_key", name=op.f("uq_improvement_events_event_key")),
    )
    op.create_table(
        "improvement_cases",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("split", sa.String(length=14), nullable=False),
        sa.Column("family", sa.String(length=500), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("input_enc", sa.Text(), nullable=False),
        sa.Column("contract_enc", sa.Text(), nullable=False),
        sa.Column("seal", sa.String(length=10), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_cases")),
    )
    op.create_table(
        "improvement_experiments",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("base_revision_id", sa.String(length=28), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("base_generation", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("failure", sa.Text(), nullable=False),
        sa.Column("region", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("choice", sa.String(length=28), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_experiments")),
    )
    op.create_table(
        "improvement_candidates",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("experiment_id", sa.String(length=28), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("angle", sa.String(length=40), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("authority", sa.String(length=8), nullable=False),
        sa.Column("authority_generation", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_candidates")),
    )
    op.create_table(
        "improvement_trials",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("experiment_id", sa.String(length=28), nullable=False),
        sa.Column("phase", sa.String(length=12), nullable=False),
        sa.Column("arm", sa.String(length=28), nullable=False),
        sa.Column("case_id", sa.String(length=28), nullable=False),
        sa.Column("repeat", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("view_hash", sa.String(length=64), nullable=False),
        sa.Column("output_enc", sa.Text(), nullable=False),
        sa.Column("output_hash", sa.String(length=64), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_trials")),
    )
    op.create_table(
        "improvement_reports",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("experiment_id", sa.String(length=28), nullable=False),
        sa.Column("candidate_id", sa.String(length=28), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_reports")),
    )
    for table in POINTER_TABLES:
        _pointer_table(table)
    op.create_table(
        "improvement_exposures",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pointer_id", sa.String(length=28), nullable=False),
        sa.Column("conversation_id", sa.String(length=32), nullable=False),
        sa.Column("arm", sa.String(length=4), nullable=False),
        sa.Column("verdict", sa.String(length=4), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_exposures")),
    )
    op.create_table(
        "improvement_auto_scopes",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("agent_slug", sa.String(length=80), nullable=False),
        sa.Column("allocation_pct", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_auto_scopes")),
    )
    op.create_table(
        "improvement_routing",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("target_id", sa.String(length=28), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("verdict", sa.String(length=14), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_routing")),
    )
    op.create_table(
        "improvement_procedures",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("agent_slug", sa.String(length=80), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("origin", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_procedures")),
    )
    op.create_table(
        "improvement_team_pins",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("task_id", sa.String(length=40), nullable=False),
        sa.Column("manifest_hash", sa.String(length=64), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_team_pins")),
    )
    op.create_table(
        "improvement_team_trials",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("baseline_pin_id", sa.String(length=28), nullable=False),
        sa.Column("candidate_pin_id", sa.String(length=28), nullable=False),
        sa.Column("change", sa.JSON(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_team_trials")),
    )
    op.create_table(
        "improvement_transfers",
        sa.Column("id", sa.String(length=28), nullable=False),
        sa.Column("procedure_id", sa.String(length=28), nullable=False),
        sa.Column("target_kind", sa.String(length=8), nullable=False),
        sa.Column("target_ref", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_transfers")),
    )
    op.create_table(
        "improvement_refinements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("family", sa.String(length=80), nullable=False),
        sa.Column("cycle", sa.String(length=80), nullable=False),
        sa.Column("changed", sa.Boolean(), nullable=False),
        sa.Column("evidence_ref", sa.String(length=80), nullable=False),
        sa.Column("owner_assigned", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_refinements")),
    )
    op.create_index(
        "ix_improvement_targets_ref",
        "improvement_targets",
        ["kind", "canonical_ref", "status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_improvement_revisions_target_id"),
        "improvement_revisions",
        ["target_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_improvement_events_created_at"), "improvement_events", ["created_at"], unique=False
    )
    op.create_index(
        "ix_improvement_cases_target", "improvement_cases", ["target_id", "split"], unique=False
    )
    op.create_index(
        op.f("ix_improvement_experiments_target_id"),
        "improvement_experiments",
        ["target_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_improvement_candidates_experiment_id"),
        "improvement_candidates",
        ["experiment_id"],
        unique=False,
    )
    op.create_index(
        "ix_improvement_trials_exp", "improvement_trials", ["experiment_id", "phase"], unique=False
    )
    op.create_index(
        op.f("ix_improvement_reports_experiment_id"),
        "improvement_reports",
        ["experiment_id"],
        unique=False,
    )
    for table in POINTER_TABLES:
        op.create_index(f"ix_{table}_state", table, ["state"], unique=False)
    op.create_index(
        "ix_improvement_exposures_ptr",
        "improvement_exposures",
        ["pointer_id", "conversation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_improvement_auto_scopes_target_id"),
        "improvement_auto_scopes",
        ["target_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_improvement_routing_target_id"), "improvement_routing", ["target_id"], unique=False
    )
    op.create_index(
        op.f("ix_improvement_procedures_agent_slug"),
        "improvement_procedures",
        ["agent_slug"],
        unique=False,
    )
    op.create_index(
        op.f("ix_improvement_team_pins_team_id"), "improvement_team_pins", ["team_id"], unique=False
    )
    op.create_index(
        op.f("ix_improvement_team_trials_team_id"),
        "improvement_team_trials",
        ["team_id"],
        unique=False,
    )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
