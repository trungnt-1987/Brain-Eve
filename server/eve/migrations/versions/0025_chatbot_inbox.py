# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Hộp thư of the Chatbot page (v0.0.3 Đợt 3, 3B): who answers each conversation, unread,
pins, tags, notes, drafts, "Bot im: lý do", "Không cần bot", friend requests, Bàn với Cộng sự.

``chatbot_chats.taken_over`` becomes ``mode`` ("human" where it was set).

Revision ID: 0025_chatbot_inbox
Revises: 0024_chatbots
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_chatbot_inbox"
down_revision: str | None = "0024_chatbots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("accept_friends", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    with op.batch_alter_table("chatbot_accounts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("no_bot", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    with op.batch_alter_table("chatbot_chats", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("mode", sa.String(length=8), server_default="ai", nullable=False)
        )
        batch_op.add_column(
            sa.Column("waiting", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(sa.Column("unread", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(
            sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(
            sa.Column("hidden", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(
            sa.Column("blocked", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(sa.Column("note_enc", sa.Text(), server_default="", nullable=False))
        batch_op.add_column(sa.Column("draft_enc", sa.Text(), server_default="", nullable=False))
        batch_op.add_column(sa.Column("last_at", _TS, nullable=True))
        batch_op.add_column(
            sa.Column("last_preview_enc", sa.Text(), server_default="", nullable=False)
        )
        batch_op.add_column(
            sa.Column("last_direction", sa.String(length=8), server_default="", nullable=False)
        )
        batch_op.add_column(
            sa.Column("message_count", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.create_index("ix_chatbot_chats_last_at", ["last_at"])
    op.execute("UPDATE chatbot_chats SET mode = 'human' WHERE taken_over")
    op.execute(
        "UPDATE chatbot_chats SET last_at = COALESCE(last_customer_at, last_bot_at, last_owner_at)"
    )
    # Rebuilt with AUTOINCREMENT: a deleted conversation's row id is never given to a new one,
    # so nothing keyed by it (tags, "Bàn với Cộng sự" notes) can reach another customer.
    with op.batch_alter_table(
        "chatbot_chats",
        schema=None,
        recreate="always",
        table_kwargs={"sqlite_autoincrement": True},
    ) as batch_op:
        batch_op.drop_column("taken_over")
    with op.batch_alter_table("chatbot_messages", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("skip_reason", sa.String(length=40), server_default="", nullable=False)
        )
        batch_op.add_column(
            sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    op.create_table(
        "chatbot_tags",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("color", sa.String(length=12), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "chatbot_chat_tags",
        sa.Column("chat_row_id", sa.Integer(), nullable=False),
        sa.Column("tag_id", sa.Integer(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("chat_row_id", "tag_id"),
    )
    with op.batch_alter_table("chatbot_chat_tags", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_chat_tags_tag_id", ["tag_id"])
    op.create_table(
        "chatbot_agent_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_row_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=8), nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_agent_notes", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_agent_notes_chat", ["chat_row_id", "id"])


def downgrade() -> None:
    op.drop_table("chatbot_agent_notes")
    op.drop_table("chatbot_chat_tags")
    op.drop_table("chatbot_tags")
    with op.batch_alter_table("chatbot_messages", schema=None) as batch_op:
        batch_op.drop_column("pinned")
        batch_op.drop_column("skip_reason")
    with op.batch_alter_table("chatbot_chats", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("taken_over", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    op.execute("UPDATE chatbot_chats SET taken_over = (mode = 'human')")
    with op.batch_alter_table("chatbot_chats", schema=None) as batch_op:
        batch_op.drop_index("ix_chatbot_chats_last_at")
        for column in (
            "message_count",
            "last_direction",
            "last_preview_enc",
            "last_at",
            "draft_enc",
            "note_enc",
            "blocked",
            "hidden",
            "pinned",
            "unread",
            "waiting",
            "mode",
        ):
            batch_op.drop_column(column)
    with op.batch_alter_table("chatbot_accounts", schema=None) as batch_op:
        batch_op.drop_column("no_bot")
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.drop_column("accept_friends")
