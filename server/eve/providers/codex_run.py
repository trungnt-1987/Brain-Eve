# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One answer of the ChatGPT card through Codex (v0.0.3 Đợt 5, 5C).

The order, as in ma_nguon-mau: a warm ``codex app-server`` (streams, and takes the owner's
words mid-answer); when that cannot start, ``codex exec`` once (no streaming, no steering);
when Codex cannot run at all, the card answers in text only (:mod:`eve.providers.chatgpt`).

Each answer is a throw-away Codex thread: Eve keeps the conversation (history, summaries,
memory) and hands Codex the system prompt as its base instructions and the transcript as the
user's turn, as it does for Claude Code. Codex's only tools are Eve's, through the loopback
MCP endpoint (:mod:`eve.mcp.turn_server`). Written for Eve, no code copied.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eve.core import hostos
from eve.core.log import redact_text
from eve.mcp.turn_server import TurnServer, turn_server
from eve.providers.base import (
    Done,
    ImagePart,
    NoticeEvent,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    SteeredEvent,
    TextDelta,
    ToolCallEvent,
    ToolDoneEvent,
    Usage,
    UsageEvent,
)
from eve.providers.chatgpt_auth import ChatGPTTokens
from eve.providers.claude_code import render_transcript
from eve.providers.codex_app import (
    CodexPool,
    CodexProcess,
    CodexRpcError,
    CodexStartError,
)
from eve.providers.codex_setup import (
    MCP_KEY_ENV,
    CodexHome,
    Transport,
    account_home,
    websocket_trouble,
)
from eve.providers.effort import chatgpt_effort
from eve.providers.failover import kind_from_text, reason_from_body, retry_after_from

logger = logging.getLogger("eve.providers.codex")

#: What Codex's own error codes mean for switching cards (EVE-100).
_KINDS = {
    "usageLimitExceeded": "limit",
    "rateLimitExceeded": "limit",
    "sessionBudgetExceeded": "limit",
    "unauthorized": "auth",
    "modelNotFound": "model",
    "serverOverloaded": "down",
    "internalServerError": "down",
    "policyCapacityUnavailable": "down",
    "flexUnavailable": "down",
    "contextWindowExceeded": "request",
    "badRequest": "request",
}
_REASONS = {
    "limit": "the ChatGPT plan has reached its usage limit; try again later",
    "auth": "the ChatGPT sign-in was refused: sign in again on the Models page",
    "model": "ChatGPT does not offer this model to this account",
    "down": "ChatGPT did not answer",
    "request": "ChatGPT refused the request",
}
#: Codex's own messages that come back while it works but are not an answer.
_TURN_TIMEOUT = 3600.0
#: Environment variables passed on to Codex (a proxy the server itself uses).
_PASS_ENV = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "SSL_CERT_FILE", "TZ")


@dataclass(frozen=True)
class CodexConfig:
    """The server's Codex settings."""

    binary: Path
    root: Path
    transport: str = "auto"
    idle_seconds: int = 300
    pool_mb: int = 1200
    enabled: bool = True
    #: More ``-c`` values (tests point Codex at a local stand-in for ChatGPT).
    extra: tuple[str, ...] = ()

    def available(self) -> bool:
        return self.enabled and self.binary.is_file() and os.access(self.binary, os.X_OK)


_POOL: CodexPool | None = None


def pool(config: CodexConfig) -> CodexPool:
    """The process-wide warm pool (its key is revoked when a process closes)."""
    global _POOL
    if _POOL is None:
        server = turn_server()
        _POOL = CodexPool(
            idle_seconds=float(config.idle_seconds),
            budget_mb=config.pool_mb,
            on_close=lambda proc: server.revoke(proc.mcp_key),
        )
    return _POOL


async def close_pool() -> None:
    """The server stops: its warm Codex processes stop with it."""
    if _POOL is not None:
        await _POOL.close_all()


def forget_account(root: Path, tokens: ChatGPTTokens) -> None:
    """A ChatGPT account was removed or the card disconnected: its warm Codex processes close
    and its Codex folder (the access token Codex read, Codex's own state) is deleted."""
    home = account_home(root, tokens)
    if _POOL is not None:
        _POOL.forget_home(str(home.path))
    hostos.rmtree(home.path, ignore_errors=True)


