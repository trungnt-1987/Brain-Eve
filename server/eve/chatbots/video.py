# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Read a customer's video or voice message with ffmpeg (v0.1.32).

A Model cannot watch a video, so it gets pictures: up to 12 frames spread evenly over at most
3 minutes, three to a picture so that text on a filmed screen stays readable, plus the words of
the sound track.

The files come from strangers. ffmpeg therefore runs exactly as for meetings
(:mod:`eve.meetings.limited`): a process of its own with hard limits on memory and time, no
environment, no network, no file it may write, and only the format Eve recognised by itself. A
file has ``WORK_SECONDS`` in all; :mod:`eve.chatbots.look` reads one at a time on the whole
server, so a row of videos cannot take every core.
"""

from __future__ import annotations

import io
import math
import os
import re
import shutil
import subprocess  # nosec B404
import sys
import threading
import time
from dataclasses import dataclass

from eve.core import hostos
from eve.meetings.audio import (
    Converter,
    SoundError,
    StoppedError,
    _in_memory,
    hand_over,
    recognise,
    source_of,
)

#: A longer video is read up to here, and the customer is told.
VIDEO_MAX_SECONDS = 180
VOICE_MAX_SECONDS = 600
MAX_FRAMES = 12
MIN_FRAMES = 3
#: One frame every so many seconds in a short video.
FRAME_EVERY = 5.0
PER_SHEET = 3
SHEET_SIDE = 1568
#: Video formats Eve reads: MP4/MOV and WebM/MKV.
VIDEO_KINDS = frozenset({"mov", "matroska"})
#: For one file in all, whatever it takes to read it.
WORK_SECONDS = 90.0

_DURATION = re.compile(rb"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)")


class MediaReadError(Exception):
    """The file cannot be read; ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Watched:
    """What a video gave: pictures (JPEG), seconds between two frames, length, sound (MP3)."""

    sheets: list[bytes]
    every: float
    seconds: float
    sound: bytes
    #: There may be a sound, but it could not be taken out.
    mute: bool = False


def _run(program: str, args: list[str], fd: int, ends: float) -> tuple[bytes, bytes]:
    found = shutil.which(program)
    if found is None:
        raise MediaReadError("no_program")
    command = [sys.executable, "-I", "-B", "-m", "eve.meetings.limited", os.path.abspath(found)]
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603  # fixed argv, no shell
            [*command, "-nostdin", "-hide_banner", *args],
            capture_output=True,
            env=hostos.bare_env(),
            cwd=hostos.bare_folder(),
            **hand_over(fd),
            timeout=max(0.1, ends - time.monotonic()),
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise MediaReadError("too_slow") from None
    return done.stdout, done.stderr


def frame_plan(seconds: float | None) -> tuple[int, float]:
    """How many frames to take and how far apart."""
    if not seconds or seconds <= 0:
        return MAX_FRAMES, VIDEO_MAX_SECONDS / MAX_FRAMES  # the length is not written in the file
    span = min(seconds, VIDEO_MAX_SECONDS)
    count = max(MIN_FRAMES, min(MAX_FRAMES, math.ceil(span / FRAME_EVERY)))
    return count, span / count


def _split(stream: bytes) -> list[bytes]:
    """The JPEG pictures of an ``image2pipe`` stream."""
    parts = stream.split(b"\xff\xd9\xff\xd8")
    out = []
    for index, part in enumerate(parts):
        whole = part if index == 0 else b"\xff\xd8" + part
        out.append(whole if index == len(parts) - 1 else whole + b"\xff\xd9")
    return [p for p in out if p.startswith(b"\xff\xd8")]


