# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Open a stranger's picture in a process of its own (v0.1.32).

A chatbot's customer may send a file made to keep a decoder busy for minutes or to fill the
memory: Pillow has no way to stop. The picture is therefore cleaned by a short-lived process
with hard limits (as ffmpeg is, :mod:`eve.meetings.limited`), no environment and one scratch
folder; Eve itself never parses the file, only the clean copy.

``python -I -B -m eve.media.stranger <source> <out>`` prints one line of JSON.
"""

from __future__ import annotations

import json
import subprocess  # nosec B404
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from eve.core import hostos
from eve.media.image_prep import (
    MAX_BYTES,
    MIME,
    ImagePrepError,
    PreparedImage,
    prepare_image,
)
from eve.meetings.limited import limit

WALL_SECONDS = 15.0
CPU_SECONDS = 12
MEMORY_BYTES = 768 * 1024 * 1024
FILE_BYTES = 64 * 1024 * 1024
_CODES = frozenset({"too_large", "not_an_image", "unsupported_type", "unreadable"})


def open_stranger(data: bytes) -> tuple[PreparedImage, bytes]:
    """The clean copy of a picture. Blocking: call it from a worker thread."""
    with TemporaryDirectory(prefix="eve-chatbot-", dir=hostos.private_temp) as tmp:
        source, out = Path(tmp) / "in", Path(tmp) / "out"
        source.write_bytes(data)
        try:
            done = subprocess.run(  # noqa: S603  # nosec B603  # fixed argv, no shell
                [sys.executable, "-I", "-B", "-m", "eve.media.stranger", str(source), str(out)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=hostos.bare_env(),
                cwd=hostos.bare_folder(),
                timeout=WALL_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise ImagePrepError("too_slow") from None
        if hostos.ended_by_limit(done.returncode):
            raise ImagePrepError("too_slow")
        try:
            said = json.loads(done.stdout)
            if code := said.get("error"):
                raise ImagePrepError(code if code in _CODES else "unreadable")
            made = PreparedImage(**said)
            if made.ext not in MIME:
                raise ValueError(made.ext)
            clean = out.with_suffix(f".{made.ext}")
            if clean.is_symlink() or not clean.is_file() or clean.stat().st_size > MAX_BYTES:
                raise ValueError("size")
            return PreparedImage(**{**said, "mime": MIME[made.ext]}), clean.read_bytes()
        except (ValueError, TypeError, AttributeError, OSError, RecursionError):
            raise ImagePrepError("unreadable") from None


def main(argv: list[str]) -> int:
    """The process: limit itself, clean the picture, say what came out."""
    if len(argv) != 2:
        return 64
    limit(memory=MEMORY_BYTES, cpu=CPU_SECONDS, file_size=FILE_BYTES)
    try:
        said = vars(prepare_image(Path(argv[0]), Path(argv[1]), stranger=True))
    except ImagePrepError as exc:
        said = {"error": exc.code}
    print(json.dumps(said))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through open_stranger
    raise SystemExit(main(sys.argv[1:]))
