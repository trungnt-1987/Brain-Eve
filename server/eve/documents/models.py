# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Google Docs Eve made (v0.1.35): what the bot page offers to send to customers."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class GoogleDocMade(Base):
    """One Google Doc made by the tool ``document_create``. The text stays in Google."""

    __tablename__ = "google_docs_made"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_id: Mapped[str] = mapped_column(String(120), unique=True)
    title: Mapped[str] = mapped_column(String(150))
    url: Mapped[str] = mapped_column(String(400))
    #: The Google account that owns it.
    account: Mapped[str] = mapped_column(String(254))
    folder: Mapped[str] = mapped_column(String(80), default="Eve")
    #: Anyone with the link can read it.
    shared: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
