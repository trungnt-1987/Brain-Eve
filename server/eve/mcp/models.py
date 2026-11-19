# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Tables of the MCP Hub, external MCP servers, plugins and stored tool results (0003_mcp)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class ToolSetting(Base):
    """Owner override for one tool: a different level, or switched off."""

    __tablename__ = "tool_settings"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    level: Mapped[str | None] = mapped_column(String(16), default=None)
    enabled: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class McpServer(Base):
    """An external MCP server. Command, env, URL and headers are encrypted in ``config``."""

    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    transport: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(default=True)
    config: Mapped[str] = mapped_column(Text)
    default_level: Mapped[str] = mapped_column(String(16), default="full")
    trust_annotations: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PluginState(Base):
    """Whether a plugin is on, and the hash of the code the owner approved."""

    __tablename__ = "plugin_states"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    approved_sha256: Mapped[str | None] = mapped_column(String(64), default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ToolResultRecord(Base):
    """Full text of a large tool result, Fernet-encrypted, deleted after its TTL (MCP-06)."""

    __tablename__ = "tool_results"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    conversation_id: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    tool: Mapped[str] = mapped_column(String(64))
    ciphertext: Mapped[str] = mapped_column(Text)
    chars: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(index=True)
