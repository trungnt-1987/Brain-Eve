# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""``/api/mcp`` (tools, external servers, OAuth) and ``/api/plugins`` endpoints.

Every change needs the owner's session and CSRF token and is written to the audit log.
Secret values (env, headers, OAuth tokens) are accepted but never returned.
"""

from __future__ import annotations

import asyncio
import html
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError
from eve.mcp.external import ServerConfig, ServerInput, ServerView
from eve.mcp.types import Level
from eve.plugins.manager import PluginInfo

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
    """Owner override. ``level: null`` goes back to the tool's own level."""

    level: Level | Literal[""] | None = ""
    enabled: bool | None = None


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
    """PLG-03: the owner confirms the plugin runs Python code on the server."""

    acknowledge_code: bool = Field(default=False)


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
def patch_tool(name: str, body: ToolPatch, state: StateDep, info: SessionDep) -> list[ToolOut]:
    """Change a tool's level or switch it off."""
    state.tooling.hub.configure(name, level=body.level, enabled=body.enabled, actor=info.username)
    return list_tools(state, info)


# -- external servers --------------------------------------------------------------------------


@router.get("/api/mcp/servers")
def list_servers(state: StateDep, _: SessionDep) -> list[ServerOut]:
    return [ServerOut.of(v) for v in state.tooling.servers.views()]


@router.post("/api/mcp/servers", status_code=201)
def create_server(body: ServerInput, state: StateDep, info: SessionDep) -> ServerOut:
    return ServerOut.of(state.tooling.servers.create(body, actor=info.username))


@router.get("/api/mcp/servers/{server_id}/config")
def server_config(server_id: str, state: StateDep, _: SessionDep) -> ServerConfig:
    """Config for the edit form; env and header values are blank."""
    return state.tooling.servers.config_for_edit(server_id)


@router.put("/api/mcp/servers/{server_id}")
async def update_server(
    server_id: str, body: ServerInput, state: StateDep, info: SessionDep
) -> ServerOut:
    """Replace a server. Blank env/header values keep the stored value."""
    if body.id != server_id:
        raise EveError("id in the body must match the URL")
    servers = state.tooling.servers
    old = await asyncio.to_thread(servers.stored_config, server_id)
    cfg = body.config
    merged = cfg.model_copy(
        update={
            "env": {k: v or old.env.get(k, "") for k, v in cfg.env.items()},
            "headers": {k: v or old.headers.get(k, "") for k, v in cfg.headers.items()},
        }
    )
    body = body.model_copy(update={"config": merged})
    return ServerOut.of(await servers.update(body, actor=info.username))


@router.delete("/api/mcp/servers/{server_id}", status_code=204)
async def delete_server(server_id: str, state: StateDep, info: SessionDep) -> None:
    await state.tooling.servers.delete(server_id, actor=info.username)


@router.post("/api/mcp/servers/{server_id}/refresh")
async def refresh_server(server_id: str, state: StateDep, info: SessionDep) -> ServerOut:
    """Connect and read the server's tool list."""
    return ServerOut.of(await state.tooling.servers.refresh(server_id, actor=info.username))


@router.post("/api/mcp/servers/{server_id}/oauth/start")
async def oauth_start(server_id: str, state: StateDep, info: SessionDep) -> OAuthStartOut:
    url = await state.tooling.servers.start_oauth(server_id, actor=info.username)
    return OAuthStartOut(authorization_url=url)


_PAGE = (
    "<!doctype html><meta charset='utf-8'><title>Eve</title>"
    "<body style='font-family:sans-serif;padding:2rem'><p>{}</p></body>"
)


@router.get("/api/mcp/oauth/callback", response_class=HTMLResponse, include_in_schema=False)
def oauth_callback(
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
    try:
        server_id = state.tooling.servers.complete_oauth(state_param, code, iss)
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
def enable_plugin(plugin_id: str, body: EnableIn, state: StateDep, info: SessionDep) -> PluginOut:
    plugin = state.tooling.plugins.enable(
        plugin_id, acknowledge_code=body.acknowledge_code, actor=info.username
    )
    return PluginOut.of(plugin)


@router.post("/api/plugins/{plugin_id}/disable")
def disable_plugin(plugin_id: str, state: StateDep, info: SessionDep) -> PluginOut:
    return PluginOut.of(state.tooling.plugins.disable(plugin_id, actor=info.username))
