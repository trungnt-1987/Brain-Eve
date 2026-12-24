# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Meetings, their words and their member directory (v0.1.30).

Adds ``meetings`` (with the encrypted key of its sound), ``meeting_takes`` and
``meeting_parts`` (pieces while they arrive), ``meeting_members`` (addresses encrypted),
``meeting_member_projects``, ``meeting_attendees``, ``meeting_chunks`` (the listening queue),
``meeting_voices``, ``meeting_lines``, ``meeting_terms`` (the dictionary), ``meeting_steps``
(the reading queue), ``meeting_notes`` and ``meeting_tasks`` (the draft), ``meeting_mailings``
and ``meeting_deliveries`` (minutes that were sent). Cards of the task board get the person they
were given to and the meeting they come from. The sound itself lies in files outside the
database. Downgrade drops the tables and columns; the files under ``brains/<id>/meetings`` stay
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
        sa.Column("words_error", sa.String(length=40), nullable=True),
        _when("words_at", nullable=True),
        sa.Column("words_model", sa.String(length=100), nullable=False),
        _when("wait_until", nullable=True),
        sa.Column("wait_reason", sa.String(length=16), nullable=True),
        sa.Column("review_error", sa.String(length=40), nullable=True),
        _when("review_at", nullable=True),
        sa.Column("review_stale", sa.Boolean(), server_default=sa.false(), nullable=False),
        _when("approved_at", nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=False),
        sa.Column("place_ok", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("minutes", sa.Text(), server_default="{}", nullable=False),
        sa.Column("note_path", sa.String(length=400), nullable=True),
        sa.Column("note_hash", sa.String(length=64), nullable=True),
        sa.Column("note_body", sa.String(length=64), nullable=True),
        sa.Column("note_kept", sa.Text(), nullable=True),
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

    op.create_table(
        "meeting_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("keep_start_ms", sa.Integer(), nullable=False),
        sa.Column("keep_end_ms", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=40), nullable=True),
        sa.Column("turns", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_chunks_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_chunks")),
    )
    op.create_index(op.f("ix_meeting_chunks_meeting_id"), "meeting_chunks", ["meeting_id"])

    op.create_table(
        "meeting_voices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("member_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("guess_member_id", sa.String(length=32), nullable=True),
        sa.Column("guess_answered", sa.Integer(), nullable=False),
        sa.Column("guess_introduced", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("alike", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_voices_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["meeting_members.id"],
            name=op.f("fk_meeting_voices_member_id_meeting_members"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["guess_member_id"],
            ["meeting_members.id"],
            name=op.f("fk_meeting_voices_guess_member_id_meeting_members"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_voices")),
        sa.UniqueConstraint("meeting_id", "number", name="uq_meeting_voices_number"),
    )
    op.create_index(op.f("ix_meeting_voices_meeting_id"), "meeting_voices", ["meeting_id"])

    op.create_table(
        "meeting_lines",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("voice_id", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("edited", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_lines_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["voice_id"],
            ["meeting_voices.id"],
            name=op.f("fk_meeting_lines_voice_id_meeting_voices"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_lines")),
    )
    op.create_index(op.f("ix_meeting_lines_meeting_id"), "meeting_lines", ["meeting_id"])

    op.create_table(
        "meeting_terms",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=True),
        sa.Column("word", sa.String(length=80), nullable=False),
        sa.Column("heard", sa.Text(), nullable=False),
        _when("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_terms")),
    )
    op.create_index(op.f("ix_meeting_terms_project_id"), "meeting_terms", ["project_id"])

    op.create_table(
        "meeting_steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("first", sa.Integer(), nullable=False),
        sa.Column("end", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("waits", sa.Integer(), nullable=False),
        sa.Column("people", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_steps_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_steps")),
    )
    op.create_index(op.f("ix_meeting_steps_meeting_id"), "meeting_steps", ["meeting_id"])

    op.create_table(
        "meeting_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("lines", sa.Text(), nullable=False),
        sa.Column("edited", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_notes_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_notes")),
    )
    op.create_index(op.f("ix_meeting_notes_meeting_id"), "meeting_notes", ["meeting_id"])

    op.create_table(
        "meeting_tasks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(length=300), nullable=False),
        sa.Column("member_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("due", sa.String(length=10), nullable=True),
        sa.Column("due_said", sa.String(length=100), nullable=False),
        sa.Column("due_other", sa.Text(), nullable=False),
        sa.Column("lines", sa.Text(), nullable=False),
        sa.Column("chosen", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("minor", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("by_hand", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("dropped", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("same_as", sa.Integer(), nullable=True),
        sa.Column("card_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_tasks_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["meeting_members.id"],
            name=op.f("fk_meeting_tasks_member_id_meeting_members"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_tasks")),
    )
    op.create_index(op.f("ix_meeting_tasks_meeting_id"), "meeting_tasks", ["meeting_id"])

    op.create_table(
        "meeting_mailings",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("meeting_id", sa.String(length=32), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("template", sa.String(length=16), nullable=False),
        sa.Column("sender", sa.String(length=254), nullable=False),
        _when("created_at"),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_mailings_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_mailings")),
    )
    op.create_index(op.f("ix_meeting_mailings_meeting_id"), "meeting_mailings", ["meeting_id"])

    op.create_table(
        "meeting_deliveries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("mailing_id", sa.String(length=32), nullable=False),
        sa.Column("member_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("channel", sa.String(length=8), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("error", sa.String(length=40), nullable=True),
        _when("at"),
        sa.ForeignKeyConstraint(
            ["mailing_id"],
            ["meeting_mailings.id"],
            name=op.f("fk_meeting_deliveries_mailing_id_meeting_mailings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["meeting_members.id"],
            name=op.f("fk_meeting_deliveries_member_id_meeting_members"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meeting_deliveries")),
        sa.UniqueConstraint("mailing_id", "member_id", "channel", name="uq_meeting_deliveries_who"),
    )
    for column in ("mailing_id", "state"):
        op.create_index(op.f(f"ix_meeting_deliveries_{column}"), "meeting_deliveries", [column])

    op.add_column("kanban_cards", sa.Column("member_id", sa.String(length=32), nullable=True))
    op.add_column(
        "kanban_cards",
        sa.Column("member_name", sa.String(length=120), server_default="", nullable=False),
    )
    op.add_column("kanban_cards", sa.Column("meeting_id", sa.String(length=32), nullable=True))
    for name in ("member_id", "meeting_id"):
        op.create_index(op.f(f"ix_kanban_cards_{name}"), "kanban_cards", [name])


def downgrade() -> None:
    for name in ("meeting_id", "member_id"):
        op.drop_index(op.f(f"ix_kanban_cards_{name}"), table_name="kanban_cards")
    for name in ("meeting_id", "member_name", "member_id"):
        op.drop_column("kanban_cards", name)
    for table in (
        "meeting_deliveries",
        "meeting_mailings",
        "meeting_tasks",
        "meeting_notes",
        "meeting_steps",
        "meeting_terms",
        "meeting_lines",
        "meeting_voices",
        "meeting_chunks",
        "meeting_attendees",
        "meeting_member_projects",
        "meeting_members",
        "meeting_parts",
        "meeting_takes",
        "meetings",
    ):
        op.drop_table(table)
