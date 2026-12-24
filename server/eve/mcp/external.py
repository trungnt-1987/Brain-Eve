# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""External MCP servers over stdio or Streamable HTTP (EVE-026, MCP-05).

* The whole connection config (command, arguments, environment, URL, headers) is stored
  Fernet-encrypted in ``mcp_servers.config``; listings only show non-secret parts.
* OAuth 2.1 (PKCE, dynamic client registration, refresh) uses the official ``mcp`` SDK.
  Tokens and the registered client live in the secret store as ``mcp.<id>.oauth_tokens`` and
  ``mcp.<id>.oauth_client``. Authorization is started from the web UI; the provider redirects
  back to ``EVE_MCP_OAUTH_REDIRECT_URL`` (``/api/mcp/oauth/callback``), matched by ``state``.
* Tool levels: a server's tools get its ``default_level`` (``full`` unless the owner says
  otherwise). Only when the owner sets ``trust_annotations`` are the server's own hints used
  (readOnlyHint -> readonly, destructiveHint=false -> safe), because a server can lie (MCP-09).
* Each server has one long-lived connection owned by a background task (the SDK's anyio
  contexts must be entered and left in the same task). A failed or timed-out connection is
  dropped and opened again on the next call.
* stdio servers start with the SDK's minimal environment plus the configured variables; their
  stderr goes to ``<data_dir>/logs/mcp-<id>.log`` (mode 600), never to Eve's own log.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from eve.core import hostos
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.mcp.models import McpServer, ToolSetting
from eve.mcp.types import Level, Tool, ToolContext, ToolError, safe_name
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.vault import Vault

logger = logging.getLogger("eve.mcp.external")

# Lowercase words joined by single "_" (no "__", no trailing "_"), so the tool-name prefix
# ``m__<id>__`` of one server is never the start of another server's (review EVE-104).
SERVER_ID = r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$"  # plus max_length=24 where used
OAUTH_WAIT_SECONDS = 600.0
#: How long opening a connection (start the command or reach the address, then the MCP
#: handshake) may take, and how long reading the tool list may take. A server that does not
#: answer made "Kết nối" wait 67 seconds (QA4-006, v0.1.28).
CONNECT_TIMEOUT = 20.0
LIST_TIMEOUT = 20.0


class McpServerError(EveError):
    """External MCP server problem (shown to the owner)."""

    code = "mcp_server_error"


class ServerDisabledError(McpServerError):
    """The server was disconnected; Eve does not open it until the owner connects it again."""

    status_code = 409
    code = "server_disabled"


class McpAuthRequiredError(McpServerError):
    """The server needs OAuth authorization from the web UI first."""

    code = "mcp_auth_required"


