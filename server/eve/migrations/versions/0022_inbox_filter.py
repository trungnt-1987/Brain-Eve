# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Inbox items remember how the notification filter judged them (v0.0.3 Đợt 2, 2E bell round
2): their group, priority and kind, why they did not ring ("Đã lọc") and the owner's feedback
("Nên báo" / "Không cần báo").

All nullable: items stored before read their group from their kind and count as rung.
Downgrade drops the columns.

Revision ID: 0022_inbox_filter
Revises: 0021_goal_source
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_inbox_filter"
down_revision: str | None = "0021_goal_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("inbox_items", schema=None) as batch_op:
        batch_op.add_column(sa.Column("notice_group", sa.String(16), nullable=True))
        batch_op.add_column(sa.Column("priority", sa.String(10), nullable=True))
        batch_op.add_column(sa.Column("sig", sa.String(100), nullable=True))
        batch_op.add_column(sa.Column("filtered", sa.String(10), nullable=True))
        batch_op.add_column(sa.Column("feedback", sa.String(12), nullable=True))
        batch_op.create_index("ix_inbox_items_filtered", ["filtered"])


def downgrade() -> None:
    with op.batch_alter_table("inbox_items", schema=None) as batch_op:
        batch_op.drop_index("ix_inbox_items_filtered")
        batch_op.drop_column("feedback")
        batch_op.drop_column("filtered")
        batch_op.drop_column("sig")
        batch_op.drop_column("priority")
        batch_op.drop_column("notice_group")
