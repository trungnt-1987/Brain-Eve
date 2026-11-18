"""learning: evidence, runs, learned memories and improvement proposals

Revision ID: 0005_learning
Revises: 0002_chat
Create Date: 2026-11-18

M6 (EVE-042..045). Revisions 0003 (MCP Hub, M3) and 0004 (jobs, M5) live on other branches;
whichever branch merges later points its ``down_revision`` at the head it lands on, so the
chain stays linear (agreed between the milestone threads).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_learning"
down_revision: str | None = "0002_chat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = False) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "learning_evidence",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("subject", sa.String(length=400), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("data", sa.JSON(), nullable=True),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_evidence")),
    )
    with op.batch_alter_table("learning_evidence", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_learning_evidence_kind"), ["kind"], unique=False)
        batch_op.create_index(batch_op.f("ix_learning_evidence_subject"), ["subject"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_learning_evidence_created_at"), ["created_at"], unique=False
        )

    op.create_table(
        "learning_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.String(length=32), nullable=False),
        sa.Column("through_message_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("engine", sa.String(length=32), nullable=True),
        sa.Column("candidates", sa.Integer(), nullable=False),
        sa.Column("written", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=64), nullable=True),
        _ts("started_at"),
        _ts("finished_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learning_runs")),
    )
    with op.batch_alter_table("learning_runs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_learning_runs_conversation_id"), ["conversation_id"], unique=False
        )

    op.create_table(
        "learned_memories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(length=400), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("message_ids", sa.JSON(), nullable=True),
        sa.Column("commit", sa.String(length=40), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learned_memories")),
    )
    with op.batch_alter_table("learned_memories", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_learned_memories_path"), ["path"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_learned_memories_conversation_id"), ["conversation_id"], unique=False
        )

    op.create_table(
        "improvement_proposals",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("target_path", sa.String(length=400), nullable=False),
        sa.Column("base_hash", sa.String(length=64), nullable=False),
        sa.Column("proposed_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        _ts("created_at"),
        _ts("tested_at", nullable=True),
        sa.Column("decided_by", sa.String(length=64), nullable=True),
        _ts("decided_at", nullable=True),
        sa.Column("applied_commit", sa.String(length=40), nullable=True),
        sa.Column("rollback_commit", sa.String(length=40), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_proposals")),
    )
    with op.batch_alter_table("improvement_proposals", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_improvement_proposals_status"), ["status"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("improvement_proposals", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_improvement_proposals_status"))
    op.drop_table("improvement_proposals")
    with op.batch_alter_table("learned_memories", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_learned_memories_conversation_id"))
        batch_op.drop_index(batch_op.f("ix_learned_memories_path"))
    op.drop_table("learned_memories")
    with op.batch_alter_table("learning_runs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_learning_runs_conversation_id"))
    op.drop_table("learning_runs")
    with op.batch_alter_table("learning_evidence", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_learning_evidence_created_at"))
        batch_op.drop_index(batch_op.f("ix_learning_evidence_subject"))
        batch_op.drop_index(batch_op.f("ix_learning_evidence_kind"))
    op.drop_table("learning_evidence")
