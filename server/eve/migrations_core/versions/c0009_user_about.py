# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""users.about_enc: the user profile every Brain reads (v0.0.3 Đợt 5, H16)

How the person wants to be addressed, their language, layout and level of detail, at most
4,000 characters, as in ma_nguon-mau's shared profile but per account (Eve has many users).
Encrypted with the master key like the TOTP secret (listed in ``CORE_ENCRYPTED``).

Revision ID: c0009_user_about
Revises: c0008_two_factor
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0009_user_about"
down_revision: str | None = "c0008_two_factor"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("about_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("about_enc")
