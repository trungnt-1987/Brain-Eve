# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The owner's screen layout, kept on the server so every device shows the same (M9 PR3).

Round 3 of the UI questions (21/11/2026): column widths, the order, size and visibility of
the Overview cards, and later the mascot's place and quick links are saved on the server,
not in one browser. Only a fixed shape is accepted: known card ids, sizes in range, no extra
fields, so the column never holds free text a later screen would have to trust.

M9.2 (28/11): a card's width is any whole number of the 12 columns from 3, its height can be
set in steps of 20 px (or left to its content), and the greeting and the quick question box
can be switched off.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

#: Cards of the Overview screen, in their default order.
OverviewCardId = Literal["todo", "reminders", "bots", "system", "notes"]
#: Width of a card in a 12-column grid. Phones always show one column.
CardSpan = Annotated[int, Field(strict=True, ge=3, le=12)]
#: Height of a card in px, in steps of 20 px. None: as tall as its content needs.
CardHeight = Annotated[int, Field(strict=True, ge=120, le=1200, multiple_of=20)]


class OverviewCard(BaseModel):
    """One card of the Overview screen."""

    model_config = ConfigDict(extra="forbid")

    id: OverviewCardId
    span: CardSpan
    hidden: bool = False
    height: CardHeight | None = None


class OverviewParts(BaseModel):
    """The parts of the Overview above the cards, each of which the owner can switch off."""

    model_config = ConfigDict(extra="forbid")

    greeting: bool = True
    ask: bool = True


class UiLayout(BaseModel):
    """Every layout choice the web keeps on the server. Missing parts mean "default"."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    overview: list[OverviewCard] | None = Field(default=None, max_length=10)
    overview_parts: OverviewParts | None = None

    @field_validator("overview")
    @classmethod
    def _unique_cards(cls, cards: list[OverviewCard] | None) -> list[OverviewCard] | None:
        if cards is not None and len({c.id for c in cards}) != len(cards):
            raise ValueError("each card may appear once")
        return cards


def load(raw: str | None) -> UiLayout:
    """The stored layout, or the default when none is stored or it no longer fits."""
    if not raw:
        return UiLayout()
    try:
        return UiLayout.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return UiLayout()


def dump(layout: UiLayout) -> str:
    """Compact JSON for the ``users.ui_layout`` column."""
    return layout.model_dump_json(exclude_none=True)
