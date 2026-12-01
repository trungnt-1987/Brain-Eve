# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Smoke tests for the package skeleton."""

from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest

import eve
from eve.__main__ import main

MODULES = [
    "core",
    "auth",
    "security",
    "providers",
    "mcp",
    "plugins",
    "brain",
    "learning",
    "jobs",
    "channels",
]


def test_version_is_semver() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", eve.__version__)


def test_web_version_matches_server() -> None:
    """The sidebar falls back to web/package.json; both must carry the same number, so a
    release bumps them together (Hỏi đáp 01/12)."""
    web = Path(__file__).resolve().parents[2] / "web" / "package.json"
    if not web.is_file():  # the server image has no web folder
        pytest.skip("web/package.json is not next to the server")
    assert json.loads(web.read_text(encoding="utf-8"))["version"] == eve.__version__


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name: str) -> None:
    module = importlib.import_module(f"eve.{name}")
    assert module.__doc__


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert eve.__version__ in capsys.readouterr().out


def test_cli_without_args_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: eve" in capsys.readouterr().out
