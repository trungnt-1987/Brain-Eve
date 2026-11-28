# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""users.notify_prefs: where each kind of notice goes and how long old ones stay (M9 PR8)

The bell, Web Push and messaging-channel switches of every notice category, plus the days
after which read and archived inbox items are removed, as JSON checked by
``eve.core.notify``. Nullable and without a default, so existing rows read as "defaults"
and the downgrade only drops the column.

Revision ID: c0003_notify_prefs
Revises: c0002_ui_prefs
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0003_notify_prefs"
down_revision: str | None = "c0002_ui_prefs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("notify_prefs", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("notify_prefs")
