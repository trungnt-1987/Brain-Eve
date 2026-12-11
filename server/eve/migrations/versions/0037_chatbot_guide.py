# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A bot may read Eve's user guide (v0.1.0).

Adds ``chatbots.use_guide``: off for every existing bot, so nothing changes until the owner
switches it on for the one bot that supports Eve's own customers. Downgrade drops it.

Revision ID: 0037_chatbot_guide
Revises: 0036_usage_events
Create Date: 2026-12-11
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037_chatbot_guide"
down_revision: str | None = "0036_usage_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("use_guide", sa.Boolean(), server_default=sa.false(), nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.drop_column("use_guide")
