# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Round 6 (B2): raising a tool to ``full`` and turning a plugin on need a fresh TOTP code."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth import totp
from eve.mcp.types import Level, Tool, ToolContext
from eve.state import AppState
from tests.conftest import login
from tests.test_plugins import write_plugin


def make_tool(name: str, level: Level) -> Tool:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        return "ok"

    return Tool(name, f"{name} tool", {"type": "object"}, level, "builtin", handler)


@pytest.fixture
def api(client: TestClient, state: AppState, owner_secret: str) -> TestClient:
    hub = state.tooling.hub
    hub.register(make_tool("safe_x", Level.SAFE))
    hub.register(make_tool("full_x", Level.FULL))
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def code(secret: str, steps: int = 1) -> str:
    return totp.current_code(secret, time.time() + 30 * steps)


def tool(rows: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(r for r in rows if r["name"] == name)


def patch(api: TestClient, name: str, **body: Any) -> Any:
    return api.patch(f"/api/mcp/tools/{name}", json=body)


def test_raising_to_full_needs_a_code(api: TestClient, owner_secret: str, state: AppState) -> None:
    missing = patch(api, "safe_x", level="full")
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "totp_required"
    wrong = patch(api, "safe_x", level="full", code="000000")
    assert wrong.json()["error"]["code"] == "wrong_code"
    assert tool(api.get("/api/mcp/tools").json(), "safe_x")["level"] == "safe"
    ok = patch(api, "safe_x", level="full", code=code(owner_secret))
    assert ok.status_code == 200, ok.text
    assert tool(ok.json(), "safe_x")["level"] == "full"
    # Already full and on: other edits need no code.
    assert patch(api, "safe_x", level="full").status_code == 200
    events = [e.action for e in state.audit.recent(20)]
    assert "auth.totp_confirm" in events


def test_lowering_and_switching_off_need_no_code(api: TestClient) -> None:
    assert patch(api, "full_x", level="safe").status_code == 200
    assert patch(api, "safe_x", enabled=False).status_code == 200
    assert patch(api, "full_x", enabled=False).status_code == 200
    assert patch(api, "safe_x", level="readonly").status_code == 200


def test_back_to_a_full_default_needs_a_code(api: TestClient, owner_secret: str) -> None:
    assert patch(api, "full_x", level="safe").status_code == 200
    reset = patch(api, "full_x", level=None)
    assert reset.json()["error"]["code"] == "totp_required"
    ok = patch(api, "full_x", level=None, code=code(owner_secret))
    assert tool(ok.json(), "full_x")["level"] == "full"


def test_switching_on_a_full_tool_needs_a_code(api: TestClient, owner_secret: str) -> None:
    assert patch(api, "full_x", enabled=False).status_code == 200
    on = patch(api, "full_x", enabled=True)
    assert on.json()["error"]["code"] == "totp_required"
    ok = patch(api, "full_x", enabled=True, code=code(owner_secret))
    assert tool(ok.json(), "full_x")["enabled"] is True


def test_a_missing_code_does_not_count_towards_the_lockout(
    api: TestClient, owner_secret: str
) -> None:
    for _ in range(12):
        assert patch(api, "safe_x", level="full").json()["error"]["code"] == "totp_required"
    assert patch(api, "safe_x", level="full", code=code(owner_secret)).status_code == 200


def test_unknown_tool_is_404(api: TestClient) -> None:
    assert patch(api, "nope", level="full").status_code == 404


def test_plugin_enable_needs_a_code(api: TestClient, owner_secret: str, state: AppState) -> None:
    write_plugin(state.settings.resolved_plugins_dir)
    api.post("/api/plugins/rescan")
    url = "/api/plugins/hello/enable"
    assert api.post("/api/plugins/nope/enable", json={"acknowledge_code": True}).status_code == 404
    missing = api.post(url, json={"acknowledge_code": True})
    assert missing.json()["error"]["code"] == "totp_required"
    no_ack = api.post(url, json={"code": code(owner_secret)})
    assert no_ack.status_code == 400
    assert no_ack.json()["error"]["code"] == "bad_request"
    wrong = api.post(url, json={"acknowledge_code": True, "code": "000000"})
    assert wrong.json()["error"]["code"] == "wrong_code"
    assert api.get("/api/plugins").json()[0]["status"] == "off"
    ok = api.post(url, json={"acknowledge_code": True, "code": code(owner_secret)})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "on"
    replay = api.post(url, json={"acknowledge_code": True, "code": code(owner_secret)})
    assert replay.json()["error"]["code"] == "wrong_code"
    assert api.post("/api/plugins/hello/disable").json()["status"] == "off"
