# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cộng hưởng as in ma_nguon-mau: goal frame, guards, product receipts, the owner's
confirmations, a reviewer assistant, the method lane and Auto's opportunities (v0.0.3 2C K7)

* ``goals``: frame, owner's words, guards, block reason, maintain health, accepted product,
  maker/reviewer pair, method lane counters.
* ``goal_revisions``: frame, criteria and owner's words of each revision.
* ``goal_submissions``: each product version with its sha256 (background, chat, republish).
* ``goal_confirmations``: the owner's "Đạt" / "Cần chỉnh" on a criterion he checks himself.
* ``goal_reviews``: the reviewer assistant's conclusions.
* ``method_trials``: trials of another way of working when a goal is stuck.
* ``review_pairs``: which assistant reviews another's goals.
* ``pulse_opportunities``: things waiting that an Auto wake raises once.

Downgrade drops the tables and the columns.

Revision ID: 0020_goal_frames
Revises: 0019_loops
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_goal_frames"
down_revision: str | None = "0019_loops"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _goal_columns() -> tuple[sa.Column[object], ...]:
    return (
        sa.Column("frame", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("intent", sa.Text(), nullable=False, server_default=""),
        sa.Column("guards", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("guard_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("guard_state", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("block_reason", sa.String(length=24), nullable=False, server_default=""),
        sa.Column("health", sa.String(length=10), nullable=False, server_default=""),
        sa.Column("accepted_sha", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("reviewer", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("team", sa.String(length=10), nullable=False, server_default=""),
        sa.Column("maker_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reviewer_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_rounds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_errors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("review_sha", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("review_verdict", sa.String(length=14), nullable=False, server_default=""),
        sa.Column("review_fixes", sa.Text(), nullable=False, server_default=""),
        sa.Column("method", sa.String(length=24), nullable=False, server_default="work.v1"),
        sa.Column("method_revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("explore_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("held_calls", sa.Integer(), nullable=False, server_default="0"),
    )


def upgrade() -> None:
    with op.batch_alter_table("goals", schema=None) as batch_op:
        for column in _goal_columns():
            batch_op.add_column(column)
    op.create_table(
        "goal_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("frame", sa.JSON(), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False),
        sa.Column("intent", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("goal_id", "revision", name="uq_goal_revisions"),
    )
    op.create_index("ix_goal_revisions_goal_id", "goal_revisions", ["goal_id"])
    op.create_table(
        "goal_submissions",
        sa.Column("id", sa.String(length=24), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=80), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("idem_key", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("goal_id", "idem_key", name="uq_goal_submissions_idem"),
    )
    op.create_index("ix_goal_submissions_goal_id", "goal_submissions", ["goal_id"])
    op.create_table(
        "goal_confirmations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("criterion", sa.String(length=8), nullable=False),
        sa.Column("artifact_sha", sa.String(length=80), nullable=False),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("comment", sa.String(length=600), nullable=False),
        sa.Column("actor", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("goal_id", "revision", "criterion", name="uq_goal_confirmations"),
    )
    op.create_index("ix_goal_confirmations_goal_id", "goal_confirmations", ["goal_id"])
    op.create_table(
        "goal_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("reviewer", sa.String(length=80), nullable=False),
        sa.Column("artifact_sha", sa.String(length=80), nullable=False),
        sa.Column("verdict", sa.String(length=14), nullable=False),
        sa.Column("reason_code", sa.String(length=24), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_goal_reviews_goal_id", "goal_reviews", ["goal_id"])
    op.create_table(
        "method_trials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("from_method", sa.String(length=24), nullable=False),
        sa.Column("to_method", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_method_trials_goal_id", "method_trials", ["goal_id"])
    op.create_index("ix_method_trials_agent", "method_trials", ["agent"])
    op.create_table(
        "review_pairs",
        sa.Column("maker", sa.String(length=80), primary_key=True),
        sa.Column("reviewer", sa.String(length=80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "pulse_opportunities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("source_ref", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("agent", "source_ref", "version", name="uq_pulse_opportunities"),
    )
    op.create_index("ix_pulse_opportunities_agent", "pulse_opportunities", ["agent"])


def downgrade() -> None:
    for table in (
        "pulse_opportunities",
        "review_pairs",
        "method_trials",
        "goal_reviews",
        "goal_confirmations",
        "goal_submissions",
        "goal_revisions",
    ):
        op.drop_table(table)
    with op.batch_alter_table("goals", schema=None) as batch_op:
        for column in reversed(_goal_columns()):
            batch_op.drop_column(column.name)
