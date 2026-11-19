# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Every Python file written for Eve carries the Apache-2.0 SPDX header."""

from __future__ import annotations

from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent
HEADER = "# SPDX-License-Identifier: Apache-2.0"
EXCLUDED_PARTS = {".venv", "venv", "build", "dist", ".mypy_cache", ".pytest_cache"}


def _python_files() -> list[Path]:
    return sorted(
        path
        for path in SERVER_DIR.rglob("*.py")
        if not EXCLUDED_PARTS.intersection(path.relative_to(SERVER_DIR).parts)
    )


def test_python_files_found() -> None:
    assert _python_files()


@pytest.mark.parametrize("path", _python_files(), ids=lambda p: str(p.relative_to(SERVER_DIR)))
def test_spdx_header(path: Path) -> None:
    first_line = path.read_text(encoding="utf-8").partition("\n")[0]
    assert first_line == HEADER, f"{path} lacks the SPDX header"
