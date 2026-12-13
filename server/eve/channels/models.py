# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Table of messaging channels (migration 0006_channels)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class ChannelState(Base):
    """One messaging channel: switch, webhook path token, bound owner and conversation.

    ``path_token`` is a random value in the webhook URL so the URL cannot be guessed; it is
    not the only check (every platform signature is verified too). The pairing code is
    stored only as a SHA-256 hash and expires after a few minutes.
    """

    __tablename__ = "channel_states"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    path_token: Mapped[str] = mapped_column(String(64))
    owner_ref: Mapped[str | None] = mapped_column(String(128), default=None)
    owner_label: Mapped[str | None] = mapped_column(String(100), default=None)
    conversation_id: Mapped[str | None] = mapped_column(String(32), default=None)
    #: The Cộng sự that answers the owner on this channel (v0.1.1); None: Eve herself.
    agent_slug: Mapped[str | None] = mapped_column(String(64), default=None)
    pair_code_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    pair_expires_at: Mapped[datetime | None] = mapped_column(default=None)
    pair_attempts: Mapped[int] = mapped_column(Integer, default=0)
    received_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    last_received_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
