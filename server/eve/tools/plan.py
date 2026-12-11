# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_plan``: the checklist of a long job ("Kế hoạch việc dài" in the "+" menu, v0.4.0; the
sample's ``javis_plan``).

The Model calls it on a job of three or more steps with the whole list, again each time a step
changes. The tool only checks the list and answers "saved": the chat reads the arguments of the
call and draws the "Kế hoạch 2/5" card above the answer. Nothing is stored, no side effects, so
the level is ``readonly`` and it works in every tool mode but ``off``. Customer chatbots never
get it (``NEVER`` in chatbots/runtime.py).
"""

from __future__ import annotations

from typing import Any

from eve.mcp.types import Level, Tool, ToolContext, ToolError

TOOL_NAME = "eve_plan"
MAX_ITEMS = 30
MAX_TEXT = 200
STATUSES = ("pending", "in_progress", "completed")


def parse_plan(args: dict[str, Any]) -> list[dict[str, str]]:
    """The checked list ``[{text, status}]``; :class:`ToolError` says what is wrong."""
    todos = args.get("todos")
    if not isinstance(todos, list) or not todos:
        raise ToolError("todos must be a non-empty list of {content, status}")
    if len(todos) > MAX_ITEMS:
        raise ToolError(f"at most {MAX_ITEMS} steps")
    items: list[dict[str, str]] = []
    for todo in todos:
        if not isinstance(todo, dict):
            raise ToolError("each step is an object {content, status}")
        text = " ".join(str(todo.get("content") or "").split())[:MAX_TEXT]
        status = str(todo.get("status") or "pending")
        if not text:
            raise ToolError("each step needs content")
        if status not in STATUSES:
            raise ToolError(f"status must be one of {', '.join(STATUSES)}")
        items.append({"text": text, "status": status})
    if sum(1 for i in items if i["status"] == "in_progress") > 1:
        raise ToolError("at most one step may be in_progress")
    return items


def plan_of(name: str, args: dict[str, Any]) -> list[dict[str, str]] | None:
    """The list a call of ``eve_plan`` carries, or None (another tool, or a bad list)."""
    if name != TOOL_NAME:
        return None
    try:
        return parse_plan(args)
    except ToolError:
        return None


def tool() -> Tool:
    async def handler(args: dict[str, Any], _: ToolContext) -> str:
        items = parse_plan(args)
        done = sum(1 for i in items if i["status"] == "completed")
        return f"Plan saved: {done}/{len(items)} steps done."

    return Tool(
        name=TOOL_NAME,
        description=(
            "Keep a checklist for a job of 3 or more steps. Send the WHOLE list each time: "
            "todos=[{content, status}] with status pending, in_progress (at most one) or "
            "completed. Update it as steps finish. Skip it for simple questions and short jobs."
        ),
        parameters={
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "maxItems": MAX_ITEMS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string", "maxLength": MAX_TEXT},
                            "status": {"type": "string", "enum": list(STATUSES)},
                        },
                        "required": ["content", "status"],
                    },
                }
            },
            "required": ["todos"],
        },
        level=Level.READONLY,
        source="builtin",
        handler=handler,
    )