def sheets(frames: list[bytes]) -> list[bytes]:
    """The frames three to a picture: side by side when filmed upright, else one above another."""
    from PIL import Image

    out: list[bytes] = []
    for start in range(0, len(frames), PER_SHEET):
        try:
            images = [Image.open(io.BytesIO(f)).convert("RGB") for f in frames[start:][:PER_SHEET]]
        except (OSError, ValueError, Image.DecompressionBombError):
            raise MediaReadError("unreadable") from None
        gap = 6
        if images[0].height > images[0].width:
            width = sum(i.width for i in images) + gap * (len(images) - 1)
            sheet = Image.new("RGB", (width, max(i.height for i in images)), "white")
            left = 0
            for image in images:
                sheet.paste(image, (left, 0))
                left += image.width + gap
        else:
            height = sum(i.height for i in images) + gap * (len(images) - 1)
            sheet = Image.new("RGB", (max(i.width for i in images), height), "white")
            top = 0
            for image in images:
                sheet.paste(image, (0, top))
                top += image.height + gap
        sheet.thumbnail((SHEET_SIDE, SHEET_SIDE), Image.Resampling.LANCZOS)
        done = io.BytesIO()
        sheet.save(done, format="JPEG", quality=85)
        out.append(done.getvalue())
    return out


def to_mp3(program: str, data: bytes, max_seconds: int, ends: float) -> bytes:
    """The sound of a file as MP3; ``MediaReadError("no_audio")`` when it has none."""
    kind = recognise(data[:16])
    if kind is None:
        raise MediaReadError("unreadable")
    pieces: list[bytes] = []
    converter = Converter(program)
    late = threading.Timer(max(0.1, ends - time.monotonic()), converter.stop)
    late.daemon = True
    late.start()
    try:
        converter.convert(
            kind, (data,), len(data), pieces.append, max_seconds=max_seconds, lenient=True
        )
    except StoppedError:
        raise MediaReadError("too_slow") from None
    except SoundError as exc:
        raise MediaReadError(exc.code) from None
    finally:
        late.cancel()
    return b"".join(pieces)


def read_voice(program: str, data: bytes) -> bytes:
    """A voice message as MP3. Blocking: call it from a worker thread."""
    return to_mp3(program, data, VOICE_MAX_SECONDS, time.monotonic() + WORK_SECONDS)


def watch(program: str, data: bytes) -> Watched:
    """Frames and sound of a video. Blocking: call it from a worker thread."""
    kind = recognise(data[:16])
    if kind not in VIDEO_KINDS:
        raise MediaReadError("unreadable")
    ends = time.monotonic() + WORK_SECONDS
    try:
        with _in_memory((data,), len(data)) as fd:
            name = source_of(fd)
            source = ["-protocol_whitelist", name.partition(":")[0], "-threads", "1", "-f", kind]
            source += ["-i", name]
            _, said = _run(program, ["-v", "info", *source], fd, ends)
            found = _DURATION.search(said)
            seconds = int(found[1]) * 3600 + int(found[2]) * 60 + float(found[3]) if found else None
            count, every = frame_plan(seconds)
            # The middle of each stretch, not its first moment (often black or blurred).
            shape = (
                f"fps=1/{every:.3f}:round=near,"
                "scale=w='if(gte(iw,ih),min(iw,936),-2)':h='if(gte(iw,ih),-2,min(ih,1568))'"
            )
            raw, _ = _run(
                program,
                ["-v", "error", *source, "-map", "0:v:0", "-an", "-sn", "-dn",
                 "-t", str(VIDEO_MAX_SECONDS), "-vf", shape, "-frames:v", str(count),
                 "-c:v", "mjpeg", "-q:v", "3", "-threads", "1", "-f", "image2pipe", "pipe:1"],
                fd,
                ends,
            )  # fmt: skip
    except SoundError as exc:
        raise MediaReadError(exc.code) from None
    frames = _split(raw) if raw else []
    if not frames:
        raise MediaReadError("unreadable")
    mute = False
    try:
        sound = to_mp3(program, data, VIDEO_MAX_SECONDS, ends)
    except MediaReadError as exc:
        # A video without sound is still worth looking at.
        sound, mute = b"", exc.code != "no_audio"
    return Watched(sheets(frames), every, seconds or 0.0, sound, mute)
