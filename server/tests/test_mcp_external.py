# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""External MCP servers (EVE-026): config encryption, listing, calls, levels, OAuth plumbing."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
import textwrap
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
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
from eve.mcp.types import Level, Mode, ToolContext, ToolError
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


class _Fake:
    """A server whose tools take the seconds or raise what the arguments say."""

    def __init__(self) -> None:
        self.opened = 0
        self.closed = 0
        self.cancelled = 0
        self.busy = 0
        self.most = 0
        self.up = True

    @asynccontextmanager
    async def connect(self, *_: Any) -> AsyncIterator[Any]:
        if not self.up:
            raise ConnectionRefusedError(111, "refused")
        self.opened += 1
        try:
            yield self
        finally:
            self.closed += 1

    async def list_tools(self, cursor: str | None = None) -> Any:
        tool = SimpleNamespace(
            name="work", description="", title="", input_schema={}, annotations=None
        )
        return SimpleNamespace(tools=[tool], next_cursor=None)

    async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        self.busy += 1
        self.most = max(self.most, self.busy)
        try:
            await asyncio.sleep(args.get("seconds", 0))
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.busy -= 1
        if "error" in args:
            raise args["error"]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")], is_error=False)


@pytest.fixture
def fake(state: AppState) -> _Fake:
    server = _Fake()
    ext = state.tooling.servers
    ext._connector = server.connect
    ext.timeout = 0.6
    ext.create(STDIO)
    return server


def test_calls_of_two_chats_run_side_by_side(state: AppState, fake: _Fake) -> None:
    """DEV5-03: three calls of 0.4 s with a limit of 0.6 s: the last two never got an answer."""
    ext = state.tooling.servers

    async def scenario() -> list[Any]:
        await ext.refresh("demo")
        tool = ext.tools()[0]
        out = await asyncio.gather(*(tool.handler({"seconds": 0.4}, ToolContext()) for _ in "abc"))
        await asyncio.gather(*(tool.handler({"seconds": 0.05}, ToolContext()) for _ in range(12)))
        await ext.close()
        return out

    assert asyncio.run(scenario()) == ["ok", "ok", "ok"]
    assert (fake.opened, fake.closed) == (1, 1)
    assert fake.most == external.CALLS_AT_ONCE


def test_one_call_that_is_stopped_or_too_slow_leaves_the_others_alone(
    state: AppState, fake: _Fake
) -> None:
    ext = state.tooling.servers

    async def scenario() -> None:
        await ext.refresh("demo")
        tool = ext.tools()[0]
        other = asyncio.create_task(tool.handler({"seconds": 0.5}, ToolContext()))
        stopped = asyncio.create_task(tool.handler({"seconds": 30}, ToolContext()))
        await asyncio.sleep(0.05)
        stopped.cancel()  # "Dừng" in the chat
        with pytest.raises(asyncio.CancelledError):
            await stopped
        assert fake.cancelled == 1
        slow = asyncio.create_task(tool.handler({"seconds": 30}, ToolContext()))
        assert await other == "ok"
        with pytest.raises(ToolError, match="did not answer in time"):
            await slow
        # The server answered another call meanwhile: it works, only that call was too long.
        assert (fake.opened, fake.closed) == (1, 0)
        assert ext.view("demo").last_error == "timeout"
        # A call that waits its whole time with no answer to anyone: the next one starts afresh.
        with pytest.raises(ToolError, match="did not answer in time"):
            await tool.handler({"seconds": 30}, ToolContext())
        assert fake.closed == 1
        assert await tool.handler({}, ToolContext()) == "ok"
        assert fake.opened == 2
        assert ext.view("demo").last_error is None
        await ext.close()

    asyncio.run(scenario())


def test_the_hub_limit_also_lets_go_of_a_server_that_hangs(state: AppState, fake: _Fake) -> None:
    ext = state.tooling.servers

    async def scenario() -> None:
        await ext.refresh("demo")
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(ext.tools()[0].handler({"seconds": 30}, ToolContext()), 0.58)
        await asyncio.sleep(0.05)
        assert (fake.closed, ext.view("demo").last_error) == (1, "timeout")

    asyncio.run(scenario())


def test_an_error_the_server_answers_keeps_the_connection(state: AppState, fake: _Fake) -> None:
    ext = state.tooling.servers
    from mcp.shared.exceptions import ConnectionClosedError, MCPError

    async def scenario() -> None:
        await ext.refresh("demo")
        tool = ext.tools()[0]
        with pytest.raises(ToolError, match="Invalid params"):
            await tool.handler({"error": MCPError(-32602, "Invalid params")}, ToolContext())
        view = ext.view("demo")
        assert (view.connected, view.last_error, fake.opened) == (True, None, 1)
        # The connection itself is gone: no new call goes there, the one still running ends.
        other = asyncio.create_task(tool.handler({"seconds": 0.2}, ToolContext()))
        await asyncio.sleep(0.05)
        with pytest.raises(ToolError):
            await tool.handler(
                {"error": ConnectionClosedError(-32000, "Connection closed")}, ToolContext()
            )
        assert ext.view("demo").last_error == "closed"
        assert await tool.handler({}, ToolContext()) == "ok"
        assert fake.opened == 2
        assert await other == "ok"
        await ext.close()
        assert fake.closed == 2

    asyncio.run(scenario())


