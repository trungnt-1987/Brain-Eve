# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""tasks page: card checklist, links, reminders, Eve hand-off; job run history (M9 PR6)

Revision ID: 0013_tasks
Revises: 0012_split_core
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0013_tasks"
down_revision: str | None = "0012_split_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Plain ALTER TABLE ADD COLUMN with constant defaults, never batch mode: a rebuild drops the
# old table, and with foreign keys on that would empty the rows pointing at it (0011).
_CARD_COLUMNS: tuple[sa.Column[Any], ...] = (
    sa.Column("subtasks", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    sa.Column("due_all_day", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("remind_minutes", sa.Integer(), nullable=True),
    sa.Column("assignee", sa.String(length=8), nullable=False, server_default="me"),
    sa.Column("eve_state", sa.String(length=12), nullable=True),
)
_JOB_COLUMNS: tuple[sa.Column[Any], ...] = (
    sa.Column("card_id", sa.String(length=32), nullable=True),
    sa.Column("skip_until", sa.DateTime(timezone=True), nullable=True),
)


def upgrade() -> None:
    for column in _CARD_COLUMNS:
        op.add_column("kanban_cards", column)
    for column in _JOB_COLUMNS:
        op.add_column("scheduled_jobs", column)
    op.create_index("ix_scheduled_jobs_card_id", "scheduled_jobs", ["card_id"])
    op.create_table(
        "card_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "card_id",
            sa.String(length=32),
            sa.ForeignKey("kanban_cards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("target", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("card_id", "kind", "target", name="uq_card_links_target"),
    )
    op.create_index("ix_card_links_card_id", "card_links", ["card_id"])
    op.create_index("ix_card_links_kind_target", "card_links", ["kind", "target"])
    op.create_table(
        "job_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "job_id",
            sa.String(length=32),
            sa.ForeignKey("scheduled_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("card_id", sa.String(length=32), nullable=True),
        sa.Column("trigger", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("output", sa.Text(), nullable=False),
    )
    op.create_index("ix_job_runs_job_started", "job_runs", ["job_id", "started_at"])
    op.create_index("ix_job_runs_status_started", "job_runs", ["status", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_job_runs_status_started", table_name="job_runs")
    op.drop_index("ix_job_runs_job_started", table_name="job_runs")
    op.drop_table("job_runs")
    op.drop_index("ix_card_links_kind_target", table_name="card_links")
    op.drop_index("ix_card_links_card_id", table_name="card_links")
    op.drop_table("card_links")
    op.drop_index("ix_scheduled_jobs_card_id", table_name="scheduled_jobs")
    # ALTER TABLE DROP COLUMN (SQLite 3.35 and later): again no rebuild of the table.
    for column in reversed(_JOB_COLUMNS):
        op.drop_column("scheduled_jobs", column.name)
    for column in reversed(_CARD_COLUMNS):
        op.drop_column("kanban_cards", column.name)
