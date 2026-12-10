# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Every non-Python source and config file written for Eve also carries the SPDX header.

EVE-057 (ISO/IEC 27001:2022 A.5.32): the release must show its licence in each file a user
might copy on its own. Vendored code under ``third_party/`` keeps its upstream headers.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
MARKER = "SPDX-License-Identifier: MIT"
SKIP_PARTS = {
    "node_modules",
    ".venv",
    "dist",
    ".e2e",
    "test-results",
    "playwright-report",
    "volumes",
}
PATTERNS = {
    "web/src": ("*.ts", "*.tsx", "*.css"),
    "web": ("Dockerfile", "vite.config.ts", "eslint.config.js"),
    "sidecars/zalo-personal": ("*.js", "*.mjs", "*.ts", "Dockerfile"),
    "tests/e2e": ("*.ts", "*.py", "*.sh"),
    "tests/security": ("*.sh",),
    "tests/sandbox": ("*.sh", "*.py"),
    "deploy": ("*.yml", "*.yaml", "*.sh", "*.conf", "Dockerfile*"),
    "server": ("Dockerfile", "pyproject.toml"),
    "sandbox": ("*.py", "Dockerfile"),
    ".github": ("*.yml", "*.yaml"),
}


def _files() -> list[Path]:
    found: set[Path] = set()
    for base, patterns in PATTERNS.items():
        root = REPO / base
        if not root.is_dir():
            continue
        for pattern in patterns:
            for path in root.rglob(pattern):
                if path.is_file() and not SKIP_PARTS.intersection(path.relative_to(REPO).parts):
                    found.add(path)
    return sorted(found)


def test_files_found() -> None:
    if not (REPO / "web").is_dir():
        pytest.skip("not a full repository checkout")
    assert len(_files()) > 50


@pytest.mark.parametrize("path", _files(), ids=lambda p: str(p.relative_to(REPO)))
def test_spdx_header_near_top(path: Path) -> None:
    head = path.read_text(encoding="utf-8").splitlines()[:5]
    assert any(MARKER in line for line in head), f"{path} lacks the SPDX header in its first lines"
