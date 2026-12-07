# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Acceptance of a team job (v0.0.3 Đợt 4, 4E; F1 and S1-S3 of the Đợt 4 questions, like
ma_nguon-mau's team acceptance).

* ``team_acceptance``: the owner's criteria of a job, its fix rounds and where the check stands.
* ``team_acceptance_checks``: every criterion of every check round, with its evidence.
* ``team_acceptance_decisions``: the owner's decisions on an acceptance card, by key.

Downgrade drops all three.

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


def downgrade() -> None:
    op.drop_table("team_acceptance_decisions")
    op.drop_index("ix_team_acceptance_checks", table_name="team_acceptance_checks")
    op.drop_table("team_acceptance_checks")
    op.drop_index("ix_team_acceptance_team", table_name="team_acceptance")
    op.drop_table("team_acceptance")
