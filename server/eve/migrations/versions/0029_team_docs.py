# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Documents, links and a working folder of a team (v0.0.3 Đợt 4, 4C; F4 of the Đợt 4 questions).

* ``team_docs``: what the owner attached to a team: a file or folder of the Brain, a file
  uploaded into the team's folder, or a link. The text a turn reads is kept with the row (a PDF,
  Word or Excel file is read once by the limited reader of project documents).
* ``teams.folder``: the Brain folder pinned as the team's working folder.

Downgrade drops both.

Revision ID: 0029_team_docs
Revises: 0028_team_queue
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029_team_docs"
down_revision: str | None = "0028_team_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "team_docs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("path", sa.String(length=600), nullable=False, server_default=""),
        sa.Column("url", sa.String(length=2000), nullable=False, server_default=""),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("truncated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("untrusted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("added_by", sa.String(length=90), nullable=False, server_default=""),
        sa.Column("added_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_team_docs_team", "team_docs", ["team_id", "id"])
    with op.batch_alter_table("teams") as batch:
        batch.add_column(sa.Column("folder", sa.String(length=600), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("teams") as batch:
        batch.drop_column("folder")
    op.drop_index("ix_team_docs_team", table_name="team_docs")
    op.drop_table("team_docs")
