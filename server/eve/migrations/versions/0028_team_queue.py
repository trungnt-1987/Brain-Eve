# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Team on the shared "Phê duyệt" queue and jobs given from a chat (v0.0.3 Đợt 4, 4B).

* ``team_approvals.queue_id``: the item of the shared approval queue (3A) that mirrors a team's
  approval card; the owner decides there, or on the team's own tab, once.
* ``team_jobs.origin``: where a job given from the main chat or a paired channel came from (the
  chat to report back to, the correlation id against giving it twice, what was already said).

Downgrade drops the two columns.

Revision ID: 0028_team_queue
Revises: 0027_chatbot_judge
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_team_queue"
down_revision: str | None = "0027_chatbot_judge"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("team_approvals") as batch:
        batch.add_column(sa.Column("queue_id", sa.String(length=32), nullable=True))
        batch.create_index("ix_team_approvals_queue", ["queue_id"])
    with op.batch_alter_table("team_jobs") as batch:
        batch.add_column(sa.Column("origin", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("team_jobs") as batch:
        batch.drop_column("origin")
    with op.batch_alter_table("team_approvals") as batch:
        batch.drop_index("ix_team_approvals_queue")
        batch.drop_column("queue_id")
