# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables for projects, their knowledge documents and the searchable text chunks (EVE-095).

Instructions and project memory are Markdown notes in the vault (round 5, W5), so they are
not here. Uploaded files live in ``<vault>/projects/<folder>/files/`` and are never committed.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Project(Base):
    """One project of the owner inside the (single, for now) Brain."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: The owner's id in the core database (no foreign key: another file since ADR 0012).
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")
    icon: Mapped[str] = mapped_column(String(32), default="folder")
    color: Mapped[str] = mapped_column(String(16), default="blue")
    # Folder under ``projects/`` in the vault. Fixed at creation: renaming changes the label.
    folder: Mapped[str] = mapped_column(String(80), unique=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    archived_at: Mapped[datetime | None] = mapped_column(default=None)
    deleted_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    model: Mapped[str | None] = mapped_column(String(128), default=None)
    #: Effort of the project's own card (EVE-100); None runs the card's own.
    effort: Mapped[str | None] = mapped_column(String(8), default=None)
    tool_mode: Mapped[str | None] = mapped_column(String(16), default=None)
    # Round 5, W1: only the project's own memory, not the Brain's.
    memory_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Round 5, X1-X3: server, gdrive or onedrive; Drive works once the rclone PR lands.
    source_kind: Mapped[str] = mapped_column(String(16), default="server")
    source_access: Mapped[str] = mapped_column(String(16), default="read")
    source_remote: Mapped[str | None] = mapped_column(String(400), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class ProjectDocument(Base):
    """A knowledge source: an uploaded file or a linked vault note (W4: always read live)."""

    __tablename__ = "project_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(255))
    note_path: Mapped[str | None] = mapped_column(String(400), default=None)
    stored_name: Mapped[str | None] = mapped_column(String(64), default=None)
    file_type: Mapped[str] = mapped_column(String(8), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64), default=None)
    summary: Mapped[str] = mapped_column(String(500), default="")
    chars: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(8), default="ready")
    error: Mapped[str | None] = mapped_column(String(200), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ProjectChunk(Base):
    """A piece of an uploaded file's text, indexed for retrieval (W3)."""

    __tablename__ = "project_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("project_documents.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    ord: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
