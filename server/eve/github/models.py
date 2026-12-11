# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A repository snapshot attached to a chat (v0.4.0)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class ChatRepo(Base):
    """One snapshot a chat may read. ``workspace_id`` names the unpacked copy in the Brain's
    repository store; the copy may be gone (expired), then the row is dropped when listed."""

    __tablename__ = "chat_repos"
    __table_args__ = (Index("ix_chat_repos_chat", "conversation_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    workspace_id: Mapped[str] = mapped_column(String(12))
    #: ``owner/name`` and the branch, tag or commit that was fetched.
    repo: Mapped[str] = mapped_column(String(140))
    ref: Mapped[str] = mapped_column(String(100))
    private: Mapped[bool] = mapped_column(default=False)
    files: Mapped[int] = mapped_column(Integer, default=0)
    fetched_at: Mapped[datetime] = mapped_column(default=utcnow)
