# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``usage_events``: the tokens of what no chat message records (v0.1.0, B7).

One row per call to a Model made for a customer chatbot or a background job, and one per
picture drawn. Only counts: no text, no price, no customer. Rows older than a year are
dropped by :func:`eve.usage.ledger.UsageLedger.prune`.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    #: ``chatbot``, ``background``, ``workflow`` or ``image``.
    source: Mapped[str] = mapped_column(String(12))
    provider: Mapped[str] = mapped_column(String(32), default="")
    model: Mapped[str] = mapped_column(String(100), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    estimated: Mapped[bool] = mapped_column(Boolean, default=False)
