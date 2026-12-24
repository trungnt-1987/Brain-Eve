# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Describes a finished setup file for Eve's self-update: version, size, SHA-256 and what the
newest versions bring. The owner of Eve signs this text (docs/ops/ky-ban-windows.md), Eve reads
it with server/eve/desktop/signed.py.

Usage: python ban-moi.py <EveBrain-Setup.exe> <version> <installed bytes> <out.json>
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[2]
#: So many versions are described; whoever is further behind reads the release page.
VERSIONS = 5
HEAD = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})", re.MULTILINE)
#: Eve reads no more than this together with the signature.
MAX_BYTES = 480_000


def describe(setup: Path, version: str, installed: int, changelog: str) -> bytes:
    path = REPO / "deploy/updater/eve_updater.py"
    spec = importlib.util.spec_from_file_location("eve_updater", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    updater = importlib.util.module_from_spec(spec)
    sys.modules["eve_updater"] = updater  # its dataclasses look themselves up
    # Parts of Linux it takes along; reading a changelog has no use for them.
    for name in ("fcntl", "pwd"):
        sys.modules.setdefault(name, ModuleType(name))
    spec.loader.exec_module(updater)

    dates = dict(HEAD.findall(changelog))
    names = list(dates)
    # A trial build is not in the list yet.
    names = names[names.index(version) :] if version in names else [version, *names]
    releases = [
        {
            "version": name,
            "date": dates.get(name),
            "sections": updater.parse_changelog(changelog, name),
        }
        for name in names[:VERSIONS]
    ]
    with setup.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    about = {
        "schema": 1,
        "version": version,
        "size": setup.stat().st_size,
        "sha256": digest,
        "installed": installed,
        "releases": releases,
    }
    while True:
        text = json.dumps(about, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        if len(text) <= MAX_BYTES or len(releases) == 1:
            return text
        releases.pop()


if __name__ == "__main__":
    setup, version, installed, out = sys.argv[1:]
    text = describe(
        Path(setup),
        version,
        int(installed),
        (REPO / "CHANGELOG.md").read_text(encoding="utf-8"),
    )
    Path(out).write_bytes(text)
