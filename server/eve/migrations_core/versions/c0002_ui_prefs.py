# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""users.ui_prefs: display choices shared by every device (M9.2)

Language, date format, 12/24-hour clock, time zone and colour palette, as JSON checked by
``eve.auth.display``. Nullable and without a default, so existing rows read as "defaults"
and the downgrade only drops the column.

Revision ID: c0002_ui_prefs
Revises: c0001_core
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0002_ui_prefs"
down_revision: str | None = "c0001_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("ui_prefs", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("ui_prefs")
