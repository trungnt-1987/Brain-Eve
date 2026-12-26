# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Small catalog of official MCP servers the owner can add in one step (EVE-104, round 6 C1).

An entry is a template: where the server lives, how it signs in, and the tool level Eve gives it.
The owner's own copy (a "connection") is an ordinary row in ``mcp_servers`` built from it, so
everything else (encryption, OAuth, refresh, audit) works as for a server added by hand.

The idea of a template catalog comes from ma_nguon-mau; the code and entries are Eve's own.
Differences on purpose:

* Only remote servers over Streamable HTTP for now. Eve's image has no Node.js or uv, so
  ``npx``/``uvx`` servers could not start (round 6 follow-up, option A). When stdio entries come
  they must pin an exact package version, never ``@latest``.
* The URL, header names and levels come from this file, never from the request, so a client
  cannot use a catalog entry to point a token at another host.
* Display text lives in the web app's language files (``connections.catalog.<id>``), so the
  server holds structure only.

Each entry was checked against the vendor's documentation on 2026-11-26 (see ``docs``); Composio
and Meta Ads were added on 2026-12-02 (M12, owner's request).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from eve.mcp.types import Level

AuthKind = Literal["none", "token", "oauth"]


@dataclass(frozen=True)
class CatalogField:
    """A value the owner pastes in. Write-only: stored encrypted, never shown again."""

    key: str
    # The HTTP header it goes into, and how: ``{value}`` is replaced by what the owner typed.
    header: str
    template: str = "{value}"
    max_length: int = 4096


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    name: str
    url: str
    auth: AuthKind
    # Level for tools the server does not mark itself. With ``trust_annotations`` the server's own
    # readOnlyHint / destructiveHint still apply (MCP-09): why only official servers are here.
    default_level: Level
    trust_annotations: bool
    docs: str
    category: str
    fields: tuple[CatalogField, ...] = field(default_factory=tuple)
    # Where the owner creates the token or app (shown as a link next to the steps).
    setup_url: str | None = None


CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        id="mslearn",
        name="Microsoft Learn",
        url="https://learn.microsoft.com/api/mcp",
        auth="none",
        # Three tools, all reading public documentation (search, fetch, code samples).
        default_level=Level.READONLY,
        trust_annotations=False,
        docs="https://learn.microsoft.com/training/support/mcp",
        category="docs",
    ),
    CatalogEntry(
        id="github",
        name="GitHub",
        url="https://api.githubcopilot.com/mcp/",
        auth="token",
        default_level=Level.FULL,
        trust_annotations=True,
        docs="https://docs.github.com/en/copilot/how-tos/provide-context/use-mcp-in-your-ide/set-up-the-github-mcp-server",
        category="dev",
        fields=(CatalogField(key="token", header="Authorization", template="Bearer {value}"),),
        setup_url="https://github.com/settings/personal-access-tokens/new",
    ),
    CatalogEntry(
        id="cloudflare",
        name="Cloudflare",
        url="https://mcp.cloudflare.com/mcp",
        auth="token",
        default_level=Level.FULL,
        trust_annotations=True,
        docs="https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/",
        category="infra",
        fields=(CatalogField(key="token", header="Authorization", template="Bearer {value}"),),
        setup_url="https://dash.cloudflare.com/profile/api-tokens",
    ),
    CatalogEntry(
        id="notion",
        name="Notion",
        url="https://mcp.notion.com/mcp",
        auth="oauth",
        default_level=Level.FULL,
        trust_annotations=True,
        docs="https://developers.notion.com/guides/mcp/get-started-with-mcp",
        category="office",
    ),
    CatalogEntry(
        id="composio",
        name="Composio",
        url="https://connect.composio.dev/mcp",
        auth="token",
        # One gateway tool runs actions of 500+ apps (send mail, edit sheets ...), so every tool is
        # Full: only a chat at "Toàn quyền" can call it. ma_nguon-mau splits the gateway's
        # sub-actions by name; Eve does not, until that check exists here (fail closed).
        default_level=Level.FULL,
        trust_annotations=False,
        docs="https://docs.composio.dev/docs/composio-connect",
        category="apps",
        fields=(CatalogField(key="token", header="x-consumer-api-key", max_length=512),),
        setup_url="https://composio.dev/",
    ),
    CatalogEntry(
        id="meta_ads",
        name="Meta Ads",
        url="https://mcp.facebook.com/ads",
        auth="token",
        # Meta's own server for Facebook and Instagram ads: it can change campaigns and spend money.
        default_level=Level.FULL,
        trust_annotations=False,
        docs="https://developers.facebook.com/documentation/ads-commerce/ads-ai-connectors/ads-mcp-server/ads-mcp-server-get-started",
        category="marketing",
        fields=(CatalogField(key="token", header="Authorization", template="Bearer {value}"),),
        setup_url="https://developers.facebook.com/tools/explorer/",
    ),
)

_BY_ID = {entry.id: entry for entry in CATALOG}


def get(entry_id: str) -> CatalogEntry | None:
    return _BY_ID.get(entry_id)
