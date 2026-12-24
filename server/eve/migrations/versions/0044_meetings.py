# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Meetings and their member directory (v0.1.30, part 1).

Adds ``meetings`` (with the encrypted key of its sound), ``meeting_takes`` and
``meeting_parts`` (pieces while they arrive), ``meeting_members`` (addresses encrypted),
``meeting_member_projects`` and ``meeting_attendees``. The sound itself lies in files outside
the database. Downgrade drops the tables; the files under ``brains/<id>/meetings`` stay
unreadable without their keys and can be removed by hand.

Revision ID: 0044_meetings
Revises: 0043_goal_project
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0044_meetings"
down_revision: str | None = "0043_goal_project"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _when(name: str, *, nullable: bool = False) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "meetings",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error", sa.String(length=40), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        _when("consent_at"),
        sa.Column("consent_by", sa.String(length=64), nullable=False),
        sa.Column("marks", sa.Text(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("file_bytes", sa.Integer(), nullable=False),
        sa.Column("audio_key_enc", sa.Text(), nullable=True),
        sa.Column("audio_bytes", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("keep_audio", sa.Boolean(), server_default=sa.false(), nullable=False),
        _when("audio_delete_at", nullable=True),
        _when("deleted_at", nullable=True),
        _when("started_at"),
        _when("ended_at", nullable=True),
        _when("created_at"),
        _when("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meetings")),
    )
    for column in ("project_id", "status", "audio_delete_at", "deleted_at", "started_at"):
        op.create_index(op.f(f"ix_meetings_{column}"), "meetings", [column])

    op.create_table(
        "meeting_takes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        _when("created_at"),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_takes_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_takes")),
        sa.UniqueConstraint("meeting_id", "number", name="uq_meeting_takes_number"),
    )
    op.create_index(op.f("ix_meeting_takes_meeting_id"), "meeting_takes", ["meeting_id"])

    op.create_table(
        "meeting_parts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("take", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        _when("created_at"),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_parts_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_parts")),
        sa.UniqueConstraint("meeting_id", "take", "seq", name="uq_meeting_parts_seq"),
    )
    op.create_index(op.f("ix_meeting_parts_meeting_id"), "meeting_parts", ["meeting_id"])

    op.create_table(
        "meeting_members",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=120), nullable=False),
        sa.Column("contact_enc", sa.Text(), nullable=True),
        _when("created_at"),
        _when("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_members")),
    )

    op.create_table(
        "meeting_member_projects",
        sa.Column("member_id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["meeting_members.id"],
            name=op.f("fk_meeting_member_projects_member_id_meeting_members"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("member_id", "project_id", name=op.f("pk_meeting_member_projects")),
    )
    op.create_index(
        op.f("ix_meeting_member_projects_project_id"), "meeting_member_projects", ["project_id"]
    )

    op.create_table(
        "meeting_attendees",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("member_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=120), nullable=False),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_attendees_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["meeting_members.id"],
            name=op.f("fk_meeting_attendees_member_id_meeting_members"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_attendees")),
    )
    op.create_index(op.f("ix_meeting_attendees_meeting_id"), "meeting_attendees", ["meeting_id"])


def downgrade() -> None:
    for table in (
        "meeting_attendees",
        "meeting_member_projects",
        "meeting_members",
        "meeting_parts",
        "meeting_takes",
        "meetings",
    ):
        op.drop_table(table)
