# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Bộ phán xử nhóm of the Chatbot page (v0.0.3 Đợt 3, 3C): decisions, learned cases, watches,
role profiles, per-chat thresholds, lessons, knobs, changes (to undo), self-review times, open
questions and learning limits; a bot's other names and "chủ bot" ids.

Revision ID: 0026_chatbot_judge
Revises: 0025_chatbot_inbox
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_chatbot_judge"
down_revision: str | None = "0025_chatbot_inbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("judge_aliases", sa.Text(), server_default="[]", nullable=False)
        )
        batch_op.add_column(
            sa.Column("judge_trainers", sa.Text(), server_default="[]", nullable=False)
        )
    op.create_table(
        "chatbot_judge_decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("msg_id", sa.String(length=128), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("sender_enc", sa.Text(), nullable=False),
        sa.Column("sender_id", sa.String(length=128), nullable=False),
        sa.Column("sender_role", sa.String(length=8), nullable=False),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("signals", sa.Text(), nullable=False),
        sa.Column("candidate", sa.Boolean(), nullable=False),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("reason_enc", sa.Text(), nullable=False),
        sa.Column("code", sa.String(length=24), nullable=False),
        sa.Column("label", sa.String(length=10), nullable=True),
        sa.Column("label_weight", sa.Float(), nullable=False),
        sa.Column("label_at", _TS, nullable=True),
        sa.Column("reaction", sa.String(length=8), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("chatbot_judge_decisions", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_judge_decisions_bot_id", ["bot_id"])
        batch_op.create_index("ix_chatbot_judge_decisions_at", ["at"])
        batch_op.create_index("ix_judge_decision_chat", ["bot_id", "account_id", "chat_id", "at"])
    op.create_table(
        "chatbot_judge_cases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("sender_id", sa.String(length=128), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("features", sa.Text(), nullable=False),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("reason_enc", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_judge_cases", schema=None) as batch_op:
        batch_op.create_index("ix_judge_case_bot", ["bot_id", "at"])
        batch_op.create_index("ix_chatbot_judge_cases_decision_id", ["decision_id"])
        batch_op.create_index("ix_judge_case_sender", ["account_id", "sender_id"])
    op.create_table(
        "chatbot_judge_watches",
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("expires_at", _TS, nullable=False),
        sa.Column("left", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("decision_id"),
    )
    op.create_table(
        "chatbot_judge_profiles",
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("agent_hash", sa.String(length=16), nullable=False),
        sa.Column("by_owner", sa.Boolean(), nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("bot_id"),
    )
    op.create_table(
        "chatbot_judge_offsets",
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("offset", sa.Float(), nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("bot_id", "account_id", "chat_id"),
    )
    op.create_table(
        "chatbot_judge_lessons",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("text_enc", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=12), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_judge_lessons", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_judge_lessons_bot_id", ["bot_id"])
    op.create_table(
        "chatbot_judge_tuning",
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("key", sa.String(length=24), nullable=False),
        sa.Column("value", sa.String(length=16), nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("bot_id", "key"),
    )
    op.create_table(
        "chatbot_judge_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.Column("actor", sa.String(length=8), nullable=False),
        sa.Column("review_id", sa.String(length=16), nullable=False),
        sa.Column("op", sa.String(length=24), nullable=False),
        sa.Column("target", sa.String(length=200), nullable=False),
        sa.Column("before_enc", sa.Text(), nullable=False),
        sa.Column("after_enc", sa.Text(), nullable=False),
        sa.Column("reason_enc", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("status_at", _TS, nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("chatbot_judge_changes", schema=None) as batch_op:
        batch_op.create_index("ix_chatbot_judge_changes_bot_id", ["bot_id"])
    op.create_table(
        "chatbot_judge_reviews",
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("last_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("bot_id"),
    )
    op.create_table(
        "chatbot_judge_questions",
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.String(length=128), nullable=False),
        sa.Column("addressee", sa.String(length=128), nullable=False),
        sa.Column("asked_at", _TS, nullable=False),
        sa.Column("asked_by", sa.String(length=8), nullable=False),
        sa.Column("answer_key", sa.String(length=160), nullable=False),
        sa.PrimaryKeyConstraint("bot_id", "account_id", "chat_id", "addressee"),
    )
    op.create_table(
        "chatbot_judge_counts",
        sa.Column("bot_id", sa.String(length=16), nullable=False),
        sa.Column("key", sa.String(length=160), nullable=False),
        sa.Column("bucket", sa.String(length=16), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("bot_id", "key", "bucket"),
    )


def downgrade() -> None:
    for table in (
        "chatbot_judge_counts",
        "chatbot_judge_questions",
        "chatbot_judge_reviews",
        "chatbot_judge_changes",
        "chatbot_judge_tuning",
        "chatbot_judge_lessons",
        "chatbot_judge_offsets",
        "chatbot_judge_profiles",
        "chatbot_judge_watches",
        "chatbot_judge_cases",
        "chatbot_judge_decisions",
    ):
        op.drop_table(table)
    with op.batch_alter_table("chatbots", schema=None) as batch_op:
        batch_op.drop_column("judge_trainers")
        batch_op.drop_column("judge_aliases")
