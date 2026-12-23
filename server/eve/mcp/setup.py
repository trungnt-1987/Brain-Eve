# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Wire the Hub, built-in tools, plugins and external MCP servers together."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import NotFoundError
from eve.mcp.external import ExternalServers
from eve.mcp.guard import SecretGuard, default_protected
from eve.mcp.hub import McpHub
from eve.mcp.results import ResultStore
from eve.plugins.manager import PluginManager
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.vault import Vault
from eve.tools.files import FileTools
from eve.tools.web import SeenSources, WebFetcher, WebSearch, web_tools

BRAVE_KEY = "tool.web_search.brave_api_key"


@dataclass
class Tooling:
    """Everything tool-related, kept on :class:`~eve.state.AppState`."""

    hub: McpHub
    plugins: PluginManager
    servers: ExternalServers
    fetcher: WebFetcher
    search: WebSearch
    #: Pages each chat read with web_fetch (cited by eve_wiki_learn, v0.1.2).
    seen: SeenSources
    #: files_list and files_read: AppState tells them which projects a caller may see (H5).
    files: FileTools


def build_tooling(
    settings: Settings,
    db: Database,
    vault: Vault,
    audit: AuditLog,
    secrets: SecretStore,
    *,
    root: Path | None = None,
) -> Tooling:
    """Create the Hub and register every tool source.

    ``root`` is the Brain's folder: plugin working data and MCP server logs stay inside it, so
    two Brains never share them (ADR 0012). Plugin code is shared (``EVE_PLUGINS_DIR``).
    """
    root = root or settings.data_dir
    guard = SecretGuard(default_protected(settings.data_dir, settings.resolved_master_key_file))
    results = ResultStore(
        db,
        vault,
        max_chars=settings.tool_result_max_chars,
        ttl_hours=settings.tool_result_ttl_hours,
    )
    hub = McpHub(
        db,
        audit,
        guard,
        results,
        timeout=settings.tool_timeout_seconds,
        confirm_timeout=settings.tool_confirm_timeout_seconds,
        grant_max_minutes=settings.tool_grant_max_minutes,
    )

    def brave_key() -> str | None:
        try:
            return secrets.get(BRAVE_KEY)
        except NotFoundError:
            return None

    fetcher = WebFetcher(max_bytes=settings.web_fetch_max_bytes, ports=settings.web_fetch_ports)
    search = WebSearch(
        settings.web_search_provider, key=brave_key, searxng_url=settings.web_searxng_url
    )
    seen = SeenSources()
    for tool in web_tools(fetcher, search, seen):
        hub.register(tool)
    files = FileTools(settings.tools_file_roots, guard)
    for tool in files.tools():
        hub.register(tool)
    plugins = PluginManager(
        db,
        audit,
        settings.resolved_plugins_dir,
        timeout=settings.plugin_timeout_seconds,
        memory_mb=settings.plugin_memory_mb,
        data_dir=root,
    )
    hub.add_provider(plugins)
    servers = ExternalServers(
        db,
        vault,
        secrets,
        audit,
        log_dir=root / "logs",
        timeout=settings.tool_timeout_seconds,
        oauth_redirect_url=settings.resolved_mcp_oauth_redirect_url,
    )
    hub.add_provider(servers)
    return Tooling(
        hub=hub,
        plugins=plugins,
        servers=servers,
        fetcher=fetcher,
        search=search,
        seen=seen,
        files=files,
    )
