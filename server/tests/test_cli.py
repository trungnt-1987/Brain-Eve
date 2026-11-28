# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

from collections.abc import Iterator

import pytest

from eve import __main__ as cli
from eve.core.config import Settings, get_settings


@pytest.fixture
def env(settings: Settings) -> Iterator[Settings]:
    get_settings.cache_clear()
    yield settings
    get_settings.cache_clear()


def test_full_cli_flow(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["keys", "init"]) == 0
    assert env.resolved_master_key_file.exists()
    assert cli.main(["keys", "init"]) == 1  # refuses overwrite
    assert cli.main(["db", "upgrade"]) == 0
    monkeypatch.setattr("getpass.getpass", lambda _: "correct horse battery staple")
    assert cli.main(["owner", "create", "trung"]) == 0
    out = capsys.readouterr().out
    assert "otpauth://totp/Eve%20One:trung" in out
    assert cli.main(["owner", "create", "other"]) == 1
    assert cli.main(["owner", "unlock", "trung"]) == 0
    assert cli.main(["owner", "reset-totp", "trung"]) == 0
    assert cli.main(["owner", "reset-password", "trung"]) == 0
    assert cli.main(["keys", "rotate"]) == 0
    assert "core: 2 keys -> 1, re-encrypted 0 secrets.ciphertext, 1 users.totp_secret_enc" in (
        capsys.readouterr().out
    )
    assert cli.main(["db", "current"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "core: c0003_notify_prefs"
    brain_id, rest = lines[1].split(" ", 1)
    assert rest == "Brain chính: 0014_learning_settings"
    # A Brain key alone, then every key (ADR 0012 section 5).
    assert cli.main(["keys", "rotate", "--brain", brain_id]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"{brain_id}: 2 keys -> 1, re-encrypted 0 secrets.ciphertext")
    assert "core:" not in out
    assert cli.main(["keys", "rotate", "--all"]) == 0
    assert "core: 2 keys -> 1" in capsys.readouterr().out
    assert cli.main(["keys", "rotate", "--brain", "zzzzzzzz"]) == 1
    # The two trees are migrated apart; a revision must say which one.
    with pytest.raises(SystemExit, match="--core or --brain"):
        cli.main(["db", "downgrade", "0011_chat_list"])
    assert cli.main(["db", "downgrade", "0011_chat_list", "--brain", brain_id]) == 0
    capsys.readouterr()
    assert cli.main(["db", "current"]) == 0
    assert capsys.readouterr().out.strip().splitlines()[1].endswith(": 0011_chat_list")
    assert cli.main(["db", "upgrade"]) == 0
    assert f"{brain_id}: 0014_learning_settings" in capsys.readouterr().out
    assert cli.main(["db", "downgrade", "base", "--core"]) == 0
    capsys.readouterr()
    assert cli.main(["db", "current"]) == 0
    assert capsys.readouterr().out.strip() == "core: (empty database)"


def test_password_mismatch(env: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter(["one long password", "two long password"])
    monkeypatch.setattr("getpass.getpass", lambda _: next(answers))
    with pytest.raises(SystemExit, match="do not match"):
        cli._read_password("x")


def test_usage_errors(env: Settings) -> None:
    with pytest.raises(SystemExit):
        cli.main(["owner", "unlock"])
    with pytest.raises(SystemExit, match="needs a revision"):
        cli.main(["db", "downgrade"])


def test_serve_calls_uvicorn(env: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    called: dict[str, object] = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: called.update(k))
    assert cli.main(["serve", "--port", "9000"]) == 0
    assert called["port"] == 9000
    assert called["host"] == "127.0.0.1"
    assert called["factory"] is True


def test_secret_commands(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    # A blank value is refused, so an engine never shows as configured without a key.
    monkeypatch.setattr("getpass.getpass", lambda _: "   ")
    assert cli.main(["secret", "set", "engine.anthropic.api_key"]) == 1
    monkeypatch.setattr("getpass.getpass", lambda _: "  sk-test-value  ")
    assert cli.main(["secret", "set", "engine.anthropic.api_key"]) == 0
    assert cli.main(["secret", "list"]) == 0
    out = capsys.readouterr().out
    assert "engine.anthropic.api_key" in out
    assert "sk-test-value" not in out
    assert cli.main(["secret", "delete", "engine.anthropic.api_key"]) == 0
    assert cli.main(["secret", "delete", "engine.anthropic.api_key"]) == 1
    with pytest.raises(SystemExit):
        cli.main(["secret", "set"])


def test_learn_commands(env: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    assert cli.main(["learn", "status"]) == 0
    assert '"level": 1' in capsys.readouterr().out
    assert cli.main(["learn", "sweep"]) == 0
    assert cli.main(["learn", "prune"]) == 0
    assert "pruned 0 evidence row(s)" in capsys.readouterr().out
