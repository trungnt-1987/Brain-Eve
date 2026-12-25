# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""External MCP servers (EVE-026): config encryption, listing, calls, levels, OAuth plumbing."""

from __future__ import annotations

import asyncio
import os
import sys
import textwrap
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from sqlalchemy import select

from eve.core.errors import ConflictError, NotFoundError
from eve.mcp import external
from eve.mcp.external import (
    ExternalServers,
    McpServerError,
    RemoteTool,
    SecretTokenStorage,
    ServerConfig,
    ServerInput,
    check_url,
    level_for,
    render_result,
)
from eve.mcp.models import McpServer
from eve.mcp.types import Level, Mode, ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import login


def demo_server() -> MCPServer:
    server = MCPServer("demo")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    @server.tool(annotations=ToolAnnotations(destructive_hint=False))
    def note(text: str) -> str:
        """Save a note."""
        return f"saved {text}"

    @server.tool()
    def wipe() -> str:
        """Delete everything."""
        raise RuntimeError("refused")

    return server


@pytest.fixture
def servers(state: AppState) -> ExternalServers:
    demo = demo_server()

    @asynccontextmanager
    async def connector(
        server_id: str, transport: str, cfg: ServerConfig, auth: Any
    ) -> AsyncIterator[Any]:
        async with Client(demo) as client:
            yield client

    ext = state.tooling.servers
    ext._connector = connector
    return ext


STDIO = ServerInput(
    id="demo",
    name="Demo",
    transport="stdio",
    config=ServerConfig(command="demo-mcp", args=["--x"], env={"API_TOKEN": "s3cret"}),
)


def test_config_is_encrypted_and_hidden(servers: ExternalServers, state: AppState) -> None:
    view = servers.create(STDIO, actor="trung")
    assert view.env_keys == ["API_TOKEN"]
    assert "s3cret" not in repr(view)
    with state.db.session() as session:
        row = session.scalars(select(McpServer)).one()
        assert "s3cret" not in row.config
        assert "demo-mcp" not in row.config
    assert servers.config_for_edit("demo").env == {"API_TOKEN": ""}
    assert servers.stored_config("demo").env == {"API_TOKEN": "s3cret"}
    with pytest.raises(ConflictError):
        servers.create(STDIO)


def test_refresh_and_call(servers: ExternalServers, state: AppState) -> None:
    servers.create(STDIO)
    hub = state.tooling.hub

    async def scenario() -> list[Any]:
        await servers.refresh("demo")
        names = {t.name: t.level for t in hub.tools(Mode.FULL) if t.source == "mcp:demo"}
        assert names == {
            "m__demo__add": Level.FULL,
            "m__demo__note": Level.FULL,
            "m__demo__wipe": Level.FULL,
        }
        assert "m__demo__add" not in {s.name for s in hub.specs(Mode.SAFE)}
        hub.configure("m__demo__add", level=Level.READONLY)
        ok = await hub.call(
            ToolCall("1", "m__demo__add", {"a": 2, "b": 3}), ToolContext(), Mode.SAFE
        )
        bad = await hub.call(ToolCall("2", "m__demo__add", {"a": "x"}), ToolContext(), Mode.SAFE)
        view = servers.view("demo")
        await servers.close()
        return [ok, bad, view]

    ok, bad, view = asyncio.run(scenario())
    assert (ok.status, ok.text) == ("ok", "5")
    assert bad.status == "error"
    assert view.tools == ["add", "note", "wipe"]


def test_trusted_annotations(servers: ExternalServers, state: AppState) -> None:
    servers.create(
        STDIO.model_copy(update={"trust_annotations": True, "default_level": Level.SAFE})
    )

    async def scenario() -> dict[str, Level]:
        await servers.refresh("demo")
        levels = {t.name: t.level for t in servers.tools()}
        # SR-01: output of an outside server is untrusted and it may reach the network.
        assert all(t.untrusted_output and t.egress for t in servers.tools())
        out = await state.tooling.hub.call(
            ToolCall("1", "m__demo__note", {"text": "hi"}), ToolContext(), Mode.SAFE
        )
        assert out.text == "saved hi"
        await servers.close()
        return levels

    levels = asyncio.run(scenario())
    assert levels == {
        "m__demo__add": Level.READONLY,
        "m__demo__note": Level.SAFE,
        "m__demo__wipe": Level.FULL,
    }


def test_level_for() -> None:
    tool = RemoteTool("t", "d", {}, read_only=None, destructive=None)
    assert level_for(tool, Level.SAFE, trust=False) is Level.SAFE
    assert level_for(tool, Level.SAFE, trust=True) is Level.FULL


def test_update_delete_and_disabled(servers: ExternalServers, state: AppState) -> None:
    servers.create(STDIO)

    async def scenario() -> None:
        await servers.refresh("demo")
        await servers.update(STDIO.model_copy(update={"enabled": False, "name": "Off"}))
        assert servers.tools() == []
        await servers.delete("demo", actor="trung")
        with pytest.raises(NotFoundError):
            await servers.delete("demo")

    asyncio.run(scenario())
    assert servers.views() == []


