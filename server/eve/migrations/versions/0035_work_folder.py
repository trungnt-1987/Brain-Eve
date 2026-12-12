# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Working folder of a chat and the undo of Eve's changes in it (v0.1.0).

Adds ``chat_repos`` (repository snapshots a chat may read), ``work_folders`` (the folder a chat is pinned to) and ``work_changes`` (each file Eve
created, changed or deleted there, with the encrypted text it replaced). Both follow their
chat when it is deleted. Downgrade drops them; no file in a user's folder is touched.

Revision ID: 0035_work_folder
Revises: 0034_improvement
Create Date: 2026-12-11
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035_work_folder"
down_revision: str | None = "0034_improvement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "work_folders",
        sa.Column(
            "conversation_id",
            sa.String(32),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("path", sa.String(1000), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "work_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(32),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rel_path", sa.String(500), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("before", sa.Text(), nullable=True),
        sa.Column("before_sha", sa.String(64), nullable=True),
        sa.Column("after_sha", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("undone_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_work_changes_chat", "work_changes", ["conversation_id", "id"])
    op.create_table(
        "chat_repos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(32),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.String(12), nullable=False),
        sa.Column("repo", sa.String(140), nullable=False),
        sa.Column("ref", sa.String(100), nullable=False),
        sa.Column("private", sa.Boolean(), nullable=False),
        sa.Column("files", sa.Integer(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_chat_repos_chat", "chat_repos", ["conversation_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_chat_repos_chat", table_name="chat_repos")
    op.drop_table("chat_repos")
    op.drop_index("ix_work_changes_chat", table_name="work_changes")
    op.drop_table("work_changes")
    op.drop_table("work_folders")
