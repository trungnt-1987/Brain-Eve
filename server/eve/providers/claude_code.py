# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Claude Code provider (EVE-018) through ``claude-agent-sdk``.

Security defaults for v0.0.0: every built-in tool (Bash, Read, Write, Edit, web...) is turned
off, no settings or CLAUDE.md files are loaded from disk, one turn only, and the working folder
is an empty sandbox under ``data/``. Tools come back in M3 through the MCP Hub, where risky
calls wait for the owner's confirmation.

Credentials: a token from ``claude setup-token`` (one per account on the Models page). It is
passed only in the child process environment, never on disk. Since EVE-100 Claude Code no
longer borrows the Anthropic API key: that is its own card, as in ma_nguon-mau.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator, Callable
from pathlib import Path
from typing import Any

from eve.providers.base import (
    Done,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    Usage,
    UsageEvent,
)
from eve.providers.effort import claude_effort
from eve.providers.failover import kind_from_text, retry_after_from

QueryFn = Callable[..., AsyncIterator[Any]]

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


class ClaudeCodeProvider(Provider):
    """Claude via the Claude Code runtime."""

    id = "claude_code"
    label = "Claude Code"
    supports_tools = False  # built-in tools disabled until the MCP Hub (M3)
    supports_effort = True

    def __init__(
        self,
        *,
        credential_env: dict[str, str],
        default_model: str,
        context_window: int,
        timeout: float,
        workspace: Path,
        query_fn: QueryFn | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self._env = credential_env
        self._workspace = workspace
        self._query = query_fn

    def _load(self) -> tuple[QueryFn, Any]:
        try:
            from claude_agent_sdk import ClaudeAgentOptions, query
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise ProviderError(
                "claude-agent-sdk is not installed (pip install 'brain-eve[claude-code]')"
            ) from exc
        return (self._query or query), ClaudeAgentOptions

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        query, options_cls = self._load()
        self._workspace.mkdir(parents=True, exist_ok=True)
        extra: dict[str, Any] = {}
        effort = claude_effort(request.model, request.effort)
        if effort:
            extra["effort"] = effort  # passed to the CLI as --effort
        options = options_cls(
            model=request.model,
            system_prompt=request.system or "",
            tools=[],
            allowed_tools=[],
            setting_sources=[],
            max_turns=1,
            include_partial_messages=True,
            cwd=str(self._workspace),
            env={
                **self._env,
                # Keep Claude Code's own state inside the sandbox (the image root is read-only).
                "CLAUDE_CONFIG_DIR": str(self._workspace / ".claude"),
            },
            **extra,
        )
        streamed = False
        fallback: list[str] = []
        usage: Usage | None = None
        stop = "end_turn"
        messages = query(prompt=render_transcript(request), options=options)
        while True:
            try:
                message = await anext(messages)
            except StopAsyncIteration:
                break
            except ProviderError:
                raise
            except Exception as exc:
                # The CLI says why it stopped in words: a limit or a lost sign-in lets the
                # next account or card take over (EVE-100).
                raise _failure(str(exc)) from exc
            kind = type(message).__name__
            if kind == "StreamEvent":
                event = getattr(message, "event", {}) or {}
                delta = event.get("delta") or {}
                if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    streamed = True
                    yield TextDelta(str(delta.get("text", "")))
            elif kind == "AssistantMessage":
                error = getattr(message, "error", None)
                if error:
                    raise _failure(str(error), _SDK_ERRORS.get(str(error), "other"))
                for block in getattr(message, "content", []) or []:
                    if type(block).__name__ == "TextBlock":
                        fallback.append(str(getattr(block, "text", "")))
            elif kind == "ResultMessage":
                if getattr(message, "is_error", False):
                    raise _failure(str(getattr(message, "result", "") or ""))
                raw = getattr(message, "usage", None) or {}
                usage = Usage(
                    input_tokens=int(raw.get("input_tokens") or 0)
                    + int(raw.get("cache_read_input_tokens") or 0)
                    + int(raw.get("cache_creation_input_tokens") or 0),
                    output_tokens=int(raw.get("output_tokens") or 0),
                )
                stop = str(getattr(message, "stop_reason", None) or "end_turn")
        if not streamed and fallback:
            yield TextDelta("".join(fallback))
        if usage:
            yield UsageEvent(usage)
        yield Done(stop_reason=stop, usage=usage or Usage(), model=str(request.model))
