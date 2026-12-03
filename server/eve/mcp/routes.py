# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/mcp`` (tools, external servers, OAuth) and ``/api/plugins`` endpoints.

Every change needs the owner's session and CSRF token and is written to the audit log.
Secret values (env, headers, OAuth tokens) are accepted but never returned.
"""

from __future__ import annotations

import asyncio
import html
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError, NotFoundError
from eve.mcp import catalog
from eve.mcp.external import SERVER_ID, McpServerError, ServerConfig, ServerInput, ServerView
from eve.mcp.types import Level, safe_name
from eve.plugins.manager import PluginInfo
from eve.state import CoreState, get_core

router = APIRouter(tags=["mcp"])


class ToolOut(BaseModel):
    """A tool in the catalog."""

    name: str
    description: str
    source: str
    default_level: Level
    level: Level
    enabled: bool


class ToolPatch(BaseModel):
    """Owner override. ``level: null`` goes back to the tool's own level.

    ``code`` is the owner's password or PIN (M12, owner 03/12), needed only when the change
    leaves the tool switched on at level ``full`` while it was not before (round 6, B2).
    """

    level: Level | Literal[""] | None = ""
    enabled: bool | None = None
    code: str | None = Field(default=None, max_length=256)


class ServerOut(BaseModel):
    """An external MCP server without secret values."""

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

    @classmethod
    def of(cls, view: ServerView) -> ServerOut:
        return cls(**view.__dict__)


class OAuthStartOut(BaseModel):
    """URL the owner opens to authorize Eve at the MCP server."""

    authorization_url: str


class PluginToolOut(BaseModel):
    name: str
    description: str
    level: Level


class PluginOut(BaseModel):
    """A plugin. ``status``: off, on, changed (needs approval again), invalid."""

    id: str
    status: str
    enabled: bool
    name: str | None
    version: str | None
    description: str | None
    author: str | None
    license: str | None
    sha256: str | None
    error: str | None
    tools: list[PluginToolOut]

    @classmethod
    def of(cls, info: PluginInfo) -> PluginOut:
        m = info.manifest
        return cls(
            id=info.id,
            status=info.status,
            enabled=info.enabled,
            name=m.name if m else None,
            version=m.version if m else None,
            description=m.description if m else None,
            author=m.author if m else None,
            license=m.license if m else None,
            sha256=info.sha256,
            error=info.error,
            tools=[
                PluginToolOut(name=t.name, description=t.description, level=t.level)
                for t in (m.tools if m else [])
            ],
        )


class EnableIn(BaseModel):
    """PLG-03: the owner confirms the plugin runs Python code on the server.

    Turning a plugin on, or approving its changed code, needs no ``code`` (M12, owner 03/12)
    (round 6, B2).
    """

    acknowledge_code: bool = Field(default=False)
    code: str | None = Field(default=None, max_length=256)


# -- tools -----------------------------------------------------------------------------------


@router.get("/api/mcp/tools")
def list_tools(state: StateDep, _: SessionDep) -> list[ToolOut]:
    """Every tool the Hub knows, with its effective level."""
    return [
        ToolOut(
            name=eff.name,
            description=eff.description,
            source=eff.source,
            default_level=orig.level,
            level=eff.level,
            enabled=on,
        )
        for orig, eff, on in state.tooling.hub.catalog()
    ]


@router.patch("/api/mcp/tools/{name}")
def patch_tool(
    name: str, body: ToolPatch, request: Request, state: StateDep, info: SessionDep
) -> list[ToolOut]:
    """Change a tool's level or switch it off.

    Leaving a tool on at ``full`` when it was not before (raising it, resetting it to a ``full``
    default, or switching on a ``full`` tool) needs the owner's password or PIN.
    """
    row = next((r for r in state.tooling.hub.catalog() if r[0].name == name), None)
    if row is None:  # fail closed: never write a setting the check above could not see
        raise NotFoundError(f"tool {name!r} not found")
    original, effective, on = row
    if body.level == "":
        target = effective.level
    elif body.level is None:
        target = original.level
    else:
        target = Level(body.level)
    target_on = on if body.enabled is None else body.enabled
    was_full = on and effective.level is Level.FULL
    if target_on and target is Level.FULL and not was_full:
        confirm_with_secret(state, request, info.user_id, body.code)
    state.tooling.hub.configure(name, level=body.level, enabled=body.enabled, actor=info.username)
    return list_tools(state, info)


# -- external servers --------------------------------------------------------------------------


class ServerIn(ServerInput):
    """A server definition plus the owner's password or PIN (``code``) when the change needs one
    (C3; TOTP until M12)."""

    code: str | None = Field(default=None, max_length=256)

    def definition(self) -> ServerInput:
        return ServerInput.model_validate(self.model_dump(exclude={"code"}))


class CatalogFieldOut(BaseModel):
    key: str
    header: str


class CatalogEntryOut(BaseModel):
    """A catalog template. Names and help text are in the web app's language files."""

    id: str
    name: str
    url: str
    auth: str
    default_level: Level
    trust_annotations: bool
    docs: str
    setup_url: str | None
    category: str
    fields: list[CatalogFieldOut]
    needs_totp: bool


