# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Display choices kept on the server for every device (M9.2, Settings > Display)."""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from eve.auth import display
from eve.auth.models import User
from eve.core import migrate
from eve.state import AppState
from tests.conftest import login

DEFAULTS = {
    "version": 1,
    "language": None,
    "date_format": None,
    "hour12": None,
    "timezone": None,
    "palette": None,
}


def test_display_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/auth/display").status_code == 401
    assert client.put("/api/auth/display", json={"palette": "forest"}).status_code in (401, 403)


def test_display_needs_the_csrf_token(client: TestClient, owner_secret: str) -> None:
    login(client, owner_secret)
    assert client.put("/api/auth/display", json={"palette": "forest"}).status_code == 403


def test_display_round_trip(client: TestClient, owner_secret: str, state: AppState) -> None:
    csrf = login(client, owner_secret)
    first = client.get("/api/auth/display").json()
    assert first == {**DEFAULTS, "server_timezone": state.settings.timezone}
    choice = {
        "language": "en",
        "date_format": "ymd",
        "hour12": True,
        "timezone": "Europe/Berlin",
        "palette": "amber",
    }
    saved = client.put("/api/auth/display", json=choice, headers={"X-CSRF-Token": csrf})
    assert saved.status_code == 200, saved.text
    assert client.get("/api/auth/display").json() == {
        **DEFAULTS,
        **choice,
        "server_timezone": state.settings.timezone,
    }
    # A field left out goes back to its default.
    client.put("/api/auth/display", json={"palette": "violet"}, headers={"X-CSRF-Token": csrf})
    again = client.get("/api/auth/display").json()
    assert again["palette"] == "violet"
    assert again["language"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"palette": "neon"},
        {"language": "fr"},
        {"date_format": "%Y"},
        {"hour12": "yes please"},
        {"timezone": "Mars/Olympus"},
        {"timezone": "../../etc/passwd"},
        {"timezone": "/etc/localtime"},
        {"timezone": "EST5EDT,M3.2.0,M11.1.0"},
        {"timezone": "A" * 65},
        {"version": 2},
        {"theme": "dark"},  # light/dark stays in the browser
        {"css": "body{display:none}"},
    ],
)
def test_display_rejects_unknown_values(
    client: TestClient, owner_secret: str, body: dict[str, object]
) -> None:
    csrf = login(client, owner_secret)
    response = client.put("/api/auth/display", json=body, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 422


def test_display_does_not_touch_the_layout(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    layout = [{"id": "todo", "span": 12, "hidden": False}]
    client.put("/api/auth/layout", json={"overview": layout}, headers={"X-CSRF-Token": csrf})
    client.put("/api/auth/display", json={"palette": "forest"}, headers={"X-CSRF-Token": csrf})
    assert client.get("/api/auth/layout").json()["overview"] == layout


def test_broken_stored_display_falls_back_to_defaults(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    login(client, owner_secret)
    with state.core.db.session() as session:
        for user in session.query(User).all():
            user.ui_prefs = '{"palette": "gone", "timezone": "Nowhere/Land"}'
    body = client.get("/api/auth/display").json()
    assert {k: body[k] for k in DEFAULTS} == DEFAULTS


def test_dump_leaves_defaults_out() -> None:
    stored = display.dump(display.DisplayPrefs(palette="forest"))
    assert stored == '{"version":1,"palette":"forest"}'
    assert display.load(None) == display.DisplayPrefs()
    assert display.load("not json") == display.DisplayPrefs()


@pytest.mark.parametrize("name", ["Asia/Ho_Chi_Minh", "UTC", "America/Argentina/Buenos_Aires"])
def test_known_zones(name: str) -> None:
    assert display.valid_zone(name)


def test_migration_adds_and_drops_the_column(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'core.db'}"
    migrate.upgrade(url, tree="core")
    engine = sa.create_engine(url)
    try:
        columns = {c["name"] for c in sa.inspect(engine).get_columns("users")}
        assert "ui_prefs" in columns
        migrate.downgrade(url, "c0001_core", tree="core")
        columns = {c["name"] for c in sa.inspect(engine).get_columns("users")}
        assert "ui_prefs" not in columns
        assert "ui_layout" in columns
    finally:
        engine.dispose()
