# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Prepare an image the owner attached to a chat message (v0.0.3 Đợt 5, 5D; G3, K1).

Decoded in the server process with Pillow, as in ma_nguon-mau's vision_input (bảng giữ/bỏ 5D,
D4), from a worker thread; a stranger's picture in a process of its own (:mod:`.stranger`):

* checks the content is really a JPEG, PNG, WebP or GIF (the extension alone is not trusted) and
  refuses a picture of more than 60 million pixels (decompression bomb) before decoding it;
* turns the picture the way the camera held it, then re-encodes it WITHOUT its metadata, so the
  GPS position, camera and time a phone writes into a photo never reach the disk or a Model
  (K1, A.8.12);
* shrinks the long side to 1568 px and keeps the file under 4.5 MB, as in ma_nguon-mau
  (Anthropic's recommended size; larger only costs tokens);
* keeps only the first frame of an animated GIF (as a PNG).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

IMAGE_TYPES = ("jpg", "jpeg", "png", "webp", "gif")
MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
MAX_SIDE = 1568
MAX_BYTES = 4_500_000
MAX_INPUT_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 60_000_000
#: A stranger's picture (a chatbot's customer): a tiny PNG of 60 million pixels would take
#: 800 MB to open. 20 million is a 5K screen; a JPEG is opened at a reduced size instead.
STRANGER_MAX_PIXELS = 20_000_000
#: MPO: the JPEG with a second picture behind it that some phones write.
_FORMATS = {"JPEG": "jpg", "MPO": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "png"}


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


def convert(source: Path, out_base: Path, *, stranger: bool = False) -> PreparedImage:
    """Decode ``source`` and write the clean picture next to ``out_base``."""
    from PIL import Image, ImageOps

    if source.stat().st_size > MAX_INPUT_BYTES:
        raise ImagePrepError("too_large")
    with source.open("rb") as handle:
        if not _magic_ok(handle.read(16)):
            raise ImagePrepError("not_an_image")
    with Image.open(source) as probe:
        fmt = str(probe.format or "")
        width, height = probe.size
        # Pillow only warns between one and two times its own limit: refuse by size first.
        limit = STRANGER_MAX_PIXELS if stranger and fmt not in ("JPEG", "MPO") else MAX_PIXELS
        if width * height > limit:
            raise ImagePrepError("too_large")
        probe.verify()
    if fmt not in _FORMATS:
        raise ImagePrepError("unsupported_type")
    with Image.open(source) as opened:
        if stranger and fmt in ("JPEG", "MPO"):
            opened.draft("RGB", (MAX_SIDE, MAX_SIDE))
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


def prepare_image(source: Path, out_base: Path, *, stranger: bool = False) -> PreparedImage:
    """Clean ``source``; the result is written as ``out_base`` with the right extension.
    Call it from a worker thread (``asyncio.to_thread``): decoding takes a moment.
    ``stranger``: the picture comes from outside, so it may use less memory."""
    try:
        return convert(source, out_base, stranger=stranger)
    except ImagePrepError:
        raise
    except MemoryError as exc:
        raise ImagePrepError("too_large") from exc
    except Exception as exc:  # any decoder problem: a code, never content
        bomb = type(exc).__name__.startswith("DecompressionBomb")
        raise ImagePrepError("too_large" if bomb else "unreadable") from exc
