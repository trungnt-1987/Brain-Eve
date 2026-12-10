# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Speaking up by itself, assistants' emoji and the department goal of a team (v0.0.3 Đợt 4,
4D; M1 and M2 of the Đợt 4 questions, like ma_nguon-mau's team judge and team mandate).

* ``team_judge_profiles``, ``team_judge_decisions``, ``team_judge_offsets``,
  ``team_judge_cases``, ``team_judge_waits``: who speaks up on a message nobody addressed to
  them, why, and what the owner's labels taught.
* ``team_reactions``: emoji the assistants put on messages.
* ``team_turns.judge_id``: the decision a ``member_volunteer`` turn carries out.
* ``team_mandates``, ``team_mandate_versions``, ``team_observations``,
  ``team_opportunities``: the department goal, what it watches and what it found.

Downgrade drops all of them.

Revision ID: 0030_team_judge
Revises: 0029_team_docs
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_team_judge"
down_revision: str | None = "0029_team_docs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _s(name: str, length: int, default: str = "") -> sa.Column[str]:
    return sa.Column(name, sa.String(length=length), nullable=False, server_default=default)


def upgrade() -> None:
    op.create_table(
        "team_judge_profiles",
        sa.Column("agent", sa.String(length=80), primary_key=True),
        _s("eagerness", 8, "medium"),
        _s("source", 40),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "team_judge_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("root_id", sa.Integer(), nullable=False),
        _s("kind", 10, "message"),
        sa.Column("verdict", sa.String(length=8), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        _s("reason", 300),
        _s("code", 24),
        sa.Column("volunteer", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reply_id", sa.Integer(), nullable=True),
        _s("ask_clarify", 300),
        _s("react", 8),
        _s("react_note", 16),
        sa.Column("features", sa.JSON(), nullable=False),
        _s("excerpt", 600),
        _s("label", 16),
        _s("label_effect", 24),
        sa.Column("label_delta", sa.Float(), nullable=False, server_default="0"),
        sa.Column("label_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_team_judge_team", "team_judge_decisions", ["team_id", "agent", "id"])
    op.create_index("ix_team_judge_message", "team_judge_decisions", ["team_id", "message_id"])
    op.create_index("ix_team_judge_root", "team_judge_decisions", ["team_id", "root_id", "kind"])
    op.create_index(
        "uq_team_judge_once",
        "team_judge_decisions",
        ["team_id", "agent", "message_id", "kind"],
        unique=True,
        sqlite_where=sa.text("kind IN ('direct', 'message', 'related')"),
    )
    op.create_table(
        "team_judge_offsets",
        sa.Column("team_id", sa.String(length=32), primary_key=True),
        sa.Column("agent", sa.String(length=80), primary_key=True),
        sa.Column("offset", sa.Float(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "team_judge_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=True),
        sa.Column("label", sa.String(length=8), nullable=False),
        _s("excerpt", 600),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_team_judge_cases", "team_judge_cases", ["team_id", "agent", "id"])
    op.create_table(
        "team_judge_waits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("decision_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("root_id", sa.Integer(), nullable=False),
        sa.Column("kinds", sa.JSON(), nullable=False),
        sa.Column("job_ids", sa.JSON(), nullable=False),
        sa.Column("until_at", sa.DateTime(), nullable=False),
        _s("status", 10, "waiting"),
        _s("release_event", 16),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_team_judge_waits", "team_judge_waits", ["status", "team_id"])
    op.create_table(
        "team_reactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("reactor", sa.String(length=90), nullable=False),
        sa.Column("value", sa.String(length=8), nullable=False),
        _s("source", 8, "op"),
        sa.Column("decision_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("uq_team_reactions", "team_reactions", ["message_id", "reactor"], unique=True)
    op.create_index("ix_team_reactions_team", "team_reactions", ["team_id", "message_id"])
    with op.batch_alter_table("team_turns") as batch:
        batch.add_column(sa.Column("judge_id", sa.Integer(), nullable=True))

    op.create_table(
        "team_mandates",
        sa.Column("team_id", sa.String(length=32), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        _s("status", 10, "off"),
        sa.Column("outcome", sa.Text(), nullable=False, server_default=""),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False, server_default=""),
        sa.Column("budget", sa.JSON(), nullable=False),
        sa.Column("cadence_min", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("autonomy", sa.JSON(), nullable=False),
        sa.Column("stop", sa.JSON(), nullable=False),
        _s("updated_by", 40),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "team_mandate_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        _s("by", 40),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "uq_team_mandate_versions", "team_mandate_versions", ["team_id", "version"], unique=True
    )
    op.create_table(
        "team_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("ref", sa.String(length=400), nullable=False),
        sa.Column("version_key", sa.String(length=120), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_team_observations_src", "team_observations", ["team_id", "source", "ref", "id"]
    )
    op.create_index("ix_team_observations_day", "team_observations", ["team_id", "observed_at"])
    op.create_table(
        "team_opportunities",
        sa.Column("id", sa.String(length=24), primary_key=True),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("ref", sa.String(length=400), nullable=False),
        sa.Column("version_key", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        _s("benefit", 300),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("observation_id", sa.Integer(), nullable=True),
        _s("decision", 8, "none"),
        _s("status", 10, "open"),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("message_id", sa.Integer(), nullable=True),
        _s("decided_by", 40),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "uq_team_opportunities",
        "team_opportunities",
        ["team_id", "source", "ref", "version_key"],
        unique=True,
    )
    op.create_index(
        "ix_team_opportunities_team", "team_opportunities", ["team_id", "status", "created_at"]
    )


def downgrade() -> None:
    for name, table in (
        ("ix_team_opportunities_team", "team_opportunities"),
        ("uq_team_opportunities", "team_opportunities"),
        ("ix_team_observations_day", "team_observations"),
        ("ix_team_observations_src", "team_observations"),
        ("uq_team_mandate_versions", "team_mandate_versions"),
    ):
        op.drop_index(name, table_name=table)
    for table in (
        "team_opportunities",
        "team_observations",
        "team_mandate_versions",
        "team_mandates",
    ):
        op.drop_table(table)
    with op.batch_alter_table("team_turns") as batch:
        batch.drop_column("judge_id")
    op.drop_index("ix_team_reactions_team", table_name="team_reactions")
    op.drop_index("uq_team_reactions", table_name="team_reactions")
    op.drop_table("team_reactions")
    op.drop_index("ix_team_judge_waits", table_name="team_judge_waits")
    op.drop_table("team_judge_waits")
    op.drop_index("ix_team_judge_cases", table_name="team_judge_cases")
    op.drop_table("team_judge_cases")
    op.drop_table("team_judge_offsets")
    for name in (
        "uq_team_judge_once",
        "ix_team_judge_root",
        "ix_team_judge_message",
        "ix_team_judge_team",
    ):
        op.drop_index(name, table_name="team_judge_decisions")
    op.drop_table("team_judge_decisions")
    op.drop_table("team_judge_profiles")
