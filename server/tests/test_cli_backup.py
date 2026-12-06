# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve brain`` and ``eve backup`` commands."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from eve import __main__ as cli
from eve.core.config import Settings, get_settings


@pytest.fixture
def env(settings: Settings) -> Iterator[Settings]:
    get_settings.cache_clear()
    yield settings
    get_settings.cache_clear()


def test_brain_and_backup_flow(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    capsys.readouterr()
    # Opening a Brain sets up its notes folder (ADR 0012), so init finds it ready.
    assert cli.main(["brain", "init"]) == 0
    assert "already set up" in capsys.readouterr().out
    assert cli.main(["brain", "history"]) == 0
    assert "eve: initialise vault" in capsys.readouterr().out

    assert cli.main(["backup", "restore-test"]) == 1  # no archive yet
    assert cli.main(["backup", "create"]) == 0
    assert "created" in capsys.readouterr().out
    assert cli.main(["backup", "list"]) == 0
    name = capsys.readouterr().out.split()[0]
    path = env.resolved_backup_dir / name
    assert cli.main(["backup", "verify", str(path)]) == 0
    assert cli.main(["backup", "restore-test"]) == 0
    assert "database integrity_check ok" in capsys.readouterr().out

    broken = env.data_dir / "broken.tar.gz"
    broken.write_bytes(b"x")
    assert cli.main(["backup", "verify", str(broken)]) == 2
    assert cli.main(["backup", "restore-test", str(broken)]) == 2

    target = env.data_dir / "restored"
    assert cli.main(["backup", "restore", str(path), str(target)]) == 0
    assert (target / "core" / "core.db").is_file()
    assert len(list((target / "brains").glob("*/brain.db"))) == 1
    with pytest.raises(SystemExit):
        cli.main(["backup", "restore", str(path)])
    with pytest.raises(SystemExit):
        cli.main(["backup", "verify"])

    assert cli.main(["backup", "push"]) == 1  # no remotes configured


def test_backup_push(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EVE_BACKUP_REMOTES", "nas-crypt:eve,plain:eve")
    get_settings.cache_clear()
    config = env.resolved_rclone_config
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[x]\n")
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0

    def runner(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        out = "nas-crypt: crypt\nplain: drive\n" if args[3] == "listremotes" else ""
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr("eve.backup.rclone._default_runner", runner)
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{Path(name).name}")
    assert cli.main(["backup", "create", "--push"]) == 2
    out = capsys.readouterr().out
    assert "OK nas-crypt:eve" in out
    assert "FAILED plain:eve" in out


def test_backup_push_reaches_the_clouds_connected_on_the_screen(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """v0.0.3 A5: ``eve-backup.timer`` (``create --push``) also feeds one-click cloud backup."""
    from eve.backup.cloud import GOOGLE, CloudBackup
    from eve.backup.rclone import PushResult

    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    pushed: list[str] = []

    def push(
        self: CloudBackup, backup_dir: Path, *, keep_days: int, actor: str
    ) -> list[PushResult]:
        pushed.append(actor)
        return [PushResult("cloud:google", True, "copied and checked")]

    monkeypatch.setattr(CloudBackup, "connected", lambda self: [GOOGLE])
    monkeypatch.setattr(CloudBackup, "push", push)
    assert cli.main(["backup", "create", "--push"]) == 0
    assert "OK cloud:google: copied and checked" in capsys.readouterr().out
    assert pushed == ["cli"]
