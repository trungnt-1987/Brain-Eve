# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A Cộng sự may answer the owner on a channel (v0.1.1).

Adds ``channel_states.agent_slug``: empty for every existing channel, so Eve keeps answering
as before until the owner picks an assistant. Downgrade drops it.

Revision ID: 0038_channel_agent
Revises: 0037_chatbot_guide
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038_channel_agent"
down_revision: str | None = "0037_chatbot_guide"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("channel_states", schema=None) as batch_op:
        batch_op.add_column(sa.Column("agent_slug", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("channel_states", schema=None) as batch_op:
        batch_op.drop_column("agent_slug")
