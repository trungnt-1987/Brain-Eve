# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""EVE-104: MCP catalog, TOTP for stdio and widening (round 6, C3), safe edits (F2/F3)."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core.errors import NotFoundError
from eve.mcp.external import SecretTokenStorage
from eve.mcp.models import ToolSetting
from eve.state import AppState
from tests.conftest import PASSWORD, login


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def code(secret: str) -> str:
    """The owner's password: these actions take the password or PIN since M12 (owner 03/12)."""
    return PASSWORD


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
    assert set(rows) == {"mslearn", "github", "cloudflare", "notion", "composio", "meta_ads"}
    assert rows["mslearn"]["needs_totp"] is False
    assert rows["mslearn"]["default_level"] == "readonly"
    assert rows["github"]["needs_totp"] is True
    assert rows["github"]["fields"] == [{"key": "token", "header": "Authorization"}]
    assert rows["notion"]["auth"] == "oauth"
    assert all(r["url"].startswith("https://") for r in rows.values())
    # M12: Composio runs actions of many apps, Meta Ads can spend money: both Full, never trusted.
    for gateway in ("composio", "meta_ads"):
        assert rows[gateway]["default_level"] == "full"
        assert rows[gateway]["trust_annotations"] is False
        assert rows[gateway]["needs_totp"] is True
    assert rows["composio"]["fields"] == [{"key": "token", "header": "x-consumer-api-key"}]
    assert rows["meta_ads"]["fields"] == [{"key": "token", "header": "Authorization"}]


def test_composio_key_goes_in_its_own_header(
    api: TestClient, owner_secret: str, state: AppState
) -> None:
    body = {"catalog_id": "composio", "values": {"token": "ck_test_value"}}
    assert err(api.post("/api/mcp/servers/from-catalog", json=body)) == "secret_required"
    made = api.post("/api/mcp/servers/from-catalog", json={**body, "code": code(owner_secret)})
    assert made.status_code == 201, made.text
    assert "ck_test_value" not in made.text
    stored = state.tooling.servers.stored_config("composio")
    assert stored.headers == {"x-consumer-api-key": "ck_test_value"}
    assert stored.url == "https://connect.composio.dev/mcp"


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
    assert err(api.post(url, json=body)) == "secret_required"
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
        assert err(api.post("/api/mcp/servers", json=stdio)) == "secret_required"
    assert api.get("/api/auth/session").status_code == 200


def test_custom_servers(api: TestClient, owner_secret: str) -> None:
    # A read-only http server: nothing widened, no code.
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    assert err(api.post("/api/mcp/servers", json=http("f", default_level="full"))) == (
        "secret_required"
    )
    assert err(api.post("/api/mcp/servers", json=http("t", trust_annotations=True))) == (
        "secret_required"
    )
    wrong = api.post("/api/mcp/servers", json={**http("f", default_level="full"), "code": "000000"})
    assert err(wrong) == "wrong_secret"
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
        "secret_required"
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
    monkeypatch.setattr(state.auth, "confirm_secret", lambda _u, c, **_k: calls.append(c))
    stdio = http(transport="stdio", config={"command": "/bin/true", "env": {"K": "v"}})
    assert api.post("/api/mcp/servers", json={**stdio, "code": "1"}).status_code == 201
    renamed = {**stdio, "name": "Renamed"}
    assert err(api.put("/api/mcp/servers/own", json=renamed)) == "secret_required"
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


