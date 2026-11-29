# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
""" "Engine" became "Models" (ADR 0014): columns, secret names and environment names."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from eve.core import migrate
from eve.core.config import Settings, legacy_env_in_use
from eve.security.secrets import InvalidSecretError, is_core_secret, renamed_secret
from eve.state import AppState

NOW = "2026-11-29 03:00:00"


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def _columns(path: Path, table: str) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {row[1] for row in con.execute(f"pragma table_info({table})")}
    finally:
        con.close()


def test_brain_columns_are_renamed_and_back(tmp_path: Path) -> None:
    db = tmp_path / "brain.db"
    migrate.upgrade(_url(db), "0014_learning_settings")
    con = sqlite3.connect(db)
    con.execute(
        "insert into conversations (id, user_id, title, engine, created_at, updated_at)"
        " values ('c1', 1, 't', 'ollama', ?, ?)",
        (NOW, NOW),
    )
    con.commit()
    con.close()
    # Stop at 0015: 0016 lets a chat with no model follow the order of use (ADR 0014).
    migrate.upgrade(_url(db), "0015_provider_names")
    for table in ("conversations", "chat_messages", "projects", "scheduled_jobs", "learning_runs"):
        assert "provider" in _columns(db, table), table
        assert "engine" not in _columns(db, table), table
    con = sqlite3.connect(db)
    assert con.execute("select provider from conversations").fetchall() == [("ollama",)]
    con.close()
    migrate.downgrade(_url(db), "0014_learning_settings")
    assert "engine" in _columns(db, "conversations")
    con = sqlite3.connect(db)
    assert con.execute("select engine from conversations").fetchall() == [("ollama",)]
    con.close()


def _secret_names(path: Path) -> list[str]:
    con = sqlite3.connect(path)
    try:
        return sorted(r[0] for r in con.execute("select name from secrets"))
    finally:
        con.close()


def test_core_keys_are_renamed_and_an_existing_new_name_wins(tmp_path: Path) -> None:
    db = tmp_path / "core.db"
    migrate.upgrade(_url(db), "c0003_notify_prefs", tree="core")
    con = sqlite3.connect(db)
    for name, value in (
        ("engine.anthropic.api_key", "old-a"),
        ("engine.openai.api_key", "old-o"),
        ("models.openai.api_key", "new-o"),
        ("push.vapid_private_key", "p"),
    ):
        con.execute(
            "insert into secrets (name, ciphertext, created_at, updated_at) values (?, ?, ?, ?)",
            (name, value, NOW, NOW),
        )
    con.commit()
    con.close()
    migrate.upgrade(_url(db), tree="core")
    assert _secret_names(db) == [
        "engine.openai.api_key",  # models.openai.api_key already existed: nothing overwritten
        "models.anthropic.api_key",
        "models.openai.api_key",
        "push.vapid_private_key",
    ]
    con = sqlite3.connect(db)
    rows = dict(con.execute("select name, ciphertext from secrets"))
    con.close()
    assert rows["models.anthropic.api_key"] == "old-a"
    assert rows["models.openai.api_key"] == "new-o"
    migrate.downgrade(_url(db), "c0003_notify_prefs", tree="core")
    assert "engine.anthropic.api_key" in _secret_names(db)


def test_old_secret_names_are_refused_with_the_new_one(state: AppState) -> None:
    with pytest.raises(InvalidSecretError, match=r"models\.anthropic\.api_key"):
        state.secrets.set("engine.anthropic.api_key", "sk-x")
    with pytest.raises(InvalidSecretError, match="models"):
        state.secrets.replace_many({"engine.openai.api_key": "sk-x"})
    state.secrets.set("models.anthropic.api_key", "sk-x")
    assert state.core.secrets.get("models.anthropic.api_key") == "sk-x"
    assert renamed_secret("engine.gemini.api_key") == "models.gemini.api_key"
    assert renamed_secret("channel.telegram.bot_token") == "channel.telegram.bot_token"
    assert is_core_secret("engine.gemini.api_key")  # a v0.0.x database still splits right


def test_old_environment_names_are_not_read_any_more(monkeypatch: pytest.MonkeyPatch) -> None:
    # Trung, table (a) C2: only the new names; the old ones are only named in a log line.
    monkeypatch.setenv("EVE_ENGINE_DEFAULT", "ollama")
    monkeypatch.setenv("EVE_ENGINE_TIMEOUT_SECONDS", "120")
    monkeypatch.setenv("EVE_LEARNING_ENGINE", "ollama")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.models_default == "anthropic"
    assert settings.models_timeout_seconds == 300
    assert settings.learning_provider is None
    monkeypatch.setenv("EVE_MODELS_DEFAULT", "gemini")
    assert Settings(_env_file=None).models_default == "gemini"  # type: ignore[call-arg]
    assert Settings(_env_file=None, models_default="openai").models_default == "openai"  # type: ignore[call-arg]
    assert legacy_env_in_use({"EVE_ENGINE_DEFAULT": "x", "EVE_OTHER": "y"}) == [
        ("EVE_ENGINE_DEFAULT", "EVE_MODELS_DEFAULT")
    ]
    assert legacy_env_in_use({"EVE_MODELS_DEFAULT": "x"}) == []
