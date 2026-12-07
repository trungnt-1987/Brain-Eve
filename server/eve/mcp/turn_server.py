# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Eve's tools for Codex over MCP (v0.0.3 Đợt 5, 5C).

Codex (the ChatGPT card's runtime) reaches tools only through MCP servers. Eve gives it exactly
one: this small HTTP endpoint, listening on 127.0.0.1 inside the server container on a port the
system picks, never published and never part of the public app (no cookies, no browser can
reach it). Each Codex process gets its own random key in its environment; the key is bound to
one lane (a chat) and, while a turn runs, to that turn's tool list and Eve's own tool pipeline
(:data:`~eve.providers.base.ToolRunner`): levels, the secret guard, the owner's confirmation,
taint and audit all stay in the MCP Hub, exactly as for Claude Code (B2). Between turns a key
lists the same tools but runs nothing.

The transport is the plain MCP "Streamable HTTP" request/response form: JSON-RPC in a POST,
one JSON answer back, no server-sent events and no sessions. HTTP/1.1 is parsed by ``h11``.
Written for Eve, no code copied.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import h11

from eve import __version__
from eve.providers.base import (
    ProviderEvent,
    ToolCall,
    ToolCallEvent,
    ToolDoneEvent,
    ToolRunner,
    ToolSpec,
)

logger = logging.getLogger("eve.mcp.turn")

#: Path Codex posts to (anything else is 404).
PATH = "/mcp"
#: MCP protocol versions this endpoint answers in; the newest is offered when the client asks
#: for one it does not know.
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_BODY = 1_000_000
MAX_HEADERS = 16_384
#: A connection that sends nothing for this long is closed (Codex reconnects on its own).
IDLE_SECONDS = 120.0
#: The same for a connection that has not yet made one request with a valid key, and the most
#: time one request may take to arrive (a slow sender cannot hold a connection slot).
FIRST_SECONDS = 10.0
REQUEST_SECONDS = 30.0
#: Tool calls refused past the limit before the turn is stopped.
OVER_LIMIT = 3
#: Most connections served at once (one or two per Codex process).
MAX_CONNECTIONS = 64

Emit = Callable[[ProviderEvent], None]


@dataclass
class Lane:
    """What one key may do. ``specs`` is fixed for the life of the Codex process (Codex reads
    the list once); ``runner``/``emit`` are set only while a turn runs."""

    digest: str
    label: str
    specs: tuple[ToolSpec, ...]
    runner: ToolRunner | None = None
    emit: Emit | None = None
    turn: str = ""
    names: frozenset[str] = field(default_factory=frozenset)
    #: Tool calls allowed in the running turn (None: no limit) and calls made so far.
    limit: int | None = None
    calls: int = 0
    #: Told once the model keeps calling well past the limit (the turn is then stopped).
    stop: Callable[[], None] | None = None


class TurnServer:
    """The loopback endpoint and its keys. One per server process (see :func:`turn_server`)."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self._lanes: dict[str, Lane] = {}
        self._server: asyncio.Server | None = None
        self._port = 0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = asyncio.Lock()
        self._open = 0

    # -- keys --------------------------------------------------------------------------------

    @staticmethod
    def _digest(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def issue(self, specs: tuple[ToolSpec, ...], *, label: str = "") -> str:
        """A new key for one Codex process that lists ``specs``. The caller passes it to the
        process in its environment only, and :meth:`revoke` s it when the process ends."""
        key = secrets.token_urlsafe(32)
        digest = self._digest(key)
        self._lanes[digest] = Lane(
            digest=digest,
            label=label[:80],
            specs=tuple(specs),
            names=frozenset(s.name for s in specs),
        )
        return key

    def revoke(self, key: str) -> None:
        self._lanes.pop(self._digest(key), None)

    def attach(
        self,
        key: str,
        runner: ToolRunner | None,
        emit: Emit,
        *,
        limit: int | None = None,
        stop: Callable[[], None] | None = None,
    ) -> str:
        """Let the key's process run tools for one turn; returns the turn's id. At most
        ``limit`` calls run (the request's ``max_tool_rounds``, as on the other cards); later
        ones are refused, and ``stop`` is called when the model does not give up."""
        lane = self._lanes.get(self._digest(key))
        if lane is None:
            raise KeyError("unknown key")
        lane.runner, lane.emit, lane.turn = runner, emit, uuid.uuid4().hex[:12]
        lane.limit, lane.calls, lane.stop = limit, 0, stop
        return lane.turn

    def detach(self, key: str, turn: str) -> None:
        """End the turn: later calls on this key are refused until the next :meth:`attach`."""
        lane = self._lanes.get(self._digest(key))
        if lane is not None and lane.turn == turn:
            lane.runner, lane.emit, lane.turn = None, None, ""
            lane.limit, lane.calls, lane.stop = None, 0, None

    def _lane(self, header: str) -> Lane | None:
        if not header.lower().startswith("bearer "):
            return None
        key = header[7:].strip()
        if not key or len(key) > 200:
            return None
        lane = self._lanes.get(self._digest(key))
        # The dict lookup is by digest; compare again in constant time for good measure.
        if lane is None or not hmac.compare_digest(lane.digest, self._digest(key)):
            return None
        return lane

    # -- listener ----------------------------------------------------------------------------

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self._port}{PATH}"

    async def start(self) -> str:
        """Start listening (once); returns the URL Codex is given."""
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            # First start, or one on a loop that is gone (tests run one loop each).
            self._loop, self._server, self._lock = loop, None, asyncio.Lock()
        async with self._lock:
            if self._server is None:
                self._server = await asyncio.start_server(
                    self._serve, host=self.host, port=0, limit=MAX_HEADERS * 2
                )
                self._port = int(self._server.sockets[0].getsockname()[1])
                logger.info("codex tool endpoint listening", extra={"port": self._port})
        return self.url

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await self._server.wait_closed()
            self._server = None

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._open >= MAX_CONNECTIONS:
            writer.close()
            return
        self._open += 1
        conn = h11.Connection(h11.SERVER, max_incomplete_event_size=MAX_HEADERS)
        idle = FIRST_SECONDS
        try:
            while True:
                request, body = await self._read_request(conn, reader, idle)
                if request is None:
                    return
                status, payload = await self._handle(request, body)
                if status not in {401, 403, 404}:
                    idle = IDLE_SECONDS
                if not await self._send(conn, writer, status, payload):
                    return
                if conn.our_state is h11.MUST_CLOSE or conn.their_state is h11.MUST_CLOSE:
                    return
                try:
                    conn.start_next_cycle()
                except h11.LocalProtocolError:
                    return
        except (
            h11.RemoteProtocolError,
            ConnectionError,
            TimeoutError,
            asyncio.IncompleteReadError,
        ):
            return
        except Exception:
            logger.warning("codex tool endpoint failed", exc_info=True)
        finally:
            self._open -= 1
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _read_request(
        self, conn: h11.Connection, reader: asyncio.StreamReader, idle: float
    ) -> tuple[h11.Request | None, bytes]:
        request: h11.Request | None = None
        body = bytearray()
        loop = asyncio.get_running_loop()
        deadline: float | None = None
        while True:
            event = conn.next_event()
            if event is h11.NEED_DATA:
                wait = idle if deadline is None else deadline - loop.time()
                if wait <= 0:
                    raise TimeoutError("request too slow")
                data = await asyncio.wait_for(reader.read(65536), wait)
                if deadline is None:
                    deadline = loop.time() + REQUEST_SECONDS
                conn.receive_data(data)
                if not data and conn.their_state is h11.IDLE:
                    return None, b""
                continue
            if isinstance(event, h11.Request):
                request = event
            elif isinstance(event, h11.Data):
                body.extend(event.data)
                if len(body) > MAX_BODY:
                    raise h11.RemoteProtocolError("body too large")
            elif isinstance(event, h11.EndOfMessage):
                return request, bytes(body)
            elif isinstance(event, h11.ConnectionClosed):
                return None, b""

    async def _send(
        self,
        conn: h11.Connection,
        writer: asyncio.StreamWriter,
        status: int,
        payload: dict[str, Any] | None,
    ) -> bool:
        data = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode()
        headers = [("Content-Length", str(len(data))), ("Cache-Control", "no-store")]
        if payload is not None:
            headers.append(("Content-Type", "application/json"))
        try:
            writer.write(conn.send(h11.Response(status_code=status, headers=headers)) or b"")
            if data:
                writer.write(conn.send(h11.Data(data=data)) or b"")
            writer.write(conn.send(h11.EndOfMessage()) or b"")
            await writer.drain()
        except (ConnectionError, h11.LocalProtocolError):
            return False
        return True

    # -- MCP ---------------------------------------------------------------------------------

    async def _handle(self, request: h11.Request, body: bytes) -> tuple[int, dict[str, Any] | None]:
        headers = {k.decode().lower(): v.decode("latin-1") for k, v in request.headers}
        target = request.target.decode("latin-1").split("?", 1)[0]
        if target != PATH:
            return 404, None
        # Only Codex inside this container talks here: anything sent through a name instead of
        # the loopback address (a rebinding page, a proxy) is refused.
        if headers.get("host", "").rsplit(":", 1)[0] not in {self.host, f"[{self.host}]"}:
            return 403, None
        lane = self._lane(headers.get("authorization", ""))
        if lane is None:
            return 401, {"error": "unauthorized"}
        method = request.method.decode()
        if method == "DELETE":
            return 200, None
        if method != "POST":
            return 405, None
        try:
            message = json.loads(body)
        except ValueError:
            return 400, _rpc_error(None, -32700, "parse error")
        if not isinstance(message, dict):
            return 400, _rpc_error(None, -32600, "one JSON-RPC message per request")
        if "id" not in message:
            return 202, None  # a notification (initialized, cancelled): nothing to answer
        rid = message.get("id")
        name = message.get("method")
        raw = message.get("params")
        params: dict[str, Any] = raw if isinstance(raw, dict) else {}
        if name == "initialize":
            asked = str(params.get("protocolVersion") or "")
            return 200, _rpc_result(
                rid,
                {
                    "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "eve", "version": __version__},
                    "instructions": "Eve's own tools. Every call is checked by Eve.",
                },
            )
        if name == "ping":
            return 200, _rpc_result(rid, {})
        if name == "tools/list":
            return 200, _rpc_result(
                rid,
                {
                    "tools": [
                        {
                            "name": spec.name,
                            "description": spec.description,
                            "inputSchema": spec.parameters or {"type": "object", "properties": {}},
                        }
                        for spec in lane.specs
                    ]
                },
            )
        if name == "tools/call":
            return 200, _rpc_result(rid, await self._call(lane, params))
        return 200, _rpc_error(rid, -32601, "method not found")

    async def _call(self, lane: Lane, params: dict[str, Any]) -> dict[str, Any]:
        tool = str(params.get("name") or "")
        args = params.get("arguments")
        if tool not in lane.names:
            return _tool_text(f"Tool {tool!r} is not offered in this chat.", error=True)
        runner, emit = lane.runner, lane.emit
        if runner is None or emit is None:
            return _tool_text("No answer is running in this chat right now.", error=True)
        lane.calls += 1
        if lane.limit is not None and lane.calls > lane.limit:
            if lane.calls > lane.limit + OVER_LIMIT and lane.stop is not None:
                stop, lane.stop = lane.stop, None
                stop()
            return _tool_text(
                "The tool limit for this answer is reached. Do not call more tools; "
                "answer now with what you have.",
                error=True,
            )
        call = ToolCall(
            id=f"cx_{uuid.uuid4().hex[:12]}",
            name=tool,
            arguments=args if isinstance(args, dict) else {},
        )
        emit(ToolCallEvent(call))
        try:
            text, status = await runner(call)
        except Exception:  # the Hub never raises for tool problems; be safe anyway
            logger.warning("codex tool call failed", exc_info=True)
            text, status = f"Tool {tool!r} failed unexpectedly.", "error"
        emit(ToolDoneEvent(call, status, text))
        return _tool_text(text, error=status != "ok")


def _rpc_result(rid: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _rpc_error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _tool_text(text: str, *, error: bool) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": error}


_SERVER: TurnServer | None = None


def turn_server() -> TurnServer:
    """The process-wide endpoint (started on the first Codex turn)."""
    global _SERVER
    if _SERVER is None:
        _SERVER = TurnServer()
    return _SERVER