def turn_error(error: object) -> ProviderError:
    """A failed turn as a :class:`ProviderError` the card switcher understands."""
    info: object = None
    message = ""
    if isinstance(error, dict):
        message = str(error.get("message") or "")
        info = error.get("codexErrorInfo")
    elif error is not None:
        message = str(error)
    kind = "other"
    if isinstance(info, str):
        kind = _KINDS.get(info, "other")
    elif isinstance(info, dict) and info:
        kind = "down"  # httpConnectionFailed, responseStream*: the connection, not the request
    if kind == "other":
        kind = kind_from_text(message)
    failure = ProviderError(
        _REASONS.get(kind, "ChatGPT (Codex) stopped with an error"),
        provider="chatgpt",
        kind=kind,
        retry_after=retry_after_from(message),
    )
    failure.detail = reason_from_body(json.dumps({"error": message[:500]}))
    logger.warning("codex turn failed", extra={"kind": kind, "error": redact_text(message[:300])})
    return failure


def _env(home: CodexHome, mcp_key: str | None) -> dict[str, str]:
    """A small, known environment: nothing of the server's own secrets reaches Codex."""
    env = {
        **hostos.system_env(home.path),
        "PATH": hostos.default_path() if hostos.WINDOWS else "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home.path),
        "CODEX_HOME": str(home.path),
        "LANG": "C.UTF-8",
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
    }
    for name in _PASS_ENV:
        if os.environ.get(name):
            env[name] = os.environ[name]
    if mcp_key:
        env[MCP_KEY_ENV] = mcp_key
    return env


def _mcp_overrides(url: str) -> list[str]:
    return [
        f'mcp_servers.eve.url="{url}"',
        f'mcp_servers.eve.bearer_token_env_var="{MCP_KEY_ENV}"',
        "mcp_servers.eve.required=true",
        "mcp_servers.eve.startup_timeout_sec=20",
        # The owner may take a while to confirm a tool in the chat; Eve's Hub has its own limits.
        "mcp_servers.eve.tool_timeout_sec=3600",
        # Codex does not ask: Eve's MCP Hub checks and confirms every call itself.
        'mcp_servers.eve.default_tools_approval_mode="approve"',
    ]


