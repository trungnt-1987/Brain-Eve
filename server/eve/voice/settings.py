# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Giọng nói settings: one JSON document shared by every Brain (5E).

Kept in the Models settings table under its own name, next to the order of use, so no new
table is needed. Only names and choices are kept here: the FPT.AI key is a secret."""

from __future__ import annotations

import logging
import threading
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from eve.core.db import Database
from eve.providers.models import ModelsSettingRecord

logger = logging.getLogger(__name__)

NAME = "voice"
#: Speech to text, always tried in this order (G6); the owner can turn each one off.
EARS = ("chatgpt", "openai", "groq", "gemini")
READERS = ("browser", "fpt", "piper")
#: FPT.AI's voices (northern, central, southern), its own ids.
FPT_VOICES = ("banmai", "thuminh", "leminh", "myan", "lannhi", "linhsan", "giahuy")
#: Longest recording the chat box takes (K4: five minutes).
MAX_SECONDS = 300

Reader = Literal["browser", "fpt", "piper"]


class VoiceSettings(BaseModel):
    """What Cài đặt > Giọng nói shows."""

    #: Speech-to-text cards in use, in :data:`EARS` order.
    ears: list[str] = Field(default_factory=lambda: list(EARS))
    #: Language of the recording ("" lets the service guess).
    language: Literal["vi", "en", ""] = "vi"
    #: Run the words through the background Model to fix punctuation and obvious slips.
    tidy: bool = False
    reader: Reader = "browser"
    #: The browser voice by its name ("" = the browser's Vietnamese voice, if any).
    browser_voice: str = Field(default="", max_length=200)
    fpt_voice: str = "banmai"
    #: FPT.AI speed, -3 (slow) to 3 (fast).
    fpt_speed: int = Field(default=0, ge=-3, le=3)
    #: Piper voice file name without ``.onnx`` ("" = the first one installed).
    piper_voice: str = Field(default="", max_length=100)
    #: Speed of the browser and Piper voices, 0.5 to 2.
    rate: float = Field(default=1.0, ge=0.5, le=2.0)
    #: Read each new answer aloud without pressing "Đọc to".
    auto_read: bool = False

    @field_validator("ears")
    @classmethod
    def _known_ears(cls, value: list[str]) -> list[str]:
        unknown = [e for e in value if e not in EARS]
        if unknown:
            raise ValueError(f"unknown speech-to-text card: {unknown[0]}")
        return [e for e in EARS if e in value]

    @field_validator("fpt_voice")
    @classmethod
    def _known_voice(cls, value: str) -> str:
        if value not in FPT_VOICES:
            raise ValueError("unknown FPT.AI voice")
        return value

    @field_validator("piper_voice")
    @classmethod
    def _plain_name(cls, value: str) -> str:
        if value and (not value.replace("-", "").replace("_", "").isalnum()):
            raise ValueError("a Piper voice is a plain file name")
        return value


class VoiceSettingsStore:
    """Read and save :class:`VoiceSettings` (in memory when there is no database: tests)."""

    def __init__(self, db: Database | None) -> None:
        self._db = db
        self._memory = VoiceSettings()
        self._lock = threading.Lock()

    def get(self) -> VoiceSettings:
        if self._db is None:
            return self._memory.model_copy(deep=True)
        with self._db.session() as session:
            row = session.get(ModelsSettingRecord, NAME)
            data = row.data if row is not None else None
        if data is None:
            return VoiceSettings()
        try:
            return VoiceSettings.model_validate_json(data)
        except ValidationError:
            logger.error("voice settings unreadable; using the defaults")
            return VoiceSettings()

    def save(self, value: VoiceSettings, actor: str | None) -> VoiceSettings:
        with self._lock:
            if self._db is None:
                self._memory = value.model_copy(deep=True)
                return value
            data = value.model_dump_json()
            with self._db.session() as session:
                row = session.get(ModelsSettingRecord, NAME)
                if row is None:
                    session.add(ModelsSettingRecord(name=NAME, data=data, updated_by=actor))
                else:
                    row.data, row.updated_by = data, actor
        return value
