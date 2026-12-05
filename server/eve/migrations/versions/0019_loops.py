# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Việc định kỳ: loop state, loop runs and incidents (v0.0.3 C8)

* ``loop_state``: per loop (``loops/<slug>.md`` in the Brain) the last round, the failed
  streak, the automatic pause, rounds today and the "Toàn quyền" confirmation.
* ``loop_runs``: the log of rounds.
* ``incidents``: background work that failed and Eve Core's decision.
* ``scheduled_jobs.tool_mode`` / ``remember_last``: what a "Tự làm rồi báo" reminder may do
  and whether it gets its last report back.

Downgrade drops the three tables and the two columns; the loop notes stay in the Brain.

Revision ID: 0019_loops
Revises: 0018_agents
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_loops"
down_revision: str | None = "0018_agents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "loop_state",
        sa.Column("slug", sa.String(length=80), primary_key=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=16), nullable=True),
        sa.Column("last_summary", sa.String(length=600), nullable=False),
        sa.Column("last_verify", sa.String(length=8), nullable=True),
        sa.Column("last_verify_reason", sa.String(length=300), nullable=False),
        sa.Column("fail_streak", sa.Integer(), nullable=False),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_reason", sa.String(length=300), nullable=False),
        sa.Column("day", sa.String(length=10), nullable=False),
        sa.Column("runs_today", sa.Integer(), nullable=False),
        sa.Column("full_ok_hash", sa.String(length=80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "loop_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("verify", sa.String(length=8), nullable=True),
        sa.Column("verify_reason", sa.String(length=300), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column("refused", sa.String(length=500), nullable=False),
        sa.Column("paused", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_loop_runs_slug_started", "loop_runs", ["slug", "started_at"])
    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("ref", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column("cause", sa.String(length=16), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("by_model", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("retried", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_incidents_status", "incidents", ["status", "created_at"])

    with op.batch_alter_table("scheduled_jobs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("tool_mode", sa.String(length=8), nullable=False, server_default="readonly")
        )
        batch_op.add_column(
            sa.Column("remember_last", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("scheduled_jobs", schema=None) as batch_op:
        batch_op.drop_column("remember_last")
        batch_op.drop_column("tool_mode")
    op.drop_table("incidents")
    op.drop_table("loop_runs")
    op.drop_table("loop_state")
