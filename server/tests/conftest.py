# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Shared fixtures: isolated settings, migrated database, vault and HTTP client."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyotp
import pytest
from fastapi.testclient import TestClient

from eve.app import build_app
from eve.auth import totp
from eve.brains import dbcheck
from eve.core import migrate
from eve.core.config import Settings, get_settings
from eve.core.db import Database
from eve.security.vault import Vault, init_master_key
from eve.state import AppState

ORIGIN = "http://localhost:5173"
PASSWORD = "correct horse battery staple"


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.chdir(tmp_path)
    for key in list(__import__("os").environ):
        if key.startswith("EVE_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("EVE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EVE_ENV", "test")
    get_settings.cache_clear()
    # No background polling in tests: a test that needs it turns it on and calls poll_once.
    return Settings(
        data_dir=tmp_path / "data",
        env="test",
        login_rate_limit_per_minute=50,
        channel_polling=False,
        # Tool calls in chat are off by default (owner, 26/11); the tool tests need them on.
        chat_tools_enabled=True,
        brain_min_free_mb=0,
        # Eve Store reads the copy shipped with Eve, never the internet (v0.1.24).
        store_index_url="",
    )


@pytest.fixture
def db(settings: Settings) -> Iterator[Database]:
    migrate.upgrade(settings.resolved_database_url, tree="core")
    database = Database(settings.resolved_database_url)
    yield database
    database.dispose()


@pytest.fixture
def vault(settings: Settings) -> Vault:
    init_master_key(settings.resolved_master_key_file)
    return Vault.from_file(settings.resolved_master_key_file)


@pytest.fixture
def app_and_state(settings: Settings, db: Database, vault: Vault) -> tuple[object, AppState]:
    return build_app(settings, db, vault)


@pytest.fixture
def state(app_and_state: tuple[object, AppState]) -> Iterator[AppState]:
    state = app_and_state[1]
    yield state
    # Whatever Eve wrote during the test, Eve has to take back: an export of it is an import later.
    if state.paths.db_file.exists():
        with contextlib.closing(sqlite3.connect(state.paths.db_file)) as con:
            dbcheck.check_values(con)


@pytest.fixture
def client(app_and_state: tuple[object, AppState]) -> Iterator[TestClient]:
    app, _ = app_and_state
    with TestClient(app, base_url="http://localhost", headers={"Origin": ORIGIN}) as test_client:  # type: ignore[arg-type]
        yield test_client


@pytest.fixture
def owner_secret(state: AppState) -> str:
    secret = state.auth.create_owner("trung", PASSWORD).totp_secret
    assert secret
    return secret


def current_code(secret: str, now: float | None = None) -> str:
    """The six digits an authenticator app shows at ``now``.

    The clock is the one ``eve.auth.totp`` uses: tests put their own in its place."""
    app = pyotp.TOTP(secret, digits=totp.DIGITS, interval=totp.PERIOD)
    return app.at(totp.time.time() if now is None else now)  # type: ignore[attr-defined]


def login(client: TestClient, secret: str, *, now: float | None = None) -> str:
    """Sign in and return the CSRF token."""
    response = client.post(
        "/api/auth/login",
        json={"username": "trung", "password": PASSWORD, "totp": current_code(secret, now)},
    )
    assert response.status_code == 200, response.text
    token: str = response.json()["csrf_token"]
    return token


@pytest.fixture
def drive(state: AppState) -> Any:
    """Google's token endpoint and a Drive that records every call (Google Docs, v0.1.35)."""
    from tests.fake_drive import Drive  # late: it imports the tests of Google Workspace

    found = Drive()
    state.google._transport = found.transport
    state.google._public_url = lambda: "https://eve.example.com"
    return found
