# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A Codex ``app-server`` process and the warm pool that keeps a few of them ready (5C).

``codex app-server`` speaks JSON-RPC, one message per line on stdin/stdout. Eve starts it,
says hello (``initialize``), then for each answer opens a throw-away thread and a turn, reads
the turn's notifications, and may add the owner's words to a running turn (``turn/steer``).
Codex may ask Eve things too (approvals, questions for the user); Eve says no to all of them:
Codex has no tools of its own here, and Eve's tools are confirmed in Eve's MCP Hub.

Starting Codex takes a second or two, so a process that finished a turn is kept for
``EVE_CODEX_IDLE_SECONDS`` (5 minutes) for the next one, within a memory budget, as in
ma_nguon-mau: at most ``EVE_CODEX_POOL_MB`` and 25% of the free memory, about 80 MB each.
Written for Eve, no code copied.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import signal
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from eve import __version__
from eve.core import hostos
from eve.core.log import redact_text

logger = logging.getLogger("eve.providers.codex")

#: One message per line; a finished turn repeats its items, so lines can be long.
LINE_LIMIT = 32 * 1024 * 1024
START_TIMEOUT = 40.0
REQUEST_TIMEOUT = 60.0
#: Memory one warm Codex process is counted at.
SLOT_MB = 80
#: A process older than this is not kept warm again (a fresh one picks up new settings).
MAX_AGE_S = 3600.0
#: What Eve answers when Codex asks for something it may not have.
_REFUSALS: dict[str, dict[str, Any]] = {
    "item/commandExecution/requestApproval": {"decision": "decline"},
    "item/fileChange/requestApproval": {"decision": "decline"},
    "execCommandApproval": {"decision": "denied"},
    "applyPatchApproval": {"decision": "denied"},
    "item/permissions/requestApproval": {"permissions": {}},
    "item/tool/requestUserInput": {"answers": {}},
    "mcpServer/elicitation/request": {"action": "decline"},
}


class CodexStartError(Exception):
    """Codex did not start or did not answer its hello: the card falls back to text only."""


class CodexRpcError(Exception):
    """Codex answered a request with an error."""

    def __init__(self, method: str, error: dict[str, Any]) -> None:
        self.method = method
        self.error = error
        super().__init__(f"{method}: {str(error.get('message') or 'error')[:300]}")


Notify = Callable[[str, dict[str, Any]], None]


