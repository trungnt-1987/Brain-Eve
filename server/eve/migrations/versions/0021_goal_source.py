# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A goal remembers the owner's chat message it was formed from ("Theo đuổi tin này",
bảng 2C B5): one goal per message.

Downgrade drops the column.

Revision ID: 0021_goal_source
Revises: 0020_goal_frames
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_goal_source"
down_revision: str | None = "0020_goal_frames"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("goals", schema=None) as batch_op:
        batch_op.add_column(sa.Column("source_message_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_goals_source_message_id", ["source_message_id"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("goals", schema=None) as batch_op:
        batch_op.drop_index("ix_goals_source_message_id")
        batch_op.drop_column("source_message_id")
