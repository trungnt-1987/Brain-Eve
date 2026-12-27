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
    # Two-factor sign-in is optional (v0.0.3 Đợt 5, 5B): off unless asked for.
    assert "Two-factor sign-in: off" in out
    assert "otpauth://" not in out
    assert cli.main(["owner", "create", "other"]) == 1
    assert cli.main(["owner", "unlock", "trung"]) == 0
    assert cli.main(["owner", "reset-totp", "trung"]) == 0
    out = capsys.readouterr().out
    assert "otpauth://totp/Eve:trung" in out
    assert out.count("-") >= 20  # ten recovery codes such as ABCD-EFGH-JKMN
    assert cli.main(["owner", "reset-password", "trung"]) == 0
    assert cli.main(["keys", "rotate"]) == 0
    assert "core: 2 keys -> 1, re-encrypted 0 secrets.ciphertext, 1 users.totp_secret_enc" in (
        capsys.readouterr().out
    )
    assert cli.main(["db", "current"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "core: c0008_two_factor"
    brain_id, rest = lines[1].split(" ", 1)
    assert rest == "Bộ não chính: 0046_documents_links"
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
    assert f"{brain_id}: 0046_documents_links" in capsys.readouterr().out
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

    served: list[uvicorn.Config] = []

    def run(self: uvicorn.Server) -> None:
        self.started = True
        served.append(self.config)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    assert cli.main(["serve", "--port", "9000"]) == 0
    assert (served[0].host, served[0].port) == ("127.0.0.1", 9000)
    # Well under the 10 seconds Docker gives a container that has no stop_grace_period.
    assert served[0].timeout_graceful_shutdown == cli.STOP_SECONDS <= 5


def test_secret_commands(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    # A blank value is refused, so a provider never shows as configured without a key.
    monkeypatch.setattr("getpass.getpass", lambda _: "   ")
    assert cli.main(["secret", "set", "models.anthropic.api_key"]) == 1
    monkeypatch.setattr("getpass.getpass", lambda _: "  sk-test-value  ")
    assert cli.main(["secret", "set", "models.anthropic.api_key"]) == 0
    assert cli.main(["secret", "list"]) == 0
    out = capsys.readouterr().out
    assert "models.anthropic.api_key" in out
    assert "sk-test-value" not in out
    assert cli.main(["secret", "delete", "models.anthropic.api_key"]) == 0
    assert cli.main(["secret", "delete", "models.anthropic.api_key"]) == 1
    with pytest.raises(SystemExit):
        cli.main(["secret", "set"])


def test_secret_set_from_stdin(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Setup scripts pipe the value in; only the first line counts and blank is refused."""
    import io

    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))
    assert cli.main(["secret", "set", "channel.zalo_personal.sidecar_secret", "--stdin"]) == 1
    monkeypatch.setattr("sys.stdin", io.StringIO("abc123secret\nsecond line\n"))
    assert cli.main(["secret", "set", "channel.zalo_personal.sidecar_secret", "--stdin"]) == 0
    assert "abc123secret" not in capsys.readouterr().out


def test_learn_commands(env: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    assert cli.main(["learn", "status"]) == 0
    assert '"level": 1' in capsys.readouterr().out
    assert cli.main(["learn", "sweep"]) == 0
    assert cli.main(["learn", "prune"]) == 0
    assert "pruned 0 evidence row(s)" in capsys.readouterr().out


def test_owner_create_from_installer(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The installer pipes the password on standard input (never in ``ps`` or the log)."""
    import io

    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    with pytest.raises(SystemExit) as none:
        cli.main(["owner", "exists"])
    assert none.value.code == 3
    monkeypatch.setattr("sys.stdin", io.StringIO("a generated long password 42\n"))
    assert cli.main(["owner", "create", "admin", "--password-stdin", "--generated", "--2fa"]) == 0
    out = capsys.readouterr().out
    assert "otpauth://totp/Eve:admin" in out
    assert "a generated long password" not in out
    assert cli.main(["owner", "exists"]) == 0
    assert cli.main(["owner", "reset-totp", "admin", "--off"]) == 0
    assert "two-factor sign-in is off" in capsys.readouterr().out


def test_reset_password_from_a_pipe_and_without_a_terminal(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """QA1-006: ``--password-stdin`` works for ``reset-password`` too, and without a terminal
    the command ends with one line, not a traceback (``docker compose exec -T``)."""
    import getpass
    import io
    import warnings

    from eve.auth.models import User
    from eve.auth.passwords import verify_password
    from eve.core.db import Database

    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("the first long password 1\n"))
    assert cli.main(["owner", "create", "chu.eve", "--password-stdin"]) == 0

    def stored() -> str:
        db = Database(env.resolved_database_url)
        try:
            with db.session() as session:
                return str(session.query(User).one().password_hash)
        finally:
            db.dispose()

    monkeypatch.setattr("sys.stdin", io.StringIO("Mat khau moi rat dai 2027\n"))
    assert cli.main(["owner", "reset-password", "chu.eve", "--password-stdin"]) == 0
    assert "password changed" in capsys.readouterr().out
    assert verify_password(stored(), "Mat khau moi rat dai 2027")

    def no_terminal(prompt: str) -> str:
        warnings.warn("Can not control echo on the terminal.", getpass.GetPassWarning, stacklevel=1)
        raise AssertionError("must not go on to read the password with the echo on")

    monkeypatch.setattr("getpass.getpass", no_terminal)
    with pytest.raises(SystemExit, match="--password-stdin"):
        cli.main(["owner", "reset-password", "chu.eve"])

    def closed(prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("getpass.getpass", closed)
    with pytest.raises(SystemExit, match="no terminal"):
        cli.main(["owner", "reset-password", "chu.eve"])
    assert verify_password(stored(), "Mat khau moi rat dai 2027")  # unchanged


def test_learn_status_after_eve_has_learned(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """QA4-005: once there is a last run, the status holds a datetime; it must still print."""
    import json
    from datetime import UTC, datetime

    from eve.learning.service import LearningService

    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    real = LearningService.status

    def learned(self: LearningService) -> dict[str, object]:
        return {**real(self), "last_run_at": datetime(2026, 12, 22, 9, 30, tzinfo=UTC)}

    monkeypatch.setattr(LearningService, "status", learned)
    capsys.readouterr()
    assert cli.main(["learn", "status"]) == 0
    assert json.loads(capsys.readouterr().out)["last_run_at"] == "2026-12-22T09:30:00+00:00"
