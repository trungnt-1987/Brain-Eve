# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chatbot page tables (v0.0.3 Đợt 3, 3A): bots, channel accounts, chats, messages, customers, log.

Downgrade drops the tables (and with them every stored customer conversation).

Revision ID: 0024_chatbots
Revises: 0023_approvals
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_chatbots"
down_revision: str | None = "0023_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "chatbots",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("icon", sa.String(length=40), nullable=False),
        sa.Column("agent_slug", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("audience", sa.String(length=8), nullable=False),
        sa.Column("reply_when", sa.String(length=8), nullable=False),
        sa.Column("level", sa.String(length=10), nullable=False),
        sa.Column("risk_ack_at", _TS, nullable=True),
        sa.Column("groups", sa.Text(), nullable=False),
        sa.Column("people", sa.Text(), nullable=False),
        sa.Column("blocked", sa.Text(), nullable=False),
        sa.Column("skip_labels", sa.Text(), nullable=False),
        sa.Column("hours", sa.Text(), nullable=False),
        sa.Column("yield_minutes", sa.Integer(), nullable=True),
        sa.Column("quiet_wait_s", sa.Integer(), nullable=False),
        sa.Column("group_typing", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("avatar_hint", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("customer_profile", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_table(
        "chatbot_accounts",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=60), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.Column("external_uid", sa.String(length=64), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=True),
        sa.Column("poll_offset", sa.Integer(), nullable=False),
        sa.Column("cursor", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(length=300), nullable=False),
        sa.Column("last_ok_at", _TS, nullable=True),
        sa.Column("created_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_accounts", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_accounts_bot_id", ["bot_id"])
    op.create_table(
        "chatbot_chats",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("chat_type", sa.String(length=8), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("pending", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("pending_count", sa.Integer(), nullable=False),
        sa.Column("ignored", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("last_customer_at", _TS, nullable=True),
        sa.Column("last_bot_at", _TS, nullable=True),
        sa.Column("last_owner_at", _TS, nullable=True),
        sa.Column("taken_over", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("profile_read_id", sa.Integer(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "account_id", "chat_id", name="uq_chatbot_chat"),
    )
    with op.batch_alter_table("chatbot_chats", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_chats_bot_id", ["bot_id"])
    op.create_table(
        "chatbot_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("sender_id", sa.String(length=128), nullable=False),
        sa.Column("sender_name", sa.String(length=100), nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("msg_id", sa.String(length=128), nullable=False),
        sa.Column("error", sa.String(length=300), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_messages", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_messages_chat", ["bot_id", "account_id", "chat_id", "at"])
    op.create_table(
        "chatbot_customers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("sender_id", sa.String(length=128), nullable=False),
        sa.Column("profile_enc", sa.Text(), nullable=False),
        sa.Column("avatar_checked", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "sender_id", name="uq_chatbot_customer"),
    )
    with op.batch_alter_table("chatbot_customers", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_customers_bot_id", ["bot_id"])
    op.create_table(
        "chatbot_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("resolved", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_events", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_events_bot_at", ["bot_id", "at"])


def downgrade() -> None:
    for table in (
        "chatbot_events",
        "chatbot_customers",
        "chatbot_messages",
        "chatbot_chats",
        "chatbot_accounts",
        "chatbots",
    ):
        op.drop_table(table)
