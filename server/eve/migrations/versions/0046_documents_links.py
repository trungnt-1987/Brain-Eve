# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Google Docs made by Eve and the links a chatbot may send (v0.1.35).

* ``google_docs_made``: one row per Google Doc the tool ``document_create`` made.
* ``chatbot_links``: the list "Tài liệu gửi cho khách" of one bot.
* ``chatbot_link_sends``: every link sent in a chat (the limits read it).
* ``chatbots.send_links``: the switch of the bot; off for every existing bot, so nothing changes
  until the owner turns it on.

Downgrade drops them all.

Revision ID: 0046_documents_links
Revises: 0045_status_indexes
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046_documents_links"
down_revision: str | None = "0045_status_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_docs_made",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("file_id", sa.String(length=120), nullable=False, unique=True),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("url", sa.String(length=400), nullable=False),
        sa.Column("account", sa.String(length=254), nullable=False),
        sa.Column("folder", sa.String(length=80), nullable=False, server_default="Eve"),
        sa.Column("shared", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "chatbot_links",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "bot_id",
            sa.String(length=16),
            sa.ForeignKey("chatbots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("when_text", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("url", sa.String(length=400), nullable=False),
        sa.Column("file_id", sa.String(length=120), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("bot_id", "file_id", name="uq_chatbot_link"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_chatbot_links_bot_id", "chatbot_links", ["bot_id"])
    op.create_table(
        "chatbot_link_sends",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("link_id", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sqlite_autoincrement=True,
    )
    op.create_index(
        "ix_chatbot_link_sends_chat",
        "chatbot_link_sends",
        ["bot_id", "account_id", "chat_id", "at"],
    )
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("send_links", sa.Boolean(), server_default=sa.false(), nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.drop_column("send_links")
    op.drop_index("ix_chatbot_link_sends_chat", table_name="chatbot_link_sends")
    op.drop_table("chatbot_link_sends")
    op.drop_index("ix_chatbot_links_bot_id", table_name="chatbot_links")
    op.drop_table("chatbot_links")
    op.drop_table("google_docs_made")
