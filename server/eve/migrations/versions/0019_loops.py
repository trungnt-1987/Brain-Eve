# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Việc định kỳ, Auto and Cộng hưởng: loops, incidents, rhythm and goals (v0.0.3 C8, Q4)

* ``loop_state``: per loop (``loops/<slug>.md`` in the Brain) the last round, the failed
  streak, the automatic pause, rounds today and the "Toàn quyền" confirmation.
* ``loop_runs``: the log of rounds.
* ``incidents``: background work that failed and Eve Core's decision.
* Auto and Cộng hưởng: reactions, rhythm signals and state, check-backs, messages an
  assistant sent by itself, goals and their log, "Tin này thế nào?" and presentation lessons.
* ``scheduled_jobs.tool_mode`` / ``remember_last``: what a "Tự làm rồi báo" reminder may do
  and whether it gets its last report back.

Downgrade drops the tables and the two columns; the loop notes stay in the Brain.

Revision ID: 0019_loops
Revises: 0018_agents
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_loops"
down_revision: str | None = "0018_agents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "loop_state",
        sa.Column("slug", sa.String(length=80), primary_key=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=16), nullable=True),
        sa.Column("last_summary", sa.String(length=600), nullable=False),
        sa.Column("last_verify", sa.String(length=8), nullable=True),
        sa.Column("last_verify_reason", sa.String(length=300), nullable=False),
        sa.Column("fail_streak", sa.Integer(), nullable=False),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_reason", sa.String(length=300), nullable=False),
        sa.Column("day", sa.String(length=10), nullable=False),
        sa.Column("runs_today", sa.Integer(), nullable=False),
        sa.Column("full_ok_hash", sa.String(length=80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "loop_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("verify", sa.String(length=8), nullable=True),
        sa.Column("verify_reason", sa.String(length=300), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column("refused", sa.String(length=500), nullable=False),
        sa.Column("paused", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_loop_runs_slug_started", "loop_runs", ["slug", "started_at"])
    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("ref", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=False),
        sa.Column("cause", sa.String(length=16), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("by_model", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("retried", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_incidents_status", "incidents", ["status", "created_at"])

    # Auto and Cộng hưởng (v0.0.3 Q4).
    op.create_table(
        "message_reactions",
        sa.Column("message_id", sa.Integer(), primary_key=True),
        sa.Column("conversation_id", sa.String(length=32), nullable=False),
        sa.Column("persona", sa.String(length=80), nullable=True),
        sa.Column("emoji", sa.String(length=8), nullable=True),
        sa.Column("speak", sa.String(length=8), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_message_reactions_conversation_id", "message_reactions", ["conversation_id"]
    )
    op.create_table(
        "pulse_signals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("source_ref", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source_ref", "agent", name="uq_pulse_signal_source"),
    )
    op.create_index("ix_pulse_signals_agent", "pulse_signals", ["agent"])
    op.create_table(
        "agent_pulse",
        sa.Column("agent", sa.String(length=80), primary_key=True),
        sa.Column("auto", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("auto_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("auto_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("tier", sa.Integer(), nullable=False),
        sa.Column("last_change_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resumed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_decision", sa.String(length=8), nullable=False),
        sa.Column("last_reason", sa.String(length=32), nullable=False),
        sa.Column("next_wake_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_wake_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_result", sa.String(length=300), nullable=False),
        sa.Column("day", sa.String(length=10), nullable=False),
        sa.Column("turns_today", sa.Integer(), nullable=False),
    )
    op.create_table(
        "agent_checkbacks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("untrusted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_checkbacks_agent", "agent_checkbacks", ["agent"])
    op.create_index("ix_agent_checkbacks_due", "agent_checkbacks", ["status", "due_at"])
    op.create_table(
        "proactive_messages",
        sa.Column("message_id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_proactive_messages_agent", "proactive_messages", ["agent"])
    op.create_table(
        "goals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False),
        sa.Column("target_path", sa.String(length=300), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("scope", sa.String(length=10), nullable=False),
        sa.Column("budget", sa.Integer(), nullable=False),
        sa.Column("calls_used", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("no_progress", sa.Integer(), nullable=False),
        sa.Column("errors", sa.Integer(), nullable=False),
        sa.Column("last_score", sa.Float(), nullable=False),
        sa.Column("last_reason", sa.String(length=300), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline_told", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("next_wake_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("wake_reason", sa.String(length=16), nullable=False),
        sa.Column("review_hours", sa.Integer(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("draft", sa.Text(), nullable=False),
        sa.Column("written_hash", sa.String(length=80), nullable=False),
        sa.Column("outside_told_hash", sa.String(length=80), nullable=False),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("untrusted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_goals_agent", "goals", ["agent"])
    op.create_index("ix_goals_status_wake", "goals", ["status", "next_wake_at"])
    op.create_table(
        "goal_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("detail", sa.String(length=600), nullable=False),
        sa.Column("model_called", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_goal_events_goal_id", "goal_events", ["goal_id"])
    op.create_table(
        "message_feedback",
        sa.Column("message_id", sa.Integer(), primary_key=True),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=10), nullable=True),
        sa.Column("report", sa.String(length=12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_message_feedback_agent", "message_feedback", ["agent"])
    op.create_index("ix_message_feedback_goal_id", "message_feedback", ["goal_id"])
    op.create_table(
        "presentation_lessons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("rule", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_presentation_lessons_agent", "presentation_lessons", ["agent"])
    with op.batch_alter_table("scheduled_jobs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("tool_mode", sa.String(length=8), nullable=False, server_default="readonly")
        )
        batch_op.add_column(
            sa.Column("remember_last", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    for table in (
        "presentation_lessons",
        "message_feedback",
        "goal_events",
        "goals",
        "proactive_messages",
        "agent_checkbacks",
        "agent_pulse",
        "pulse_signals",
        "message_reactions",
    ):
        op.drop_table(table)
    with op.batch_alter_table("scheduled_jobs", schema=None) as batch_op:
        batch_op.drop_column("remember_last")
        batch_op.drop_column("tool_mode")
    op.drop_table("incidents")
    op.drop_table("loop_runs")
    op.drop_table("loop_state")
