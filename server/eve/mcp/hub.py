# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""MCP Hub (EVE-025): the single gateway every tool call goes through (MCP-01..04).

Order of checks for one call, all in code:

1. the tool exists and is not switched off by the owner;
2. its level (after the owner's override) is allowed in the turn's mode;
3. the secret guard accepts its arguments (MCP-08);
4. a ``full`` tool waits for the owner's confirmation, unless a short grant for this tool in
   this chat is still running (MCP-03). So does an ``egress`` tool (``web_fetch``) once the
   chat has seen untrusted output, or when the chat comes from a messaging channel, where
   forwarded text is untrusted from the start (SR-01: prompt injection must not be able to
   send what the model has read to an attacker's address without the owner seeing it);
5. a service may ask the owner itself before it acts (``OwnerQuestion``, v0.1.3); that question
   goes to the owner whatever the mode, and nobody else's yes counts. The same for a ``public``
   tool once the chat has seen untrusted output;
6. it runs with a timeout; output is scrubbed and large output is shrunk (MCP-06);
7. one audit event is written whatever happened (MCP-04). Arguments are never written to the
   audit log or the application log: they may hold personal data.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from sqlalchemy import select, update

from eve.chat.models import Conversation
from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.mcp.finder import (
    FIND_PARAMETERS,
    FIND_TOOL,
    LAZY_LIMIT,
    RUN_TOOL,
    lazy_specs,
    search,
    unwrap,
)
from eve.mcp.guard import SecretGuard
from eve.mcp.models import ToolSetting
from eve.mcp.results import ResultStore
from eve.mcp.types import (
    TOOL_NAME,
    ConfirmDecision,
    Confirmer,
    ConfirmRequest,
    Level,
    Mode,
    Outcome,
    OwnerQuestion,
    Receipt,
    Tool,
    ToolContext,
    ToolError,
    ToolProvider,
    ToolResult,
    allowed,
)
from eve.providers.base import CancelToken, ToolCall, ToolSpec
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.mcp.hub")

PREVIEW_CHARS = 1500
#: A service's own preview of an action (Google shows recipients and text) and how many times one
#: call may ask the owner.
QUESTION_CHARS = 20_000
#: What strangers will read is shown to the owner in full (the dialog scrolls).
PUBLIC_PREVIEW_CHARS = 100_000
MAX_QUESTIONS = 3
#: Seconds a stopped call may take to tidy up (the word to its server, the log line) before the
#: turn ends without it.
STOP_GRACE = 2.0
#: What the model reads about a call "Dừng" ended. The second one may have done its work.
STOPPED_BEFORE = "Cancelled by the owner."
STOPPED_RUNNING = (
    "The owner stopped this call while it was running. It may already have done its work. Do not "
    "run it again unless the owner asks for it."
)
MAX_TAINTED = 5000  # in-memory cache of conversations known to hold untrusted content


class InvalidToolError(EveError):
    """Bad tool registration or setting."""

    code = "invalid_tool"


def preview_arguments(arguments: dict[str, Any], limit: int = PREVIEW_CHARS) -> str:
    """Arguments as the owner sees them in a confirmation prompt (redacted, shortened). Short
    values come first: a long text must not push the address or the Page out of sight."""
    from eve.core.log import redact

    ordered = dict(sorted(arguments.items(), key=lambda item: len(str(item[1]))))
    return _shorten(json.dumps(redact(ordered), ensure_ascii=False, indent=2, default=str), limit)


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit]}\n… (+{len(text) - limit})"


