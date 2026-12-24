# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Claude Code provider (EVE-018) through ``claude-agent-sdk``.

Security defaults: every built-in tool (Bash, Read, Write, Edit, web...) stays off, no settings
or CLAUDE.md files are loaded from disk, and the working folder is an empty sandbox under
``data/``. Since v0.0.3 (B2) Eve's own tools reach Claude Code through an in-process MCP server
("eve"): each call goes through the same MCP Hub as every other card (levels, secret guard,
the owner's confirmation for ``full`` tools, audit), and only those tools are allowed.

Credentials: a token from ``claude setup-token`` (one per account on the Models page). It is
passed only in the child process environment, never on disk. Since EVE-100 Claude Code no
longer borrows the Anthropic API key: that is its own card, as in ma_nguon-mau.

Since M12 D2-17 an account can also hold a full claude.ai session (a folder the CLI keeps, see
:mod:`eve.providers.claude_login`). A run then uses the session first; when Claude refuses it
(signed out, expired) before any text came, the same question runs again on the token, and the
session is skipped until the CLI writes it again (a new sign-in), as in ma_nguon-mau.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from pathlib import Path
from typing import Any

from eve.providers import claude_signin
from eve.providers.base import (
    Done,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolDoneEvent,
    ToolRunner,
    ToolSpec,
    Usage,
    UsageEvent,
)
from eve.providers.effort import claude_effort
from eve.providers.failover import kind_from_text, retry_after_from

QueryFn = Callable[..., AsyncIterator[Any]]

#: The variable Claude Code reads a long-lived token from (a name, not a secret).
_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"  # noqa: S105  # nosec B105

#: Sessions Claude refused, by folder: the stamp of the session file then. A new sign-in or a
#: refresh writes the file again, which lifts the mark.
_LOST: dict[str, tuple[int, int] | None] = {}
_LOST_LOCK = threading.Lock()


def _stamp(folder: Path) -> tuple[int, int] | None:
    try:
        info = (folder / ".credentials.json").stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


def session_lost(folder: Path) -> bool:
    """Whether Claude refused this session and it was not written again since."""
    with _LOST_LOCK:
        if str(folder) not in _LOST:
            return False
        if _LOST[str(folder)] != _stamp(folder):
            del _LOST[str(folder)]
            return False
        return True


def mark_session_lost(folder: Path) -> None:
    with _LOST_LOCK:
        _LOST[str(folder)] = _stamp(folder)


#: Name of the in-process MCP server that carries Eve's tools; Claude sees ``mcp__eve__<tool>``.
MCP_SERVER = "eve"


def bridge_tools(
    specs: list[ToolSpec] | tuple[ToolSpec, ...],
    runner: ToolRunner,
    emit: Callable[[ProviderEvent], None],
    tool_cls: Any,
) -> list[Any]:
    """One SDK MCP tool per Eve tool. A call is shown, run through ``runner`` (the MCP Hub)
    and its result handed back to Claude; nothing runs outside Eve's pipeline."""

    def make(spec: ToolSpec) -> Any:
        async def handler(args: dict[str, Any]) -> dict[str, Any]:
            call = ToolCall(id=f"cc_{uuid.uuid4().hex[:12]}", name=spec.name, arguments=args or {})
            emit(ToolCallEvent(call))
            try:
                text, status = await runner(call)
            except Exception:  # the hub never raises for tool problems; be safe anyway
                text, status = f"Tool {spec.name!r} failed unexpectedly.", "error"
            emit(ToolDoneEvent(call, status, text))
            return {"content": [{"type": "text", "text": text}], "is_error": status != "ok"}

        return tool_cls(
            name=spec.name,
            description=spec.description,
            input_schema=spec.parameters or {"type": "object", "properties": {}},
            handler=handler,
        )

    return [make(spec) for spec in specs]


#: ``AssistantMessage.error`` values of the agent SDK and the kind each one is.
_SDK_ERRORS = {
    "rate_limit": "limit",
    "billing_error": "limit",
    "authentication_failed": "auth",
    "server_error": "down",
}
_REASONS = {
    "limit": "the Claude plan has reached its usage limit; try again later",
    "auth": "the Claude Code sign-in was refused or has expired",
    "down": "Claude Code did not answer",
}


def _failure(text: str, kind: str | None = None) -> ProviderError:
    kind = kind or kind_from_text(text)
    return ProviderError(
        _REASONS.get(kind, "Claude Code returned an error"),
        provider="claude_code",
        kind=kind,
        retry_after=retry_after_from(text),
    )


def render_transcript(request: ProviderRequest) -> str:
    """Claude Code takes one prompt, so earlier turns are rendered as a quoted transcript."""
    if not request.messages:
        return ""
    *history, last = request.messages
    if not history:
        return last.content
    lines = ["<conversation_history>"]
    for message in history:
        who = {Role.USER: "User", Role.ASSISTANT: "Assistant", Role.TOOL: "Tool"}[message.role]
        lines.append(f"{who}: {message.content}")
    lines.append("</conversation_history>")
    lines.append("")
    lines.append(last.content)
    return "\n".join(lines)


def _prompt(request: ProviderRequest) -> str | AsyncIterator[dict[str, Any]]:
    """The prompt: plain text, or one streamed user message when the question carries
    pictures (5D; Claude Code reads image blocks of a streamed message)."""
    text = render_transcript(request)
    last = request.messages[-1] if request.messages else None
    if last is None or last.role is not Role.USER or not last.images:
        return text
    content: list[dict[str, Any]] = [
        {"type": "image", "source": {"type": "base64", "media_type": i.mime, "data": i.data}}
        for i in last.images
    ]
    content.append({"type": "text", "text": text})

    async def one() -> AsyncIterator[dict[str, Any]]:
        yield {
            "type": "user",
            "message": {"role": "user", "content": content},
            "parent_tool_use_id": None,
            "session_id": "default",
        }

    return one()


class ClaudeCodeProvider(Provider):
    """Claude via the Claude Code runtime."""

    id = "claude_code"
    label = "Claude Code"
    supports_tools = True  # Eve's tools only, through the in-process MCP server (v0.0.3 B2)
    supports_images = True
    runs_tools = True
    supports_effort = True

    def __init__(
        self,
        *,
        credential_env: dict[str, str],
        default_model: str,
        context_window: int,
        timeout: float,
        workspace: Path,
        session_dir: Path | None = None,
        query_fn: QueryFn | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self._env = credential_env
        self._workspace = workspace
        self._session = session_dir
        self._query = query_fn

    @staticmethod
    def _session_env(folder: Path) -> dict[str, str]:
        """The session's own folder, and no token: the CLI reads a token before its own
        sign-in, so the variable is passed empty instead."""
        return {_TOKEN_ENV: "", "CLAUDE_CONFIG_DIR": str(folder)}

    def _attempts(self) -> list[tuple[dict[str, str], Path | None]]:
        """The ways this account runs, in order: (environment, session folder)."""
        token = {k: v for k, v in self._env.items() if v}
        ways: list[tuple[dict[str, str], Path | None]] = []
        if self._session is not None and not session_lost(self._session):
            ways.append((self._session_env(self._session), self._session))
        if token:
            ways.append(
                # Keep Claude Code's own state inside the sandbox (the image root is read-only).
                ({**token, "CLAUDE_CONFIG_DIR": str(self._workspace / ".claude")}, None)
            )
        if not ways and self._session is not None:
            # The session was refused before and there is no token: try it once more.
            ways.append((self._session_env(self._session), self._session))
        return ways

    def _load(self) -> tuple[QueryFn, Any]:
        try:
            from claude_agent_sdk import ClaudeAgentOptions, query
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise ProviderError(
                "claude-agent-sdk is not installed (pip install ./server, then rebuild eve-server)"
            ) from exc
        return (self._query or query), ClaudeAgentOptions

    @staticmethod
    def _mcp_parts() -> tuple[Any, Any]:
        from claude_agent_sdk import SdkMcpTool, create_sdk_mcp_server

        return SdkMcpTool, create_sdk_mcp_server

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        ways = self._attempts()
        if not ways:
            raise ProviderError("Claude Code has no sign-in", provider="claude_code", kind="auth")
        for index, (env, session) in enumerate(ways):
            last = index == len(ways) - 1
            sent = False
            try:
                async for event in self._run(request, env):
                    sent = True
                    yield event
                return
            except ProviderError as exc:
                if session is not None and exc.kind == "auth":
                    mark_session_lost(session)
                if sent or last or exc.kind != "auth":
                    raise

    async def _run(
        self, request: ProviderRequest, env: dict[str, str]
    ) -> AsyncGenerator[ProviderEvent, None]:
        query, options_cls = self._load()
        self._workspace.mkdir(parents=True, exist_ok=True)
        extra: dict[str, Any] = {}
        effort = claude_effort(request.model, request.effort)
        if effort:
            extra["effort"] = effort  # passed to the CLI as --effort
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        allowed: list[str] = []
        if request.tools and request.tool_runner is not None:
            tool_cls, make_server = self._mcp_parts()
            sdk_tools = bridge_tools(
                list(request.tools),
                request.tool_runner,
                lambda event: queue.put_nowait(("event", event)),
                tool_cls,
            )
            extra["mcp_servers"] = {MCP_SERVER: make_server(MCP_SERVER, tools=sdk_tools)}
            allowed = [f"mcp__{MCP_SERVER}__{t.name}" for t in request.tools]
        # Only Eve's own MCP server: never MCP servers from a user config on the machine
        # (security review 2A, L3). Older SDKs without the option load none anyway
        # (setting_sources=[]).
        if "strict_mcp_config" in getattr(options_cls, "__dataclass_fields__", {}):
            extra["strict_mcp_config"] = True
        if claude_signin.own_cli is not None:
            program = claude_signin.own_cli()
            if program is None:
                raise ProviderError(
                    "Claude Code has not been downloaded yet: open Models AI",
                    provider="claude_code",
                    kind="down",
                )
            extra["cli_path"] = program
        options = options_cls(
            model=request.model,
            system_prompt=request.system or "",
            tools=[],  # Claude Code's own tools (Bash, files, web) stay off
            allowed_tools=allowed,
            setting_sources=[],
            max_turns=(request.max_tool_rounds + 1) if allowed else 1,
            include_partial_messages=True,
            cwd=str(self._workspace),
            env=env,
            **extra,
        )
        streamed = False
        fallback: list[str] = []
        usage: Usage | None = None
        stop = "end_turn"
        messages = query(prompt=_prompt(request), options=options)

        async def pump() -> None:
            # SDK messages and tool events share one queue: a tool runs while the SDK waits
            # for its result, so its events cannot come from the loop that reads messages.
            try:
                async for item in messages:
                    await queue.put(("message", item))
            except BaseException as exc:
                await queue.put(("error", exc))
            else:
                await queue.put(("end", None))

        reader = asyncio.ensure_future(pump())
        try:
            while True:
                tag, message = await queue.get()
                if tag == "end":
                    break
                if tag == "error":
                    if isinstance(message, ProviderError):
                        raise message
                    # The CLI says why it stopped in words: a limit or a lost sign-in lets the
                    # next account or card take over (EVE-100).
                    raise _failure(str(message)) from message
                if tag == "event":
                    yield message
                    continue
                async for out in self._handle(message, fallback):
                    if isinstance(out, TextDelta):
                        streamed = True
                    yield out
                kind = type(message).__name__
                if kind == "ResultMessage":
                    raw = getattr(message, "usage", None) or {}
                    usage = Usage(
                        input_tokens=int(raw.get("input_tokens") or 0)
                        + int(raw.get("cache_read_input_tokens") or 0)
                        + int(raw.get("cache_creation_input_tokens") or 0),
                        output_tokens=int(raw.get("output_tokens") or 0),
                    )
                    stop = str(getattr(message, "stop_reason", None) or "end_turn")
        finally:
            if not reader.done():
                reader.cancel()
            with contextlib.suppress(BaseException):
                await reader
        if not streamed and fallback:
            yield TextDelta("".join(fallback))
        if usage:
            yield UsageEvent(usage)
        yield Done(stop_reason=stop, usage=usage or Usage(), model=str(request.model))

    @staticmethod
    async def _handle(message: Any, fallback: list[str]) -> AsyncGenerator[ProviderEvent, None]:
        """Events of one SDK message (text pieces); errors raise :class:`ProviderError`."""
        kind = type(message).__name__
        if kind == "StreamEvent":
            event = getattr(message, "event", {}) or {}
            delta = event.get("delta") or {}
            if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                yield TextDelta(str(delta.get("text", "")))
        elif kind == "AssistantMessage":
            error = getattr(message, "error", None)
            if error:
                raise _failure(str(error), _SDK_ERRORS.get(str(error), "other"))
            for block in getattr(message, "content", []) or []:
                if type(block).__name__ == "TextBlock":
                    fallback.append(str(getattr(block, "text", "")))
        elif kind == "ResultMessage" and getattr(message, "is_error", False):
            if getattr(message, "subtype", "") == "error_max_turns":
                return  # out of tool rounds: the answer so far stands, as on other cards
            raise _failure(str(getattr(message, "result", "") or ""))