def test_unreachable_server(state: AppState) -> None:
    ext = state.tooling.servers
    ext.create(STDIO.model_copy(update={"config": ServerConfig(command="/nonexistent/mcp-bin")}))
    with pytest.raises(McpServerError, match="cannot reach") as failed:
        asyncio.run(ext.refresh("demo"))
    # QA4-006 (v0.1.28): a code the page has a sentence for, never the exception text.
    assert failed.value.details == {"reason": "command_not_found"}
    assert "Errno" not in failed.value.message
    assert ext.view("demo").last_error == "command_not_found"


def test_a_server_that_never_answers_times_out_soon(
    state: AppState, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """QA4-006: "Kết nối" on a command that starts and then says nothing waited 67 seconds
    and showed "TimeoutError". It gives up after CONNECT_TIMEOUT with the code ``timeout``."""
    monkeypatch.setattr(external, "CONNECT_TIMEOUT", 0.5)
    script = tmp_path / "treo.py"
    script.write_text("import time\ntime.sleep(600)\n", encoding="utf-8")
    ext = state.tooling.servers
    ext.create(
        STDIO.model_copy(
            update={"config": ServerConfig(command=sys.executable, args=[str(script)])}
        )
    )

    async def scenario() -> float:
        started = time.monotonic()
        view = await ext.connect("demo", seen=ext.snapshot("demo")[1])
        assert view.last_error == "timeout"
        return time.monotonic() - started

    assert asyncio.run(scenario()) < 4


def test_problem_codes() -> None:
    group = ExceptionGroup("unhandled errors in a TaskGroup", [ConnectionRefusedError(111, "x")])
    assert external.problem_of(group) == "unreachable"
    assert external.problem_of(ExceptionGroup("g", [ExceptionGroup("h", [TimeoutError()])])) == (
        "timeout"
    )
    assert external.problem_of(FileNotFoundError(2, "No such file")) == "command_not_found"
    assert external.problem_of(PermissionError(13, "denied")) == "command_not_allowed"
    assert external.problem_of(McpServerError("connection closed")) == "closed"
    assert external.problem_of(ValueError("boom")) == "failed"


@pytest.mark.parametrize(
    ("transport", "config", "message"),
    [
        ("stdio", ServerConfig(), "need a command"),
        ("stdio", ServerConfig(command="x", url="https://a"), "for http"),
        ("http", ServerConfig(), "need a url"),
        ("http", ServerConfig(url="https://a", command="x"), "for stdio"),
        ("http", ServerConfig(url="http://example.com/mcp"), "plain http"),
        ("http", ServerConfig(url="https://u:p@example.com/mcp"), "credentials"),
        ("http", ServerConfig(url="ftp://example.com"), "http"),
    ],
)
def test_validation(
    servers: ExternalServers, transport: str, config: ServerConfig, message: str
) -> None:
    with pytest.raises(McpServerError, match=message):
        servers.create(ServerInput(id="x", name="x", transport=transport, config=config))


def test_lan_http_allowed() -> None:
    check_url("http://192.168.1.20:5678/mcp")
    check_url("http://localhost:3000/mcp")
    check_url("http://n8n.lan/mcp")


def test_a_malformed_address_is_refused_not_a_crash() -> None:
    """Round 2: an unclosed IPv6 bracket made ``urlsplit`` raise (HTTP 500)."""
    with pytest.raises(McpServerError):
        check_url("http://[::1/mcp")


def test_render_result() -> None:
    class Part:
        def __init__(self, kind: str, **kw: Any) -> None:
            self.type = kind
            self.__dict__.update(kw)

    result = Part(
        "r",
        content=[
            Part("text", text="a"),
            Part("image"),
            Part("resource", resource=Part("x", text=None, uri="u://1")),
        ],
        structured_content=None,
    )
    assert render_result(result) == "a\n[image content omitted]\n[resource u://1]"

    structured = Part("r", content=[], structured_content={"x": 1})
    assert render_result(structured) == '{"x": 1}'


def test_token_storage(state: AppState) -> None:
    from mcp.shared.auth import OAuthToken

    storage = SecretTokenStorage(state.secrets, "gh")

    async def scenario() -> Any:
        assert await storage.get_tokens() is None
        assert await storage.get_client_info() is None
        await storage.set_tokens(OAuthToken(access_token="tok", refresh_token="r"))
        return await storage.get_tokens()

    token = asyncio.run(scenario())
    assert token.access_token == "tok"
    assert storage.connected()
    storage.clear()
    assert not storage.connected()


def test_oauth_needs_redirect_url(servers: ExternalServers) -> None:
    servers.create(
        ServerInput(
            id="gh",
            name="GH",
            transport="http",
            config=ServerConfig(url="https://mcp.example.com/mcp", oauth=True),
        )
    )
    with pytest.raises(McpServerError, match="turn on Settings > Remote access"):
        asyncio.run(servers.start_oauth("gh"))
    servers.create(
        ServerInput(
            id="plain", name="P", transport="http", config=ServerConfig(url="https://a.example/mcp")
        )
    )
    with pytest.raises(McpServerError, match="does not use OAuth"):
        asyncio.run(servers.start_oauth("plain"))
    with pytest.raises(McpServerError, match="unknown"):
        servers.complete_oauth("nope", "code", None)
    with pytest.raises(McpServerError, match="unknown"):
        servers.complete_oauth("start:gh", "code", None)


def test_oauth_callback_delivers_code(servers: ExternalServers) -> None:
    from eve.mcp.external import _PendingAuth

    async def scenario() -> tuple[str, Any]:
        future: asyncio.Future[tuple[str, str | None]] = asyncio.get_running_loop().create_future()
        servers._pending["st"] = _PendingAuth("gh", future, float("inf"))
        server_id = servers.complete_oauth("st", "the-code", "https://issuer")
        return server_id, await future

    assert asyncio.run(scenario()) == ("gh", ("the-code", "https://issuer"))


def test_api(
    client: TestClient,
    owner_secret: str,
    servers: ExternalServers,
    state: AppState,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    # stdio servers need the password or PIN (C3); the check itself is covered in
    # test_mcp_servers_totp.py, here every code is accepted.
    monkeypatch.setattr(state.auth, "confirm_secret", lambda *a, **k: None)
    body = {**STDIO.model_dump(mode="json"), "code": "123456"}
    assert client.post("/api/mcp/servers", json=body).status_code == 403  # CSRF
    created = client.post("/api/mcp/servers", json=body, headers=headers)
    assert created.status_code == 201, created.text
    assert "s3cret" not in created.text
    refreshed = client.post("/api/mcp/servers/demo/refresh", headers=headers)
    assert refreshed.json()["tools"] == ["add", "note", "wipe"]
    cfg = client.get("/api/mcp/servers/demo/config").json()
    assert cfg["env"] == {"API_TOKEN": ""}
    body["name"] = "Renamed"
    body["config"]["env"] = {"API_TOKEN": ""}
    updated = client.put("/api/mcp/servers/demo", json=body, headers=headers)
    assert updated.json()["name"] == "Renamed"
    assert servers.stored_config("demo").env == {"API_TOKEN": "s3cret"}  # blank keeps value
    assert client.put("/api/mcp/servers/other", json=body, headers=headers).status_code == 400
    tools = client.get("/api/mcp/tools").json()
    assert any(t["name"] == "web_fetch" for t in tools)
    patched = client.patch("/api/mcp/tools/web_fetch", json={"enabled": False}, headers=headers)
    assert next(t for t in patched.json() if t["name"] == "web_fetch")["enabled"] is False
    assert client.get("/api/mcp/servers").json()[0]["id"] == "demo"
    bad = client.get("/api/mcp/oauth/callback", params={"code": "c", "state": "zzz"})
    assert bad.status_code == 400
    assert "unknown" in bad.text
    denied = client.get("/api/mcp/oauth/callback", params={"error": "access_denied"})
    assert "access_denied" in denied.text
    assert client.post("/api/mcp/servers/demo/oauth/start", headers=headers).status_code == 400
    assert client.delete("/api/mcp/servers/demo", headers=headers).status_code == 204


def test_api_oauth_callback_ok(client: TestClient, servers: ExternalServers) -> None:
    from eve.mcp.external import _PendingAuth

    class FakeFuture:
        def __init__(self) -> None:
            self.value: Any = None

        def done(self) -> bool:
            return False

        def get_loop(self) -> Any:
            class Loop:
                @staticmethod
                def call_soon_threadsafe(fn: Any, fut: Any, value: Any) -> None:
                    fut.value = value

            return Loop()

    fut = FakeFuture()
    servers._pending["ok-state"] = _PendingAuth("gh", fut, float("inf"))  # type: ignore[arg-type]
    page = client.get("/api/mcp/oauth/callback", params={"code": "c", "state": "ok-state"})
    assert page.status_code == 200
    assert "gh" in page.text
    assert fut.value == ("c", None)


STDIO_SERVER = textwrap.dedent(
    """
    from mcp.server import MCPServer
    server = MCPServer("real")

    @server.tool()
    def echo(text: str) -> str:
        return "echo " + text

    server.run("stdio")
    """
)


def test_real_stdio_server(state: AppState, tmp_path: Path) -> None:
    script = tmp_path / "srv.py"
    script.write_text(STDIO_SERVER, encoding="utf-8")
    ext = state.tooling.servers
    ext.create(
        ServerInput(
            id="real",
            name="Real",
            transport="stdio",
            config=ServerConfig(command=sys.executable, args=[str(script)]),
        )
    )

    async def scenario() -> str:
        await ext.refresh("real")
        state.tooling.hub.configure("m__real__echo", level=Level.SAFE)
        out = await state.tooling.hub.call(
            ToolCall("1", "m__real__echo", {"text": "hi"}), ToolContext(), Mode.SAFE
        )
        await ext.close()
        return out.text

    assert asyncio.run(scenario()) == "echo hi"
    log = state.paths.root / "logs" / "mcp-real.log"  # each Brain keeps its own MCP logs
    assert log.exists()
    if os.name == "posix":  # Windows: the folder says who may open it
        assert oct(log.stat().st_mode & 0o777) == "0o600"
