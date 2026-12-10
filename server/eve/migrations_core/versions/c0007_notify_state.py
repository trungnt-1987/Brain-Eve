# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""users.notify_state: the notification filter of the account (v0.0.3 Đợt 2, 2E): each group's
mode, per-kind rules, recent changes with "Hoàn tác", feedback, the phone's daily count and the
digest queue, as JSON checked by ``eve.core.notify_policy`` on the way in.

Nullable without a default: an account without it uses the defaults. Downgrade drops it.

Revision ID: c0007_notify_state
Revises: c0006_profile
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0007_notify_state"
down_revision: str | None = "c0006_profile"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("notify_state", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("notify_state")
