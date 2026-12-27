# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Turn any recording into one simple format, in a separate limited ffmpeg (v0.1.30).

The result is MP3 at a constant 64 kbit/s, one channel, 24 kHz, without the bit reservoir: every
frame is exactly 192 bytes and stands alone. A position in time is therefore a position in bytes
(8000 per second), sounds can be joined end to end, and a stretch can be cut out without reading
the rest.

ffmpeg reads files strangers made, so it runs with hard limits (:mod:`eve.meetings.limited`), no
environment, no network protocol and only the format Eve recognised itself. Sound goes in and
out through pipes; a format whose index is at the end needs a file it can seek in, which then
lives in memory only (``memfd``), never on the disk. Windows has no such file: see
:func:`_in_memory`.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import IO, Any

from eve.core import hostos
from eve.core.errors import EveError

FRAME_BYTES = 192
FRAME_MS = 24
BYTES_PER_SECOND = 8000
#: A sound shorter than this is no recording.
MIN_BYTES = BYTES_PER_SECOND // 2 // FRAME_BYTES * FRAME_BYTES
#: ``mov`` files (m4a, mp4) are read from memory: at most this many bytes.
MAX_IN_MEMORY = 600 * 1024 * 1024
#: Memory that must stay free next to such a file.
_SPARE_MEMORY = 200 * 1024 * 1024
WALL_SECONDS = 3600
#: The same file fails the same way again.
FOR_GOOD = frozenset({"unreadable", "no_audio", "too_long"})
#: First bytes needed by :func:`recognise`.
HEAD_BYTES = 16


class SoundError(EveError):
    """The sound cannot be used. ``code`` says why."""

    status_code = 422

    def __init__(self, code: str) -> None:
        super().__init__(f"recording refused: {code}", reason=code)
        self.code = code


class StoppedError(Exception):
    """The server is shutting down; the work starts again next time."""


def recognise(head: bytes) -> str | None:
    """The ffmpeg format of a file by its first bytes, None when it is no sound Eve reads."""
    if head.startswith(b"\x1aE\xdf\xa3"):
        return "matroska"
    if head[4:8] == b"ftyp":
        return "mov"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return "wav"
    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"#!AMR"):
        return "amr"
    if head.startswith(b"ID3"):
        return "mp3"
    if len(head) > 1 and head[0] == 0xFF:
        if head[1] & 0xF6 == 0xF0:
            return "aac"
        if head[1] & 0xE0 == 0xE0 and head[1] & 0x06:
            return "mp3"
    return None


def _free_memory() -> int | None:
    if (known := hostos.memory_mb()) is not None:
        return known[1] * 1024 * 1024
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


class Converter:
    """Runs one conversion at a time; :meth:`stop` ends it from another thread."""

    def __init__(self, program: str = "ffmpeg") -> None:
        self._program = program
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._stopped = False

    def stop(self) -> None:
        """End the running conversion and refuse new ones."""
        with self._lock:
            self._stopped = True
            process = self._process
        if process is not None:
            process.kill()

    def _command(self, kind: str, source: str, seconds: int) -> list[str]:
        program = shutil.which(self._program)
        if program is None:
            raise SoundError("no_program")
        return [
            sys.executable, "-I", "-B", "-m", "eve.meetings.limited", os.path.abspath(program),
            "-nostdin", "-hide_banner", "-v", "error",
            "-protocol_whitelist", source.partition(":")[0],
            "-threads", "1", "-f", kind, "-i", source,
            "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
            "-t", str(seconds), "-ac", "1", "-ar", "24000", "-c:a", "libmp3lame", "-b:a", "64k",
            "-reservoir", "0", "-write_xing", "0", "-id3v2_version", "0", "-write_id3v1", "0",
            "-threads", "1", "-f", "mp3", "pipe:1",
        ]  # fmt: skip

    def convert(
        self,
        kind: str,
        pieces: Iterable[bytes],
        size: int,
        sink: Callable[[bytes], None],
        *,
        max_seconds: int,
        lenient: bool = False,
    ) -> int:
        """Convert ``pieces`` (one file, cut up) and hand the MP3 to ``sink``.

        Returns the number of bytes written. Sound after ``max_seconds`` is left out.
        ``lenient`` accepts what could be read of a file that ends badly: a recording cut off by
        a dead battery is still worth keeping.
        """
        if kind == "mov":
            with _in_memory(pieces, size) as fd:
                command = self._command(kind, source_of(fd), max_seconds)
                return self._run(command, (), sink, lenient, fd)
        return self._run(self._command(kind, "pipe:0", max_seconds), pieces, sink, lenient)

    def _start(self, command: list[str], fd: int | None) -> subprocess.Popen[bytes]:
        with self._lock:
            if self._stopped:
                raise StoppedError
            self._process = subprocess.Popen(  # noqa: S603  # nosec B603  # fixed argv, no shell
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=hostos.bare_env(),
                cwd=hostos.bare_folder(),
                **({"stdin": subprocess.PIPE} if fd is None else hand_over(fd)),
            )
            return self._process

    def _run(
        self,
        command: list[str],
        pieces: Iterable[bytes],
        sink: Callable[[bytes], None],
        lenient: bool,
        fd: int | None = None,
    ) -> int:
        process = self._start(command, fd)
        stdin, stdout, stderr = process.stdin, process.stdout, process.stderr
        if stdout is None or stderr is None:  # pragma: no cover - always pipes
            raise RuntimeError("the program has no pipes")
        feeder = _Feeder(stdin, pieces)
        said = _Tail(stderr)
        out_of_time = threading.Event()

        def end() -> None:
            out_of_time.set()
            process.kill()

        late = threading.Timer(WALL_SECONDS, end)
        late.daemon = True
        for thread in (feeder, said, late):
            thread.start()
        written = 0
        rest = b""
        try:
            while block := stdout.read(1 << 16):
                block = rest + block
                whole = len(block) // FRAME_BYTES * FRAME_BYTES
                rest = block[whole:]
                if whole:
                    sink(block[:whole])
                    written += whole
            code = process.wait()
        finally:
            late.cancel()
            process.kill()
            process.wait()
            feeder.join()
            said.join()
            stdout.close()
            with self._lock:
                self._process = None
        if self._stopped:
            raise StoppedError
        if feeder.error is not None:
            raise feeder.error
        if b"matches no streams" in said.text:
            raise SoundError("no_audio")
        # Killed (no memory, an hour is over): says nothing of the file. On Windows a program
        # that Eve ends leaves with code 1, like one that could not read the file.
        killed = hostos.ended_by_limit(code) or (out_of_time.is_set() and code != 0)
        if killed and not lenient:
            raise SoundError("interrupted")
        if written < MIN_BYTES or (code != 0 and not lenient):
            raise SoundError("unreadable")
        return written


