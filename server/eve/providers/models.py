# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What the Models page stores in the core database (EVE-100)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class ModelsSettingRecord(Base):
    """One JSON document of the Models page. ``routing`` holds the order of use, the cards'
    models and Effort, the accounts (names only: values are secrets), the addresses and the
    background model. Shared by every Brain."""

    __tablename__ = "models_settings"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    data: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(64), default=None)