class ServerConfig(BaseModel):
    """Secret part of a server definition (stored encrypted)."""

    model_config = ConfigDict(extra="forbid")

    command: str | None = Field(default=None, max_length=500)
    args: list[str] = Field(default_factory=list, max_length=64)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None
    url: str | None = Field(default=None, max_length=2000)
    headers: dict[str, str] = Field(default_factory=dict)
    oauth: bool = False
    scope: str | None = Field(default=None, max_length=500)

    @field_validator("env", "headers")
    @classmethod
    def _small(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 64:
            raise ValueError("too many entries")
        return value


class ServerInput(BaseModel):
    """What the owner submits to add or change a server."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SERVER_ID, max_length=24)
    name: str = Field(min_length=1, max_length=100)
    transport: Literal["stdio", "http"]
    enabled: bool = True
    default_level: Level = Level.FULL
    trust_annotations: bool = False
    config: ServerConfig


@dataclass(frozen=True)
class RemoteTool:
    """A tool as the remote server lists it (cached, non-secret)."""

    name: str
    description: str
    parameters: dict[str, Any]
    read_only: bool | None
    destructive: bool | None


@dataclass(frozen=True)
class ServerView:
    """A server as the API shows it: no env values, no header values, no tokens."""

    id: str
    name: str
    transport: str
    enabled: bool
    default_level: str
    trust_annotations: bool
    command: str | None
    args: list[str]
    env_keys: list[str]
    url: str | None
    header_keys: list[str]
    oauth: bool
    oauth_connected: bool
    tools: list[str]
    connected: bool
    last_error: str | None


def check_url(url: str) -> None:
    """HTTPS required, except for loopback and private LAN addresses (owner's own servers)."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError as exc:  # e.g. an unclosed "[" of an IPv6 address
        raise McpServerError("MCP URL must be http(s)://host/...") from exc
    if parts.scheme not in {"http", "https"} or not host:
        raise McpServerError("MCP URL must be http(s)://host/...")
    if parts.username or parts.password:
        raise McpServerError("put credentials in headers, not in the URL")
    if parts.scheme == "http":
        try:
            local = not ipaddress.ip_address(host).is_global
        except ValueError:
            local = host == "localhost" or host.endswith((".local", ".lan", ".internal"))
        if not local:
            raise McpServerError("plain http is only allowed for LAN or localhost servers")


def level_for(remote: RemoteTool, default: Level, trust: bool) -> Level:
    """Hub level of a remote tool (MCP-09)."""
    if not trust:
        return default
    if remote.read_only:
        return Level.READONLY
    if remote.destructive is False:
        return Level.SAFE
    return Level.FULL


# -- OAuth ------------------------------------------------------------------------------------


class SecretTokenStorage:
    """``mcp`` SDK token storage backed by Eve's encrypted secret store."""

    def __init__(self, secrets_store: SecretStore, server_id: str) -> None:
        self._secrets = secrets_store
        self._tokens = f"mcp.{server_id}.oauth_tokens"
        self._client = f"mcp.{server_id}.oauth_client"

    def _read(self, name: str) -> str | None:
        try:
            return self._secrets.get(name)
        except NotFoundError:
            return None

    async def get_tokens(self) -> Any:
        from mcp.shared.auth import OAuthToken

        raw = await asyncio.to_thread(self._read, self._tokens)
        return OAuthToken.model_validate_json(raw) if raw else None

    async def set_tokens(self, tokens: Any) -> None:
        await asyncio.to_thread(self._secrets.set, self._tokens, tokens.model_dump_json())

    async def get_client_info(self) -> Any:
        from mcp.shared.auth import OAuthClientInformationFull

        raw = await asyncio.to_thread(self._read, self._client)
        return OAuthClientInformationFull.model_validate_json(raw) if raw else None

    async def set_client_info(self, client_info: Any) -> None:
        await asyncio.to_thread(self._secrets.set, self._client, client_info.model_dump_json())

    def connected(self) -> bool:
        return self._read(self._tokens) is not None

    def clear(self) -> None:
        for name in (self._tokens, self._client):
            with contextlib.suppress(NotFoundError):
                self._secrets.delete(name)


@dataclass
class _PendingAuth:
    server_id: str
    future: asyncio.Future[tuple[str, str | None]]
    expires: float


# -- connections ------------------------------------------------------------------------------

Connector = Callable[[str, str, ServerConfig, Any], AbstractAsyncContextManager[Any]]


class _Connection:
    """One live MCP client owned by a background task; requests are queued to it."""

    def __init__(self, opener: Callable[[], AbstractAsyncContextManager[Any]]) -> None:
        self._opener = opener
        self._queue: asyncio.Queue[
            tuple[Callable[[Any], Awaitable[Any]], asyncio.Future[Any]] | None
        ] = asyncio.Queue()
        self._ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        # A caller that gave up waiting never reads the failure: read it here, so asyncio
        # does not log "Future exception was never retrieved".
        self._ready.add_done_callback(lambda f: None if f.cancelled() else f.exception())
        self._task = asyncio.create_task(self._run())

    @property
    def alive(self) -> bool:
        return not self._task.done()

    async def _run(self) -> None:
        try:
            async with self._opener() as client:
                self._ready.set_result(None)
                while True:
                    item = await self._queue.get()
                    if item is None:
                        break
                    func, future = item
                    if future.cancelled():
                        continue
                    try:
                        result = await func(client)
                    except Exception as exc:
                        if not future.done():
                            future.set_exception(exc)
                    else:
                        if not future.done():
                            future.set_result(result)
        except BaseException as exc:
            if not self._ready.done():
                self._ready.set_exception(
                    exc if isinstance(exc, Exception) else McpServerError("connection closed")
                )
            if not isinstance(exc, Exception):
                raise
        finally:
            while not self._queue.empty():
                pending = self._queue.get_nowait()
                if pending is not None and not pending[1].done():
                    pending[1].set_exception(McpServerError("connection closed"))

    async def request(
        self,
        func: Callable[[Any], Awaitable[Any]],
        timeout: float,
        connect_timeout: float | None = None,
    ) -> Any:
        await asyncio.wait_for(asyncio.shield(self._ready), connect_timeout or CONNECT_TIMEOUT)
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        await self._queue.put((func, future))
        return await asyncio.wait_for(future, timeout)

    async def close(self) -> None:
        if self.alive:
            await self._queue.put(None)
            try:
                # A connection still opening (a server that never answers) reads no queue:
                # it is cut at once instead of after the 5 seconds a live one gets to finish.
                grace = 5 if self._ready.done() else 0.05
                await asyncio.wait_for(asyncio.shield(self._task), grace)
            except (TimeoutError, Exception):
                self._task.cancel()
                with contextlib.suppress(BaseException):
                    await self._task


class ExternalServers:
    """CRUD for MCP servers, their tool listings, connections and OAuth."""

    @property
    def oauth_redirect_url(self) -> str | None:
        """Where OAuth servers send the browser back (``/api/mcp/oauth/callback``)."""
        if self._redirect:
            return self._redirect
        return self.redirect_source() if self.redirect_source is not None else None

    @oauth_redirect_url.setter
    def oauth_redirect_url(self, value: str | None) -> None:
        self._redirect = value

    def __init__(
        self,
        db: Database,
        vault: Vault,
        secrets_store: SecretStore,
        audit: AuditLog,
        *,
        log_dir: Path,
        timeout: float,
        oauth_redirect_url: str | None,
        connector: Connector | None = None,
    ) -> None:
        self._db = db
        self._vault = vault
        self._secrets = secrets_store
        self._audit = audit
        self.log_dir = log_dir
        self.timeout = timeout
        self._redirect = oauth_redirect_url
        #: Since v0.1.0 the address may come from Remote access, known only at run time.
        self.redirect_source: Callable[[], str | None] | None = None
        self._connector = connector or default_connector(log_dir)
        self._connections: dict[str, _Connection] = {}
        self._tools: dict[str, list[RemoteTool]] = {}
        self._errors: dict[str, str] = {}
        self._pending: dict[str, _PendingAuth] = {}
        self._rows: dict[str, tuple[str, bool, Level, bool]] = {}
        self._load()

    # -- storage -----------------------------------------------------------------------------

    def _load(self) -> None:
        with self._db.session() as session:
            rows = list(session.scalars(select(McpServer)))
            self._rows = {
                r.id: (r.name, r.enabled, Level(r.default_level), r.trust_annotations) for r in rows
            }

    def _config(self, server_id: str) -> tuple[McpServer, ServerConfig]:
        with self._db.session() as session:
            row = session.get(McpServer, server_id)
            if row is None:
                raise NotFoundError(f"MCP server {server_id!r} not found")
            session.expunge(row)
        return row, ServerConfig.model_validate_json(self._vault.decrypt(row.config))

    def _validate(self, data: ServerInput) -> None:
        cfg = data.config
        if data.transport == "stdio":
            if not cfg.command:
                raise McpServerError("stdio servers need a command")
            if cfg.url or cfg.headers or cfg.oauth:
                raise McpServerError("url, headers and oauth are for http servers")
        else:
            if not cfg.url:
                raise McpServerError("http servers need a url")
            if cfg.command or cfg.args or cfg.env:
                raise McpServerError("command, args and env are for stdio servers")
            check_url(cfg.url)

    def create(self, data: ServerInput, *, actor: str | None = None) -> ServerView:
        """Add a server. Its command runs on the Eve host: owner only, audited."""
        self._validate(data)
        with self._db.session() as session:
            if session.get(McpServer, data.id) is not None:
                raise ConflictError(f"MCP server {data.id!r} already exists")
            # Settings left by an older server with this id must not apply to this one.
            self._forget_tool_settings(session, data.id)
            session.add(
                McpServer(
                    id=data.id,
                    name=data.name,
                    transport=data.transport,
                    enabled=data.enabled,
                    config=self._vault.encrypt(data.config.model_dump_json()),
                    default_level=data.default_level.value,
                    trust_annotations=data.trust_annotations,
                )
            )
        self._audit.record(
            "mcp.server_add",
            "success",
            actor=actor,
            target=data.id,
            details={"transport": data.transport, "level": data.default_level.value},
        )
        self._load()
        return self.view(data.id)

    async def update(
        self, data: ServerInput, *, actor: str | None = None, moved: bool = False
    ) -> ServerView:
        """Replace a server definition and reconnect on next use.

        ``moved``: the server now lives somewhere else (new URL origin or command). Its OAuth
        sign-in and the owner's per-tool settings belonged to the old one and are dropped.
        """
        self._validate(data)
        with self._db.session() as session:
            row = session.get(McpServer, data.id)
            if row is None:
                raise NotFoundError(f"MCP server {data.id!r} not found")
            row.name = data.name
            row.transport = data.transport
            row.enabled = data.enabled
            row.config = self._vault.encrypt(data.config.model_dump_json())
            row.default_level = data.default_level.value
            row.trust_annotations = data.trust_annotations
            row.updated_at = utcnow()
            if moved:
                self._forget_tool_settings(session, data.id)
        await self._drop(data.id)
        if moved:
            self._tools.pop(data.id, None)
            await asyncio.to_thread(SecretTokenStorage(self._secrets, data.id).clear)
        self._audit.record(
            "mcp.server_update", "success", actor=actor, target=data.id, details={"moved": moved}
        )
        self._load()
        return self.view(data.id)

    async def disconnect(self, server_id: str, *, actor: str | None = None) -> ServerView:
        """Stop using a server without forgetting it (M11, "Ngắt kết nối").

        The server is switched off, its live connection closed and its OAuth sign-in dropped, so
        nothing keeps a session open on the remote side. Header and env values stay: connecting
        again does not need them typed in once more.
        """
        with self._db.session() as session:
            row = session.get(McpServer, server_id)
            if row is None:
                raise NotFoundError(f"MCP server {server_id!r} not found")
            row.enabled = False
            row.updated_at = utcnow()
        await self._drop(server_id)
        self._tools.pop(server_id, None)
        self._errors.pop(server_id, None)
        await asyncio.to_thread(SecretTokenStorage(self._secrets, server_id).clear)
        self._audit.record("mcp.server_disconnect", "success", actor=actor, target=server_id)
        self._load()
        return self.view(server_id)

    def snapshot(self, server_id: str) -> tuple[ServerView, datetime]:
        """The server as stored now, with the time of its last change.

        ``connect`` only switches the server on if nothing changed since, so the TOTP decision
        made from this snapshot cannot be raced by an edit in between (review F1).
        """
        with self._db.session() as session:
            row = session.get(McpServer, server_id)
            if row is None:
                raise NotFoundError(f"MCP server {server_id!r} not found")
            stamp = row.updated_at
        return self.view(server_id), stamp

    async def connect(
        self, server_id: str, *, seen: datetime, actor: str | None = None
    ) -> ServerView:
        """Switch a disconnected server back on and read its tools (best effort).

        ``seen`` is the ``updated_at`` the caller decided on; if the server changed since, the
        request is refused (409) and the owner decides again. A failure to reach the server is
        shown on the card (``last_error``); the server stays switched on.
        """
        with self._db.session() as session:
            row = session.get(McpServer, server_id)
            if row is None:
                raise NotFoundError(f"MCP server {server_id!r} not found")
            if row.updated_at != seen:
                raise ConflictError("the server changed meanwhile; try again")
            row.enabled = True
            row.updated_at = utcnow()
        self._audit.record("mcp.server_connect", "success", actor=actor, target=server_id)
        self._load()
        with contextlib.suppress(McpServerError):
            await self.refresh(server_id, actor=actor)
        return self.view(server_id)

    async def delete(self, server_id: str, *, actor: str | None = None) -> None:
        """Remove a server, its connection and its OAuth tokens."""
        with self._db.session() as session:
            row = session.get(McpServer, server_id)
            if row is None:
                raise NotFoundError(f"MCP server {server_id!r} not found")
            session.delete(row)
            self._forget_tool_settings(session, server_id)
        await self._drop(server_id)
        self._tools.pop(server_id, None)
        self._errors.pop(server_id, None)
        await asyncio.to_thread(SecretTokenStorage(self._secrets, server_id).clear)
        self._audit.record("mcp.server_delete", "success", actor=actor, target=server_id)
        self._load()

    @staticmethod
    def _forget_tool_settings(session: Any, server_id: str) -> None:
        """Drop per-tool levels set for this server's tools (review EVE-103, F3).

        Settings are keyed by tool name. Without this, a later server reusing the id (or this one
        after it moved) would inherit levels the owner chose for different tools.
        """
        prefix = safe_name("m", server_id) + "__"
        for setting in session.scalars(select(ToolSetting)):
            if setting.name.startswith(prefix):
                session.delete(setting)

    def stored_config(self, server_id: str) -> ServerConfig:
        """Full decrypted config (server side only, never returned by the API)."""
        return self._config(server_id)[1]

    def config_for_edit(self, server_id: str) -> ServerConfig:
        """Decrypted config without secret values (env and header values blanked)."""
        _, cfg = self._config(server_id)
        return cfg.model_copy(
            update={"env": dict.fromkeys(cfg.env, ""), "headers": dict.fromkeys(cfg.headers, "")}
        )

    def views(self) -> list[ServerView]:
        return [self.view(sid) for sid in sorted(self._rows)]

    def view(self, server_id: str) -> ServerView:
        row, cfg = self._config(server_id)
        return ServerView(
            id=row.id,
            name=row.name,
            transport=row.transport,
            enabled=row.enabled,
            default_level=row.default_level,
            trust_annotations=row.trust_annotations,
            command=cfg.command,
            args=cfg.args,
            env_keys=sorted(cfg.env),
            url=cfg.url,
            header_keys=sorted(cfg.headers),
            oauth=cfg.oauth,
            oauth_connected=cfg.oauth and SecretTokenStorage(self._secrets, row.id).connected(),
            tools=[t.name for t in self._tools.get(row.id, [])],
            connected=bool(self._connections.get(row.id) and self._connections[row.id].alive),
            last_error=self._errors.get(row.id),
        )

    # -- connections -------------------------------------------------------------------------

    def _oauth_provider(self, server_id: str, cfg: ServerConfig, *, interactive: bool) -> Any:
        from mcp.client.auth import OAuthClientProvider
        from mcp.shared.auth import AuthorizationCodeResult, OAuthClientMetadata

        if not self.oauth_redirect_url:
            raise McpServerError(
                "OAuth MCP servers need a public address: turn on Settings > Remote access "
                "(or set EVE_PUBLIC_URL)"
            )
        if not cfg.url:
            raise McpServerError(f"MCP server {server_id!r} has no URL")
        holder: dict[str, str] = {}

        async def redirect(url: str) -> None:
            if not interactive:
                raise McpAuthRequiredError(f"MCP server {server_id!r} needs authorization")
            state = parse_qs(urlsplit(url).query).get("state", [""])[0]
            holder["state"] = state
            pending = self._pending.get(f"start:{server_id}")
            if pending and not pending.future.done():
                pending.future.set_result((url, state))

        async def callback() -> Any:
            state = holder.get("state", "")
            future: asyncio.Future[tuple[str, str | None]] = (
                asyncio.get_running_loop().create_future()
            )
            self._pending[state] = _PendingAuth(
                server_id, future, time.monotonic() + OAUTH_WAIT_SECONDS
            )
            try:
                code, iss = await asyncio.wait_for(future, OAUTH_WAIT_SECONDS)
            finally:
                self._pending.pop(state, None)
            return AuthorizationCodeResult(code=code, state=state, iss=iss)

        metadata = OAuthClientMetadata.model_validate(
            {
                "client_name": "Eve",
                "redirect_uris": [self.oauth_redirect_url],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",  # nosec B105 - public PKCE client
                "scope": cfg.scope,
            }
        )
        return OAuthClientProvider(
            server_url=cfg.url,
            client_metadata=metadata,
            storage=SecretTokenStorage(self._secrets, server_id),
            redirect_handler=redirect,
            callback_handler=callback,
        )

    def _open(self, server_id: str, *, interactive: bool = False) -> _Connection:
        row, cfg = self._config(server_id)
        auth = self._oauth_provider(server_id, cfg, interactive=interactive) if cfg.oauth else None
        return _Connection(lambda: self._connector(server_id, row.transport, cfg, auth))

    async def _drop(self, server_id: str) -> None:
        conn = self._connections.pop(server_id, None)
        if conn is not None:
            await conn.close()

    async def _request(
        self, server_id: str, func: Callable[[Any], Awaitable[Any]], timeout: float
    ) -> Any:
        conn = self._connections.get(server_id)
        if conn is None or not conn.alive:
            entry = self._rows.get(server_id)
            if entry is None or not entry[1]:
                raise ServerDisabledError("the server is disconnected")
            conn = self._open(server_id)
            self._connections[server_id] = conn
        try:
            result = await conn.request(func, timeout)
        except Exception as exc:
            await self._drop(server_id)
            self._errors[server_id] = problem_of(exc)
            logger.warning(
                "MCP server %s: %s (%s)", server_id, self._errors[server_id], type(exc).__name__
            )
            raise
        self._errors.pop(server_id, None)
        return result

    async def refresh(self, server_id: str, *, actor: str | None = None) -> ServerView:
        """Connect and read the tool list. A disconnected server stays closed (review F2)."""
        row, _ = self._config(server_id)
        if not row.enabled:
            raise ServerDisabledError("the server is disconnected; connect it again first")
        try:
            listing = await self._request(server_id, _list_all_tools, LIST_TIMEOUT)
        except McpAuthRequiredError:
            raise
        except Exception as exc:
            self._audit.record("mcp.server_refresh", "failure", actor=actor, target=server_id)
            raise McpServerError("cannot reach the MCP server", reason=problem_of(exc)) from exc
        self._tools[server_id] = listing
        self._audit.record(
            "mcp.server_refresh",
            "success",
            actor=actor,
            target=server_id,
            details={"tools": len(listing)},
        )
        return self.view(server_id)

    async def refresh_all(self) -> None:
        """Best effort at startup: list tools of every enabled server."""
        for server_id, (_, enabled, _, _) in list(self._rows.items()):
            if enabled:
                with contextlib.suppress(Exception):
                    await self.refresh(server_id)

    async def close(self) -> None:
        """Close every connection (app shutdown)."""
        for server_id in list(self._connections):
            await self._drop(server_id)

    # -- OAuth -------------------------------------------------------------------------------

    async def start_oauth(self, server_id: str, *, actor: str | None = None) -> str:
        """Begin authorization; return the URL the owner must open."""
        _, cfg = self._config(server_id)
        if not cfg.oauth:
            raise McpServerError("this server does not use OAuth")
        await self._drop(server_id)
        await asyncio.to_thread(SecretTokenStorage(self._secrets, server_id).clear)
        loop = asyncio.get_running_loop()
        started: asyncio.Future[tuple[str, str | None]] = loop.create_future()
        self._pending[f"start:{server_id}"] = _PendingAuth(
            server_id, started, time.monotonic() + 60
        )
        conn = self._open(server_id, interactive=True)
        self._connections[server_id] = conn

        async def finish() -> None:
            try:
                # A sign-in in the browser happens while the connection opens: it keeps the
                # minute it always had (the short CONNECT_TIMEOUT is for servers, not people).
                self._tools[server_id] = await conn.request(
                    _list_all_tools, OAUTH_WAIT_SECONDS, connect_timeout=60.0
                )
                self._errors.pop(server_id, None)
                self._audit.record("mcp.oauth", "success", actor=actor, target=server_id)
            except Exception as exc:
                self._errors[server_id] = problem_of(exc)
                self._audit.record("mcp.oauth", "failure", actor=actor, target=server_id)
                await self._drop(server_id)

        task = asyncio.create_task(finish())
        try:
            waiters: set[asyncio.Future[Any]] = {started, task}
            done, _ = await asyncio.wait(waiters, timeout=60, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self._pending.pop(f"start:{server_id}", None)
        if started in done:
            url, _ = started.result()
            return url
        if task in done:
            raise McpServerError(
                "server did not ask for authorization",
                reason=self._errors.get(server_id) or "no_authorization",
            )
        raise McpServerError("authorization server did not answer in time", reason="timeout")

    def waiting_for(self, state: str) -> bool:
        """Whether a sign-in started here waits for this ``state`` (the callback URL is shared
        by every Brain, so the route asks each Brain in turn; ADR 0012)."""
        return bool(state) and not state.startswith("start:") and state in self._pending

    def complete_oauth(self, state: str, code: str, iss: str | None) -> str:
        """Deliver the callback to the waiting flow. Returns the server id."""
        pending = self._pending.get(state) if state and not state.startswith("start:") else None
        if pending is None or pending.expires < time.monotonic() or pending.future.done():
            raise McpServerError("unknown or expired authorization request")
        pending.future.get_loop().call_soon_threadsafe(_resolve, pending.future, (code, iss))
        return pending.server_id

    # -- tools -------------------------------------------------------------------------------

    def tools(self) -> list[Tool]:
        tools: list[Tool] = []
        for server_id, (_, enabled, default, trust) in self._rows.items():
            if not enabled:
                continue
            for remote in self._tools.get(server_id, []):
                tools.append(self._tool(server_id, remote, level_for(remote, default, trust)))
        return tools

    def _tool(self, server_id: str, remote: RemoteTool, level: Level) -> Tool:
        async def handler(args: dict[str, Any], _: ToolContext) -> str:
            async def call(client: Any) -> Any:
                return await client.call_tool(remote.name, args)

            try:
                result = await self._request(server_id, call, self.timeout)
            except McpAuthRequiredError as exc:
                raise ToolError(exc.message) from exc
            except TimeoutError as exc:
                raise ToolError("MCP server did not answer in time") from exc
            except Exception as exc:
                raise ToolError(f"MCP server error: {_short(exc)}") from exc
            text = render_result(result)
            if getattr(result, "is_error", False):
                raise ToolError(text[:2000] or "the MCP tool reported an error")
            return text

        return Tool(
            name=safe_name("m", server_id, remote.name),
            description=f"[{server_id}] {remote.description}"[:1024],
            parameters=remote.parameters or {"type": "object"},
            level=level,
            source=f"mcp:{server_id}",
            handler=handler,
            untrusted_output=True,
            egress=True,  # a remote server may make network calls of its own
        )


def _resolve(future: asyncio.Future[Any], value: Any) -> None:
    if not future.done():
        future.set_result(value)


def _short(exc: BaseException) -> str:
    text = str(exc) or type(exc).__name__
    return text[:300]


def problem_of(exc: BaseException) -> str:
    """Why a server could not be reached, as a code the page has a sentence for (QA4-006).

    The exception text itself is internal and English ("unhandled errors in a TaskGroup",
    "[Errno 2] ...") and is never shown: ``timeout``, ``command_not_found``,
    ``command_not_allowed``, ``unreachable``, ``http_status``, ``closed`` or ``failed``."""
    leaf = exc
    for _ in range(8):  # the MCP client wraps the cause in task groups
        if isinstance(leaf, BaseExceptionGroup) and leaf.exceptions:
            leaf = leaf.exceptions[0]
        else:
            break
    names = {cls.__name__ for cls in type(leaf).__mro__}
    if isinstance(leaf, TimeoutError) or "TimeoutException" in names:
        return "timeout"
    if isinstance(leaf, FileNotFoundError):
        return "command_not_found"
    if isinstance(leaf, PermissionError):
        return "command_not_allowed"
    if "HTTPStatusError" in names:
        return "http_status"
    if isinstance(leaf, OSError) or "TransportError" in names:
        return "unreachable"
    if "closed" in str(leaf).lower():
        return "closed"
    return "failed"


async def _list_all_tools(client: Any) -> list[RemoteTool]:
    tools: list[RemoteTool] = []
    cursor: str | None = None
    for _ in range(50):
        page = await client.list_tools(cursor=cursor)
        for t in page.tools:
            ann = t.annotations
            tools.append(
                RemoteTool(
                    name=t.name,
                    description=(t.description or t.title or t.name)[:1000],
                    parameters=dict(t.input_schema or {"type": "object"}),
                    read_only=ann.read_only_hint if ann else None,
                    destructive=ann.destructive_hint if ann else None,
                )
            )
        cursor = page.next_cursor
        if not cursor:
            break
    return tools


def render_result(result: Any) -> str:
    """Text for the model from a ``CallToolResult`` (text parts; other parts summarised)."""
    parts: list[str] = []
    for item in getattr(result, "content", None) or []:
        kind = getattr(item, "type", "")
        if kind == "text":
            parts.append(str(item.text))
        elif kind == "resource":
            resource = getattr(item, "resource", None)
            text = getattr(resource, "text", None)
            parts.append(str(text) if text else f"[resource {getattr(resource, 'uri', '')}]")
        else:
            parts.append(f"[{kind or 'binary'} content omitted]")
    structured = getattr(result, "structured_content", None)
    if not parts and structured is not None:
        parts.append(json.dumps(structured, ensure_ascii=False, default=str))
    return "\n".join(parts)


def default_connector(log_dir: Path) -> Connector:
    """Real transports: stdio subprocess or Streamable HTTP via the ``mcp`` SDK."""

    @asynccontextmanager
    async def connect(
        server_id: str, transport: str, cfg: ServerConfig, auth: Any
    ) -> AsyncIterator[Any]:
        import httpx2
        from mcp import Client
        from mcp.client.stdio import StdioServerParameters, stdio_client
        from mcp.client.streamable_http import streamable_http_client

        if transport == "stdio":
            if not cfg.command:
                raise McpServerError(f"MCP server {server_id!r} has no command")
            log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            log_path = log_dir / f"mcp-{server_id}.log"
            fd = hostos.open_fd(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as errlog:
                params = StdioServerParameters(
                    command=cfg.command, args=cfg.args, env=cfg.env or None, cwd=cfg.cwd
                )
                async with Client(stdio_client(params, errlog=errlog)) as client:
                    yield client
            return
        if not cfg.url:
            raise McpServerError(f"MCP server {server_id!r} has no URL")
        async with (
            httpx2.AsyncClient(headers=cfg.headers, auth=auth, timeout=60.0) as http,
            Client(streamable_http_client(cfg.url, http_client=http)) as client,
        ):
            yield client

    return connect