class McpHub:
    """Registry of tools plus the call pipeline."""

    def __init__(
        self,
        db: Database,
        audit: AuditLog,
        guard: SecretGuard,
        results: ResultStore,
        *,
        timeout: float,
        confirm_timeout: float,
        grant_max_minutes: int,
    ) -> None:
        self._db = db
        self._audit = audit
        self.guard = guard
        self.results = results
        self.timeout = timeout
        self.confirm_timeout = confirm_timeout
        self.grant_max_minutes = grant_max_minutes
        self._builtin: dict[str, Tool] = {}
        self._providers: list[ToolProvider] = []
        self._grants: dict[tuple[str, str], float] = {}
        self._tainted: dict[str, None] = {}  # cache of tainted conversation ids (LRU order)
        #: Stopped calls that did not end within ``STOP_GRACE`` (a thread cannot be ended).
        self._stopped: set[asyncio.Task[Outcome]] = set()
        self.register(results.tool())

    # -- registration ------------------------------------------------------------------------

    def register(self, tool: Tool) -> None:
        """Add a built-in tool (also used by other modules, e.g. jobs)."""
        if not TOOL_NAME.fullmatch(tool.name) or tool.name in (FIND_TOOL, RUN_TOOL):
            raise InvalidToolError(f"invalid tool name {tool.name!r}")
        self._builtin[tool.name] = tool

    def add_provider(self, provider: ToolProvider) -> None:
        """Add a dynamic source of tools (plugins, external MCP servers)."""
        self._providers.append(provider)

    def _settings(self) -> dict[str, ToolSetting]:
        with self._db.session() as session:
            return {s.name: s for s in session.scalars(select(ToolSetting))}

    def _raw_tools(self) -> dict[str, Tool]:
        tools = dict(self._builtin)
        for provider in self._providers:
            try:
                provided = provider.tools()
            except Exception:  # a broken provider must not break chat (PLG-02)
                logger.exception("tool provider failed")
                continue
            for tool in provided:
                if tool.name in (FIND_TOOL, RUN_TOOL):  # the Hub's own names
                    continue
                if TOOL_NAME.fullmatch(tool.name) and tool.name not in tools:
                    tools[tool.name] = tool
        return tools

    def catalog(self) -> list[tuple[Tool, Tool, bool]]:
        """(original, effective, enabled) for every known tool, sorted by name."""
        settings = self._settings()
        rows = []
        for name, tool in sorted(self._raw_tools().items()):
            setting = settings.get(name)
            effective = tool
            if setting is not None and setting.level:
                effective = replace(tool, level=Level(setting.level))
            rows.append((tool, effective, setting.enabled if setting else True))
        return rows

    def tools(self, mode: Mode) -> list[Tool]:
        """Enabled tools allowed in ``mode`` (what the model is offered)."""
        return [eff for _, eff, on in self.catalog() if on and allowed(eff.level, mode)]

    def specs(
        self, mode: Mode, *, leave_out: Callable[[Tool], bool] | None = None
    ) -> list[ToolSpec]:
        """Tool definitions for :class:`~eve.providers.base.ProviderRequest`, without those
        ``leave_out`` names.

        Past ``LAZY_LIMIT`` the ``lazy`` ones are replaced by a search tool and a run tool."""
        tools = [t for t in self.tools(mode) if leave_out is None or not leave_out(t)]
        lazy = [t for t in tools if t.lazy]
        listed = tools if len(lazy) <= LAZY_LIMIT else [t for t in tools if not t.lazy]
        specs = [ToolSpec(t.name, t.description, t.parameters) for t in listed]
        return specs if len(lazy) <= LAZY_LIMIT else [*specs, *lazy_specs(lazy)]

    def _finder(self) -> Tool:
        """The search tool. Not in the catalog: there is nothing in it for the owner to set."""

        async def find(args: dict[str, Any], _: ToolContext) -> str:
            lazy = [t for t in await asyncio.to_thread(self.tools, Mode.FULL) if t.lazy]
            return search(lazy, str(args.get("query") or ""), str(args.get("source") or ""))

        return Tool(
            name=FIND_TOOL,
            description="Search the tools of the owner's connected services.",
            parameters=FIND_PARAMETERS,
            level=Level.READONLY,
            source="builtin",
            handler=find,
        )

    def find(self, name: str) -> Tool | None:
        """The effective tool, or None when unknown or switched off."""
        if name == FIND_TOOL:
            return self._finder()
        for _, eff, on in self.catalog():
            if eff.name == name:
                return eff if on else None
        return None

    def configure(
        self,
        name: str,
        *,
        level: Level | str | None = "",
        enabled: bool | None = None,
        actor: str | None = None,
    ) -> None:
        """Owner override. ``level=None`` clears the override; ``""`` leaves it unchanged."""
        if name not in self._raw_tools():
            raise NotFoundError(f"tool {name!r} not found")
        with self._db.session() as session:
            setting = session.get(ToolSetting, name)
            if setting is None:
                setting = ToolSetting(name=name, enabled=True)
                session.add(setting)
            if level != "":
                setting.level = Level(level).value if level else None
            if enabled is not None:
                setting.enabled = enabled
            setting.updated_at = utcnow()
            details = {"level": setting.level, "enabled": setting.enabled}
        self._audit.record("tool.configure", "success", actor=actor, target=name, details=details)

    # -- grants ------------------------------------------------------------------------------

    def _granted(self, ctx: ToolContext, tool: str) -> bool:
        if not ctx.conversation_id:
            return False
        until = self._grants.get((ctx.conversation_id, tool))
        if until is None:
            return False
        if until < time.monotonic():
            del self._grants[(ctx.conversation_id, tool)]
            return False
        return True

    def grant(self, ctx: ToolContext, tool: str, minutes: int) -> None:
        """Allow ``tool`` in this chat without asking for ``minutes`` (capped by settings)."""
        minutes = min(minutes, self.grant_max_minutes)
        if minutes > 0 and ctx.conversation_id:
            self._grants[(ctx.conversation_id, tool)] = time.monotonic() + minutes * 60

    def revoke_tool_grants(self, prefix: str) -> None:
        """Drop every chat's grants for tools whose name starts with ``prefix`` (a source)."""
        for key in [k for k in self._grants if k[1].startswith(prefix)]:
            del self._grants[key]

    # -- untrusted content (SR-01) ------------------------------------------------------------

    def tainted(self, ctx: ToolContext) -> bool:
        """Whether this chat may hold instructions planted by a third party.

        True for messaging channels (forwarded text is untrusted from the start) and for any
        chat that has run a tool with untrusted output. Stored on the conversation row so it
        survives restarts and follows the chat from a channel into the web app.
        """
        if (ctx.actor or "").startswith("channel:"):
            self._taint(ctx)
            return True
        if ctx.untrusted:
            return True
        if not ctx.conversation_id:
            return False
        if ctx.conversation_id in self._tainted:
            return True
        with self._db.session() as session:
            flag = session.scalar(
                select(Conversation.untrusted).where(Conversation.id == ctx.conversation_id)
            )
        if flag:
            self._remember(ctx.conversation_id)
        return bool(flag)

    def _remember(self, conversation_id: str) -> None:
        self._tainted.pop(conversation_id, None)
        self._tainted[conversation_id] = None
        while len(self._tainted) > MAX_TAINTED:
            del self._tainted[next(iter(self._tainted))]

    def mark_untrusted(self, ctx: ToolContext) -> None:
        """Mark the chat as holding third-party text (a pinned document, a workflow step)."""
        self._taint(ctx)

    def _taint(self, ctx: ToolContext) -> None:
        if not ctx.conversation_id or ctx.conversation_id in self._tainted:
            return
        self._remember(ctx.conversation_id)
        with self._db.session() as session:
            session.execute(
                update(Conversation)
                .where(Conversation.id == ctx.conversation_id)
                .values(untrusted=True)
            )

    # -- calls -------------------------------------------------------------------------------

    def _audit_call(
        self, ctx: ToolContext, tool: Tool | None, name: str, outcome: Outcome, unasked: bool
    ) -> None:
        details: dict[str, Any] = {
            "conversation": ctx.conversation_id,
            "level": tool.level.value if tool else None,
            "source": tool.source if tool else None,
            "duration_ms": outcome.duration_ms,
        }
        if unasked:
            details["approved"] = "full_mode"  # the owner chose not to be asked
        if outcome.status != "ok":
            details["reason"] = outcome.text[:200]
        self._audit.record(
            "tool.call",
            {"ok": "success", "error": "failure"}.get(outcome.status, outcome.status),
            actor=ctx.actor,
            target=name,
            details=details,
        )

    async def call(
        self,
        call: ToolCall,
        ctx: ToolContext,
        mode: Mode,
        confirm: Confirmer | None = None,
        stop: CancelToken | None = None,
    ) -> Outcome:
        """Run one tool call through every check. Never raises for tool problems. ``stop``:
        "Dừng" of the turn ends the call at once, also while the tool runs (RQA2-03)."""
        call = unwrap(call)
        began = asyncio.Event()
        if stop is None:
            return await self._call(call, ctx, mode, confirm, began)
        task = asyncio.create_task(self._call(call, ctx, mode, confirm, began))
        stopping = asyncio.create_task(stop.wait())
        try:
            await asyncio.wait({task, stopping}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stopping.cancel()
            if not task.done():
                task.cancel()
                self._stopped.add(task)
                task.add_done_callback(self._let_go)
                await asyncio.wait({task}, timeout=STOP_GRACE)
        if task.done() and not task.cancelled():
            return task.result()
        if began.is_set():  # its audit event is written where it ran
            return Outcome(tool=call.name, status="stopped", text=STOPPED_RUNNING)
        outcome = Outcome(tool=call.name, status="cancelled", text=STOPPED_BEFORE)
        self._audit_call(ctx, None, call.name, outcome, False)
        return outcome

    def _let_go(self, task: asyncio.Task[Outcome]) -> None:
        self._stopped.discard(task)
        if not task.cancelled() and (exc := task.exception()) is not None:
            logger.warning("a stopped tool call failed", exc_info=exc)

    async def _call(
        self,
        call: ToolCall,
        ctx: ToolContext,
        mode: Mode,
        confirm: Confirmer | None,
        began: asyncio.Event,
    ) -> Outcome:
        """:meth:`call` itself. ``began`` is set when the tool starts."""
        start = time.monotonic()
        tool = await asyncio.to_thread(self.find, call.name)
        unasked = False

        def finish(
            status: str, text: str, ref: str | None = None, receipt: Receipt | None = None
        ) -> Outcome:
            outcome = Outcome(
                tool=call.name,
                status=status,
                text=text,
                level=tool.level if tool else None,
                ref=ref,
                duration_ms=int((time.monotonic() - start) * 1000),
                receipt=receipt,
            )
            self._audit_call(ctx, tool, call.name, outcome, unasked)
            logger.info(
                "tool call",
                extra={"tool": call.name, "status": status, "duration_ms": outcome.duration_ms},
            )
            return outcome

        if tool is None:
            return finish("denied", f"Tool {call.name!r} does not exist or is switched off.")
        if not allowed(tool.level, mode):
            return finish(
                "denied",
                f"Tool {call.name!r} needs permission '{tool.level.value}', but this chat runs "
                f"in '{mode.value}' mode.",
            )
        reason = self.guard.check_arguments(call.arguments, tool.path_args)
        if reason:
            return finish("denied", f"Blocked by the secret guard: {reason}.")
        tainted = await asyncio.to_thread(self.tainted, ctx)
        guarded_egress = tool.egress and tainted
        # A guarded egress call is asked every time and never granted for minutes: the
        # owner approves one address, not the tool (SR-01 re-test, bypass 2). The same for a
        # tool whose result acts later (a skill, a reminder) once the chat is tainted.
        # A public action is the owner's alone from then on, whatever the mode (v0.1.3, C03).
        owner_only = tool.public and tainted
        guarded = guarded_egress or owner_only or (tool.guard_tainted and tainted)
        ask_each = guarded or tool.confirm_each
        if ask_each or (tool.level is Level.FULL and not self._granted(ctx, tool.name)):
            decision = await self._ask(
                tool, call, confirm, untrusted=guarded, owner_only=owner_only
            )
            if not decision.approved:
                if guarded and (confirm is None or (owner_only and not decision.by_owner)):
                    return finish(
                        "denied",
                        f"Tool {call.name!r} needs the owner's confirmation in the Eve web app "
                        "because this chat holds untrusted content.",
                    )
                return finish("denied", "The owner did not approve this action.")
            unasked = decision.unasked
            if not ask_each:
                self.grant(ctx, tool.name, decision.minutes)
        # Write tools mark what they save from a tainted chat (security review 2A, H2).
        run_ctx = dataclasses.replace(ctx, untrusted=True) if tainted and not ctx.untrusted else ctx
        limit = tool.timeout or self.timeout
        questions = 0
        began.set()
        try:
            raw: ToolResult = await asyncio.wait_for(tool.handler(call.arguments, run_ctx), limit)
            while isinstance(raw, OwnerQuestion):
                # The time the owner takes to read is not the tool's time.
                questions += 1
                if questions > MAX_QUESTIONS:
                    return finish("denied", f"{raw.service} kept asking; nothing was done.")
                decision = await self._ask_for(tool, raw, confirm)
                if not decision.approved:
                    return finish(
                        "denied",
                        f"{raw.service} asks the owner to approve this action and the owner did "
                        "not approve it, or nobody was there to answer. Nothing was done. Do not "
                        "try again or look for another way: tell the owner what is waiting.",
                    )
                unasked = False
                raw = await asyncio.wait_for(raw.resume(), limit)
        except asyncio.CancelledError:
            finish("stopped", STOPPED_RUNNING)
            raise
        except TimeoutError:
            return finish("timeout", f"Tool {call.name!r} took longer than {limit:.0f} s.")
        except ToolError as exc:
            return finish("error", f"Tool error: {exc.message}")
        except Exception:
            logger.exception("tool crashed", extra={"tool": call.name})
            return finish("error", f"Tool {call.name!r} failed unexpectedly.")
        finally:
            # Error text from a third party reaches the model too (bypass 1).
            if tool.untrusted_output:
                await asyncio.to_thread(self._taint, ctx)
        receipt = raw if isinstance(raw, Receipt) else None
        if receipt is not None and receipt.untrusted:
            await asyncio.to_thread(self._taint, ctx)
        body = receipt.text if receipt is not None else raw
        text = self.guard.scrub(body if isinstance(body, str) else str(body))
        text, ref = await asyncio.to_thread(
            self.results.shrink, text, tool=tool.name, conversation_id=ctx.conversation_id
        )
        if receipt is not None and not (receipt.label or receipt.undo or receipt.images):
            receipt = None
        return finish("ok", text, ref, receipt)

    async def _answer(self, request: ConfirmRequest, confirm: Confirmer | None) -> ConfirmDecision:
        """The answer to ``request``; no answer is a no. For an ``owner_only`` request only a
        person's yes counts (fail closed: a confirmer that agrees by itself is refused here)."""
        if confirm is None:
            return ConfirmDecision(approved=False)
        try:
            decision = await asyncio.wait_for(confirm(request), self.confirm_timeout)
        except TimeoutError:
            return ConfirmDecision(approved=False)
        if request.owner_only and decision.approved and not decision.by_owner:
            return ConfirmDecision(approved=False)
        return decision

    async def _ask_for(
        self, tool: Tool, question: OwnerQuestion, confirm: Confirmer | None
    ) -> ConfirmDecision:
        """Put a service's own question (``OwnerQuestion``) to the owner, never to the model."""
        return await self._answer(
            ConfirmRequest(
                id=uuid.uuid4().hex,
                tool=tool.name,
                description=f"{question.service} asks before doing this.",
                level=tool.level,
                source=tool.source,
                arguments=_shorten(question.preview, QUESTION_CHARS),
                max_grant_minutes=0,
                owner_only=True,
                service=question.service,
            ),
            confirm,
        )

    async def _ask(
        self,
        tool: Tool,
        call: ToolCall,
        confirm: Confirmer | None,
        *,
        untrusted: bool = False,
        owner_only: bool = False,
    ) -> ConfirmDecision:
        description = tool.description[:500]
        if untrusted:
            description = (
                "This chat has read web or external content that may contain hidden "
                "instructions. Check that the arguments below are what you expect before "
                "allowing. " + description
            )[:700]
        request = ConfirmRequest(
            id=uuid.uuid4().hex,
            tool=tool.name,
            description=description,
            level=tool.level,
            source=tool.source,
            arguments=preview_arguments(
                call.arguments, PUBLIC_PREVIEW_CHARS if tool.public else PREVIEW_CHARS
            ),
            max_grant_minutes=0 if untrusted or tool.confirm_each else self.grant_max_minutes,
            untrusted=untrusted,
            owner_only=owner_only,
        )
        return await self._answer(request, confirm)