class FromCatalogIn(BaseModel):
    """Add a server from a catalog entry. ``values`` holds the pasted secrets by field key."""

    catalog_id: str = Field(max_length=40)
    id: str | None = Field(default=None, pattern=SERVER_ID, max_length=24)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    values: dict[str, str] = Field(default_factory=dict, max_length=8)
    code: str | None = Field(default=None, max_length=256)


class _Shape(BaseModel):
    """The parts of a server definition that decide whether a change needs TOTP."""

    transport: str
    default_level: Level
    trust_annotations: bool
    enabled: bool = True
    # The edit points the server somewhere new (other URL origin, command or arguments).
    moved: bool = False


def server_needs_totp(old: _Shape | None, new: _Shape) -> bool:
    """Round 6, C3: adding or editing a stdio server, or widening a server's levels.

    Widening means the server ends up switched on with default level ``full`` or trusting its
    own read-only/destructive hints (a server can lie about them, MCP-09) when it was not before:
    a new server, a raised level, trust turned on, a disabled server switched back on, or a server
    moved to a new place, since what the owner approved was the old one (review EVE-104).
    Changes that keep or narrow an http server's reach (rename, new token, lower level, switch
    off) need no code.
    """
    if new.transport == "stdio":
        return True
    wide = new.default_level is Level.FULL or new.trust_annotations
    if not new.enabled or not wide:
        return False
    if old is None or not old.enabled or new.moved:
        return True
    if new.default_level is Level.FULL and old.default_level is not Level.FULL:
        return True
    return new.trust_annotations and not old.trust_annotations


def _shape(entry: catalog.CatalogEntry) -> _Shape:
    return _Shape(
        transport="http",
        default_level=entry.default_level,
        trust_annotations=entry.trust_annotations,
    )


@router.get("/api/mcp/catalog")
def list_catalog(_: SessionDep) -> list[CatalogEntryOut]:
    """Official MCP servers that can be added in one step (EVE-104, C1)."""
    return [
        CatalogEntryOut(
            id=e.id,
            name=e.name,
            url=e.url,
            auth=e.auth,
            default_level=e.default_level,
            trust_annotations=e.trust_annotations,
            docs=e.docs,
            setup_url=e.setup_url,
            category=e.category,
            fields=[CatalogFieldOut(key=f.key, header=f.header) for f in e.fields],
            needs_totp=server_needs_totp(None, _shape(e)),
        )
        for e in catalog.CATALOG
    ]


@router.post("/api/mcp/servers/from-catalog", status_code=201)
def create_from_catalog(
    body: FromCatalogIn, request: Request, state: StateDep, info: SessionDep
) -> ServerOut:
    """Add a server from the catalog. URL, headers and levels come from the catalog only."""
    entry = catalog.get(body.catalog_id)
    if entry is None:
        raise NotFoundError(f"catalog entry {body.catalog_id!r} not found")
    headers: dict[str, str] = {}
    for f in entry.fields:
        value = (body.values.get(f.key) or "").strip()
        if not value:
            raise McpServerError(f"{f.key} is required")
        if len(value) > f.max_length or any(c in value for c in "\r\n\0"):
            raise McpServerError(f"{f.key} is not a valid value")
        headers[f.header] = f.template.replace("{value}", value)
    unknown = set(body.values) - {f.key for f in entry.fields}
    if unknown:
        raise McpServerError(f"unknown fields: {', '.join(sorted(unknown))}")
    if server_needs_totp(None, _shape(entry)):
        confirm_with_secret(state, request, info.user_id, body.code)
    data = ServerInput(
        id=body.id or entry.id,
        name=body.name or entry.name,
        transport="http",
        enabled=True,
        default_level=entry.default_level,
        trust_annotations=entry.trust_annotations,
        config=ServerConfig(url=entry.url, headers=headers, oauth=entry.auth == "oauth"),
    )
    return ServerOut.of(state.tooling.servers.create(data, actor=info.username))


