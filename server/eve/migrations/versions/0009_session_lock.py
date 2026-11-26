# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""auth: server-side session lock and a quick-unlock PIN (M9 PR2)

Revision ID: 0009_session_lock
Revises: 0008_projects
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_session_lock"
down_revision: str | None = "0008_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("pin_hash", sa.Text(), nullable=True))
        batch.add_column(sa.Column("pin_failed", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("lock_minutes", sa.Integer(), nullable=True))
    with op.batch_alter_table("auth_sessions") as batch:
        batch.add_column(sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("authenticated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("pin_failed", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("auth_sessions") as batch:
        batch.drop_column("pin_failed")
        batch.drop_column("authenticated_at")
        batch.drop_column("locked_at")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("lock_minutes")
        batch.drop_column("pin_failed")
        batch.drop_column("pin_hash")
