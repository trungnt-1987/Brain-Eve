# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Bridge to the vendored harness2 tree (EVE-041, LRN-05).

harness2 (Apache-2.0, Google LLC) is kept verbatim in ``third_party/harness2/``; Eve never
edits it and never copies its files elsewhere. This module only answers "is it present, and
is its license next to it", so the improvement sandbox can report which evaluation methods
are available. Level 1 does not need harness2; Levels 2-3 (v0.1/v0.2) will call into it
from here, keeping the rest of ``eve.learning`` free of third-party code.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DIR = REPO_ROOT / "third_party" / "harness2"


@dataclass(frozen=True)
class HarnessStatus:
    """What the sandbox report and the status page show."""

    vendored: bool
    license_present: bool
    path: str
    note: str


def status(root: Path | None = None) -> HarnessStatus:
    """Detect the vendored tree without importing any of it."""
    folder = root or DEFAULT_DIR
    has_files = folder.is_dir() and any(
        p.suffix == ".py" for p in folder.rglob("*.py") if p.is_file()
    )
    license_present = (folder / "LICENSE").is_file()
    if not has_files:
        note = "not vendored (expected at third_party/harness2, EVE-041)"
    elif not license_present:
        note = "vendored without LICENSE: not allowed to ship (Apache-2.0 section 4a)"
    else:
        note = "vendored; used by improvement levels 2-3 (v0.1+)"
    return HarnessStatus(has_files, license_present, str(folder), note)