def test_moving_or_re_enabling_a_wide_server_needs_a_code(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(state.auth, "confirm_secret", lambda _u, c, **_k: calls.append(c))
    wide = http(default_level="full", trust_annotations=True)
    assert api.post("/api/mcp/servers", json={**wide, "code": "1"}).status_code == 201
    # The owner approved full + trust for this host, not for another one.
    moved = {"url": "https://other.example/mcp", "headers": {"Authorization": "tok-2"}}
    assert err(api.put("/api/mcp/servers/own", json={**wide, "config": moved})) == "secret_required"
    assert (
        api.put("/api/mcp/servers/own", json={**wide, "config": moved, "code": "2"}).status_code
        == 200
    )
    # Switching off is free; switching back on is not.
    off = {**wide, "config": {**moved, "headers": {"Authorization": ""}}, "enabled": False}
    assert api.put("/api/mcp/servers/own", json=off).status_code == 200
    on = {**off, "enabled": True}
    assert err(api.put("/api/mcp/servers/own", json=on)) == "secret_required"
    assert api.put("/api/mcp/servers/own", json={**on, "code": "3"}).status_code == 200
    assert calls == ["1", "2", "3"]


def test_new_stdio_arguments_need_secrets_again(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(state.auth, "confirm_secret", lambda *_a, **_k: None)
    cfg = {"command": "npx", "args": ["-y", "pkg-a@1.0.0"], "env": {"K": "v"}}
    stdio = http(transport="stdio", config=cfg, code="1")
    assert api.post("/api/mcp/servers", json=stdio).status_code == 201
    other = {**stdio, "config": {**cfg, "args": ["-y", "pkg-b@1.0.0"], "env": {"K": ""}}}
    assert (
        "enter the value" in api.put("/api/mcp/servers/own", json=other).json()["error"]["message"]
    )
    same = {**stdio, "config": {**cfg, "env": {"K": ""}}}
    assert api.put("/api/mcp/servers/own", json=same).status_code == 200
    assert state.tooling.servers.stored_config("own").env == {"K": "v"}


@pytest.mark.parametrize("bad", ["gh__x", "gh_", "Gh", "1gh", "a" * 25])
def test_server_ids_cannot_prefix_each_other(api: TestClient, bad: str) -> None:
    assert api.post("/api/mcp/servers", json=http(bad)).status_code == 422


def test_new_server_does_not_inherit_old_settings(api: TestClient, state: AppState) -> None:
    add_settings(state, "m__own__a", "m__own_x__a")
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    assert settings(state) == {"m__own_x__a"}


def test_invalid_port_counts_as_a_move() -> None:
    from eve.mcp.routes import _origin

    assert _origin("https://h.example:99999/mcp") is None
    assert _origin("https://H.example/mcp") == ("https", "h.example", None)


def test_disconnect_switches_off_and_signs_out(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(state.auth, "confirm_secret", lambda _u, c, **_k: calls.append(c))
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    state.secrets.set("mcp.own.oauth_tokens", '{"access_token": "x", "token_type": "Bearer"}')
    assert SecretTokenStorage(state.secrets, "own").connected()
    off = api.post("/api/mcp/servers/own/disconnect")
    assert off.status_code == 200, off.text
    assert off.json()["enabled"] is False
    assert not SecretTokenStorage(state.secrets, "own").connected()
    # The header token stays, so connecting again needs nothing typed in.
    assert state.tooling.servers.stored_config("own").headers == {"Authorization": "tok-1"}
    # A read-only http server comes back on without a code; the refresh failure is only shown.
    on = api.post("/api/mcp/servers/own/connect")
    assert on.status_code == 200, on.text
    assert on.json()["enabled"] is True
    assert calls == []
    assert api.post("/api/mcp/servers/nope/disconnect").status_code == 404
    assert api.post("/api/mcp/servers/nope/connect").status_code == 404


def test_connecting_a_wide_server_again_needs_a_code(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(state.auth, "confirm_secret", lambda _u, c, **_k: calls.append(c))
    wide = http(default_level="full")
    assert api.post("/api/mcp/servers", json={**wide, "code": "1"}).status_code == 201
    assert api.post("/api/mcp/servers/own/disconnect").status_code == 200
    assert calls == ["1"]
    assert err(api.post("/api/mcp/servers/own/connect")) == "secret_required"
    assert state.tooling.servers.view("own").enabled is False
    assert api.post("/api/mcp/servers/own/connect", json={"code": "2"}).status_code == 200
    assert calls == ["1", "2"]
    # Already on: nothing to widen, no code asked.
    assert api.post("/api/mcp/servers/own/connect").status_code == 200
    assert calls == ["1", "2"]


def test_connect_with_a_wrong_code_stays_off(api: TestClient, owner_secret: str) -> None:
    assert (
        api.post(
            "/api/mcp/servers", json={**http(default_level="full"), "code": code(owner_secret)}
        ).status_code
        == 201
    )
    assert api.post("/api/mcp/servers/own/disconnect").status_code == 200
    bad = api.post("/api/mcp/servers/own/connect", json={"code": "000000"})
    assert err(bad) == "wrong_secret"
    assert api.get("/api/mcp/servers").json()[0]["enabled"] is False


def test_connect_refuses_a_server_changed_after_the_decision(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review F1: an edit between the TOTP decision and the switch cannot ride along."""
    monkeypatch.setattr(state.auth, "confirm_secret", lambda _u, _c, **_k: None)
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    assert api.post("/api/mcp/servers/own/disconnect").status_code == 200
    servers = state.tooling.servers
    real = servers.snapshot

    def racing(server_id: str) -> Any:
        seen = real(server_id)
        # While the owner's "connect" is being decided, the stored server is widened (still off,
        # so the edit itself needs no code).
        widened = {**http(default_level="full"), "enabled": False}
        widened["config"] = {**widened["config"], "headers": {"Authorization": ""}}
        assert api.put("/api/mcp/servers/own", json=widened).status_code == 200
        return seen

    monkeypatch.setattr(servers, "snapshot", racing)
    assert api.post("/api/mcp/servers/own/connect").status_code == 409
    assert servers.view("own").enabled is False


@pytest.mark.parametrize(
    "body",
    [
        http(trust_annotations=True),
        {
            "id": "own",
            "name": "Own",
            "transport": "stdio",
            "default_level": "readonly",
            "config": {"command": "demo-mcp"},
        },
    ],
)
def test_connecting_stdio_or_trusting_server_needs_a_code(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch, body: dict[str, Any]
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(state.auth, "confirm_secret", lambda _u, c, **_k: calls.append(c))
    assert api.post("/api/mcp/servers", json={**body, "code": "1"}).status_code == 201
    assert api.post("/api/mcp/servers/own/disconnect").status_code == 200
    assert err(api.post("/api/mcp/servers/own/connect")) == "secret_required"
    assert calls == ["1"]


def test_disconnected_server_is_not_reopened(api: TestClient, state: AppState) -> None:
    """Review F2/F3: refresh refuses, tool grants end, OAuth client info is dropped."""
    assert api.post("/api/mcp/servers", json=http()).status_code == 201
    state.secrets.set("mcp.own.oauth_client", '{"client_id": "c"}')
    hub = state.tooling.hub
    hub._grants[("chat-1", "m__own__run")] = time.monotonic() + 600
    hub._grants[("chat-1", "m__own_2__run")] = time.monotonic() + 600
    assert api.post("/api/mcp/servers/own/disconnect").status_code == 200
    assert set(hub._grants) == {("chat-1", "m__own_2__run")}
    refused = api.post("/api/mcp/servers/own/refresh")
    assert (refused.status_code, err(refused)) == (409, "server_disabled")
    with pytest.raises(NotFoundError):
        state.secrets.get("mcp.own.oauth_client")
