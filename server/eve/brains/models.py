# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The list of Brains, kept in the core database."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class BrainRecord(Base):
    """One Brain. Its data lives in ``<data_dir>/brains/<id>/``, never in the core database."""

    __tablename__ = "brains"

    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    label: Mapped[str] = mapped_column(String(60))
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_default: Mapped[bool] = mapped_column(default=False, server_default="0")
    #: Background work (schedules, self-learning, channel polling, MCP) is off (round 7 B6).
    paused: Mapped[bool] = mapped_column(default=False, server_default="0")
    #: Webhook URLs without a Brain id (made before the split) go to this Brain.
    legacy_webhooks: Mapped[bool] = mapped_column(default=False, server_default="0")
    #: Notes folder outside ``brains/<id>/vault`` (kept from ``EVE_BRAIN_DIR``); usually None.
    vault_dir: Mapped[str | None] = mapped_column(String(500), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    #: Set when the Brain is moved to the trash (PR 2b-2); hidden and closed from then on.
    trashed_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
