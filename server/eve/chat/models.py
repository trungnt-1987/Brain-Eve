# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables for conversations and chat messages (EVE-022, EVE-023)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Conversation(Base):
    """One chat thread of the owner."""

    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: The owner's id in the core database (no foreign key: another file since ADR 0012).
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    #: The card this chat is pinned to; None follows the Models page order (EVE-100).
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    #: The local card (Ollama) the chat moved away from after it failed there; Eve offers
    #: the way back once that card answers again (Trung, table (a) B2).
    left_local: Mapped[str | None] = mapped_column(String(32), default=None)
    model: Mapped[str | None] = mapped_column(String(128), default=None)
    summary: Mapped[str | None] = mapped_column(Text, default=None)
    summary_through_id: Mapped[int | None] = mapped_column(Integer, default=None)
    # Set once the chat has read web/external content or came from a messaging channel;
    # from then on tools that send data out need the owner's confirmation (SR-01).
    untrusted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # The project this chat belongs to (EVE-095); None for chats outside any project.
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), default=None, index=True
    )
    # The assistant (``agent:<slug>``), workflow (``workflow:<slug>``) or Eve Core (``core``)
    # this chat belongs to, on the Trợ lý page (v0.0.3 A1); None for the main chat list.
    persona: Mapped[str | None] = mapped_column(String(80), default=None, index=True)
    # Pinned chats stay at the top of the list (M9 PR4).
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Archived chats leave the list but keep their messages; they can come back (M9 PR4).
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Set when an answer finishes, cleared when the owner has the chat on screen (M9 PR4).
    unread: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Facts the chat keeps about itself (0042): ``tool_mode``, the tool mode an assistant's chat
    # was started with, so an old chat keeps it when the assistant's default changes (#14).
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class ChatMessage(Base):
    """One turn. ``status`` is complete, cancelled or error."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(32), default=None)
    model: Mapped[str | None] = mapped_column(String(128), default=None)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    tokens_estimated: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16), default="complete")
    # Extra facts shown under an answer: document sources and memories Eve saved (EVE-095).
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
