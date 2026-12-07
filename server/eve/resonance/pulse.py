# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""How often an assistant with Auto wakes by itself: the rhythm policy, pure functions.

Written from ma_nguon-mau's ``pulse.v1`` (its design note "nhịp thích nghi"): eight tiers from
15 minutes to a month plus hibernation, a new assistant starts at one day, the fastest an
assistant may go by itself is one hour. Reactions on its messages are signals; a message left
without one for 24 hours is a small negative signal. The tier moves one step at a time, only
after it held long enough, and never turns around without a hold in between.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

#: Minutes per tier; tier 8 (``HIBERNATE``) has no schedule.
TIERS = (15, 60, 240, 1440, 4320, 10080, 20160, 43200)
HIBERNATE = 8
START_TIER = 3
#: The fastest tier reached by feedback alone (B1 = one hour, as in ma_nguon-mau).
MAX_TIER = 1
HALF_LIFE_DAYS = 21.0
UP_AT = 0.25
DOWN_AT = -0.25
NEW_NEEDED = 1.0

#: Emoji -> (value, weight) (ma_nguon-mau 6.1).
EMOJI = {
    "❤️": (0.8, 1.0),
    "😮": (0.6, 1.0),
    "👍": (0.4, 1.0),
    "😂": (0.2, 0.5),
    "😢": (-0.2, 0.4),
    "😡": (-0.4, 0.4),
}
#: An Auto message seen and left for 24 hours without a reaction.
IGNORED = (-0.15, 0.6)
#: Events of the host (not an assistant's words) -> (value, weight), ma_nguon-mau 6.1. Team
#: job acceptance (4E, owner table 7 E5) writes ``accept``, ``objective_pass`` and
#: ``objective_fail``, once per job revision.
HOST_EVENT = {
    "accept": (0.6, 0.8),
    "objective_pass": (0.5, 0.8),
    "objective_fail": (-0.5, 0.8),
}
#: A team result's credit (ma_nguon-mau 6.5): 0.8 shared by the inputs of the summary, at
#: most 0.6 each, 0.2 to the author of the summary.
CONTRIB_INPUTS = 0.8
CONTRIB_SYNTH = 0.2
CONTRIB_CAP = 0.6


@dataclass(frozen=True)
class Signal:
    value: float
    weight: float
    at: datetime
    #: Not an interaction (an ignored message): it does not keep the rhythm fast.
    ignored: bool = False


@dataclass(frozen=True)
class Score:
    estimate: float
    confidence: float
    u: float
    new: float


def interval(tier: int) -> timedelta | None:
    return None if tier >= HIBERNATE else timedelta(minutes=TIERS[tier])


def _decay(signal: Signal, now: datetime) -> float:
    age = max(0.0, (now - signal.at).total_seconds() / 86400)
    return math.pow(0.5, age / HALF_LIFE_DAYS)


def score(signals: Iterable[Signal], now: datetime, since: datetime) -> Score:
    """``u = estimate x confidence``; ``new`` = weight of the interactions after ``since``."""
    top = bottom = new = 0.0
    for s in signals:
        d = _decay(s, now)
        top += s.weight * s.value * d
        bottom += s.weight * d
        if s.at > since and not s.ignored:
            new += s.weight * d
    estimate = top / (bottom + 2)
    confidence = bottom / (bottom + 4)
    return Score(estimate, confidence, estimate * confidence, new)


@dataclass(frozen=True)
class Decision:
    tier: int
    #: up, down or hold.
    direction: str
    reason: str


def decide(
    tier: int,
    last_change_at: datetime,
    last_decision: str,
    signals: list[Signal],
    now: datetime,
    *,
    waiting: bool = False,
) -> Decision:
    """One evaluation. ``waiting``: something is waiting for the assistant (a check-back), so
    a quiet spell is not a reason to slow down."""
    if tier >= HIBERNATE:
        return Decision(tier, "hold", "hibernating")
    span = interval(tier) or timedelta(days=30)
    dwell = max(2 * span, timedelta(days=1))
    if now - last_change_at < dwell:
        return Decision(tier, "hold", "dwell")
    s = score(signals, now, last_change_at)

    def turn(direction: str) -> bool:
        opposite = {"up": "down", "down": "up"}[direction]
        return last_decision == opposite

    if s.u >= UP_AT and s.new >= NEW_NEEDED and tier > MAX_TIER:
        if turn("up"):
            return Decision(tier, "hold", "hysteresis")
        return Decision(tier - 1, "up", "helpful")
    if s.u <= DOWN_AT and s.new >= NEW_NEEDED and tier < HIBERNATE - 1:
        if turn("down"):
            return Decision(tier, "hold", "hysteresis")
        return Decision(tier + 1, "down", "unhelpful")
    if not waiting:
        interactions = [x.at for x in signals if not x.ignored]
        last_touch = max(interactions) if interactions else None
        quiet_since_change = last_touch is None or last_touch <= last_change_at
        long_quiet = last_touch is None or now - last_touch > max(4 * span, timedelta(days=3))
        if quiet_since_change or long_quiet:
            if turn("down"):
                return Decision(tier, "hold", "hysteresis")
            return Decision(tier + 1, "down", "low_demand")
    return Decision(tier, "hold", "steady")


def attribute(synth: str, inputs: Iterable[str]) -> dict[str, float]:
    """Share a signal on a team summary (ma_nguon-mau 6.5). ``inputs``: the assistant of each
    part the summary was made from (one entry per part, repeats allowed). 0.8 is split evenly
    over them, at most 0.6 each; what is over the cap goes to those still under it, and only
    when everyone is at the cap to the summary's author; 0.2 goes to the author. No inputs: the
    author gets all of it. The shares always add up to 1."""
    items = [str(a) for a in inputs if a]
    author = str(synth or "")
    if not items:
        return {author: 1.0}
    per = CONTRIB_INPUTS / len(items)
    raw: dict[str, float] = {}
    for a in items:
        raw[a] = raw.get(a, 0.0) + per
    alloc = {a: min(v, CONTRIB_CAP) for a, v in raw.items()}
    over = sum(max(0.0, v - CONTRIB_CAP) for v in raw.values())
    to_author = 0.0
    while over > 1e-12:
        under = [a for a in alloc if alloc[a] < CONTRIB_CAP - 1e-12]
        if not under:
            to_author += over
            break
        each, over = over / len(under), 0.0
        for a in under:
            give = min(each, CONTRIB_CAP - alloc[a])
            alloc[a] += give
            over += each - give
    alloc[author] = alloc.get(author, 0.0) + CONTRIB_SYNTH + to_author
    total = sum(alloc.values())
    if abs(total - 1.0) > 1e-9:
        alloc[author] += 1.0 - total
    return alloc
