# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""When a card fails: what kind of failure it was and how long the link rests.

The rules follow ma_nguon-mau's Models page (EVE-100). A link is one model on one key of one
card, so a model the key may not use does not bench the key's other models. A link that hit
its quota rests five minutes, a provider that did not answer rests half an hour, a refused key
or a missing model rests six hours, and when the provider says how long to wait
("Retry-After", "try again in 20s") that wins. A resting link is skipped while another key or
card can answer; once everything rests, the one that wakes first is still tried, because a
reply must not fail only because Eve was being careful.

A chat moves to the next card only on a limit or a refused sign-in, as in ma_nguon-mau;
background work also moves on when a provider is down or a model is missing.

Rest marks live in memory: a restart clears them, which at worst costs one failed call.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from eve.core.log import redact_text
from eve.providers.base import ProviderError

REST_LIMIT_S = 5 * 60
REST_DOWN_S = 30 * 60
REST_AUTH_S = 6 * 3600
REST_MAX_S = 6 * 3600
#: Kinds after which background work tries the next link.
SWITCH_KINDS = frozenset({"limit", "auth", "down", "model"})
#: Kinds after which a chat answer moves to the next card (before any text).
CHAT_SWITCH_KINDS = frozenset({"limit", "auth"})

_RETRY_AFTER = re.compile(
    r"retry[- ]?after\D{0,5}(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|m|min|minutes?)?", re.I
)
_TRY_AGAIN = re.compile(
    r"try again in\s*(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|m|min|minutes?|h|hours?)", re.I
)
_AUTH_WORDS = (
    "unauthorized",
    "forbidden",
    "invalid api key",
    "invalid_api_key",
    "invalid x-api-key",
    "authentication",
    "not logged in",
    "please run /login",
    "oauth token has expired",
    "token expired",
    "permission",
    "no access",
)
_LIMIT_WORDS = (
    "rate limit",
    "rate_limit",
    "usage limit",
    "quota",
    "too many requests",
    "resource_exhausted",
    "limit reached",
    "insufficient balance",
    "credit balance is too low",
)
_DOWN_WORDS = (
    "overloaded",
    "timed out",
    "timeout",
    "unavailable",
    "bad gateway",
    "could not reach",
    "took too long",
)


def _seconds(number: str, unit: str | None) -> float:
    value = float(number)
    unit = (unit or "s").lower()
    if unit == "ms":
        return value / 1000
    if unit.startswith("h"):
        return value * 3600
    if unit.startswith("m"):
        return value * 60
    return value


def retry_after_from(text: str) -> float | None:
    """The wait the provider asked for in ``text``, in seconds, or None."""
    for rx in (_RETRY_AFTER, _TRY_AGAIN):
        found = rx.search(text or "")
        if found:
            return max(1.0, _seconds(found.group(1), found.group(2)))
    return None


#: The longest provider reason kept for the owner to read under a failed answer.
REASON_MAX = 240
_SPACES = re.compile(r"\s+")
_CONTROL = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\u061c\u180e\u200b-\u200f\u2028-\u202e\u2066-\u2069\ue000-\uf8ff]"
)


def reason_from_body(body: str | None) -> str:
    """The provider's own words for an error, short and safe to show the owner (M12).

    Read from the usual JSON shapes (``error.message``, ``error`` as text, ``detail``,
    ``message``); a plain-text body is used as it is, an HTML page (a proxy or a block page)
    gives nothing. Secrets are masked, control and bidi characters dropped, the length capped.
    """
    text = (body or "").strip()
    if not text:
        return ""
    found = ""
    try:
        value = json.loads(text)
    except ValueError:
        value = None
        if not text.startswith("<"):
            found = text
    if isinstance(value, dict):
        found = _reason_in(value)
    elif isinstance(value, str):
        found = value
    found = _CONTROL.sub("", _SPACES.sub(" ", found)).strip()
    found = redact_text(found)
    if len(found) > REASON_MAX:
        found = found[: REASON_MAX - 1].rstrip() + "…"
    return found


def _reason_in(value: dict[str, object]) -> str:
    for key in ("error", "detail", "message", "error_description"):
        item = value.get(key)
        if isinstance(item, str) and item.strip():
            return item
        if isinstance(item, dict):
            for inner in ("message", "detail", "code", "type"):
                got = item.get(inner)
                if isinstance(got, str) and got.strip():
                    return got
    return ""


def kind_from_status(status: int) -> str:
    """Error kind of an HTTP status."""
    if status == 429:
        return "limit"
    if status in {401, 403}:
        return "auth"
    if status == 404:
        return "model"  # the model is not there for this key: another card may have it
    if status in {408, 500, 502, 503, 504, 529}:
        return "down"
    if 400 <= status < 500:
        return "request"
    return "other"


def kind_from_text(text: str) -> str:
    """Error kind of a provider message (Claude Code and gateways that say it in words)."""
    low = (text or "").lower()
    if any(w in low for w in _LIMIT_WORDS) or re.search(r"\b429\b", low):
        return "limit"
    if any(w in low for w in _AUTH_WORDS) or re.search(r"\b(401|403)\b", low):
        return "auth"
    if any(w in low for w in _DOWN_WORDS) or re.search(r"\b(502|503|504|529)\b", low):
        return "down"
    return "other"


def rest_seconds(error: ProviderError) -> float:
    """How long the key that failed with ``error`` rests; 0 when it says nothing about it."""
    if error.retry_after:
        return min(REST_MAX_S, max(1.0, error.retry_after))
    return {
        "limit": REST_LIMIT_S,
        "down": REST_DOWN_S,
        "auth": REST_AUTH_S,
        "model": REST_AUTH_S,
    }.get(error.kind, 0.0)


@dataclass(frozen=True)
class Rest:
    """Why and until when (epoch seconds) one link rests."""

    until: float
    kind: str


class RestBook:
    """Which links rest right now. A link is ``provider`` + account id + model; thread-safe."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._rests: dict[tuple[str, str, str], Rest] = {}

    def rest(
        self,
        provider: str,
        account: str,
        model: str,
        seconds: float,
        kind: str,
        *,
        most: float = REST_MAX_S,
    ) -> None:
        """Rest one link for ``seconds``, at most ``most``. A longer rest already set is kept."""
        if seconds <= 0:
            return
        until = self._clock() + min(seconds, most)
        key = (provider, account, model)
        with self._lock:
            old = self._rests.get(key)
            if old is None or old.until < until:
                self._rests[key] = Rest(until, kind)

    def wake(self, provider: str, account: str | None = None) -> None:
        """Forget the rests of one key, or of every key of a provider (after a new test)."""
        with self._lock:
            for key in list(self._rests):
                if key[0] == provider and (account is None or key[1] == account):
                    del self._rests[key]

    def resting(
        self,
        provider: str,
        account: str,
        model: str | None = None,
        *,
        kinds_but: str | None = None,
    ) -> Rest | None:
        """The rest of one link, or None when it may be used now. Without ``model``: the
        longest rest of any model on that key (for the Models page), ``kinds_but`` left out."""
        now = self._clock()
        with self._lock:
            for key in [k for k, r in self._rests.items() if r.until <= now]:
                del self._rests[key]
            if model is not None:
                return self._rests.get((provider, account, model))
            rests = [
                r
                for k, r in self._rests.items()
                if k[:2] == (provider, account) and r.kind != kinds_but
            ]
            return max(rests, key=lambda r: r.until) if rests else None
