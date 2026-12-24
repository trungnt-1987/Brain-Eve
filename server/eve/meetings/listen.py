# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Sends one stretch of a meeting to Gemini Transcribe and reads the answer (v0.1.30).

The owner's own Gemini keys are used, one after the other. The sound goes to Google in the
request and nowhere else; neither the sound nor the words are ever logged. What went wrong is
told apart, because each kind asks for something else: a used-up quota waits for the next day, a
refused key needs the owner, a service that is down is tried again soon.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from eve.core.errors import EveError
from eve.meetings.speech import Turn, read_answer
from eve.providers.base import ProviderError
from eve.providers.failover import rest_seconds
from eve.providers.gemini import GEMINI_URL
from eve.providers.http import make_client, raise_for_status
from eve.providers.service import ModelsService

logger = logging.getLogger("eve.meetings")

CARD = "gemini"
#: The service takes 15 minutes with voices told apart; about 20 MB in one request.
MAX_MS = 15 * 60 * 1000
TIMEOUT = 300.0
#: Names and terms sent along.
MAX_VOCABULARY = 200
#: A key that just failed for another reason than its quota does not cut short the wait of others.
FAILED_REST = {"down": 60.0, "key_refused": 600.0, "no_model": 600.0}
#: Google answers 400, not 401, to a key that is wrong or has run out.
_DAY_S = 24 * 3600
_BAD_KEY = ("API_KEY_INVALID", "API key not valid", "API key expired")
#: Google counts a day of free requests in this time zone.
_QUOTA_ZONE = ZoneInfo("America/Los_Angeles")


class ListenError(EveError):
    """The stretch was not heard. ``code`` says why, ``again_at`` when to try next (epoch)."""

    status_code = 409

    def __init__(self, code: str, again_at: float | None = None) -> None:
        super().__init__(f"the recording was not heard: {code}", reason=code)
        self.code = code
        self.again_at = again_at


@dataclass(frozen=True)
class Heard:
    """The answer for one stretch."""

    turns: list[Turn]
    model: str
    tokens_in: int
    tokens_out: int


def next_quota_day(now: float) -> float:
    """When the free requests of the day come back, a few minutes added."""
    here = datetime.fromtimestamp(now, _QUOTA_ZONE)
    tomorrow = (here + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return tomorrow.timestamp()


def _quota_wait(error: ProviderError, now: float) -> float:
    """When a key that is out of quota can be used again."""
    try:
        details = json.loads(error.body or "")["error"]["details"]
    except (ValueError, KeyError, TypeError):
        details = []
    for item in details if isinstance(details, list) else []:
        if not isinstance(item, dict):
            continue
        for broken in item.get("violations") or []:
            if isinstance(broken, dict) and "PerDay" in str(broken.get("quotaId", "")):
                return next_quota_day(now)
        delay = str(item.get("retryDelay", "")).removesuffix("s")
        if delay.replace(".", "", 1).isdigit():
            return now + max(5.0, float(delay))
    return now + max(60.0, rest_seconds(error))


class Listener:
    """Hears stretches with the owner's Gemini keys."""

    def __init__(
        self,
        models: ModelsService,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._models = models
        self.model = model
        self._transport = transport
        self._clock = clock
        #: Account to the time from which it counts as free again.
        self._failed: dict[str, float] = {}

    def _accounts(self) -> list[tuple[str, float]]:
        return [
            (account, until)
            for account, until in self._models.usable(CARD, model=self.model)
            if account is not None
        ]

    def ready(self) -> bool:
        """Whether a Gemini key is connected at all (it may be out of quota today)."""
        return bool(self._accounts())

    def free(self) -> bool:
        """Whether a key can hear now: not out of quota, and it did not just fail."""
        now = self._clock()
        return any(
            max(until, self._failed.get(account, 0.0)) <= now for account, until in self._accounts()
        )

    async def hear(self, mp3: bytes, offset: int, length: int, words: Sequence[str]) -> Heard:
        """The turns in ``length`` ms of sound that begin ``offset`` ms into the meeting."""
        accounts = self._accounts()
        if not accounts:
            raise ListenError("no_key")
        now = self._clock()
        last: ListenError | None = None
        for account, until in accounts:
            if until > now:
                last = _sooner(last, ListenError("quota", until))
                continue
            key = self._models.credential(CARD, account)
            if not key:
                continue
            try:
                heard = await self._ask(key, mp3, offset, length, words)
            except ProviderError as exc:
                failed = self._understand(exc, account)
            except (httpx.HTTPError, ValueError, ArithmeticError, RecursionError) as exc:
                logger.warning("meeting not heard", extra={"error": type(exc).__name__})
                failed = ListenError("down", now + 60)
            else:
                self._failed.pop(account, None)
                return heard
            if failed.code in FAILED_REST:
                self._failed[account] = self._clock() + FAILED_REST[failed.code]
            if failed.code == "refused_sound":
                raise failed  # another key would get the same answer
            last = _sooner(last, failed)
        raise last or ListenError("no_key")

    def _understand(self, error: ProviderError, account: str) -> ListenError:
        now = self._clock()
        logger.warning(
            "meeting not heard", extra={"status": error.details.get("status"), "kind": error.kind}
        )
        if error.kind == "limit":
            again = _quota_wait(error, now)
            # Until the very hour the free requests are back, for every meeting that waits.
            self._models.rest.rest(CARD, account, self.model, again - now, "limit", most=_DAY_S)
            return ListenError("quota", again)
        if error.kind == "auth" or any(sign in (error.body or "") for sign in _BAD_KEY):
            return ListenError("key_refused")
        if error.kind == "model":
            return ListenError("no_model")
        if error.kind == "request":
            return ListenError("refused_sound")
        return ListenError("down", now + 60)

    async def _ask(
        self, key: str, mp3: bytes, offset: int, length: int, words: Sequence[str]
    ) -> Heard:
        config: dict[str, Any] = {"mode": "VERBATIM", "diarization": True, "wordTimestamp": True}
        if words:
            config["customVocabulary"] = list(words[:MAX_VOCABULARY])
        sound = {"mimeType": "audio/mpeg", "data": base64.b64encode(mp3).decode("ascii")}
        body = {
            "contents": [{"role": "user", "parts": [{"inlineData": sound}]}],
            "generationConfig": {"audioTranscriptionConfig": config},
        }
        url = f"{GEMINI_URL}/models/{quote(self.model, safe='-._')}:generateContent"
        async with make_client(TIMEOUT, self._transport) as client:
            response = await client.post(url, headers={"x-goog-api-key": key}, json=body)
            await raise_for_status(response, CARD)
            payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("unexpected answer")
        feedback = payload.get("promptFeedback")
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise ListenError("refused_sound")
        used = payload.get("usageMetadata")
        used = used if isinstance(used, dict) else {}
        return Heard(
            read_answer(payload, offset, length),
            self.model,
            _count(used.get("promptTokenCount")),
            _count(used.get("candidatesTokenCount")),
        )


def _count(value: Any) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def _sooner(a: ListenError | None, b: ListenError) -> ListenError:
    """The failure that lets the work go on first."""
    if a is None or (b.again_at or float("inf")) < (a.again_at or float("inf")):
        return b
    return a
