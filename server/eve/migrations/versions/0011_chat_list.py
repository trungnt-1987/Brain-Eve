# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""chat list: pinned, archived and unread conversations (M9 PR4)

Revision ID: 0011_chat_list
Revises: 0010_ui_layout
Create Date: 2026-11-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_chat_list"
down_revision: str | None = "0010_ui_layout"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ("pinned", "archived", "unread")


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        for name in _COLUMNS:
            batch.add_column(
                sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false())
            )


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        for name in reversed(_COLUMNS):
            batch.drop_column(name)
