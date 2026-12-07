# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Fetch the Vietnamese Piper voice for the server image (v0.0.3 Đợt 5, 5E).

Only the pinned revision of rhasspy/piper-voices on Hugging Face, and only files whose SHA-256
match the ones written here: anything else stops the build. The voice (vais1000, medium
quality) is trained on the VAIS-1000 corpus, CC BY 4.0: see licenses/piper-voice-vais1000.txt.
Other Vietnamese Piper voices are left out on purpose: vivos is non-commercial only and
25hours_single gives no license for its data.

Usage (build stage): python fetch-piper-voice.py <out-dir>
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

REVISION = "b9110752e0ab85cfcf6fc4606b9a08df4c5c1c25"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/{rev}/vi/vi_VN/vais1000/medium/{name}"
FILES = {
    "vi_VN-vais1000-medium.onnx": (
        "0567643f67b8329a46b3f0b549befc58e1e7e21ef558677768068d23a41d8471"
    ),
    "vi_VN-vais1000-medium.onnx.json": (
        "19240ab1eb13e5eb9c7dd00f9d1de5db08ff88d591c5008cbd24f1a25f51e13a"
    ),
}


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        url = BASE.format(rev=REVISION, name=name)
        with urllib.request.urlopen(url, timeout=600) as response:  # noqa: S310  # nosec B310  # nosemgrep  # fixed https URL
            data = response.read()
        got = hashlib.sha256(data).hexdigest()
        if got != expected:
            print(f"fetch-piper-voice: checksum mismatch for {name} ({got})", file=sys.stderr)
            return 1
        (out / name).write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
