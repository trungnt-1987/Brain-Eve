# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What the Models page stores and the order in which Eve tries cards (EVE-100).

Follows ma_nguon-mau's model routing:

* **Order of use**: only connected cards. The first is MAIN, the others are fallbacks 1, 2...
  A card that gets connected joins at the end; one that loses its last account leaves.
* Each card remembers its own **model and Effort**.
* **Accounts** of a card are used one after the other: the first until it hits a limit, then
  the second... A resting account is skipped while another can answer.
* **Chat**: the chat's own pick (if any) first, then the order. Eve moves on only before the
  answer has started (no text, no tool call yet), at most three times.
* **Background work**: the background model, then MAIN, then the fallbacks, each on its
  card's model and Effort. The same card and model only once; a plan card (Claude Code) only
  once at all, because its limit belongs to the account, not to the model.

Everything here is pure: the service passes in what is connected and what rests.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from eve.providers.base import EFFORT_LEVELS

ROUTING_VERSION = 1
MAX_CUSTOM_MODELS = 20
#: Chat: the first card plus at most three switches (ma_nguon-mau).
MAX_CHAT_HOPS = 3
#: Background work tries at most this many steps before it gives up.
MAX_BACKGROUND_STEPS = 6
TIERS = ("light", "mid")
Tier = Literal["light", "mid"]

_MODEL_ID = r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$"
_PROVIDER_ID = r"^[a-z][a-z0-9_]{0,31}$"
_ACCOUNT_ID = r"^(main|[a-z0-9]{8})$"


def _effort(value: str | None) -> str | None:
    if value is not None and value not in EFFORT_LEVELS:
        raise ValueError(f"effort must be one of {', '.join(EFFORT_LEVELS)}")
    return value


class Account(BaseModel):
    """One API key or plan token of a card. The value itself is a secret, never here."""

    id: str = Field(pattern=_ACCOUNT_ID)
    label: str = Field(default="", max_length=40)
    enabled: bool = True
    added_at: datetime | None = None
    #: When a Claude plan token runs out (``claude setup-token`` gives one year).
    expires_at: date | None = None
    #: Claude Code (M12 D2-17): the account is signed in to claude.ai with a full session
    #: (``data/claude-sessions/<id>``); its token, when there is one, is the backup.
    session: bool = False
    #: The claude.ai account and plan of that session, as ``claude auth status`` named them.
    email: str = Field(default="", max_length=260)
    plan: str = Field(default="", max_length=40)


class Profile(BaseModel):
    """Model and Effort picked on a card."""

    model: str | None = Field(default=None, pattern=_MODEL_ID)
    effort: str | None = None

    @field_validator("effort")
    @classmethod
    def _check_effort(cls, value: str | None) -> str | None:
        return _effort(value)


class Background(BaseModel):
    """The background model: Automatic (picked from MAIN's list) or fixed by the owner."""

    auto: bool = True
    provider: str | None = Field(default=None, pattern=_PROVIDER_ID)
    model: str | None = Field(default=None, pattern=_MODEL_ID)
    effort: str | None = "off"

    @field_validator("effort")
    @classmethod
    def _check_effort(cls, value: str | None) -> str | None:
        return _effort(value)


class Picks(BaseModel):
    """Automatic background picks of one card, chosen by MAIN from the card's own list."""

    light: str = ""
    mid: str = ""
    #: The card's chat models from lightest to MAIN's, as MAIN ordered them.
    ladder: list[str] = Field(default_factory=list, max_length=60)
    #: Fingerprint of the list the picks were made from.
    sig: str = ""
    checked: float = 0.0
    retry_at: float = 0.0


class RoutingDoc(BaseModel):
    """Everything the owner sets on the Models page (one JSON row in the core database)."""

    version: int = ROUTING_VERSION
    order: list[str] = Field(default_factory=list, max_length=32)
    profiles: dict[str, Profile] = Field(default_factory=dict)
    accounts: dict[str, list[Account]] = Field(default_factory=dict)
    #: Address of Ollama and of the two gateway cards.
    endpoints: dict[str, str] = Field(default_factory=dict)
    #: Model names the owner typed for a gateway without a model list.
    custom_models: dict[str, list[str]] = Field(default_factory=dict)
    background: Background = Field(default_factory=Background)
    #: When the owner acknowledged a card's notice ("Tôi đã hiểu", DeepSeek).
    acks: dict[str, datetime] = Field(default_factory=dict)
    picks: dict[str, Picks] = Field(default_factory=dict)
    #: A local card (Ollama) a chat failed on, and since when: Eve tries it again until it
    #: answers, then tells the owner (Trung, table (a) B2).
    down: dict[str, datetime] = Field(default_factory=dict)
    #: The day each plan token ("card:account") was last reminded about (part (c)).
    reminded: dict[str, date] = Field(default_factory=dict)


@dataclass(frozen=True)
class Step:
    """One attempt: a card, one of its accounts, a model and an Effort level.

    ``model`` None means the card's default; ``account`` None means the card has no keys
    (Ollama, a gateway without a key, a provider set up in code).
    """

    provider: str
    model: str | None
    effort: str | None
    account: str | None
    #: ``pin`` (the chat's or job's own pick), ``main``, ``fallback`` or ``background``.
    role: str


def effective_order(order: Sequence[str], connected: Sequence[str]) -> list[str]:
    """The order of use: stored order without the cards that are no longer connected, then
    connected cards that are not in it yet (in catalog order)."""
    live = set(connected)
    out = [p for p in dict.fromkeys(order) if p in live]
    out.extend(p for p in connected if p not in out)
    return out