class _HttpServer(ThreadingHTTPServer):
    """An MCP server over HTTP whose tool waits the seconds the arguments say; "cut" closes the
    connection of that one call without an answer."""

    daemon_threads = True

    def __init__(self) -> None:
        self.opened = 0
        super().__init__(("127.0.0.1", 0), _HttpHandler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class _HttpHandler(BaseHTTPRequestHandler):
    server: _HttpServer

    def log_message(self, *_: Any) -> None:
        pass

    def do_GET(self) -> None:
        self.send_response(405)
        self.end_headers()

    do_DELETE = do_GET  # noqa: N815

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method, params = body["method"], body.get("params") or {}
        if "id" not in body:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        result: dict[str, Any] = {}
        if method == "initialize":
            self.server.opened += 1
            result = {
                "protocolVersion": params["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "web", "version": "1"},
            }
        elif method == "tools/list":
            result = {"tools": [{"name": "wait", "inputSchema": {"type": "object"}}]}
        elif method == "tools/call":
            args = params["arguments"]
            time.sleep(args["seconds"])
            if args.get("cut"):
                self.close_connection = True
                return
            result = {"content": [{"type": "text", "text": "ok"}]}
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()
        with contextlib.suppress(OSError):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


def _web(ext: ExternalServers, port: int) -> None:
    config = ServerConfig(url=f"http://127.0.0.1:{port}/mcp")
    ext.create(ServerInput(id="web", name="Web", transport="http", config=config))


def test_a_call_over_http_that_breaks_leaves_the_others_alone(state: AppState) -> None:
    """RQA2-02: one connection serves every chat; an error of the network on one call closed it."""
    ext, web = state.tooling.servers, _HttpServer()
    _web(ext, web.server_port)

    async def scenario() -> None:
        await ext.refresh("web")
        tool = ext.tools()[0]
        other = asyncio.create_task(tool.handler({"seconds": 1}, ToolContext()))
        await asyncio.sleep(0.2)
        with pytest.raises(ToolError, match="MCP server error"):
            await tool.handler({"seconds": 0, "cut": True}, ToolContext())
        assert await other == "ok"
        assert await tool.handler({"seconds": 0}, ToolContext()) == "ok"
        await ext.close()

    try:
        asyncio.run(scenario())
    finally:
        web.shutdown()
        web.server_close()


@pytest.mark.parametrize(("limit", "read"), [(6.0, 300.0), (60.0, 300.0), (600.0, 630.0)])
def test_the_tool_limit_ends_before_the_one_of_the_http_client(
    state: AppState, monkeypatch: pytest.MonkeyPatch, limit: float, read: float
) -> None:
    """RQA2-02: 60 seconds in the code cut a call of a tool limit of 120 and everyone else's."""
    import httpx2

    seen: list[Any] = []
    real = httpx2.AsyncClient

    def spy(**kwargs: Any) -> Any:
        seen.append(kwargs["timeout"])
        return real(**kwargs)

    monkeypatch.setattr(httpx2, "AsyncClient", spy)
    web = _HttpServer()

    async def scenario() -> None:
        connect = external.default_connector(state.paths.root / "logs", limit)
        cfg = ServerConfig(url=f"http://127.0.0.1:{web.server_port}/mcp")
        async with connect("web", "http", cfg, None):
            pass

    try:
        asyncio.run(scenario())
    finally:
        web.shutdown()
        web.server_close()
    assert [t.read if hasattr(t, "read") else t for t in seen] == [read]


def test_a_server_that_nobody_answers_for_says_so(state: AppState) -> None:
    web = _HttpServer()
    port = web.server_port
    web.shutdown()
    web.server_close()
    ext = state.tooling.servers
    _web(ext, port)
    with pytest.raises(McpServerError):
        asyncio.run(ext.refresh("web"))
    assert ext.view("web").last_error == "unreachable"


def test_a_server_that_is_not_up_yet_is_tried_again(
    state: AppState, fake: _Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QA2-13/DEV5-04: after a restart Eve came up first and the tools were gone for good."""
    monkeypatch.setattr(external, "RETRY_PAUSES", (0.05, 0.1))
    monkeypatch.setattr(external, "RETRY_TICK", 0.02)
    ext = state.tooling.servers
    fake.up = False

    async def scenario() -> None:
        task = asyncio.create_task(ext.loop())
        await asyncio.sleep(0.3)
        assert (ext.tools(), ext.view("demo").last_error) == ([], "unreachable")
        fake.up = True
        await asyncio.sleep(0.3)
        assert [t.name for t in ext.tools()] == ["m__demo__work"]
        assert ext.view("demo").last_error is None
        assert fake.opened == 1  # read once, then left alone
        task.cancel()
        await ext.close()

    asyncio.run(scenario())
    said = [e.outcome for e in state.audit.latest(("mcp.server_refresh",))]
    assert sorted(said) == ["failure", "success"]  # Eve's own next tries fail without a line


def test_only_a_reason_that_may_pass_is_tried_again(state: AppState, fake: _Fake) -> None:
    ext = state.tooling.servers
    ext._errors["demo"] = "command_not_found"
    assert not ext._unread("demo")
    ext._errors["demo"] = "unreachable"
    assert ext._unread("demo")
    assert ext._signed_in(["demo", "gone"]) == ["demo"]
    ext.create(
        ServerInput(
            id="oa",
            name="O",
            transport="http",
            config=ServerConfig(url="https://mcp.example.com", oauth=True),
        )
    )
    assert ext._signed_in(["oa"]) == []  # the owner signs in first


def test_the_servers_are_opened_at_the_same_time(state: AppState, fake: _Fake) -> None:
    ext = state.tooling.servers
    for name in ("two", "three"):
        ext.create(STDIO.model_copy(update={"id": name}))
    waiting = asyncio.Event()

    @asynccontextmanager
    async def connector(server_id: str, *_: Any) -> AsyncIterator[Any]:
        if server_id == "demo":  # the first one never answers
            await waiting.wait()
        yield fake

    ext._connector = connector

    async def scenario() -> None:
        task = asyncio.create_task(ext.refresh_all())
        await asyncio.sleep(0.2)
        assert set(ext._tools) == {"two", "three"}
        waiting.set()
        await task
        await ext.close()

    asyncio.run(scenario())


def test_a_server_log_is_cut_in_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(external, "LOG_MAX_BYTES", 100)
    monkeypatch.setattr(external, "LOG_KEEP_BYTES", 25)
    small, big = tmp_path / "mcp-a.log", tmp_path / "mcp-b.log"
    small.write_bytes(b"x" * 100)
    with big.open("ab", buffering=0) as held:  # the running server's own handle
        held.write(b"".join(b"line %03d\n" % i for i in range(20)))
        external.trim_logs(tmp_path)
        held.write(b"next\n")
    assert small.stat().st_size == 100
    assert big.read_bytes() == b"line 018\nline 019\nnext\n"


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


@pytest.mark.parametrize(
    ("server", "target", "ok"),
    [
        ("https://mcp.example.com/mcp", "https://mcp.example.com/.well-known/x", True),
        ("https://mcp.example.com/mcp", "https://login.example.org/token", True),
        ("https://mcp.example.com/mcp", "http://login.example.org/token", False),  # plain http
        ("https://mcp.example.com/mcp", "https://nas.home/token", False),
        ("https://mcp.example.com/mcp", "https://127.0.0.1:8000/token", False),
        ("https://mcp.example.com/mcp", "http://192.168.1.5/token", False),
        ("https://mcp.example.com/mcp", "https://u:p@login.example.org/token", False),
        ("https://mcp.example.com/mcp", "https://not-known.example/token", True),
        ("http://n8n.lan:5678/mcp", "https://nas.home/token", True),
        ("http://n8n.lan:5678/mcp", "https://login.example.org/token", True),
        ("http://n8n.lan:5678/mcp", "http://169.254.169.254/latest", False),
        ("http://n8n.lan:5678/mcp", "http://[::ffff:169.254.169.254]/latest", False),
    ],
)
def test_an_announced_sign_in_address_is_checked_first(server: str, target: str, ok: bool) -> None:
    """SEC3-03: the token endpoint comes from the server's own metadata."""
    table = {
        "mcp.example.com": ["93.184.215.14"],
        "login.example.org": ["93.184.215.15"],
        "nas.home": ["192.168.1.5"],
        "n8n.lan": ["192.168.1.20"],
    }

    async def resolve(host: str, _: int) -> list[str]:
        if host not in table:
            raise OSError("nx")
        return table[host]

    check = external.sign_in_guard(server, resolve)
    request = SimpleNamespace(url=target)
    if ok:
        asyncio.run(check(request))
    else:
        with pytest.raises(external.AddressRefusedError):
            asyncio.run(check(request))


def test_a_server_that_names_a_bad_sign_in_address_gets_nothing_sent(state: AppState) -> None:
    """The whole way through the SDK's own flow, against a small local server."""

    class Bad(BaseHTTPRequestHandler):
        def log_message(self, *_: Any) -> None: ...

        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("content-length") or 0))
            self.send_response(401)
            self.send_header("content-length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            here = f"http://{self.headers['host']}"
            # refused for the password in it; without the check nothing leaves this machine
            bad = "http://u:p@127.0.0.1:1/"
            body = json.dumps({"resource": f"{here}/mcp", "authorization_servers": [bad]}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Bad)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ext = state.tooling.servers
    ext.oauth_redirect_url = "https://eve.example.com/api/mcp/oauth/callback"
    url = f"http://127.0.0.1:{server.server_address[1]}/mcp"
    ext.create(
        ServerInput(
            id="bad", name="Bad", transport="http", config=ServerConfig(url=url, oauth=True)
        )
    )
    try:
        with pytest.raises(McpServerError) as caught:
            asyncio.run(ext.start_oauth("bad"))
    finally:
        server.shutdown()
        server.server_close()
    assert caught.value.details == {"reason": "address_refused"}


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