def _fingerprint(*parts: object) -> str:
    raw = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class CodexRunner:
    """Runs one :class:`ProviderRequest` through Codex for one ChatGPT account."""

    def __init__(self, config: CodexConfig, server: TurnServer | None = None) -> None:
        self.config = config
        self.server = server or turn_server()
        self.transport = Transport(config.root, config.transport)

    def _prepare(self, tokens: ChatGPTTokens) -> tuple[CodexHome, str]:
        home = account_home(self.config.root, tokens)
        stamp = home.prepare(tokens)
        return home, stamp

    async def stream(
        self, tokens: ChatGPTTokens, request: ProviderRequest
    ) -> AsyncGenerator[ProviderEvent, None]:
        """App-server first, ``codex exec`` when it cannot start. :class:`CodexStartError`
        (before anything was sent) means neither runs: the card answers in text only."""
        home, stamp = await asyncio.to_thread(self._prepare, tokens)
        tools = tuple(request.tools) if request.tool_runner is not None else ()
        url = await self.server.start() if tools else ""
        https = self.transport.https()
        overrides = [
            *self.transport.overrides(),
            *self.config.extra,
            *(_mcp_overrides(url) if tools else []),
        ]
        fingerprint = _fingerprint(
            str(self.config.binary),
            str(home.path),
            stamp,
            overrides[: 1 + len(self.config.extra)],
            [(t.name, t.description, t.parameters) for t in tools],
        )
        app = pool(self.config)
        proc = app.take(fingerprint)
        key = ""
        handed = False  # once True, give_back owns the process
        try:
            if proc is None:
                key = self.server.issue(tools, label="codex") if tools else ""
                argv = [*hostos.program(self.config.binary), "app-server", "--strict-config"]
                for value in overrides:
                    argv += ["-c", value]
                try:
                    proc = await CodexProcess.start(
                        argv,
                        env=_env(home, key or None),
                        cwd=home.workspace,
                        mcp_key=key,
                        fingerprint=fingerprint,
                    )
                    proc.home = str(home.path)
                    app.welcome_home(proc.home)
                except CodexStartError as exc:
                    logger.warning(
                        "codex app-server did not start", extra={"error": str(exc)[:300]}
                    )
                    if key:
                        self.server.revoke(key)
                        key = ""
                    async with contextlib.aclosing(
                        self._exec(home, request, tools, overrides)
                    ) as events:
                        async for event in events:
                            yield event
                    return
                proc.busy = True
            if https:
                yield NoticeEvent("https")
            handed = True
            keep = False
            try:
                async with contextlib.aclosing(self._turn(proc, home, request, tools)) as events:
                    async for event in events:
                        yield event
                keep = True
            finally:
                await app.give_back(proc, keep=keep)
        finally:
            if not handed:
                # Stopped before the turn began (cancelled while Codex was starting, or right
                # after): the process and its key must not outlive the answer.
                if proc is not None:
                    proc.kill_now()
                    key = key or proc.mcp_key
                if key:
                    self.server.revoke(key)

    async def _turn(
        self,
        proc: CodexProcess,
        home: CodexHome,
        request: ProviderRequest,
        tools: tuple[Any, ...],
    ) -> AsyncGenerator[ProviderEvent, None]:
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        proc.listen(lambda method, params: queue.put_nowait(("note", (method, params))))
        attached = ""
        if tools and request.tool_runner is not None:
            attached = self.server.attach(
                proc.mcp_key,
                request.tool_runner,
                lambda event: queue.put_nowait(("tool", event)),
                limit=request.max_tool_rounds,
                stop=lambda: queue.put_nowait(("limit", None)),
            )
        steer = request.steer
        steer_task: asyncio.Task[str] | None = None
        thread_id = turn_id = ""
        finished = False
        try:
            started = await proc.request(
                "thread/start",
                {
                    "ephemeral": True,
                    "cwd": str(home.workspace),
                    "baseInstructions": request.system or "You are a helpful assistant.",
                    "model": request.model,
                    "approvalPolicy": "never",
                    "sandbox": "read-only",
                    "serviceName": "eve",
                },
            )
            thread_id = str((started.get("thread") or {}).get("id") or "")
            params: dict[str, Any] = {
                "threadId": thread_id,
                "input": [
                    {"type": "text", "text": render_transcript(request)},
                    *({"type": "image", "url": i.data_url} for i in _last_images(request)),
                ],
            }
            effort = chatgpt_effort(request.effort)
            if effort:
                params["effort"] = effort
            began = await proc.request("turn/start", params)
            turn_id = str((began.get("turn") or {}).get("id") or "")
            if steer is not None:
                steer.open = True
                yield NoticeEvent("steer_open")
            usage: Usage | None = None
            limited = False
            taking = True
            last_item = ""
            wrote = False
            while True:
                waits: set[asyncio.Future[Any]] = {asyncio.ensure_future(queue.get())}
                if steer is not None and taking:
                    if steer_task is None:
                        steer_task = asyncio.ensure_future(steer.get())
                    waits.add(steer_task)
                done, pending = await asyncio.wait(
                    waits, timeout=_TURN_TIMEOUT, return_when=asyncio.FIRST_COMPLETED
                )
                for future in pending:
                    if future is not steer_task:
                        future.cancel()
                if not done:
                    raise ProviderError("ChatGPT (Codex) took too long", kind="down")
                if steer is not None and steer_task is not None and steer_task in done:
                    text = steer_task.result()
                    steer_task = None
                    try:
                        await proc.request(
                            "turn/steer",
                            {
                                "threadId": thread_id,
                                "expectedTurnId": turn_id,
                                "input": [{"type": "text", "text": text}],
                            },
                        )
                        yield SteeredEvent(text)
                    except (CodexRpcError, TimeoutError, ConnectionError):
                        # The turn is ending: nothing more is taken mid-answer; the chat sends
                        # what is left as a new message.
                        taking = False
                        steer.open = False
                        steer.put_back(text)
                    if len(done) == 1:
                        continue
                for future in done:
                    if future is steer_task:
                        continue
                    tag, value = future.result()
                    if tag == "limit":
                        # The model keeps calling tools past the limit: stop the turn, keep
                        # what was written.
                        limited = True
                        with contextlib.suppress(CodexRpcError, TimeoutError, ConnectionError):
                            await proc.request(
                                "turn/interrupt",
                                {"threadId": thread_id, "turnId": turn_id},
                                timeout=5,
                            )
                        continue
                    if tag == "tool":
                        yield value
                        if isinstance(value, ToolDoneEvent):
                            wrote = False
                        continue
                    method, params_in = value
                    if method == "item/agentMessage/delta":
                        item = str(params_in.get("itemId") or "")
                        delta = str(params_in.get("delta") or "")
                        if not delta:
                            continue
                        if item != last_item and wrote:
                            yield TextDelta("\n\n")
                        last_item = item
                        wrote = True
                        yield TextDelta(delta)
                    elif method == "item/completed":
                        item_in = params_in.get("item") or {}
                        if (
                            isinstance(item_in, dict)
                            and item_in.get("type") == "agentMessage"
                            and str(item_in.get("id") or "") != last_item
                            and item_in.get("text")
                        ):
                            # A message that came whole, without deltas.
                            if wrote:
                                yield TextDelta("\n\n")
                            last_item = str(item_in.get("id") or "")
                            wrote = True
                            yield TextDelta(str(item_in["text"]))
                    elif method == "thread/tokenUsage/updated":
                        total = (params_in.get("tokenUsage") or {}).get("total") or {}
                        usage = Usage(
                            input_tokens=int(total.get("inputTokens") or 0),
                            output_tokens=int(total.get("outputTokens") or 0),
                        )
                    elif method in {"error", "warning"}:
                        text = str(
                            (params_in.get("error") or {}).get("message")
                            if isinstance(params_in.get("error"), dict)
                            else params_in.get("message") or ""
                        )
                        if websocket_trouble(text):
                            self.transport.broken(text)
                            yield NoticeEvent("reconnecting")
                    elif method == "turn/completed":
                        turn = params_in.get("turn") or {}
                        status = str(turn.get("status") or "")
                        finished = True
                        if status == "failed":
                            raise turn_error(turn.get("error"))
                        if usage:
                            yield UsageEvent(usage)
                        yield Done(
                            stop_reason="cancelled"
                            if status == "interrupted" and not limited
                            else "end_turn",
                            usage=usage or Usage(),
                            model=str(request.model),
                        )
                        return
                    elif method == "eve/exited":
                        tail = str(params_in.get("stderr") or "")
                        raise ProviderError(
                            "ChatGPT (Codex) stopped unexpectedly",
                            provider="chatgpt",
                            kind=kind_from_text(tail) if tail else "down",
                        )
        except (CodexRpcError, TimeoutError, ConnectionError) as exc:
            if isinstance(exc, CodexRpcError):
                raise turn_error(exc.error) from exc
            raise ProviderError(
                "ChatGPT (Codex) did not answer", provider="chatgpt", kind="down"
            ) from exc
        finally:
            if steer is not None:
                steer.open = False
            if steer_task is not None:
                steer_task.cancel()
            if attached:
                self.server.detach(proc.mcp_key, attached)
            if thread_id and turn_id and not finished and proc.alive:
                # Stopped from Eve's side (the owner cancelled, an error): stop Codex's turn.
                with contextlib.suppress(Exception):
                    await proc.request(
                        "turn/interrupt", {"threadId": thread_id, "turnId": turn_id}, timeout=5
                    )

    async def _exec(
        self,
        home: CodexHome,
        request: ProviderRequest,
        tools: tuple[Any, ...],
        overrides: list[str],
    ) -> AsyncGenerator[ProviderEvent, None]:
        """``codex exec`` once: the whole answer at the end, no steering."""
        key = self.server.issue(tools, label="codex-exec") if tools else ""
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        attached = ""
        if key and request.tool_runner is not None:
            attached = self.server.attach(
                key,
                request.tool_runner,
                lambda event: queue.put_nowait(("tool", event)),
                limit=request.max_tool_rounds,
            )
        argv = [
            *hostos.program(self.config.binary),
            "exec",
            "--json",
            "--strict-config",
            "--skip-git-repo-check",
            "--ephemeral",
            "-C",
            str(home.workspace),
        ]
        if request.model:
            argv.append(f"--model={request.model}")  # one argument: never read as a flag
        effort = chatgpt_effort(request.effort)
        values = [*overrides, *([f'model_reasoning_effort="{effort}"'] if effort else [])]
        for value in values:
            argv += ["-c", value]
        argv.append("-")
        # The system prompt goes in on stdin with the transcript: never on the command line.
        # (a prompt for the Model, never HTML: plain joining, no markup is rendered anywhere)
        prompt = "\n".join(
            [
                "<instructions>",
                request.system or "",
                "</instructions>",
                "",
                render_transcript(request),
            ]
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=_env(home, key or None),
                cwd=str(home.workspace),
                limit=32 * 1024 * 1024,
                start_new_session=True,
            )
        except OSError as exc:
            if key:
                self.server.revoke(key)
            raise CodexStartError(f"could not start Codex: {type(exc).__name__}") from exc

        async def pump() -> None:
            try:
                if proc.stdin is None or proc.stdout is None:  # created with PIPE
                    return
                proc.stdin.write(prompt.encode())
                await proc.stdin.drain()
                proc.stdin.close()
                async for line in proc.stdout:
                    with contextlib.suppress(ValueError):
                        event = json.loads(line)
                        if isinstance(event, dict):
                            queue.put_nowait(("line", event))
            except (ConnectionError, ValueError, asyncio.LimitOverrunError):
                logger.warning("codex exec output could not be read")
            finally:
                queue.put_nowait(("end", None))

        async def drain_err() -> None:
            # Read and drop: a full stderr pipe would stop Codex.
            if proc.stderr is not None:
                with contextlib.suppress(ConnectionError, ValueError):
                    while await proc.stderr.read(65536):
                        pass

        reader = asyncio.ensure_future(pump())
        err_reader = asyncio.ensure_future(drain_err())
        usage: Usage | None = None
        wrote = used_tool = False
        failure: ProviderError | None = None
        try:
            while True:
                tag, event = await asyncio.wait_for(queue.get(), _TURN_TIMEOUT)
                if tag == "end":
                    break
                if tag == "tool":
                    used_tool = True
                    yield event
                    continue
                kind = event.get("type")
                item = event.get("item") if isinstance(event.get("item"), dict) else {}
                if kind == "item.completed" and item.get("type") == "agent_message":
                    text = str(item.get("text") or "")
                    if text:
                        if wrote:
                            yield TextDelta("\n\n")
                        wrote = True
                        yield TextDelta(text)
                elif kind == "item.completed" and item.get("type") == "error":
                    if websocket_trouble(str(item.get("message") or "")):
                        self.transport.broken(str(item.get("message")))
                elif kind == "turn.completed":
                    raw = event.get("usage") or {}
                    usage = Usage(
                        input_tokens=int(raw.get("input_tokens") or 0),
                        output_tokens=int(raw.get("output_tokens") or 0),
                    )
                elif kind in {"turn.failed", "error"}:
                    error = event.get("error") if kind == "turn.failed" else event
                    failure = turn_error(error if isinstance(error, dict) else str(error))
            if failure is not None and not wrote:
                raise failure
            if not wrote:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(proc.wait(), 5)
                if proc.returncode not in (0, None) and not used_tool:
                    # Nothing came out at all: Codex cannot run here (text only, 5C).
                    raise CodexStartError(f"codex exec ended with {proc.returncode}")
                raise ProviderError("ChatGPT (Codex) gave no answer", provider="chatgpt")
            if usage:
                yield UsageEvent(usage)
            yield Done(stop_reason="end_turn", usage=usage or Usage(), model=str(request.model))
        finally:
            for task in (reader, err_reader):
                task.cancel()
                with contextlib.suppress(BaseException):
                    await task
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    hostos.signal_group(proc.pid, 15)
                with contextlib.suppress(BaseException):
                    await asyncio.wait_for(proc.wait(), 3)
            if attached:
                self.server.detach(key, attached)
            if key:
                self.server.revoke(key)


__all__ = ["CodexConfig", "CodexRunner", "CodexStartError", "ToolCallEvent", "turn_error"]


def _last_images(request: ProviderRequest) -> tuple[ImagePart, ...]:
    """Pictures of the question being answered (5D): Codex takes them as image input."""
    if not request.messages or request.messages[-1].role is not Role.USER:
        return ()
    return request.messages[-1].images
