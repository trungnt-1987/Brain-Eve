# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Find a connected tool when there are too many to list in every question (v0.1.3).

Google Workspace alone brings close to a hundred tools. Sending all of them with every message
would cost tens of thousands of tokens, and some providers refuse a request with more than 128
tools. So a source can mark its tools ``lazy``: while only a few are connected they are offered
like any other tool; past :data:`LAZY_LIMIT` the model gets two tools instead, one to search
(:data:`FIND_TOOL`) and one to run what it found (:data:`RUN_TOOL`).

The idea of a lazy tier comes from ma_nguon-mau; the code is Eve's own.

``RUN_TOOL`` is only an envelope. :func:`unwrap` opens it before any check, so the level, the
confirmation, the taint guard and the audit line are those of the tool inside, never of the
envelope. Every loop that runs calls opens it first; the Hub opens it again as a safety net.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import replace
from typing import Any

from eve.mcp.types import Tool
from eve.providers.base import ToolCall, ToolSpec

FIND_TOOL = "eve_tools_find"
RUN_TOOL = "eve_tool_run"
#: Up to this many lazy tools are listed directly.
LAZY_LIMIT = 24
MAX_FOUND = 6
#: Characters of schemas in one answer; stays under the Hub's limit for one result (MCP-06).
FOUND_BUDGET = 6500

_WORD = re.compile(r"[a-z0-9]+")

FIND_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "What you want to do, in a few English words ('search mail', 'create "
            "calendar event'), or the exact name of a tool.",
        },
        "source": {
            "type": "string",
            "description": "Optional: only tools of this source, as listed in the description.",
        },
    },
    "required": ["query"],
}
RUN_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": f"Exact name returned by {FIND_TOOL}."},
        "arguments": {
            "type": "object",
            "description": "The arguments, following the parameters of that tool.",
        },
    },
    "required": ["name", "arguments"],
}


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return _WORD.findall("".join(c for c in plain if unicodedata.category(c) != "Mn"))


def sources(tools: Iterable[Tool]) -> list[str]:
    return sorted({t.source for t in tools})


def lazy_specs(tools: list[Tool]) -> list[ToolSpec]:
    """The two tools offered in place of ``tools``."""
    return [
        ToolSpec(
            FIND_TOOL,
            f"{len(tools)} more tools of the owner's connected services are ready but not listed "
            f"here. Sources: {', '.join(sources(tools))}. Search them with this tool, then run "
            f"one with {RUN_TOOL}. Never tell the owner that a listed service is not connected "
            "before searching.",
            FIND_PARAMETERS,
        ),
        ToolSpec(
            RUN_TOOL,
            f"Run one tool found with {FIND_TOOL}. The tool's own permission level applies.",
            RUN_PARAMETERS,
        ),
    ]


def unwrap(call: ToolCall) -> ToolCall:
    """The call inside a ``RUN_TOOL`` envelope; any other call, or a broken envelope, as it is."""
    if call.name != RUN_TOOL:
        return call
    args = call.arguments if isinstance(call.arguments, dict) else {}
    name, inner = args.get("name"), args.get("arguments")
    if isinstance(inner, str):  # some models send the object as text
        try:
            inner = json.loads(inner)
        except ValueError:
            return call
    if inner is None:
        inner = {}
    # Only tools of connected services ("google__gmail_search"): Eve's own tools are offered or
    # left out per chat on purpose, and the envelope must not be a way around that.
    if not isinstance(name, str) or "__" not in name or not isinstance(inner, dict):
        return call
    return replace(call, name=name.strip(), arguments=inner)


def search(tools: list[Tool], query: str, source: str = "") -> str:
    """The tools that fit ``query`` best, with what is needed to call them, as JSON."""
    wanted = source.strip().lower()
    pool = [t for t in tools if not wanted or wanted in t.source.lower()] or tools
    exact = [t for t in pool if t.name == query.strip()]
    asked = set(_words(query))
    scored: list[tuple[int, str, Tool]] = []
    for tool in pool:
        name, about = set(_words(tool.name.replace("_", " "))), set(_words(tool.description))
        origin = set(_words(tool.source))
        score = sum(
            4 * (w in name) + 2 * (w in origin) + (w in about)
            for w in asked
        )
        if score:
            scored.append((-score, tool.name, tool))
    ranked = exact or [tool for _, _, tool in sorted(scored, key=lambda row: row[:2])]
    if not ranked:
        names = [t.name for t in pool][:60]
        return json.dumps(
            {"tools": [], "hint": "Nothing matched. These exist:", "names": names},
            ensure_ascii=False,
        )
    found: list[dict[str, Any]] = []
    others: list[str] = []
    used = 0
    for tool in ranked[:30]:
        item = {
            "name": tool.name,
            "level": tool.level.value,
            "description": tool.description[:700],
            "parameters": tool.parameters,
        }
        size = len(json.dumps(item, ensure_ascii=False))
        # The best match always comes whole, however long its parameters are.
        if found and (len(found) >= MAX_FOUND or used + size > FOUND_BUDGET):
            others.append(tool.name)
            continue
        found.append(item)
        used += size
    out: dict[str, Any] = {"tools": found, "run_with": RUN_TOOL}
    if others:
        out["also_matching"] = others[:20]
    return json.dumps(out, ensure_ascii=False)