@router.get("/api/mcp/servers")
def list_servers(state: StateDep, _: SessionDep) -> list[ServerOut]:
    return [ServerOut.of(v) for v in state.tooling.servers.views()]


@router.post("/api/mcp/servers", status_code=201)
def create_server(body: ServerIn, request: Request, state: StateDep, info: SessionDep) -> ServerOut:
    """Add a server by hand. A stdio command runs on the Eve host, so it needs the password or
    PIN (C3)."""
    data = body.definition()
    if server_needs_totp(None, _Shape.model_validate(data, from_attributes=True)):
        confirm_with_secret(state, request, info.user_id, body.code)
    return ServerOut.of(state.tooling.servers.create(data, actor=info.username))


@router.get("/api/mcp/servers/{server_id}/config")
def server_config(server_id: str, state: StateDep, _: SessionDep) -> ServerConfig:
    """Config for the edit form; env and header values are blank."""
    return state.tooling.servers.config_for_edit(server_id)


@router.put("/api/mcp/servers/{server_id}")
async def update_server(
    server_id: str, body: ServerIn, request: Request, state: StateDep, info: SessionDep
) -> ServerOut:
    """Replace a server. Blank env/header values keep the stored value.

    Stored values are only carried over while the server stays where it was: a different URL
    origin or stdio command must get its secrets typed again, so an edit can never send a
    saved token somewhere new. Editing a stdio server, or widening its levels, needs the
    password or PIN (C3).
    """
    data = body.definition()
    if data.id != server_id:
        raise EveError("id in the body must match the URL")
    servers = state.tooling.servers
    before = await asyncio.to_thread(servers.view, server_id)
    old = await asyncio.to_thread(servers.stored_config, server_id)
    if data.transport == "http":
        same_where = _origin(old.url) is not None and _origin(old.url) == _origin(data.config.url)
    else:
        same_where = (old.command, old.args, old.cwd) == (
            data.config.command,
            data.config.args,
            data.config.cwd,
        )
    same_place = before.transport == data.transport and same_where

    def keep(new: dict[str, str], stored: dict[str, str]) -> dict[str, str]:
        out = {}
        for key, value in new.items():
            if not value:
                if not same_place or key not in stored:
                    raise McpServerError(f"enter the value of {key} again")
                value = stored[key]
            out[key] = value
        return out

    cfg = data.config
    merged = cfg.model_copy(
        update={"env": keep(cfg.env, old.env), "headers": keep(cfg.headers, old.headers)}
    )
    old_shape = _Shape(
        transport=before.transport,
        default_level=Level(before.default_level),
        trust_annotations=before.trust_annotations,
        enabled=before.enabled,
    )
    new_shape = _Shape(
        transport=data.transport,
        default_level=data.default_level,
        trust_annotations=data.trust_annotations,
        enabled=data.enabled,
        moved=not same_place,
    )
    if server_needs_totp(old_shape, new_shape):
        confirm_with_secret(state, request, info.user_id, body.code)
    data = data.model_copy(update={"config": merged})
    return ServerOut.of(await servers.update(data, actor=info.username, moved=not same_place))


def _origin(url: str | None) -> tuple[str, str, int | None] | None:
    if not url:
        return None
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:  # not a valid port: treat as "somewhere else", never as the same place
        return None
    return (parts.scheme, (parts.hostname or "").lower(), port)


@router.delete("/api/mcp/servers/{server_id}", status_code=204)
async def delete_server(server_id: str, state: StateDep, info: SessionDep) -> None:
    await state.tooling.servers.delete(server_id, actor=info.username)


@router.post("/api/mcp/servers/{server_id}/refresh")
async def refresh_server(server_id: str, state: StateDep, info: SessionDep) -> ServerOut:
    """Connect and read the server's tool list."""
    return ServerOut.of(await state.tooling.servers.refresh(server_id, actor=info.username))


class ConnectIn(BaseModel):
    """``code``: the owner's password or PIN, needed when switching the server on widens Eve's
    reach."""

    code: str | None = Field(default=None, max_length=256)


@router.post("/api/mcp/servers/{server_id}/disconnect")
async def disconnect_server(server_id: str, state: StateDep, info: SessionDep) -> ServerOut:
    """Switch the server off, close its connection and drop its OAuth sign-in (narrows: no code).

    "Allow for N minutes" grants for its tools end too, so connecting again asks again (F3).
    """
    view = await state.tooling.servers.disconnect(server_id, actor=info.username)
    state.tooling.hub.revoke_tool_grants(safe_name("m", server_id) + "__")
    return ServerOut.of(view)