class _Feeder(threading.Thread):
    """Writes the pieces to the program while the caller reads what comes out."""

    def __init__(self, pipe: IO[bytes] | None, pieces: Iterable[bytes]) -> None:
        super().__init__(daemon=True, name="eve-meeting-feed")
        self._pipe = pipe
        self._pieces = pieces
        self.error: Exception | None = None

    def run(self) -> None:
        if self._pipe is None:  # the program reads a file it was handed
            return
        try:
            for piece in self._pieces:
                self._pipe.write(piece)
        except OSError:
            pass  # the program ended first; its exit code tells why
        except Exception as exc:
            self.error = exc
        finally:
            with contextlib.suppress(OSError):
                self._pipe.close()


class _Tail(threading.Thread):
    """Empties the error output and keeps its first lines, for the reason only."""

    def __init__(self, pipe: IO[bytes]) -> None:
        super().__init__(daemon=True, name="eve-meeting-said")
        self._pipe = pipe
        self.text = b""

    def run(self) -> None:
        with contextlib.suppress(OSError, ValueError), self._pipe:
            while block := self._pipe.read(4096):
                if len(self.text) < 8192:
                    self.text += block


def source_of(fd: int) -> str:
    """How ffmpeg names the file ``fd`` it is handed with :func:`hand_over`."""
    return "fd:" if hostos.WINDOWS else f"file:/proc/self/fd/{fd}"


def hand_over(fd: int) -> dict[str, Any]:
    """Arguments for ``subprocess``: the program gets ``fd`` and can jump around in it. On
    Windows only the three standard streams reach a program, so the file is its input."""
    if hostos.WINDOWS:
        os.lseek(fd, 0, os.SEEK_SET)
        return {"stdin": fd}
    return {"stdin": subprocess.DEVNULL, "pass_fds": (fd,)}


@contextlib.contextmanager
def _in_memory(pieces: Iterable[bytes], size: int) -> Iterator[int]:
    """The pieces joined in a file that exists in memory only.

    Windows has no such file: there it is a temporary one of this account that Windows itself
    deletes when it is closed, also when Eve is ended in the middle.
    """
    free = _free_memory()
    if size > MAX_IN_MEMORY or (free is not None and size + _SPARE_MEMORY > free):
        raise SoundError("no_memory")
    if sys.platform == "win32":
        where = hostos.private_temp or tempfile.gettempdir()
        name = os.path.join(where, f"eve-{os.urandom(8).hex()}.tmp")
        if shutil.disk_usage(where).free < size + _SPARE_MEMORY:
            raise SoundError("no_memory")
        how = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_BINARY | os.O_NOINHERIT
        fd = os.open(name, how | os.O_TEMPORARY | os.O_SHORT_LIVED, 0o600)
    else:
        fd = os.memfd_create("eve-meeting", os.MFD_CLOEXEC)
    try:
        for piece in pieces:
            view = memoryview(piece)
            while view:
                view = view[os.write(fd, view) :]
        yield fd
    finally:
        os.close(fd)
