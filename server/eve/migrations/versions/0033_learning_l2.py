# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Self-learning level 2 (v0.0.3 Đợt 5, part 5G, like ma_nguon-mau).

* ``learning_settings`` gets the owner's advice on what to learn (H9) and the Curator switch
  with the time it last ran (H13).
* ``team_peer_feedback``: notes one assistant leaves on a teammate's message, shown once in
  the receiver's next turn in that team (H6).

Downgrade drops the table and the columns.

Revision ID: 0033_learning_l2
Revises: 0032_team_acceptance
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_learning_l2"
down_revision: str | None = "0032_team_acceptance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _s(name: str, length: int, default: str = "") -> sa.Column[str]:
    return sa.Column(name, sa.String(length=length), nullable=False, server_default=default)


def upgrade() -> None:
    op.create_table(
        "team_peer_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("receiver", sa.String(length=80), nullable=False),
        sa.Column("author", sa.String(length=80), nullable=False),
        _s("author_role", 10, "teammate"),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("job_rev", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("untrusted", sa.Boolean(), nullable=False, server_default=sa.false()),
        _s("status", 10, "active"),
        _s("evidence_reason", 40),
        sa.Column("nonce", sa.String(length=80), nullable=False),
        _s("turn_ref", 40),
        _s("delivered_turn", 40),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_team_peer_feedback_rx",
        "team_peer_feedback",
        ["team_id", "receiver", "status", "id"],
    )
    op.create_index("uq_team_peer_feedback_nonce", "team_peer_feedback", ["nonce"], unique=True)
    with op.batch_alter_table("learning_settings") as batch:
        batch.add_column(sa.Column("guidance", sa.Text(), nullable=True))
        batch.add_column(sa.Column("curator_on", sa.Boolean(), nullable=True))
        batch.add_column(sa.Column("curator_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("learning_settings") as batch:
        batch.drop_column("curator_at")
        batch.drop_column("curator_on")
        batch.drop_column("guidance")
    op.drop_index("uq_team_peer_feedback_nonce", table_name="team_peer_feedback")
    op.drop_index("ix_team_peer_feedback_rx", table_name="team_peer_feedback")
    op.drop_table("team_peer_feedback")
