# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Acceptance of a team job (v0.0.3 Đợt 4, 4E; F1 and S1-S3 of the Đợt 4 questions, like
ma_nguon-mau's team acceptance).

* ``team_acceptance``: the owner's criteria of a job, its fix rounds and where the check stands.
* ``team_acceptance_checks``: every criterion of every check round, with its evidence.
* ``team_acceptance_decisions``: the owner's decisions on an acceptance card, by key.
* ``team_quality_policy`` (+ ``_history``) and ``team_quality_templates``: a team's quality
  policy and its versioned default acceptance template (owner table 7 E4, like the sample).
* ``team_turns`` gets the Model usage of each turn (requests, tokens) for the usage view.

Downgrade drops the tables and the columns.

Revision ID: 0032_team_acceptance
Revises: 0031_learning_modes
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_team_acceptance"
down_revision: str | None = "0031_learning_modes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _s(name: str, length: int, default: str = "") -> sa.Column[str]:
    return sa.Column(name, sa.String(length=length), nullable=False, server_default=default)


def upgrade() -> None:
    op.create_table(
        "team_acceptance",
        sa.Column("job_id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False),
        sa.Column("fix_rounds", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("rounds_used", sa.Integer(), nullable=False, server_default="0"),
        _s("status", 12, "pending"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result_message_id", sa.Integer(), nullable=True),
        sa.Column("card_message_id", sa.Integer(), nullable=True),
        sa.Column("manifest", sa.JSON(), nullable=False),
        _s("confirmed_by", 40),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("confirmed_hashes", sa.JSON(), nullable=False),
        _s("set_by", 40),
        sa.Column("set_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        _s("origin", 12, "owner"),
        sa.Column("template_version", sa.Integer(), nullable=True),
        sa.Column("contract_version", sa.Integer(), nullable=False, server_default="1"),
        _s("contract_hash", 64),
        sa.Column("expected_outputs", sa.JSON(), nullable=False),
        sa.Column("source_refs", sa.JSON(), nullable=False),
    )
    op.create_index("ix_team_acceptance_team", "team_acceptance", ["team_id", "status"])
    op.create_table(
        "team_acceptance_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("idx", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_team_acceptance_checks", "team_acceptance_checks", ["job_id", "round", "idx"]
    )
    op.create_table(
        "team_acceptance_decisions",
        sa.Column("job_id", sa.Integer(), primary_key=True),
        sa.Column("decision_key", sa.String(length=64), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "team_quality_policy",
        sa.Column("team_id", sa.String(length=32), primary_key=True),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "team_quality_policy_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False, index=True),
        sa.Column("body", sa.JSON(), nullable=False),
        _s("actor", 90),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "team_quality_templates",
        sa.Column("team_id", sa.String(length=32), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("body", sa.JSON(), nullable=False),
        _s("actor", 90),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    with op.batch_alter_table("team_turns") as batch:
        batch.add_column(
            sa.Column("requests", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(
            sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(
            sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(
            sa.Column("estimated", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("team_turns") as batch:
        batch.drop_column("estimated")
        batch.drop_column("tokens_out")
        batch.drop_column("tokens_in")
        batch.drop_column("requests")
    op.drop_table("team_quality_templates")
    op.drop_table("team_quality_policy_history")
    op.drop_table("team_quality_policy")
    op.drop_table("team_acceptance_decisions")
    op.drop_index("ix_team_acceptance_checks", table_name="team_acceptance_checks")
    op.drop_table("team_acceptance_checks")
    op.drop_index("ix_team_acceptance_team", table_name="team_acceptance")
    op.drop_table("team_acceptance")
