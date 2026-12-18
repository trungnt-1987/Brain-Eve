# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Facts a chat keeps about itself (v0.1.16 #14, QA W3).

Adds the nullable JSON column ``conversations.meta``. An assistant's chat stores there the tool
mode it was started with (``{"tool_mode": "full"}``), so an old chat keeps its own mode when the
assistant's default changes later. Existing rows stay NULL (they follow what the page sends, as
before). Downgrade drops the column.

Revision ID: 0042_conversation_meta
Revises: 0041_chatbot_member_avatars
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042_conversation_meta"
down_revision: str | None = "0041_chatbot_member_avatars"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plain ADD COLUMN, never batch mode: a rebuild of conversations would cascade (0011).
    op.add_column("conversations", sa.Column("meta", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "meta")
