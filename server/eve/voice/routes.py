# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Voice API (5E): Cài đặt > Giọng nói, the chat box's microphone and "Đọc to".

``POST /api/voice/transcribe`` takes the recording itself as the request body (its type in
``Content-Type``), read in memory up to a fixed size and dropped once the words are back.
``POST /api/voice/speak`` answers with the audio of the text it was given."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.channels.base import ascii_int
from eve.core.errors import EveError, PermissionDeniedError
from eve.state import CoreState, get_core
from eve.voice.ears import MAX_AUDIO_BYTES
from eve.voice.mouth import MAX_SPEAK
from eve.voice.service import VoiceService, VoiceView
from eve.voice.settings import FPT_VOICES, VoiceSettings

router = APIRouter(tags=["voice"])
CoreDep = Annotated[CoreState, Depends(get_core)]


class PayloadTooLargeError(EveError):
    status_code = 413
    code = "payload_too_large"


class VoiceOut(BaseModel):
    settings: VoiceSettings
    #: Speech-to-text cards connected now, in the order they are tried.
    ears: list[str]
    fpt_key: bool
    fpt_hint: str | None
    fpt_voices: list[str]
    piper_voices: list[str]
    max_seconds: int

    @classmethod
    def of(cls, view: VoiceView) -> VoiceOut:
        return cls(
            settings=view.settings,
            ears=view.ears,
            fpt_key=view.fpt_key,
            fpt_hint=view.fpt_hint,
            fpt_voices=list(FPT_VOICES),
            piper_voices=view.piper_voices,
            max_seconds=view.max_seconds,
        )


class FptKeyIn(BaseModel):
    value: str = Field(min_length=8, max_length=200, pattern=r"^[A-Za-z0-9_\-]+$")


class HeardOut(BaseModel):
    text: str
    card: str


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SPEAK * 4)


def _voice(core: CoreState) -> VoiceService:
    return core.voice


def _owner(info: SessionDep) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner changes voice settings")


@router.get("/api/voice")
def get_voice(core: CoreDep, info: SessionDep) -> VoiceOut:
    return VoiceOut.of(_voice(core).view())


@router.put("/api/voice/settings")
def put_settings(body: VoiceSettings, core: CoreDep, info: SessionDep) -> VoiceOut:
    _owner(info)
    return VoiceOut.of(_voice(core).save(body, info.username))


@router.put("/api/voice/fpt-key")
def put_fpt_key(body: FptKeyIn, core: CoreDep, info: SessionDep) -> VoiceOut:
    _owner(info)
    return VoiceOut.of(_voice(core).set_fpt_key(body.value.strip(), info.username))


@router.delete("/api/voice/fpt-key")
def delete_fpt_key(core: CoreDep, info: SessionDep) -> VoiceOut:
    _owner(info)
    return VoiceOut.of(_voice(core).clear_fpt_key(info.username))


async def _read_audio(request: Request) -> bytes:
    declared = ascii_int(request.headers.get("content-length", ""))
    if declared is not None and declared > MAX_AUDIO_BYTES:
        raise PayloadTooLargeError("the recording is too big", limit=MAX_AUDIO_BYTES)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_AUDIO_BYTES:
            raise PayloadTooLargeError("the recording is too big", limit=MAX_AUDIO_BYTES)
        body += chunk
    return bytes(body)


@router.post("/api/voice/transcribe")
async def transcribe(
    request: Request, core: CoreDep, state: StateDep, info: SessionDep
) -> HeardOut:
    voice = _voice(core)
    # The limit is checked before a byte of the recording is read.
    voice.check_rate(info.user_id, "transcribe")
    audio = await _read_audio(request)
    heard = await voice.transcribe(
        audio,
        request.headers.get("content-type", ""),
        user_id=info.user_id,
        actor=info.username,
        registry=state.chat.registry,
        counted=True,
    )
    return HeardOut(text=heard.text, card=heard.card)


@router.post("/api/voice/speak")
async def speak(body: SpeakIn, core: CoreDep, info: SessionDep) -> Response:
    speech = await _voice(core).speak(body.text, user_id=info.user_id, actor=info.username)
    return Response(
        content=speech.audio,
        media_type=speech.media_type,
        headers={"Cache-Control": "no-store"},
    )
