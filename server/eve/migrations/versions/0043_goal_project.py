# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The project of a goal and of a check-back (v0.1.29, H5).

Adds the nullable columns ``goals.project_id`` and ``agent_checkbacks.project_id``: an
assistant's background work keeps the project of the chat it was given in, so it reads that
project only and reports in a chat of that project. NULL is work given outside every project.

A goal formed from one of the owner's messages ("Theo đuổi tin này") takes the project of that
message's chat. The other goals and the check-backs given before this version do not say where
they came from: they stay NULL, as they were. Downgrade drops both columns.

Revision ID: 0043_goal_project
Revises: 0042_conversation_meta
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043_goal_project"
down_revision: str | None = "0042_conversation_meta"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("goals", sa.Column("project_id", sa.String(length=32), nullable=True))
    op.add_column("agent_checkbacks", sa.Column("project_id", sa.String(length=32), nullable=True))
    op.execute(
        "UPDATE goals SET project_id = ("
        "SELECT c.project_id FROM chat_messages m "
        "JOIN conversations c ON c.id = m.conversation_id "
        "WHERE m.id = goals.source_message_id) "
        "WHERE source_message_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("agent_checkbacks", "project_id")
    op.drop_column("goals", "project_id")
