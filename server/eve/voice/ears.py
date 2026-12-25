# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Speech to text (5E, G6): a recording from the chat box becomes words.

The owner's own cards are tried in a fixed order: the ChatGPT sign-in, then the OpenAI, Groq and
Gemini keys, each account of a card in the card's order. The first one that answers wins. The
recording is held in memory for this call only and is sent to that one service; it is never
written to disk or logged. Services sometimes "hear" stock phrases in silence (a channel
sign-off, subtitle credits): a short answer that is only such a phrase is dropped, so silence
gives an empty box instead of a stray sentence.

The ChatGPT step uses the same ``backend-api`` the ChatGPT apps use, as ma_nguon-mau does: **not yet
an official API**, it may change or close at any time. Written for Eve, no code copied.
"""

from __future__ import annotations

import base64
import logging
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from eve.core.errors import EveError
from eve.providers.base import ProviderError
from eve.providers.chatgpt_auth import ChatGPTTokens, valid_tokens
from eve.providers.gemini import GEMINI_URL
from eve.providers.http import make_client
from eve.providers.service import ModelsService
from eve.voice.settings import VoiceSettings

logger = logging.getLogger(__name__)

TRANSCRIBE_URL = "https://chatgpt.com/backend-api/transcribe"
OPENAI_URL = "https://api.openai.com/v1/audio/transcriptions"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
#: Recordings the chat box sends, by their type without parameters.
AUDIO_TYPES = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
#: A 5-minute recording is about 1-5 MB; 25 MB is what the services take at most.
MAX_AUDIO_BYTES = 25 * 1024 * 1024
#: Gemini's inline audio limit (about 20 MB after base64).
GEMINI_MAX_BYTES = 14 * 1024 * 1024
TIMEOUT = 120.0
MAX_TEXT = 20_000
#: Stock phrases speech-to-text "hears" in silence (Vietnamese and English videos).
PHANTOMS = (
    "hay subscribe cho kenh",
    "dang ky kenh",
    "nhan chuong",
    "cam on cac ban da theo doi",
    "cam on cac ban da xem",
    "hen gap lai cac ban",
    "ghien mi go",
    "la la school",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subtitles by",
    "amara.org",
)
GEMINI_PROMPT = (
    "Write down exactly what is said in this recording, in the language spoken, with normal "
    "punctuation. Write only the words spoken: no title, no notes, no translation. If nothing "
    "is said, answer with nothing."
)


class VoiceUnavailableError(EveError):
    """No speech-to-text card is connected, or none could answer."""

    status_code = 409
    code = "voice_unavailable"


class AudioRejectedError(EveError):
    """The recording is empty, too big or of a type the chat box never sends."""

    status_code = 400
    code = "audio_rejected"


@dataclass(frozen=True)
class Heard:
    text: str
    #: The card that answered (``chatgpt``, ``openai``, ``groq``, ``gemini``).
    card: str


def audio_kind(content_type: str) -> str:
    """The file extension for a recording's type; refuses any other type."""
    base = content_type.split(";", 1)[0].strip().lower()
    ext = AUDIO_TYPES.get(base)
    if ext is None:
        raise AudioRejectedError("this kind of recording is not accepted")
    return ext


def _fold(text: str) -> str:
    """Lower case without accents, for comparing phrases."""
    text = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w.\s]", " ", text)).strip()


def clean_heard(text: str) -> str:
    """The words to put in the chat box: trimmed, and empty for silence."""
    text = (text or "").strip()[:MAX_TEXT]
    if not re.search(r"\w", text):
        return ""
    folded = _fold(text)
    if len(folded) <= 90 and any(p in folded for p in PHANTOMS):
        return ""
    return text