@router.post("/api/mcp/servers/{server_id}/connect")
async def connect_server(
    server_id: str,
    request: Request,
    state: StateDep,
    info: SessionDep,
    body: ConnectIn | None = None,
) -> ServerOut:
    """Switch a disconnected server back on, then read its tools.

    Same rule as an edit that sets ``enabled`` (C3): a stdio server, or one left at level
    ``full`` or trusting its own hints, needs the password or PIN to come back on. The decision is
    made on a snapshot and the switch only happens if the server did not change since (F1).
    """
    servers = state.tooling.servers
    before, seen = await asyncio.to_thread(servers.snapshot, server_id)  # 404 before a code
    if not before.enabled:
        old = _Shape(
            transport=before.transport,
            default_level=Level(before.default_level),
            trust_annotations=before.trust_annotations,
            enabled=False,
        )
        new = old.model_copy(update={"enabled": True})
        if server_needs_totp(old, new):
            confirm_with_secret(state, request, info.user_id, body.code if body else None)
    return ServerOut.of(await servers.connect(server_id, seen=seen, actor=info.username))


@router.post("/api/mcp/servers/{server_id}/oauth/start")
async def oauth_start(server_id: str, state: StateDep, info: SessionDep) -> OAuthStartOut:
    url = await state.tooling.servers.start_oauth(server_id, actor=info.username)
    return OAuthStartOut(authorization_url=url)


_PAGE = (
    "<!doctype html><meta charset='utf-8'><title>Eve One</title>"
    "<body style='font-family:sans-serif;padding:2rem'><p>{}</p></body>"
)


@router.get("/api/mcp/oauth/callback", response_class=HTMLResponse, include_in_schema=False)
def oauth_callback(
    core: Annotated[CoreState, Depends(get_core)],
    state: StateDep,
    code: str = Query(default="", max_length=4096),
    state_param: str = Query(default="", alias="state", max_length=512),
    iss: str | None = Query(default=None, max_length=2048),
    error: str | None = Query(default=None, max_length=200),
) -> HTMLResponse:
    """Redirect target of the authorization server. Matched by the one-time ``state``."""
    if error or not code:
        message = f"Authorization failed: {error or 'no code'}"
        return HTMLResponse(_PAGE.format(html.escape(message)), status_code=400)
    # EVE_MCP_OAUTH_REDIRECT_URL is one address for every Brain: deliver the code to the
    # Brain whose sign-in waits for this one-time state (random, so it names one Brain only).
    waiting = [b for b in core.brains.all() if b.tooling.servers.waiting_for(state_param)]
    target = waiting[0] if waiting else state
    try:
        server_id = target.tooling.servers.complete_oauth(state_param, code, iss)
    except EveError as exc:
        return HTMLResponse(_PAGE.format(html.escape(exc.message)), status_code=400)
    message = f"MCP server '{server_id}' is connected. You can close this tab."
    return HTMLResponse(_PAGE.format(html.escape(message)))


# -- plugins ---------------------------------------------------------------------------------


@router.get("/api/plugins")
def list_plugins(state: StateDep, _: SessionDep) -> list[PluginOut]:
    return [PluginOut.of(p) for p in state.tooling.plugins.all()]


@router.post("/api/plugins/rescan")
def rescan_plugins(state: StateDep, _: SessionDep) -> list[PluginOut]:
    return [PluginOut.of(p) for p in state.tooling.plugins.rescan()]


@router.post("/api/plugins/{plugin_id}/enable")
def enable_plugin(
    plugin_id: str, body: EnableIn, request: Request, state: StateDep, info: SessionDep
) -> PluginOut:
    """Turn a plugin on, or approve its changed code. No code (M12, owner 03/12); the
    "runs Python on the server" box must still be ticked."""
    plugins = state.tooling.plugins
    plugins.get(plugin_id)  # 404 before spending a code
    if not body.acknowledge_code:
        raise EveError("confirm that this plugin runs Python code on the server")
    plugin = plugins.enable(plugin_id, acknowledge_code=body.acknowledge_code, actor=info.username)
    return PluginOut.of(plugin)


@router.post("/api/plugins/{plugin_id}/disable")
def disable_plugin(plugin_id: str, state: StateDep, info: SessionDep) -> PluginOut:
    return PluginOut.of(state.tooling.plugins.disable(plugin_id, actor=info.username))