def card_setting(doc: RoutingDoc, provider: str) -> Profile:
    """The model and Effort picked on a card (empty when nothing was picked)."""
    return doc.profiles.get(provider) or Profile()


#: ``(provider, model) -> [(account id or None, rest-until or 0.0)]`` in the card's own order,
#: only enabled accounts that have their secret. The rest is that of ``model`` on the account
#: (the card's model when None).
AccountsOf = Callable[[str, str | None], list[tuple[str | None, float]]]


def _expand(
    cards: list[tuple[str, str | None, str | None, str]], accounts: AccountsOf
) -> list[Step]:
    """One step per usable account. Resting accounts go to the end, the soonest awake first."""
    awake: list[Step] = []
    resting: list[tuple[float, int, Step]] = []
    for provider, model, effort, role in cards:
        for account, until in accounts(provider, model):
            step = Step(provider, model, effort, account, role)
            if until:
                resting.append((until, len(resting), step))
            else:
                awake.append(step)
    return awake + [s for _, _, s in sorted(resting, key=lambda r: (r[0], r[1]))]


def chat_route(
    doc: RoutingDoc,
    connected: Sequence[str],
    accounts: AccountsOf,
    *,
    pin: str | None = None,
    pin_model: str | None = None,
    effort: str | None = None,
    stay: bool = False,
) -> list[Step]:
    """Steps for a chat answer: the chat's pick first (when it names a connected card), then
    the order of use. The first card runs the Effort of the chat chip when one was sent; every
    other card runs its own. ``stay`` keeps a pinned chat on its own card (a local card never
    hands a chat to a cloud one)."""
    order = effective_order(doc.order, connected)
    cards: list[tuple[str, str | None, str | None, str]] = []
    if pin and pin in connected:
        mine = card_setting(doc, pin)
        cards.append((pin, pin_model or mine.model, effort or mine.effort, "pin"))
        if stay:
            order = []
    for index, provider in enumerate(order):
        if cards and provider == cards[0][0]:
            continue
        mine = card_setting(doc, provider)
        first = not cards
        cards.append(
            (
                provider,
                mine.model,
                (effort or mine.effort) if first else mine.effort,
                "main" if index == 0 else "fallback",
            )
        )
    return _expand(cards, accounts)[: MAX_CHAT_HOPS + 1]


def background_first(
    doc: RoutingDoc, connected: Sequence[str], tier: Tier
) -> tuple[str, str | None, str | None] | None:
    """``(provider, model, effort)`` of the background model, or None when none is connected.

    On Automatic it is MAIN's card with the ``tier`` pick (or MAIN's model when there is no
    pick yet); otherwise the card the owner chose, on the model picked on that card unless
    the background model names its own (QA1-06).
    """
    bg = doc.background
    order = effective_order(doc.order, connected)
    if bg.auto or not bg.provider or bg.provider not in connected:
        if not order:
            return None
        main = order[0]
        picks = doc.picks.get(main)
        model = (getattr(picks, tier) if picks else "") or card_setting(doc, main).model
        return main, model or None, bg.effort
    return bg.provider, bg.model or card_setting(doc, bg.provider).model, bg.effort


def background_route(
    doc: RoutingDoc,
    connected: Sequence[str],
    accounts: AccountsOf,
    *,
    tier: Tier = "mid",
    first: tuple[str, str | None, str | None] | None = None,
    plan_cards: frozenset[str] = frozenset(),
    stay: bool = False,
) -> list[Step]:
    """Steps for background work: ``first`` (a job's own pick) or the background model, then
    lighter-to-heavier models of its ladder above the pick (Automatic only), then MAIN and the
    fallbacks on their card settings. Repeats are dropped. ``stay`` keeps a job pinned to a
    card on that card."""
    cards: list[tuple[str, str | None, str | None, str]] = []
    if first is not None and first[0] in connected:
        cards.append((first[0], first[1] or card_setting(doc, first[0]).model, first[2], "pin"))
        if stay:
            return _expand(cards, accounts)[:MAX_BACKGROUND_STEPS]
    else:
        start = background_first(doc, connected, tier)
        if start is not None:
            cards.append((*start, "background"))
            picks = doc.picks.get(start[0])
            if doc.background.auto and picks and start[1] in picks.ladder:
                # A lighter model that fails the job hands it to the next rung up.
                rungs = picks.ladder[picks.ladder.index(start[1]) + 1 :]
                cards.extend((start[0], rung, start[2], "background") for rung in rungs)
    for index, provider in enumerate(effective_order(doc.order, connected)):
        mine = card_setting(doc, provider)
        cards.append((provider, mine.model, mine.effort, "main" if index == 0 else "fallback"))
    seen: set[tuple[str, str | None]] = set()
    unique: list[tuple[str, str | None, str | None, str]] = []
    for provider, model, level, role in cards:
        key = (provider, None if provider in plan_cards else model)
        if key in seen:
            continue
        seen.add(key)
        unique.append((provider, model, level, role))
    return _expand(unique, accounts)[:MAX_BACKGROUND_STEPS]


def provider_route(
    doc: RoutingDoc,
    provider: str,
    accounts: AccountsOf,
    *,
    model: str | None = None,
    effort: str | None = None,
) -> list[Step]:
    """Steps that stay on one card (its accounts in turn): for work whose text must not go to
    another provider, such as learning from a chat (risk R52)."""
    mine = card_setting(doc, provider)
    cards = [(provider, model or mine.model, effort or mine.effort, "pin")]
    return _expand(cards, accounts)[: MAX_CHAT_HOPS + 1]
