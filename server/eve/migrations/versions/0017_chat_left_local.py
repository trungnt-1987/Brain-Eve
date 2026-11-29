# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A chat remembers the local card it left after that card failed (EVE-100, table (a) B2)

* ``conversations.left_local``: the local card (Ollama) the chat moved to the cloud from,
  after an answer failed there and the owner picked another Model. Eve offers the way back
  once that card answers again; going back clears it. NULL for every existing chat.

Downgrade drops the column; nothing else depends on it.

Revision ID: 0017_chat_left_local
Revises: 0016_models_routing
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_chat_left_local"
down_revision: str | None = "0016_models_routing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("left_local", sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("left_local")
