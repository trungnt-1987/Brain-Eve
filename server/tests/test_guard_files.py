# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Secret guard (EVE-030) and the read-only file tools."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from eve.mcp.guard import SecretGuard, default_protected
from eve.mcp.types import ToolContext, ToolError
from eve.tools.files import FileTools


@pytest.mark.parametrize(
    "path",
    [
        "/srv/app/.env",
        "/srv/app/.env.production",
        "C:\\Users\\trung\\.ssh\\config",
        "~/.ssh/id_ed25519",
        "/home/u/.aws/credentials",
        "/etc/ssl/private/server.key",
        "certs/server.pem",
        pytest.param(
            "/proc/self/environ",
            marks=pytest.mark.skipif(os.name != "posix", reason="/proc is on Linux"),
        ),
        "file:///home/u/.git-credentials",
        "/opt/keys/master.key",
        "/opt/data/eve.db-wal",
        "rclone.conf",
        "/home/u/.config/gcloud/application_default_credentials.json",
    ],
)
def test_secret_paths_are_blocked(path: str) -> None:
    assert SecretGuard().check_path(path) is not None


@pytest.mark.parametrize("path", ["/srv/notes/todo.md", "docs/readme.txt", "C:\\Data\\report.xlsx"])
def test_normal_paths_pass(path: str) -> None:
    assert SecretGuard().check_path(path) is None


def test_protected_folders_and_symlinks(tmp_path: Path) -> None:
    data = tmp_path / "data"
    keys = tmp_path / "keys"
    data.mkdir()
    keys.mkdir()
    (keys / "master.bin").write_text("k")
    guard = SecretGuard(default_protected(data, keys / "master.key"))
    assert guard.check_path(str(data / "brain" / "note.md")) is not None
    assert guard.check_path(str(keys / "master.bin")) is not None
    link = tmp_path / "harmless.txt"
    os.symlink(keys / "master.bin", link)
    assert guard.check_path(str(link)) is not None
    assert guard.check_path(str(tmp_path / "other.txt")) is None


def test_arguments_are_walked() -> None:
    guard = SecretGuard()
    assert guard.check_arguments({"query": "how do I write a .env file"}) is None
    assert guard.check_arguments({"opts": {"files": ["a.txt", "/x/.ssh/known_hosts"]}}) is not None
    assert guard.check_arguments({"name": ".env"}) is not None
    assert guard.check_arguments({"target": "notes"}, path_args=["target"]) is None
    assert guard.check_arguments({"target": "id_rsa"}, path_args=["target"]) is not None
    assert guard.check_arguments({"n": 3, "flag": True}) is None


def test_scrub_masks_keys() -> None:
    kind = "RSA " + "PRIVATE KEY"  # built at runtime so secret scanners do not flag the test
    text = f"a -----BEGIN {kind}-----\nMIIE\n-----END {kind}----- b"
    out = SecretGuard.scrub(text)
    assert "MIIE" not in out
    assert out.startswith("a [REDACTED PRIVATE KEY] b")


@pytest.fixture
def files(tmp_path: Path) -> FileTools:
    root = tmp_path / "notes"
    (root / "sub").mkdir(parents=True)
    (root / "a.md").write_text("xin chào thế giới")
    (root / ".env").write_text("API_KEY=1")
    (root / "bin.dat").write_bytes(b"\x00\x01")
    (tmp_path / "outside.txt").write_text("no")
    os.symlink(tmp_path / "outside.txt", root / "escape.txt")
    return FileTools([root], SecretGuard())


def call(tools: FileTools, name: str, **args: object) -> str:
    tool = next(t for t in tools.tools() if t.name == name)
    return str(asyncio.run(tool.handler(dict(args), ToolContext())))


def test_a_file_read_in_part_says_so(files: FileTools, monkeypatch: pytest.MonkeyPatch) -> None:
    """DEV5-14: the length of the first 2 MB was given as the length of the whole file."""
    monkeypatch.setattr("eve.tools.files.MAX_READ_BYTES", 10)
    (files.roots[0] / "big.txt").write_text("0123456789abc")
    (files.roots[0] / "fits.txt").write_text("0123456789")
    out = call(files, "files_read", path="big.txt")
    assert "the first 10 characters: the file has 13 bytes" in out
    assert "(10 characters)" in call(files, "files_read", path="fits.txt")


def test_file_tools(files: FileTools) -> None:
    listing = call(files, "files_list")
    assert "a.md" in listing
    assert ".env" not in listing
    assert "dir  sub" in listing
    assert "xin chào" in call(files, "files_read", path="a.md")
    assert "thế" in call(files, "files_read", path="a.md", offset=9, max_chars=3)
    for bad in (".env", "escape.txt", "../outside.txt", "bin.dat", "sub", "missing.md"):
        with pytest.raises(ToolError):
            call(files, "files_read", path=bad)
    with pytest.raises(ToolError):
        call(files, "files_list", path="a.md")
    with pytest.raises(ToolError):
        call(files, "files_read", path="a.md", offset="x")


def test_file_tools_off_without_roots() -> None:
    tools = FileTools([], SecretGuard())
    assert tools.tools() == []
    with pytest.raises(ToolError):
        tools.resolve("a.md")
