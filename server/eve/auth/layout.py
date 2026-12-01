# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The owner's screen layout, kept on the server so every device shows the same (M9 PR3).

Round 3 of the UI questions (21/11/2026): column widths, the order, size and visibility of
the Overview cards, and later the mascot's place and quick links are saved on the server,
not in one browser. Only a fixed shape is accepted: known card ids, sizes in range, no extra
fields, so the column never holds free text a later screen would have to trust.

M9.2 (28/11): version 2 lays the cards on a grid of square cells, 24 columns wide; a card is
6 to 24 columns wide and, once the owner stretches it, 3 to 40 cells tall (no height: as tall
as its content). Version 1 (spans in twelfths, no height) is still read. The greeting and the
quick question box can be switched off.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
    model_validator,
)

#: Cards of the Overview screen, in their default order.
OverviewCardId = Literal["todo", "reminders", "bots", "system", "notes"]
#: Width of a card in grid columns: twelfths in version 1, 6 to 24 of 24 in version 2.
#: Phones always show one column.
CardSpan = Annotated[int, Field(strict=True, ge=3, le=24)]
#: Height of a card in square cells (version 2). None: as tall as its content needs.
CardRows = Annotated[int, Field(strict=True, ge=3, le=40)]


class OverviewCard(BaseModel):
    """One card of the Overview screen."""

    model_config = ConfigDict(extra="forbid")

    id: OverviewCardId
    span: CardSpan
    hidden: StrictBool = False
    rows: CardRows | None = None


class OverviewParts(BaseModel):
    """The parts of the Overview above the cards, each of which the owner can switch off."""

    model_config = ConfigDict(extra="forbid")

    greeting: StrictBool = True
    ask: StrictBool = True


class UiLayout(BaseModel):
    """Every layout choice the web keeps on the server. Missing parts mean "default"."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1, 2] = 1
    overview: list[OverviewCard] | None = Field(default=None, max_length=10)
    overview_parts: OverviewParts | None = None

    @field_validator("version", mode="before")
    @classmethod
    def _version_is_a_number(cls, value: object) -> object:
        # Literal would take True as 1: only a real whole number names a version.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("version must be 1 or 2")
        return value

    @field_validator("overview")
    @classmethod
    def _unique_cards(cls, cards: list[OverviewCard] | None) -> list[OverviewCard] | None:
        if cards is not None and len({c.id for c in cards}) != len(cards):
            raise ValueError("each card may appear once")
        return cards

    @model_validator(mode="after")
    def _sizes_fit_version(self) -> UiLayout:
        for card in self.overview or []:
            if self.version == 1 and (card.span > 12 or card.rows is not None):
                raise ValueError("version 1 has twelfths and no heights")
            if self.version == 2 and card.span < 6:
                raise ValueError("a card is at least 6 of 24 columns wide")
        return self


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
