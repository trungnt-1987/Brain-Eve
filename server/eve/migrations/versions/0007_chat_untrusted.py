# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""chat: remember that a conversation has seen untrusted content (SR-01, M8)

Revision ID: 0007_chat_untrusted
Revises: 0006_channels
Create Date: 2026-11-19

Chain: 0001 -> 0002_chat -> 0004_jobs -> 0003_mcp -> 0005_learning -> 0006_channels
-> 0007_chat_untrusted.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_chat_untrusted"
down_revision: str | None = "0006_channels"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(
            sa.Column("untrusted", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("untrusted")
