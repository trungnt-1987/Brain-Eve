# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Indexes for what Eve looks up all the time, and the Model of a Team turn (v0.1.34).

* ``ix_team_turns_status`` and ``ix_team_jobs_status``: the Team loop asks every few seconds
  which turns and jobs wait, and both tables only grow (DEV3-06).
* ``ix_chatbot_messages_msg``: every message of a customer chat is looked up by the id its
  channel gave it (DEV2-01).
* ``team_turns.provider`` and ``team_turns.model``: the Model that answered, for "Mức dùng" by
  Model (QA3-12). Turns from before this version stay NULL ("Không rõ").

Downgrade drops them all.

Revision ID: 0045_status_indexes
Revises: 0044_meetings
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045_status_indexes"
down_revision: str | None = "0044_meetings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_team_turns_status", "team_turns", ["status", "job_id"])
    op.create_index("ix_team_jobs_status", "team_jobs", ["status", "blocked"])
    op.create_index("ix_chatbot_messages_msg", "chatbot_messages", ["account_id", "msg_id"])
    op.add_column("team_turns", sa.Column("provider", sa.String(length=32), nullable=True))
    op.add_column("team_turns", sa.Column("model", sa.String(length=128), nullable=True))


def downgrade() -> None:
    op.drop_column("team_turns", "model")
    op.drop_column("team_turns", "provider")
    op.drop_index("ix_chatbot_messages_msg", table_name="chatbot_messages")
    op.drop_index("ix_team_jobs_status", table_name="team_jobs")
    op.drop_index("ix_team_turns_status", table_name="team_turns")
