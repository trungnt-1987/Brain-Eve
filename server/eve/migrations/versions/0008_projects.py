# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""projects: projects, knowledge documents and chunks; project links on chats, cards, jobs

Revision ID: 0008_projects
Revises: 0007_chat_untrusted
Create Date: 2026-11-25

Chain: ... -> 0006_channels -> 0007_chat_untrusted -> 0008_projects (EVE-095).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_projects"
down_revision: str | None = "0007_chat_untrusted"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FTS_STATEMENTS = (
    """
    CREATE VIRTUAL TABLE project_chunks_fts USING fts5(
        text,
        content='project_chunks',
        content_rowid='id',
        tokenize='unicode61 remove_diacritics 2'
    )
    """,
    """
    CREATE TRIGGER project_chunks_ai AFTER INSERT ON project_chunks BEGIN
        INSERT INTO project_chunks_fts(rowid, text) VALUES (new.id, new.text);
    END
    """,
    """
    CREATE TRIGGER project_chunks_ad AFTER DELETE ON project_chunks BEGIN
        INSERT INTO project_chunks_fts(project_chunks_fts, rowid, text)
        VALUES ('delete', old.id, old.text);
    END
    """,
    """
    CREATE TRIGGER project_chunks_au AFTER UPDATE OF text ON project_chunks BEGIN
        INSERT INTO project_chunks_fts(project_chunks_fts, rowid, text)
        VALUES ('delete', old.id, old.text);
        INSERT INTO project_chunks_fts(rowid, text) VALUES (new.id, new.text);
    END
    """,
)

LINKED = ("conversations", "kanban_cards", "scheduled_jobs")


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("icon", sa.String(length=32), nullable=False),
        sa.Column("color", sa.String(length=16), nullable=False),
        sa.Column("folder", sa.String(length=80), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("engine", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("tool_mode", sa.String(length=16), nullable=True),
        sa.Column("memory_only", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source_kind", sa.String(length=16), nullable=False),
        sa.Column("source_access", sa.String(length=16), nullable=False),
        sa.Column("source_remote", sa.String(length=400), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_projects_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        sa.UniqueConstraint("folder", name=op.f("uq_projects_folder")),
    )
    with op.batch_alter_table("projects") as batch:
        batch.create_index(batch.f("ix_projects_user_id"), ["user_id"], unique=False)
        batch.create_index(batch.f("ix_projects_deleted_at"), ["deleted_at"], unique=False)
        batch.create_index(batch.f("ix_projects_updated_at"), ["updated_at"], unique=False)

    op.create_table(
        "project_documents",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("note_path", sa.String(length=400), nullable=True),
        sa.Column("stored_name", sa.String(length=64), nullable=True),
        sa.Column("file_type", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("chars", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("error", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_documents_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_documents")),
    )
    with op.batch_alter_table("project_documents") as batch:
        batch.create_index(batch.f("ix_project_documents_project_id"), ["project_id"], unique=False)

    op.create_table(
        "project_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.Column("ord", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["project_documents.id"],
            name=op.f("fk_project_chunks_document_id_project_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_chunks")),
    )
    with op.batch_alter_table("project_chunks") as batch:
        batch.create_index(batch.f("ix_project_chunks_document_id"), ["document_id"], unique=False)
        batch.create_index(batch.f("ix_project_chunks_project_id"), ["project_id"], unique=False)

    for table in LINKED:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("project_id", sa.String(length=32), nullable=True))
            batch.create_index(batch.f(f"ix_{table}_project_id"), ["project_id"], unique=False)
            batch.create_foreign_key(
                batch.f(f"fk_{table}_project_id_projects"),
                "projects",
                ["project_id"],
                ["id"],
                ondelete="SET NULL",
            )
    with op.batch_alter_table("chat_messages") as batch:
        batch.add_column(sa.Column("meta", sa.JSON(), nullable=True))

    if _is_sqlite():
        for statement in FTS_STATEMENTS:
            op.execute(statement)


def downgrade() -> None:
    if _is_sqlite():
        for name in ("project_chunks_au", "project_chunks_ad", "project_chunks_ai"):
            op.execute(f"DROP TRIGGER IF EXISTS {name}")
        op.execute("DROP TABLE IF EXISTS project_chunks_fts")
    with op.batch_alter_table("chat_messages") as batch:
        batch.drop_column("meta")
    for table in reversed(LINKED):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(batch.f(f"fk_{table}_project_id_projects"), type_="foreignkey")
            batch.drop_index(batch.f(f"ix_{table}_project_id"))
            batch.drop_column("project_id")
    with op.batch_alter_table("project_chunks") as batch:
        batch.drop_index(batch.f("ix_project_chunks_project_id"))
        batch.drop_index(batch.f("ix_project_chunks_document_id"))
    op.drop_table("project_chunks")
    with op.batch_alter_table("project_documents") as batch:
        batch.drop_index(batch.f("ix_project_documents_project_id"))
    op.drop_table("project_documents")
    with op.batch_alter_table("projects") as batch:
        batch.drop_index(batch.f("ix_projects_updated_at"))
        batch.drop_index(batch.f("ix_projects_deleted_at"))
        batch.drop_index(batch.f("ix_projects_user_id"))
    op.drop_table("projects")
