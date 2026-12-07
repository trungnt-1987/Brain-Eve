# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Prepare an image the owner attached to a chat message (v0.0.3 Đợt 5, 5D; G3, K1).

Like the project file reader (:mod:`eve.projects.extract`), decoding an untrusted picture never
happens in the server process: :func:`prepare_image` starts ``python -I -B -m
eve.media.image_prep`` with a time limit, and the child caps its own memory and CPU time. A
crash, a hang or a decompression bomb ends only that child.

The child (Pillow):

* checks the content is really a JPEG, PNG, WebP or GIF (the extension alone is not trusted);
* turns the picture the way the camera held it, then re-encodes it WITHOUT its metadata, so the
  GPS position, camera and time a phone writes into a photo never reach the disk or a Model
  (K1, A.8.12);
* shrinks the long side to 1568 px and keeps the file under 4.5 MB, as in ma_nguon-mau
  (Anthropic's recommended size; larger only costs tokens);
* keeps only the first frame of an animated GIF (as a PNG).
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404  # runs our own module with a fixed argument list
import sys
import threading
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

IMAGE_TYPES = ("jpg", "jpeg", "png", "webp", "gif")
MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
MAX_SIDE = 1568
MAX_BYTES = 4_500_000
MAX_INPUT_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 60_000_000
WORKER_TIMEOUT = 60
#: Pictures cleaned at the same time (each child may use up to 1 GB).
_WORKERS = threading.BoundedSemaphore(2)
WORKER_MEMORY_BYTES = 1024 * 1024 * 1024
WORKER_CPU_SECONDS = 40
_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "png"}


class ImagePrepError(Exception):
    """The picture cannot be used; ``code`` says why (no file content, no traceback)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class PreparedImage:
    ext: str
    mime: str
    width: int
    height: int
    size: int


def is_image_name(name: str) -> bool:
    return Path(name).suffix.lower().lstrip(".") in IMAGE_TYPES


def _magic_ok(head: bytes) -> bool:
    return (
        head.startswith(b"\xff\xd8\xff")
        or head.startswith(b"\x89PNG\r\n\x1a\n")
        or head.startswith((b"GIF87a", b"GIF89a"))
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    )


def _encode(image: Any, ext: str, out: Path, quality: int) -> int:
    params: dict[str, Any] = {}
    if ext == "jpg":
        params = {"format": "JPEG", "quality": quality, "optimize": True}
    elif ext == "webp":
        params = {"format": "WEBP", "quality": quality, "method": 4}
    else:
        params = {"format": "PNG", "optimize": True}
    # No exif=, icc_profile= or pnginfo=: Pillow writes none of the source's metadata.
    image.save(out, **params)
    return out.stat().st_size


def convert(source: Path, out_base: Path) -> PreparedImage:
    """Child side: decode ``source`` and write the clean picture next to ``out_base``."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    # Pillow only warns between one and two times the limit: refuse those too.
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    if source.stat().st_size > MAX_INPUT_BYTES:
        raise ImagePrepError("too_large")
    with source.open("rb") as handle:
        if not _magic_ok(handle.read(16)):
            raise ImagePrepError("not_an_image")
    with Image.open(source) as probe:
        fmt = str(probe.format or "")
        probe.verify()
    if fmt not in _FORMATS:
        raise ImagePrepError("unsupported_type")
    with Image.open(source) as opened:
        opened.seek(0)  # an animated GIF or WebP keeps its first frame
        image = ImageOps.exif_transpose(opened)
        image.load()
    ext = _FORMATS[fmt]
    if image.mode not in ("RGB", "RGBA", "L", "LA"):
        image = image.convert(
            "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
        )
    if ext == "jpg" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    image.info = {}  # nothing of the source rides along
    out = out_base.with_suffix(f".{ext}")
    size = _encode(image, ext, out, 85)
    if size > MAX_BYTES:
        # Still too big (a detailed PNG): a JPEG of the same picture always fits.
        out.unlink(missing_ok=True)
        ext = "jpg"
        out = out_base.with_suffix(".jpg")
        flat = image.convert("RGB")
        for quality in (85, 75, 60):
            size = _encode(flat, ext, out, quality)
            if size <= MAX_BYTES:
                break
        else:
            out.unlink(missing_ok=True)
            raise ImagePrepError("too_large")
    width, height = image.size
    return PreparedImage(ext, MIME[ext], width, height, size)


def _limit_self() -> None:
    try:
        import resource  # POSIX only
    except ImportError:  # pragma: no cover - Windows development machines
        return
    resource.setrlimit(resource.RLIMIT_AS, (WORKER_MEMORY_BYTES, WORKER_MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (WORKER_CPU_SECONDS, WORKER_CPU_SECONDS))


def prepare_image(source: Path, out_base: Path) -> PreparedImage:
    """Clean ``source`` in a separate, limited Python process; the result is written as
    ``out_base`` with the right extension."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C.UTF-8"}
    argv = [sys.executable, "-I", "-B", "-m", "eve.media.image_prep", str(source), str(out_base)]
    try:
        with _WORKERS:
            result = subprocess.run(  # noqa: S603  # nosec B603  # fixed argv, no shell
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=source.parent,
                timeout=WORKER_TIMEOUT,
                env=env,
                check=False,
            )
    except subprocess.TimeoutExpired as exc:
        raise ImagePrepError("timeout") from exc
    try:
        data = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ImagePrepError("unreadable") from exc
    if not isinstance(data, dict):
        raise ImagePrepError("unreadable")
    if "error" in data:
        raise ImagePrepError(str(data["error"])[:40])
    ext = str(data.get("ext", ""))
    if ext not in MIME or not out_base.with_suffix(f".{ext}").is_file():
        raise ImagePrepError("unreadable")
    return PreparedImage(
        ext,
        MIME[ext],
        int(data.get("width", 0)),
        int(data.get("height", 0)),
        int(data.get("size", 0)),
    )


def main(argv: list[str]) -> int:
    """Child entry point: ``image_prep.py <source> <out_base>`` -> one JSON line."""
    try:
        _limit_self()
        if len(argv) != 2:
            raise ImagePrepError("bad_arguments")
        found = convert(Path(argv[0]), Path(argv[1]))
        payload: dict[str, Any] = found.__dict__
    except ImagePrepError as exc:
        payload = {"error": exc.code}
    except MemoryError:
        payload = {"error": "too_large"}
    except Exception as exc:  # any decoder problem: report a code, never content
        bomb = type(exc).__name__.startswith("DecompressionBomb")
        payload = {"error": "too_large" if bomb else "unreadable"}
    sys.stdout.write(json.dumps(payload))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through prepare_image
    raise SystemExit(main(sys.argv[1:]))
