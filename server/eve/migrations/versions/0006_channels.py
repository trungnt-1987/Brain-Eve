# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""channels: messaging channel switches, webhook path tokens and owner binding

Revision ID: 0006_channels
Revises: 0003_mcp
Create Date: 2026-11-18

Chain on this branch: 0001 -> 0002_chat -> 0004_jobs -> 0003_mcp -> 0006_channels. M6 is
developed in parallel; whoever merges later updates ``down_revision`` so the chain stays linear.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_channels"
down_revision: str | None = "0003_mcp"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "channel_states",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("path_token", sa.String(length=64), nullable=False),
        sa.Column("owner_ref", sa.String(length=128), nullable=True),
        sa.Column("owner_label", sa.String(length=100), nullable=True),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("pair_code_hash", sa.String(length=64), nullable=True),
        sa.Column("pair_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pair_attempts", sa.Integer(), nullable=False),
        sa.Column("received_count", sa.Integer(), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_states")),
    )


def downgrade() -> None:
    op.drop_table("channel_states")
