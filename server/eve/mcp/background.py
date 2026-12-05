# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tools for work nobody watches (v0.0.3 B4): scheduled prompts and tasks handed to Eve.

Nobody is there to approve anything, so only ``readonly`` tools are offered (search and read
the Brain, the web, files in the allowed folders). A call to anything else is refused by the Hub
as in a chat in "Chỉ đọc" mode, and the names of the refused tools are handed back so the job
can tell the owner (bell) that the work needs more than it was allowed.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from eve.mcp.hub import McpHub
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import Message, ProviderRequest, Role, ToolCall

#: Tool rounds one background answer may use.
MAX_ROUNDS = 6


@dataclass
class BackgroundResult:
    """The answer and what the work tried but was not allowed to do."""

    text: str
    used: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


class BackgroundTools:
    """Run a request with Eve's readonly tools on whichever card answers."""

    def __init__(self, hub: McpHub, *, rounds: int = MAX_ROUNDS) -> None:
        self.hub = hub
        self.rounds = rounds

    async def complete(
        self, providers: Any, steps: Any, request: ProviderRequest, ctx: ToolContext
    ) -> BackgroundResult:
        """``providers.complete`` in a loop: run the tool calls, feed the results back."""
        mode = Mode.READONLY
        specs = tuple(self.hub.specs(mode))
        result = BackgroundResult(text="")

        async def run(call: ToolCall) -> tuple[str, str]:
            outcome = await self.hub.call(call, ctx, mode, None)
            (result.refused if outcome.status == "denied" else result.used).append(call.name)
            return outcome.text, outcome.status

        messages = list(request.messages)
        texts: list[str] = []
        for round_no in range(self.rounds + 1):
            attempt = replace(
                request,
                messages=messages,
                tools=specs if round_no < self.rounds else (),
                tool_runner=run,
                max_tool_rounds=self.rounds,
            )
            completion, _ = await providers.complete(attempt, steps)
            if completion.text.strip():
                texts.append(completion.text.strip())
            if not completion.tool_calls:
                break
            messages.append(
                Message(Role.ASSISTANT, completion.text, tool_calls=completion.tool_calls)
            )
            for call in completion.tool_calls:
                text, _ = await run(call)
                messages.append(Message(Role.TOOL, text, tool_call_id=call.id, name=call.name))
        result.text = "\n\n".join(texts)
        return result
