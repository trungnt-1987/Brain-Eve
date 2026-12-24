# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Fetch OpenAI's Codex program for the server image (v0.0.3 Đợt 5, 5C) and for the package of
Eve for Windows (ADR 0027).

Only the pinned version, only from OpenAI's own npm package, and only when both the package and
the program inside it match the SHA-256 written here: anything else stops the build. Only the
``codex`` program is kept (not its voice libraries, sandbox helper or search tool).

Usage (build stage): python fetch-codex.py <amd64|arm64|windows> <out-file>
Raise the version: download the three packages, check them, then update VERSION and the six sums.
"""

from __future__ import annotations

import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

VERSION = "0.174.0"
#: arch -> (npm suffix, folder in the package, sha256 of the package, sha256 of the program)
PINS = {
    "amd64": (
        "linux-x64",
        "x86_64-unknown-linux-musl",
        "8e5c8e15326c377a93e4fc713120dfe3c3bb0f29582ec89d053ac8c36fb29052",
        "3ad531ae35b6619a9a6545d8d337aefb6efe9a63c7595da813a2c1e837944c1f",
    ),
    "arm64": (
        "linux-arm64",
        "aarch64-unknown-linux-musl",
        "f31e3687226ad881b746dae00d8398c00883c694c69b5f8672bcf1ef0534b4f2",
        "33a9518a5c8a23bb9e6706f57dae81db0dd48c2f7defd024edb3e060411806f7",
    ),
    "windows": (
        "win32-x64",
        "x86_64-pc-windows-msvc",
        "75476ea16558f31a44873c515d70b0fdd8296b524f9ab9fbe417677da7969ffa",
        "943ad74573ce3d54e8d052600ce1a43e2aeeba8b9622743915ec4505c94409c4",
    ),
}
URL = "https://registry.npmjs.org/@openai/codex/-/codex-{version}-{suffix}.tgz"


def main() -> int:
    arch, out = sys.argv[1], Path(sys.argv[2])
    if arch not in PINS:
        print(f"fetch-codex: no pinned Codex for {arch!r}", file=sys.stderr)
        return 2
    suffix, folder, package_sum, program_sum = PINS[arch]
    url = URL.format(version=VERSION, suffix=suffix)
    with urllib.request.urlopen(url, timeout=600) as response:  # noqa: S310  # nosec B310  # nosemgrep  # fixed https URL
        data = response.read()
    got = hashlib.sha256(data).hexdigest()
    if got != package_sum:
        print(f"fetch-codex: package checksum mismatch ({got})", file=sys.stderr)
        return 1
    name = "codex.exe" if arch == "windows" else "codex"
    member = f"package/vendor/{folder}/bin/{name}"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        entry = archive.getmember(member)
        if not entry.isfile():
            print("fetch-codex: the program is not a plain file", file=sys.stderr)
            return 1
        handle = archive.extractfile(entry)
        if handle is None:
            return 1
        program = handle.read()
    got = hashlib.sha256(program).hexdigest()
    if got != program_sum:
        print(f"fetch-codex: program checksum mismatch ({got})", file=sys.stderr)
        return 1
    out.write_bytes(program)
    out.chmod(0o755)  # nosemgrep  # a program: run by the eve user, owned by root
    print(f"fetch-codex: Codex {VERSION} for {arch} checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
