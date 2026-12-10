# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cộng sự: assistants' chats, lessons, list state and workflow runs (v0.0.3 A1)

* ``conversations.persona``: the assistant, workflow or Eve Core a chat belongs to; NULL for
  every existing chat, which stays on the main list.
* ``agent_lessons`` / ``agent_lesson_events``: scoped lessons with their history.
* ``persona_state``: pinned and muted assistants, Eve Core's Model.
* ``workflow_runs``: the run history of workflows.

Downgrade drops the new tables and the column.

Revision ID: 0018_agents
Revises: 0017_chat_left_local
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_agents"
down_revision: str | None = "0017_chat_left_local"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plain ADD COLUMN, never batch mode: a rebuild of conversations would cascade (0011).
    op.add_column("conversations", sa.Column("persona", sa.String(length=80), nullable=True))
    op.create_index("ix_conversations_persona", "conversations", ["persona"])
    op.create_table(
        "agent_lessons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("scope", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("text", sa.String(length=400), nullable=False),
        sa.Column("text_norm", sa.String(length=400), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("source_refs", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_agent_lessons_scope", "agent_lessons", ["agent", "scope", "status"])
    op.create_table(
        "agent_lesson_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lesson_id", sa.Integer(), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("by", sa.String(length=40), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_lesson_events_lesson_id", "agent_lesson_events", ["lesson_id"])
    op.create_table(
        "persona_state",
        sa.Column("persona", sa.String(length=80), primary_key=True),
        sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("muted_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mute_forever", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("input", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("output", sa.Text(), nullable=False),
        sa.Column("error", sa.String(length=1000), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_workflow_runs_slug", "workflow_runs", ["slug"])
    op.create_index("ix_workflow_runs_conversation_id", "workflow_runs", ["conversation_id"])
    op.create_index("ix_workflow_runs_started_at", "workflow_runs", ["started_at"])


def downgrade() -> None:
    op.drop_table("workflow_runs")
    op.drop_table("persona_state")
    op.drop_table("agent_lesson_events")
    op.drop_table("agent_lessons")
    op.drop_index("ix_conversations_persona", table_name="conversations")
    op.drop_column("conversations", "persona")
