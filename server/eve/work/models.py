# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the working folder (v0.4.0): the folder a chat is pinned to and the changes Eve
made there, each with the text it replaced (encrypted) so it can be taken back."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class WorkFolder(Base):
    """The folder of one chat. ``path`` is the real server path and never leaves the server:
    the page only sees the folder's name."""

    __tablename__ = "work_folders"

    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    path: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class WorkChange(Base):
    """One file Eve created, changed or deleted in a chat's folder, in order."""

    __tablename__ = "work_changes"
    __table_args__ = (Index("ix_work_changes_chat", "conversation_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    #: Path inside the folder, with ``/``.
    rel_path: Mapped[str] = mapped_column(String(500))
    #: create, modify or delete.
    kind: Mapped[str] = mapped_column(String(8))
    #: The text before the change, encrypted (None for a created file).
    before: Mapped[str | None] = mapped_column(Text, default=None)
    before_sha: Mapped[str | None] = mapped_column(String(64), default=None)
    #: The file after the change; None when it was deleted.
    after_sha: Mapped[str | None] = mapped_column(String(64), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(default=None)
