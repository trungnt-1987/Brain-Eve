# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""learning settings: per-Brain pause switch, idle minutes, confidence, per-run limit (M9 PR8b)

Revision ID: 0014_learning_settings
Revises: 0013_tasks
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_learning_settings"
down_revision: str | None = "0013_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A new table only: no existing row is touched, so an upgrade cannot lose data.
    op.create_table(
        "learning_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("idle_minutes", sa.Integer(), nullable=True),
        sa.Column("min_confidence", sa.Float(), nullable=True),
        sa.Column("max_per_run", sa.Integer(), nullable=True),
        sa.Column("digest_on", sa.String(length=10), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    # The choices go back to the EVE_LEARNING_* defaults.
    op.drop_table("learning_settings")
