# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Reading answers aloud on the server (5E, V1): FPT.AI and Piper.

The browser's own voice needs nothing from here. FPT.AI is a Vietnamese text-to-speech service
with its own key (a free allowance each month, then prepaid packs): the text goes to FPT.AI,
which answers with the address of an MP3 file that is ready a moment later. Piper is an open
voice that runs inside the server: nothing leaves the machine. Only the text to read is sent,
never the chat around it. Written for Eve, no code copied.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from eve.core import hostos
from eve.core.errors import EveError
from eve.providers.http import make_client

logger = logging.getLogger(__name__)

FPT_URL = "https://api.fpt.ai/hmi/tts/v5"
FPT_KEY = "voice.fpt.api_key"
#: Longest text one call reads (the web app sends a long answer in parts).
MAX_SPEAK = 2000
#: FPT.AI reads 3 to 5000 characters at a time.
FPT_MIN = 3
#: The MP3 is usually ready in 1-5 s; give up after this long.
FPT_WAIT = 40.0
MAX_AUDIO = 20 * 1024 * 1024
PIPER_SECONDS = 90.0


class SpeakError(EveError):
    """Reading aloud failed (no key, service refused, Piper missing)."""

    status_code = 409
    code = "speak_failed"


def speakable(text: str) -> str:
    """Text worth reading aloud: code blocks, links and Markdown marks left out."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\[\]]*\]\([^()]*\)", " ", text)
    text = re.sub(r"\[([^\[\]]+)\]\([^()]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"[*_~|#]+", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()[:MAX_SPEAK]


def _fpt_file(url: object) -> str:
    """The MP3 address FPT.AI gave, only on FPT.AI's own HTTPS hosts."""
    if not isinstance(url, str):
        raise SpeakError("FPT.AI gave no audio")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        raise SpeakError("FPT.AI gave an unexpected address") from None
    if parts.scheme != "https" or parts.username or port not in (None, 443):
        raise SpeakError("FPT.AI gave an unexpected address")
    if not (host == "fpt.ai" or host.endswith(".fpt.ai")):
        raise SpeakError("FPT.AI gave an unexpected address")
    return url


class FptVoice:
    """FPT.AI text to speech, version 5."""

    def __init__(
        self,
        key: Callable[[], str | None],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._key = key
        self._transport = transport
        self._sleep = sleep
        self._clock = clock

    def ready(self) -> bool:
        return bool(self._key())

    async def speak(self, text: str, *, voice: str, speed: int) -> bytes:
        key = self._key()
        if not key:
            raise SpeakError("add the FPT.AI key in Settings > Voice first")
        if len(text) < FPT_MIN:
            text = text.ljust(FPT_MIN, ".")
        async with make_client(30.0, self._transport) as client:
            response = await client.post(
                FPT_URL,
                headers={
                    "api-key": key,
                    "voice": voice,
                    "speed": str(speed),
                    "format": "mp3",
                    "Content-Type": "text/plain; charset=utf-8",
                },
                content=text.encode("utf-8"),
            )
            if response.status_code in (401, 403):
                raise SpeakError("FPT.AI refused the key", reason="key")
            if response.status_code == 429:
                raise SpeakError("FPT.AI limit reached", reason="limit")
            if response.status_code >= 400:
                raise SpeakError("FPT.AI did not answer", reason="service")
            try:
                payload = response.json()
            except json.JSONDecodeError:
                raise SpeakError("FPT.AI did not answer", reason="service") from None
            if not isinstance(payload, dict) or payload.get("error") not in (0, "0"):
                # FPT.AI answers 200 with an error number when the allowance is used up.
                raise SpeakError("FPT.AI refused the text", reason="refused")
            url = _fpt_file(payload.get("async"))
            # One deadline for the whole wait, requests included.
            deadline = self._clock() + FPT_WAIT
            step = 0.5
            while self._clock() < deadline:
                left = max(1.0, deadline - self._clock())
                async with client.stream("GET", url, timeout=min(30.0, left)) as got:
                    if got.status_code == 200:
                        audio = bytearray()
                        async for chunk in got.aiter_bytes():
                            audio += chunk
                            if len(audio) > MAX_AUDIO:
                                raise SpeakError("FPT.AI audio too big")
                        if audio:
                            return bytes(audio)
                    elif got.status_code not in (403, 404):
                        raise SpeakError("FPT.AI audio not available", reason="service")
                await self._sleep(step)
                step = min(2.0, step * 1.5)
        raise SpeakError("FPT.AI took too long", reason="slow")


class PiperVoice:
    """Piper voices installed in the server image (``<name>.onnx`` files)."""

    def __init__(self, binary: Path, voices_dir: Path) -> None:
        self._binary = binary
        self._dir = voices_dir
        # One at a time: a voice takes 100-200 MB of memory while it reads.
        self._one = asyncio.Semaphore(1)

    def voices(self) -> list[str]:
        if not (self._binary.is_file() and os.access(self._binary, os.X_OK)):
            return []
        if not self._dir.is_dir():
            return []
        return sorted(
            p.name[: -len(".onnx")]
            for p in self._dir.glob("*.onnx")
            if p.is_file() and p.with_name(p.name + ".json").is_file()
        )

    async def speak(self, text: str, *, voice: str, rate: float) -> bytes:
        names = self.voices()
        if not names:
            raise SpeakError("Piper is not installed on this server", reason="missing")
        name = voice if voice in names else names[0]
        model = self._dir / f"{name}.onnx"
        async with self._one:
            with tempfile.TemporaryDirectory(prefix="eve-piper-") as tmp:
                out = Path(tmp) / "speech.wav"
                proc = await asyncio.create_subprocess_exec(
                    *hostos.program(self._binary),
                    "--model",
                    str(model),
                    "--output_file",
                    str(out),
                    "--length_scale",
                    f"{1.0 / rate:.2f}",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    start_new_session=True,
                    # Nothing of Eve's own environment (keys, data paths) reaches Piper.
                    env={
                        **hostos.system_env(tmp),
                        "PATH": str(self._binary.parent),
                        "HOME": tmp,
                        "LANG": "C.UTF-8",
                    },
                    cwd=tmp,
                )
                try:
                    await asyncio.wait_for(
                        proc.communicate(text.replace("\n", " ").encode("utf-8") + b"\n"),
                        PIPER_SECONDS,
                    )
                except TimeoutError:
                    await _stop(proc)
                    raise SpeakError("Piper took too long", reason="slow") from None
                except BaseException:
                    # Cancelled (request gone, shutdown): Piper must not go on reading alone.
                    await _stop(proc)
                    raise
                if proc.returncode != 0 or not out.is_file():
                    raise SpeakError("Piper could not read this text", reason="service")
                data = out.read_bytes()
        if not data or len(data) > MAX_AUDIO:
            raise SpeakError("Piper could not read this text", reason="service")
        return data


async def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await asyncio.shield(proc.wait())
