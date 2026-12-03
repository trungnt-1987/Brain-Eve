# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""users.display_name and users.avatar: the name and picture shown for the account (M12 D2-31)

Both nullable and without a default, so existing rows keep showing the sign-in name and the
letter avatar, and the downgrade only drops the columns (the picture files stay in
``<data_dir>/avatars`` and can be deleted by hand).

Revision ID: c0006_profile
Revises: c0005_models_settings
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0006_profile"
down_revision: str | None = "c0005_models_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("display_name", sa.String(64), nullable=True))
        batch.add_column(sa.Column("avatar", sa.String(40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("avatar")
        batch.drop_column("display_name")