class CodexProcess:
    """One running ``codex app-server``."""

    def __init__(self, proc: asyncio.subprocess.Process, mcp_key: str, fingerprint: str) -> None:
        self.proc = proc
        self.mcp_key = mcp_key
        self.fingerprint = fingerprint
        #: The account folder (CODEX_HOME) the process runs in; set by the runner.
        self.home = ""
        self.started = time.monotonic()
        self.used = self.started
        self.busy = False
        self._next = 0
        self._waiting: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._listener: Notify | None = None
        self.stderr: deque[str] = deque(maxlen=40)
        self._tasks = [
            asyncio.ensure_future(self._read_out()),
            asyncio.ensure_future(self._read_err()),
        ]

    @classmethod
    async def start(
        cls, argv: list[str], *, env: dict[str, str], cwd: Path, mcp_key: str, fingerprint: str
    ) -> CodexProcess:
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                cwd=str(cwd),
                limit=LINE_LIMIT,
                start_new_session=True,  # its own process group: closing it ends its children
            )
        except OSError as exc:
            raise CodexStartError(f"could not start Codex: {type(exc).__name__}") from exc
        self = cls(proc, mcp_key, fingerprint)
        try:
            await self.request(
                "initialize",
                {"clientInfo": {"name": "eve", "title": "Eve", "version": __version__}},
                timeout=START_TIMEOUT,
            )
            self.notify("initialized", {})
        except (CodexRpcError, TimeoutError, ConnectionError) as exc:
            tail = " | ".join(list(self.stderr)[-3:])
            await self.close()
            raise CodexStartError(f"Codex did not start: {exc} {tail}"[:500]) from exc
        except BaseException:
            # Cancelled while starting (the owner pressed Stop): never leave it running.
            self.kill_now()
            raise
        return self

    @property
    def alive(self) -> bool:
        return self.proc.returncode is None

    def listen(self, listener: Notify | None) -> None:
        """Where notifications go (the running turn), or None between turns."""
        self._listener = listener

    def _write(self, message: dict[str, Any]) -> None:
        stdin = self.proc.stdin
        if stdin is None or stdin.is_closing() or not self.alive:
            raise ConnectionError("Codex has stopped")
        stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"method": method, "params": params})

    async def request(
        self, method: str, params: dict[str, Any], *, timeout: float = REQUEST_TIMEOUT
    ) -> dict[str, Any]:
        self._next += 1
        rid = self._next
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._waiting[rid] = future
        try:
            self._write({"id": rid, "method": method, "params": params})
            if self.proc.stdin is not None:
                await self.proc.stdin.drain()
            reply = await asyncio.wait_for(future, timeout)
        finally:
            self._waiting.pop(rid, None)
        if "error" in reply:
            error = reply.get("error")
            raise CodexRpcError(method, error if isinstance(error, dict) else {"message": error})
        result = reply.get("result")
        return result if isinstance(result, dict) else {}

    async def _read_out(self) -> None:
        stdout = self.proc.stdout
        if stdout is None:  # created with PIPE
            return
        try:
            while True:
                line = await stdout.readline()
                if not line:
                    break
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict):
                    self._dispatch(message)
        except (ValueError, asyncio.LimitOverrunError, ConnectionError):
            logger.warning("codex output unreadable", exc_info=True)
        finally:
            for future in self._waiting.values():
                if not future.done():
                    future.set_exception(ConnectionError("Codex has stopped"))
            if self._listener is not None:
                self._listener("eve/exited", {"stderr": " | ".join(list(self.stderr)[-3:])})

    async def _read_err(self) -> None:
        stderr = self.proc.stderr
        if stderr is None:  # created with PIPE
            return
        with contextlib.suppress(ValueError, ConnectionError):
            while True:
                line = await stderr.readline()
                if not line:
                    break
                text = line.decode("utf-8", "replace").strip()
                if text:
                    self.stderr.append(redact_text(text[:400]))

    def _dispatch(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method is None:
            rid = message.get("id")
            future = self._waiting.get(rid) if isinstance(rid, int) else None
            if future is not None and not future.done():
                future.set_result(message)
            return
        raw = message.get("params")
        params: dict[str, Any] = raw if isinstance(raw, dict) else {}
        if "id" in message:
            self._answer(message["id"], str(method), params)
            return
        if self._listener is not None:
            self._listener(str(method), params)

    def _answer(self, rid: Any, method: str, params: dict[str, Any]) -> None:
        """Codex asked something: refused, always (see the module)."""
        logger.info("codex request refused", extra={"method": method[:80]})
        if self._listener is not None and method in _REFUSALS:
            self._listener("eve/refused", {"method": method, "params": params})
        refusal = _REFUSALS.get(method)
        with contextlib.suppress(ConnectionError):
            if refusal is not None:
                self._write({"id": rid, "result": refusal})
            else:
                self._write({"id": rid, "error": {"code": -32601, "message": "not supported"}})

    def kill_now(self) -> None:
        """End the process group at once, without waiting (cancellation, clean-up paths)."""
        if self.alive:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                hostos.signal_group(self.proc.pid, hostos.SIGKILL)
        for task in self._tasks:
            task.cancel()

    async def close(self) -> None:
        if self.alive:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                hostos.signal_group(self.proc.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(self.proc.wait(), 3)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    hostos.signal_group(self.proc.pid, hostos.SIGKILL)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.proc.wait(), 3)
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(BaseException):
                await task


def free_memory_mb() -> int | None:
    """``MemAvailable`` in MB, or None where it cannot be read."""
    if (memory := hostos.memory_mb()) is not None:
        return memory[1]
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


@dataclass
class CodexPool:
    """Warm Codex processes, by fingerprint (account, tools, transport)."""

    idle_seconds: float = 300.0
    budget_mb: int = 1200
    free_mb: Callable[[], int | None] = free_memory_mb
    _idle: list[CodexProcess] = field(default_factory=list)
    _reaper: asyncio.Task[None] | None = None
    #: Account folders whose sign-in was removed: their processes are not kept warm.
    _gone: set[str] = field(default_factory=set)
    #: The loop the processes run on (set when a turn hands one back).
    _loop: asyncio.AbstractEventLoop | None = None
    _closing: set[asyncio.Future[None]] = field(default_factory=set)
    on_close: Callable[[CodexProcess], None] | None = None

    def slots(self) -> int:
        budget = self.budget_mb
        free = self.free_mb()
        if free is not None:
            budget = min(budget, free // 4)
        return max(0, budget // SLOT_MB)

    def take(self, fingerprint: str) -> CodexProcess | None:
        """A warm process for this fingerprint, marked busy; None when there is none."""
        for proc in list(self._idle):
            if proc.fingerprint == fingerprint and proc.alive:
                self._idle.remove(proc)
                proc.busy = True
                return proc
        return None

    async def give_back(self, proc: CodexProcess, *, keep: bool) -> None:
        """A turn is over: keep the process warm, or close it."""
        self._loop = asyncio.get_running_loop()
        proc.busy = False
        proc.used = time.monotonic()
        proc.listen(None)
        young = proc.used - proc.started < MAX_AGE_S
        gone = proc.home in self._gone
        if keep and not gone and proc.alive and young and self.idle_seconds > 0:
            self._idle.append(proc)
            while len(self._idle) > self.slots():
                await self._close(self._idle.pop(0))
            if proc in self._idle:
                self._ensure_reaper()
                return
            return
        await self._close(proc)

    async def _close(self, proc: CodexProcess) -> None:
        if self.on_close is not None:
            self.on_close(proc)
        await proc.close()

    def _ensure_reaper(self) -> None:
        if self._reaper is None or self._reaper.done():
            self._reaper = asyncio.ensure_future(self._reap())

    async def _reap(self) -> None:
        while self._idle:
            await asyncio.sleep(min(30.0, max(1.0, self.idle_seconds / 4)))
            now = time.monotonic()
            for proc in list(self._idle):
                if not proc.alive or now - proc.used >= self.idle_seconds:
                    self._idle.remove(proc)
                    await self._close(proc)

    def forget_home(self, home: str) -> None:
        """An account signed out: its warm processes close now, busy ones when their turn ends.

        Safe from any thread (the Models page removes accounts from a worker thread): the work
        is handed to the loop the pool's processes run on."""
        loop = self._loop
        if loop is None or loop.is_closed():
            self._gone.add(home)
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._forget(home)
        else:
            loop.call_soon_threadsafe(self._forget, home)

    def _forget(self, home: str) -> None:
        self._gone.add(home)
        for proc in [p for p in self._idle if p.home == home]:
            self._idle.remove(proc)
            task = asyncio.ensure_future(self._close(proc))
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    def welcome_home(self, home: str) -> None:
        """The account signed in again: its new processes may be kept warm."""
        self._gone.discard(home)

    async def drop(self, match: Callable[[CodexProcess], bool]) -> None:
        """Close the warm processes ``match`` picks (an account signed out)."""
        for proc in [p for p in self._idle if match(p)]:
            self._idle.remove(proc)
            await self._close(proc)

    async def close_all(self) -> None:
        idle, self._idle = self._idle, []
        await asyncio.gather(*(self._close(proc) for proc in idle))
        if self._reaper is not None:
            self._reaper.cancel()
