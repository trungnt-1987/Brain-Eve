# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Smoke tests for the package skeleton."""

from __future__ import annotations

import importlib
import re

import pytest

import eve
from eve.__main__ import main

MODULES = [
    "core",
    "auth",
    "security",
    "engines",
    "mcp",
    "plugins",
    "brain",
    "learning",
    "jobs",
    "channels",
]


def test_version_is_semver() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", eve.__version__)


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
