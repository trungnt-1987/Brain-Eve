# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from eve.core.config import Environment, Settings


def test_defaults_are_local_only(settings: Settings) -> None:
    assert settings.host == "127.0.0.1"
    assert settings.secure_cookies is False
    assert settings.resolved_database_url.endswith("/data/core.db")
    assert settings.legacy_database_path.name == "eve.db"
    assert settings.brain_keys_dir == settings.resolved_master_key_file.parent / "brains"
    assert settings.resolved_master_key_file.parent.name == "keys"


def test_csv_env(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    monkeypatch.setenv("EVE_ALLOWED_HOSTS", "eve.example.com, localhost")
    monkeypatch.setenv("EVE_ALLOWED_ORIGINS", "https://eve.example.com")
    loaded = Settings()
    assert loaded.allowed_hosts == ["eve.example.com", "localhost"]
    assert loaded.allowed_origins == ["https://eve.example.com"]


def test_prod_defaults_secure_cookies(settings: Settings) -> None:
    prod = Settings(
        env=Environment.PROD,
        allowed_hosts=["eve.example.com"],
        allowed_origins=["https://eve.example.com"],
    )
    assert prod.secure_cookies is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"env": "prod", "allowed_hosts": ["*"]},
        {"env": "prod", "cookie_secure": False},
        {"env": "prod", "allowed_origins": ["http://eve.example.com"]},
        {"log_level": "verbose"},
        {"allowed_origins": ["eve.example.com"]},
        {"allowed_origins": ["https://eve.example.com/"]},
        {"port": 0},
    ],
)
def test_rejects_unsafe_values(settings: Settings, kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings(**kwargs)  # type: ignore[arg-type]


def test_explicit_paths(tmp_path: Path, settings: Settings) -> None:
    custom = Settings(database_url="sqlite:///x.db", master_key_file=tmp_path / "k")
    assert custom.resolved_database_url == "sqlite:///x.db"
    assert custom.resolved_master_key_file == tmp_path / "k"
