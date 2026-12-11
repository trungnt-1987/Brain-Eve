# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``GET /api/usage``: the figures of Settings > "Mức dùng" (v0.4.0, F12)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from eve.auth.routes import SessionDep, StateDep
from eve.usage.service import UsageService

router = APIRouter(tags=["usage"])


@router.get("/api/usage")
def usage(
    state: StateDep,
    info: SessionDep,
    period: Annotated[str, Query(max_length=20)] = "this_month",
    group: Annotated[str, Query(max_length=20)] = "model",
    tz: Annotated[str, Query(max_length=64)] = "UTC",
) -> dict[str, Any]:
    """Tokens and turns of the owner's own chats and Teams in a calendar period, grouped by
    Model, provider, assistant, chat or source. Counts only: no message text."""
    return UsageService(state.db).report(info.user_id, period=period, group=group, tz_name=tz)
