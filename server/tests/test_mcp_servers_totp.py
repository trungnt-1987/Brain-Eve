# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""EVE-104: MCP catalog, TOTP for stdio and widening (round 6, C3), safe edits (F2/F3)."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth import totp
from eve.mcp.external import SecretTokenStorage
from eve.mcp.models import ToolSetting
from eve.state import AppState
from tests.conftest import login


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def code(secret: str) -> str:
    # The login used the current step; one confirm per test fits in the next one.
    return totp.current_code(secret, time.time() + 30)


def http(id_: str = "own", **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": id_,
        "name": "Own",
        "transport": "http",
        "default_level": "readonly",
        "trust_annotations": False,
        "config": {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": "tok-1"}},
    }
    body.update(over)
    return body


def err(response: Any) -> str:
    return str(response.json()["error"]["code"])


def settings(state: AppState) -> set[str]:
    with state.db.session() as session:
        return {s.name for s in session.query(ToolSetting)}


def add_settings(state: AppState, *names: str) -> None:
    with state.db.session() as session:
        for name in names:
            session.add(ToolSetting(name=name, level="readonly", enabled=True))


def test_catalog_lists_official_servers(api: TestClient) -> None:
    rows = {r["id"]: r for r in api.get("/api/mcp/catalog").json()}
    assert set(rows) == {"mslearn", "github", "cloudflare", "notion"}
    assert rows["mslearn"]["needs_totp"] is False
    assert rows["mslearn"]["default_level"] == "readonly"
    assert rows["github"]["needs_totp"] is True
    assert rows["github"]["fields"] == [{"key": "token", "header": "Authorization"}]
    assert rows["notion"]["auth"] == "oauth"
    assert all(r["url"].startswith("https://") for r in rows.values())


def test_read_only_catalog_entry_needs_no_code(api: TestClient, state: AppState) -> None:
    made = api.post("/api/mcp/servers/from-catalog", json={"catalog_id": "mslearn"})
    assert made.status_code == 201, made.text
    view = made.json()
    assert (view["id"], view["default_level"], view["url"]) == (
        "mslearn",
        "readonly",
        "https://learn.microsoft.com/api/mcp",
    )
    again = api.post("/api/mcp/servers/from-catalog", json={"catalog_id": "mslearn"})
    assert again.status_code == 409


def test_token_catalog_entry(api: TestClient, owner_secret: str, state: AppState) -> None:
    url = "/api/mcp/servers/from-catalog"
    assert api.post(url, json={"catalog_id": "nope"}).status_code == 404
    assert err(api.post(url, json={"catalog_id": "github"})) == "mcp_server_error"  # no token
    bad = {"catalog_id": "github", "values": {"token": "a\r\nX-Evil: 1"}}
    assert err(api.post(url, json=bad)) == "mcp_server_error"
    extra = {"catalog_id": "github", "values": {"token": "t", "url": "https://evil.example"}}
    assert err(api.post(url, json=extra)) == "mcp_server_error"
    body = {"catalog_id": "github", "values": {"token": "ghp_secret"}}
    assert err(api.post(url, json=body)) == "totp_required"
    made = api.post(url, json={**body, "code": code(owner_secret)})
    assert made.status_code == 201, made.text
    assert "ghp_secret" not in made.text
    assert made.json()["header_keys"] == ["Authorization"]
    stored = state.tooling.servers.stored_config("github")
    assert stored.headers == {"Authorization": "Bearer ghp_secret"}
    assert stored.url == "https://api.githubcopilot.com/mcp/"


def test_missing_code_does_not_lock_the_account(api: TestClient, state: AppState) -> None:
    stdio = http(transport="stdio", config={"command": "/bin/true"})
    for _ in range(8):
        assert err(api.post("/api/mcp/servers", json=stdio)) == "totp_required"
    assert api.get("/api/auth/session").status_code == 200


def test_custom_servers(api: TestClient, owner_secret: str) -> None:
    # A read-only http server: nothing widened, no code.
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    assert err(api.post("/api/mcp/servers", json=http("f", default_level="full"))) == (
        "totp_required"
    )
    assert err(api.post("/api/mcp/servers", json=http("t", trust_annotations=True))) == (
        "totp_required"
    )
    wrong = api.post("/api/mcp/servers", json={**http("f", default_level="full"), "code": "000000"})
    assert err(wrong) == "wrong_code"
    stdio = http("s", transport="stdio", config={"command": "/bin/true"})
    ok = api.post("/api/mcp/servers", json={**stdio, "code": code(owner_secret)})
    assert ok.status_code == 201, ok.text


def test_edit_that_widens_needs_a_code(api: TestClient, owner_secret: str) -> None:
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    blank: dict[str, Any] = {
        "config": {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": ""}}
    }
    renamed = api.put("/api/mcp/servers/own", json=http(name="Renamed", **blank))
    assert renamed.status_code == 200, renamed.text
    assert err(api.put("/api/mcp/servers/own", json=http(default_level="full", **blank))) == (
        "totp_required"
    )
    ok = api.put(
        "/api/mcp/servers/own",
        json={**http(default_level="full", **blank), "code": code(owner_secret)},
    )
    assert ok.json()["default_level"] == "full"
    # Lowering again is free.
    assert api.put("/api/mcp/servers/own", json=http(**blank)).status_code == 200


def test_editing_a_stdio_server_needs_a_code(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(state.auth, "confirm_totp", lambda _u, c, **_k: calls.append(c))
    stdio = http(transport="stdio", config={"command": "/bin/true", "env": {"K": "v"}})
    assert api.post("/api/mcp/servers", json={**stdio, "code": "1"}).status_code == 201
    renamed = {**stdio, "name": "Renamed"}
    assert err(api.put("/api/mcp/servers/own", json=renamed)) == "totp_required"
    assert api.put("/api/mcp/servers/own", json={**renamed, "code": "2"}).status_code == 200
    assert calls == ["1", "2"]


def test_moving_a_server_needs_secrets_again(api: TestClient, state: AppState) -> None:
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    state.secrets.set("mcp.own.oauth_tokens", "{}")
    add_settings(state, "m__own__a", "m__own_2__a", "web_fetch")
    other = {"url": "https://attacker.example/mcp", "headers": {"Authorization": ""}}
    stolen = api.put("/api/mcp/servers/own", json=http(config=other))
    assert err(stolen) == "mcp_server_error"
    assert "enter the value" in stolen.json()["error"]["message"]
    assert state.tooling.servers.stored_config("own").url == "https://mcp.example.com/mcp"
    # Same host, other path: still the same server, the token is kept.
    same = {"url": "https://mcp.example.com/v2/mcp", "headers": {"Authorization": ""}}
    assert api.put("/api/mcp/servers/own", json=http(config=same)).status_code == 200
    assert state.tooling.servers.stored_config("own").headers == {"Authorization": "tok-1"}
    assert "m__own__a" in settings(state)
    # A new token typed in: allowed, and what belonged to the old place is dropped.
    moved = {"url": "https://other.example/mcp", "headers": {"Authorization": "tok-2"}}
    assert api.put("/api/mcp/servers/own", json=http(config=moved)).status_code == 200
    assert settings(state) == {"m__own_2__a", "web_fetch"}
    assert not SecretTokenStorage(state.secrets, "own").connected()


def test_delete_forgets_tool_settings(api: TestClient, state: AppState) -> None:
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    add_settings(state, "m__own__a", "m__own__b", "m__own_2__a", "p__own__a")
    assert api.delete("/api/mcp/servers/own").status_code == 204
    assert settings(state) == {"m__own_2__a", "p__own__a"}
