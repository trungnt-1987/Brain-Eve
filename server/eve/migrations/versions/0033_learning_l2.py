# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Self-learning level 2 (v0.0.3 Đợt 5, part 5G, like ma_nguon-mau).

* ``learning_settings`` gets the owner's advice on what to learn (H9) and the Curator switch
  with the time it last ran (H13).

Downgrade drops the columns.

Revision ID: 0033_learning_l2
Revises: 0032_team_acceptance
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033_learning_l2"
down_revision: str | None = "0032_team_acceptance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("learning_settings") as batch:
        batch.add_column(sa.Column("guidance", sa.Text(), nullable=True))
        batch.add_column(sa.Column("curator_on", sa.Boolean(), nullable=True))
        batch.add_column(sa.Column("curator_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("learning_settings") as batch:
        batch.drop_column("curator_at")
        batch.drop_column("curator_on")
        batch.drop_column("guidance")
