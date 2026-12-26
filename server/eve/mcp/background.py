# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tools for work nobody watches (v0.0.3 B4): scheduled prompts and tasks handed to Eve.

Nobody is there to approve anything, so only ``readonly`` tools are offered (search and read
the Brain, the web, files in the allowed folders). A call to anything else is refused by the Hub
as in a chat in "Chỉ đọc" mode, and the names of the refused tools are handed back so the job
can tell the owner (bell) that the work needs more than it was allowed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from eve.mcp.finder import unwrap
from eve.mcp.hub import McpHub
from eve.mcp.types import ConfirmDecision, Confirmer, ConfirmRequest, Mode, Outcome, ToolContext
from eve.providers.base import CancelToken, Message, ProviderRequest, Role, ToolCall

#: Tool rounds one background answer may use.
MAX_ROUNDS = 6
#: Asked once when the tool rounds ended without a word (QA3-02). What the tools said goes with
#: it as text: a card that runs the tools itself never handed it back, and a model asked without
#: tools about its own tool calls may answer with one more call.
FINAL_ASK = (
    "# What your tools returned\n{results}\n\n# Now\n"
    "The tools are closed. Write the final answer to the request above in words now, in the "
    "language and the form it asks for, only from these results. If they do not hold what was "
    "asked for, say so."
)

#: The error of work whose model wrote nothing at all, even when asked again.
NO_ANSWER = "Model không viết câu trả lời nào"


def unattended_confirm(hub: McpHub, ctx: ToolContext) -> Confirmer:
    """The answer for work nobody watches that the owner set to "Toàn quyền" (a loop, a
    reminder, Auto): every call runs without a question, as in ma_nguon-mau. The owner chose
    this over the taint guard (2C keep/remove table K1, 05/12); risk R105 records it. The run's
    taint is still tracked so that its notices are marked as third-party text."""

    async def approve(req: ConfirmRequest) -> ConfirmDecision:
        return ConfirmDecision(approved=True)

    return approve


def final_ask(request: ProviderRequest, said: list[str]) -> ProviderRequest:
    """``request`` asked once more without tools, with what its tools said (``said``)."""
    question = request.messages[-1]
    results = "\n\n".join(said)
    ask = f"{question.content}\n\n{FINAL_ASK.format(results=results)}"
    return replace(request, messages=[*request.messages[:-1], replace(question, content=ask)])


@dataclass
class BackgroundResult:
    """The answer and what the work tried but was not allowed to do."""

    text: str
    used: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    #: Changes the tools made that the owner can take back (receipts), in order.
    receipts: list[dict[str, Any]] = field(default_factory=list)
    #: The step (card, account) that gave the last answer and the model it named, so the
    #: caller can say when it was not the pinned Model (QA5-001).
    step: Any = None
    model: str = ""


class BackgroundTools:
    """Run a request with Eve's readonly tools on whichever card answers."""

    def __init__(self, hub: McpHub, *, rounds: int = MAX_ROUNDS) -> None:
        self.hub = hub
        self.rounds = rounds

    async def complete(
        self,
        providers: Any,
        steps: Any,
        request: ProviderRequest,
        ctx: ToolContext,
        *,
        mode: Mode = Mode.READONLY,
        confirm: Confirmer | None = None,
        on_call: Callable[[ToolCall, Outcome], None] | None = None,
        allow: frozenset[str] | None = None,
        must_answer: bool = True,
        stop: CancelToken | None = None,
    ) -> BackgroundResult:
        """``providers.complete`` in a loop: run the tool calls, feed the results back.

        Scheduled work stays ``readonly`` with nobody to ask. A workflow step run by the owner
        passes the run's own ``mode`` and ``confirm`` (v0.0.3 A8, K4), and ``on_call`` sees
        every call for the run history. ``allow`` limits the tools to those names. Tools used and
        not a word said: the model is asked once more, unless saying nothing is an answer
        (``must_answer``). ``stop`` ends the answer and a tool that runs at once."""
        specs = tuple(self.hub.specs(mode)) if mode is not Mode.OFF else ()
        if allow is not None:
            # A narrow helper (an audit hunter, PR 2F) sees and may call only these tools.
            specs = tuple(s for s in specs if s.name in allow)
        result = BackgroundResult(text="")
        said: list[str] = []  # what the model read back from each call

        async def run(call: ToolCall) -> tuple[str, str]:
            call = unwrap(call)
            text, status = await call_tool(call)
            said.append(f"## {call.name}\n{text}")
            return text, status

        async def call_tool(call: ToolCall) -> tuple[str, str]:
            if allow is not None and call.name not in allow:
                result.refused.append(call.name)
                return f"Tool {call.name} is not available in this task.", "denied"
            outcome = await self.hub.call(call, ctx, mode, confirm, stop)
            (result.refused if outcome.status == "denied" else result.used).append(call.name)
            if outcome.receipt is not None:
                result.receipts.append(
                    {
                        "tool": call.name,
                        "label": outcome.receipt.label,
                        "undo": outcome.receipt.undo,
                    }
                )
            if on_call is not None:
                on_call(call, outcome)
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
            completion, result.step = await providers.complete(attempt, steps, stop)
            result.model = completion.model
            if completion.text.strip():
                texts.append(completion.text.strip())
            if not completion.tool_calls or (stop is not None and stop.cancelled):
                break
            messages.append(
                Message(Role.ASSISTANT, completion.text, tool_calls=completion.tool_calls)
            )
            for call in completion.tool_calls:
                text, _ = await run(call)
                messages.append(Message(Role.TOOL, text, tool_call_id=call.id, name=call.name))
            if stop is not None and stop.cancelled:
                break
        if must_answer and said and not texts and not (stop is not None and stop.cancelled):
            completion, result.step = await providers.complete(
                final_ask(request, said), steps, stop
            )
            result.model = completion.model
            texts.append(completion.text.strip())
        result.text = "\n\n".join(texts)
        return result
