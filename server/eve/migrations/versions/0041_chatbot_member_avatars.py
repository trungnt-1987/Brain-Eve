# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The small picture of each member who writes in a group chat (v0.1.8).

Adds ``chatbot_member_avatars``: one row per (channel account, member) with the avatar Eve fetched
from Zalo (encrypted, served by Eve itself). Downgrade drops the table.

Revision ID: 0041_chatbot_member_avatars
Revises: 0040_chatbot_avatars
Create Date: 2026-12-15
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041_chatbot_member_avatars"
down_revision: str | None = "0040_chatbot_avatars"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chatbot_member_avatars",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("member_id", sa.String(length=128), nullable=False),
        sa.Column("mime", sa.String(length=40), nullable=False),
        sa.Column("data_enc", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "member_id", name="uq_chatbot_member_avatar"),
    )


def downgrade() -> None:
    op.drop_table("chatbot_member_avatars")
