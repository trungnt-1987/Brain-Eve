# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The small picture of a conversation (v0.1.5).

Adds ``chatbot_avatars``: one row per Hội thoại conversation with the group photo or contact avatar
Eve fetched from Zalo (encrypted, served by Eve itself). Downgrade drops the table.

Revision ID: 0040_chatbot_avatars
Revises: 0039_wiki_direct
Create Date: 2026-12-14
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040_chatbot_avatars"
down_revision: str | None = "0039_wiki_direct"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chatbot_avatars",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_row_id", sa.Integer(), nullable=False),
        sa.Column("mime", sa.String(length=40), nullable=False),
        sa.Column("data_enc", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chat_row_id"),
    )


def downgrade() -> None:
    op.drop_table("chatbot_avatars")
