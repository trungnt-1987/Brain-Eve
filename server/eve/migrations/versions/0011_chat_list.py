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
# The first build of this migration rebuilt the table through this copy and could stop half
# way (``database table is locked``), leaving the copy behind with the real table untouched.
_LEFTOVER = "_alembic_tmp_conversations"


def _drop_leftover_copy() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if _LEFTOVER not in tables:
        return
    if "conversations" not in tables:
        raise RuntimeError(
            f"{_LEFTOVER} exists but conversations does not: restore the backup taken before "
            "the update (docs/ops/van-hanh.md section 5)"
        )
    op.drop_table(_LEFTOVER)


def upgrade() -> None:
    _drop_leftover_copy()
    # Plain ALTER TABLE ADD COLUMN, not batch mode: a constant default needs no table rebuild,
    # and a rebuild drops the old table, which with foreign keys on empties chat_messages.
    for name in _COLUMNS:
        op.add_column(
            "conversations",
            sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    # ALTER TABLE DROP COLUMN (SQLite 3.35 and later): again no rebuild of the table.
    for name in reversed(_COLUMNS):
        op.drop_column("conversations", name)
