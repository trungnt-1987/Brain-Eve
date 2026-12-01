# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""models_settings: the Models page (EVE-100)

One JSON row per document (``routing``: order of use, each card's model and Effort, the
accounts without their values, addresses, background model). Shared by every Brain. Key and
token values stay in ``secrets``.

Revision ID: c0005_models_settings
Revises: c0004_models_names
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0005_models_settings"
down_revision: str | None = "c0004_models_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "models_settings",
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_models_settings")),
    )


def downgrade() -> None:
    op.drop_table("models_settings")
