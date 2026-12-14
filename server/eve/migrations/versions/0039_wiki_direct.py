# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The "write straight into the wiki" switch of Tự học (v0.1.2).

Adds ``learning_settings.wiki_direct``: empty (off) for every Brain. Downgrade drops it.

Also puts a project saved as "full" back to the default: up to here that meant "ask each time",
from v0.1.2 it means "never ask", which is picked per chat only (not undone by a downgrade).

Revision ID: 0039_wiki_direct
Revises: 0038_channel_agent
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039_wiki_direct"
down_revision: str | None = "0038_channel_agent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("learning_settings", schema=None) as batch_op:
        batch_op.add_column(sa.Column("wiki_direct", sa.Boolean(), nullable=True))
    op.execute("UPDATE projects SET tool_mode = NULL WHERE tool_mode = 'full'")


def downgrade() -> None:
    with op.batch_alter_table("learning_settings", schema=None) as batch_op:
        batch_op.drop_column("wiki_direct")