class Ears:
    """Turns a recording into words with the owner's connected cards."""

    def __init__(
        self,
        models: ModelsService,
        *,
        gemini_model: str,
        openai_model: str,
        groq_model: str,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._models = models
        self._gemini_model = gemini_model
        self._openai_model = openai_model
        self._groq_model = groq_model
        self._transport = transport
        self._clock = clock

    def available(self) -> list[str]:
        """Speech-to-text cards that have an account now, in the fixed order."""
        from eve.voice.settings import EARS

        return [card for card in EARS if self._accounts(card)]

    def _accounts(self, card: str) -> list[str]:
        # A resting key (out of quota, refused) is skipped; the rest of a chat model that is
        # not there says nothing about the key and does not switch hearing off (QA2-009).
        now = self._clock()
        return [
            account
            for account, until in self._models.usable_keys(card)
            if account is not None and until <= now
        ]

    def _gemini_models(self) -> list[str]:
        """The model the Gemini card runs now (the owner's pick or a default the account
        really has), then the built-in name (QA2-004: only the built-in name was asked, and
        Google answers 404 for it with a new key)."""
        return list(
            dict.fromkeys(m for m in (self._models.default_for("gemini"), self._gemini_model) if m)
        )

    async def transcribe(self, audio: bytes, content_type: str, settings: VoiceSettings) -> Heard:
        ext = audio_kind(content_type)
        if not audio:
            raise AudioRejectedError("the recording is empty")
        if len(audio) > MAX_AUDIO_BYTES:
            raise AudioRejectedError("the recording is too big")
        mime = content_type.split(";", 1)[0].strip().lower()
        tried = 0
        last: str = ""
        for card in settings.ears:
            for account in self._accounts(card):
                tried += 1
                try:
                    text = await self._one(card, account, audio, mime, ext, settings.language)
                except (EveError, httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
                    # Never the recording or the words: the card, the account and the kind.
                    last = card
                    logger.warning(
                        "speech to text failed",
                        extra={
                            "card": card,
                            "error": type(exc).__name__,
                            "status": getattr(exc, "details", {}).get("status"),
                        },
                    )
                    continue
                return Heard(text=clean_heard(text), card=card)
        if not tried:
            raise VoiceUnavailableError(
                "no speech-to-text card is connected: sign in to ChatGPT or add an OpenAI, "
                "Groq or Gemini key on the Models page"
            )
        raise VoiceUnavailableError("speech to text did not answer", card=last)

    async def _one(
        self, card: str, account: str, audio: bytes, mime: str, ext: str, language: str
    ) -> str:
        if card == "chatgpt":
            return await self._chatgpt(account, audio, mime, ext, language)
        if card == "gemini":
            return await self._gemini(account, audio, mime, language)
        url, model = (
            (OPENAI_URL, self._openai_model) if card == "openai" else (GROQ_URL, self._groq_model)
        )
        key = self._models.credential(card, account)
        if not key:
            raise ValueError("no key")
        data = {"model": model, "response_format": "json"}
        if language:
            data["language"] = language
        async with make_client(TIMEOUT, self._transport) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {key}"},
                data=data,
                files={"file": (f"recording.{ext}", audio, mime)},
            )
        return _text(response, card)

    async def _chatgpt(self, account: str, audio: bytes, mime: str, ext: str, language: str) -> str:
        raw = self._models.credential("chatgpt", account)
        tokens = ChatGPTTokens.loads(raw)
        store = self._models.token_store("chatgpt", account)
        for attempt in (0, 1):
            tokens = await valid_tokens(
                tokens, store, force=attempt == 1, transport=self._transport, clock=self._clock
            )
            headers = {
                "Authorization": f"Bearer {tokens.access}",
                "originator": "codex_cli_rs",
            }
            if tokens.account_id:
                headers["chatgpt-account-id"] = tokens.account_id
            async with make_client(TIMEOUT, self._transport) as client:
                response = await client.post(
                    TRANSCRIBE_URL,
                    headers=headers,
                    data={"language": language} if language else None,
                    files={"file": (f"recording.{ext}", audio, mime)},
                )
            if response.status_code == 401 and attempt == 0:
                continue
            return _text(response, "chatgpt")
        raise ValueError("unreachable")

    async def _gemini(self, account: str, audio: bytes, mime: str, language: str) -> str:
        if len(audio) > GEMINI_MAX_BYTES:
            # Gemini takes about 20 MB of inline data once encoded: a longer one cannot fit.
            raise ValueError("too big for Gemini")
        key = self._models.credential("gemini", account)
        if not key:
            raise ValueError("no key")
        prompt = GEMINI_PROMPT
        if language == "vi":
            prompt += " The recording is most likely in Vietnamese."
        body: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime,
                                "data": base64.b64encode(audio).decode("ascii"),
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {"temperature": 0},
        }
        response: httpx.Response | None = None
        async with make_client(TIMEOUT, self._transport) as client:
            for model in self._gemini_models():
                url = f"{GEMINI_URL}/models/{quote(model, safe='-._')}:generateContent"
                response = await client.post(url, headers={"x-goog-api-key": key}, json=body)
                if response.status_code != 404:
                    break  # 404: this model is not there for the key, the next name may be
        if response is None or response.status_code >= 400:
            raise ProviderError(
                "gemini speech to text failed",
                provider="gemini",
                kind="other",
                status=response.status_code if response is not None else None,
            )
        payload = response.json()
        candidates = payload.get("candidates") if isinstance(payload, dict) else None
        first = candidates[0] if isinstance(candidates, list) and candidates else {}
        content = first.get("content") if isinstance(first, dict) else None
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            return ""
        return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))


def _text(response: httpx.Response, card: str) -> str:
    if response.status_code >= 400:
        raise ProviderError(
            f"{card} speech to text failed ({response.status_code})", provider=card, kind="other"
        )
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("unexpected answer")
    return str(payload.get("text", ""))
