# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_help`` ("Hướng dẫn sử dụng Eve") and the lookup done before each turn (v0.1.0)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from eve.chatbots.docs import words
from eve.help.docs import (
    BUDGET,
    CUSTOMER_SKIP,
    TOOL_LINE,
    TOP_K,
    HelpDocs,
    Passage,
    asks_abilities,
    customer_block,
    guide_block,
    passage_text,
)
from eve.mcp.types import Level, Tool, ToolContext

TOOL_NAME = "eve_help"
#: A short follow-up ("còn Zalo thì sao?") is searched together with the question before it.
SHORT = 3
NO_GUIDE = "The user guide is not installed in this build, so there is nothing to search."
NOT_FOUND = (
    "Nothing in the user guide matches. Say that the guide has no information on this; do not "
    "guess."
)


@dataclass
class HelpUsed:
    """What the guide added to a turn: the text for the prompt and what it came from (titles
    and headings only, shown under the answer and in the side panel)."""

    text: str
    items: list[dict[str, Any]] = field(default_factory=list)


def items_of(passages: list[Passage]) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for p in passages:
        seen.setdefault(p.file, {"file": p.file, "title": p.title, "headings": []})
        if p.heading not in seen[p.file]["headings"]:
            seen[p.file]["headings"].append(p.heading)
    return list(seen.values())


def before_turn(
    docs: HelpDocs,
    question: str,
    recent: tuple[str, ...] = (),
    *,
    tools: bool = False,
    customer: bool = False,
) -> HelpUsed | None:
    """The guide block for a question about Eve, or None when nothing matches (the turn then
    goes on as before). A very short question is read with the one before it."""
    asked = question
    if len(words(question)) < SHORT and recent and not asks_abilities(question):
        asked = f"{recent[0]} {question}"
    found = docs.search(
        asked, k=TOP_K, budget=BUDGET, strict=True, skip=CUSTOMER_SKIP if customer else frozenset()
    )
    if not found:
        return None
    if customer:
        return HelpUsed(customer_block(found), items_of(found))
    text = guide_block(found, docs.rules()) + (TOOL_LINE if tools else "")
    return HelpUsed(text, items_of(found))


def tool(docs: HelpDocs) -> Tool:
    def run(args: dict[str, Any]) -> str:
        if not docs.available():
            return NO_GUIDE
        op = str(args.get("op") or "search")
        if op == "read":
            got = docs.read(str(args.get("id") or args.get("file") or ""))
            if got is None:
                return "No such guide file. Use op=search, or op=list for the files."
            return f"[{got[0]}]\n{got[1]}"
        if op == "list":
            return "\n".join(f"{name} · {title}" for name, title in docs.files())
        found = docs.search(str(args.get("query") or ""), k=TOP_K)
        if not found:
            return NOT_FOUND
        return "\n\n---\n\n".join(passage_text(p) for p in found)

    async def handler(args: dict[str, Any], _: ToolContext) -> str:
        return await asyncio.to_thread(run, args)

    return Tool(
        name=TOOL_NAME,
        description=(
            "Hướng dẫn sử dụng Eve: Eve's official user guide (install, update, settings, "
            "features, choosing options). "
            "Use it first for any question about Eve itself and answer only from what it "
            "returns; if it has nothing, say the guide has no information. op=search with query: "
            "up to 4 best passages, each with an id. op=read with id (a file such as "
            "03-cai-dat, or a passage id): that file. op=list: the files. Read-only."
        ),
        parameters={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["search", "read", "list"]},
                "query": {"type": "string", "maxLength": 300},
                "id": {"type": "string", "maxLength": 80},
            },
        },
        level=Level.READONLY,
        source="builtin",
        handler=handler,
    )
