# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Python plugins (EVE-027, PLG-01..04).

A plugin is a folder in ``<data_dir>/plugins/<id>/`` with ``plugin.yaml`` (manifest) and
``plugin.py`` (one function per tool, ``def tool_name(args: dict) -> str | dict``).

* A newly found plugin is **off**. Turning it on needs an explicit acknowledgement that it
  runs Python code (PLG-03); the SHA-256 of ``plugin.yaml`` + ``plugin.py`` is stored then.
* If either file changes afterwards, the plugin stops working until it is approved again.
* Each call runs in a separate ``python -I`` process with a minimal environment, memory and
  CPU limits and a timeout, so a broken plugin cannot crash or block Eve (PLG-02), and it
  cannot read Eve's settings or master key from memory.
* On/off takes effect immediately; no restart (PLG-02). No store or download (PLG-04).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from eve.core import hostos
from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.mcp.models import PluginState
from eve.mcp.types import Level, Tool, ToolContext, ToolError, safe_name
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.plugins")

RUNNER = Path(__file__).with_name("runner.py")
MAX_OUTPUT = 1_000_000
MAX_FILES = 500  # files hashed for approval; a plugin folder is code, not a data store
MAX_TREE_BYTES = 20_000_000
_READ_CHUNK = 65536
MANIFEST = "plugin.yaml"
CODE = "plugin.py"


class PluginError(EveError):
    """Plugin action refused."""

    code = "plugin_error"


class ToolDecl(BaseModel):
    """One tool in ``plugin.yaml``."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    description: str = Field(min_length=1, max_length=1000)
    level: Level = Level.FULL
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    path_args: list[str] = Field(default_factory=list)


class Manifest(BaseModel):
    """``plugin.yaml``. Unknown keys are rejected so typos do not pass silently."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,23}$")
    name: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=32)
    description: str = ""
    author: str = ""
    license: str = ""
    timeout_seconds: float | None = Field(default=None, gt=0, le=300)
    tools: list[ToolDecl] = Field(min_length=1, max_length=50)


@dataclass(frozen=True)
class PluginInfo:
    """A plugin as the API shows it. ``status``: off, on, changed, invalid."""

    id: str
    folder: str
    status: str
    enabled: bool
    sha256: str | None
    manifest: Manifest | None
    error: str | None


def _digest(folder: Path) -> str:
    """SHA-256 over every file the plugin can import (SR-04), not only the two named files.

    Walks the folder in sorted order and refuses symlinks. ``__pycache__`` is skipped: the
    runner keeps bytecode outside the folder (``-X pycache_prefix``), so cached files there
    are never loaded.
    """
    h = hashlib.sha256()
    count = size = 0
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if path.is_symlink():
            # A link could point at code outside the approved folder (NR-01).
            raise PluginError(f"symlinks are not allowed in a plugin folder: {rel.as_posix()}")
        if "__pycache__" in rel.parts or path.is_dir():
            continue
        count += 1
        if count > MAX_FILES:
            raise PluginError(f"plugin folder holds more than {MAX_FILES} files")
        data = path.read_bytes()
        size += len(data)
        if size > MAX_TREE_BYTES:
            raise PluginError("plugin folder is too large")
        name = rel.as_posix().encode()
        h.update(name + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()


async def _read_capped(stream: asyncio.StreamReader | None, cap: int) -> tuple[bytes, bool]:
    """Read at most ``cap`` bytes; report whether the stream had more (SR-05)."""
    if stream is None:
        return b"", False
    chunks: list[bytes] = []
    size = 0
    while chunk := await stream.read(_READ_CHUNK):
        size += len(chunk)
        if size > cap:
            return b"", True
        chunks.append(chunk)
    return b"".join(chunks), False


async def _drain(stream: asyncio.StreamReader | None) -> int:
    """Discard a stream, counting bytes, so a chatty plugin cannot fill Eve's memory."""
    total = 0
    if stream is not None:
        while chunk := await stream.read(_READ_CHUNK):
            total += len(chunk)
    return total


def load_manifest(folder: Path) -> Manifest:
    """Parse and validate a plugin folder; raises :class:`PluginError`."""
    if not (folder / MANIFEST).is_file() or not (folder / CODE).is_file():
        raise PluginError("plugin.yaml and plugin.py are both required")
    try:
        data = yaml.safe_load((folder / MANIFEST).read_text(encoding="utf-8"))
        manifest = Manifest.model_validate(data)
    except (yaml.YAMLError, ValidationError, UnicodeDecodeError) as exc:
        raise PluginError(f"invalid plugin.yaml: {str(exc)[:500]}") from exc
    if manifest.id != folder.name:
        raise PluginError(f"folder name must equal plugin id {manifest.id!r}")
    return manifest


class PluginManager:
    """Discovers plugins, keeps their on/off state and runs their tools."""

    def __init__(
        self,
        db: Database,
        audit: AuditLog,
        folder: Path,
        *,
        timeout: float,
        memory_mb: int,
        data_dir: Path,
    ) -> None:
        self._db = db
        self._audit = audit
        self.folder = folder
        self.timeout = timeout
        self.memory_mb = memory_mb
        self.data_dir = data_dir
        self._cache: dict[str, PluginInfo] = {}
        self.rescan()

    # -- discovery ---------------------------------------------------------------------------

    def _states(self) -> dict[str, PluginState]:
        with self._db.session() as session:
            return {s.id: s for s in session.scalars(select(PluginState))}

    def rescan(self) -> list[PluginInfo]:
        """Read every plugin folder again. Broken plugins are listed as ``invalid``."""
        states = self._states()
        found: dict[str, PluginInfo] = {}
        if self.folder.is_dir():
            for sub in sorted(self.folder.iterdir()):
                if not sub.is_dir() or sub.name.startswith((".", "_")):
                    continue
                found[sub.name] = self._inspect(sub, states.get(sub.name))
        self._cache = found
        return list(found.values())

    def _inspect(self, folder: Path, state: PluginState | None) -> PluginInfo:
        enabled = bool(state and state.enabled)
        try:
            manifest = load_manifest(folder)
            digest = _digest(folder)
        except (PluginError, OSError) as exc:
            message = exc.message if isinstance(exc, PluginError) else "cannot read plugin files"
            return PluginInfo(folder.name, str(folder), "invalid", enabled, None, None, message)
        if not enabled:
            status = "off"
        elif state and state.approved_sha256 == digest:
            status = "on"
        else:
            status = "changed"
        return PluginInfo(folder.name, str(folder), status, enabled, digest, manifest, None)

    def all(self) -> list[PluginInfo]:
        """Cached view (call :meth:`rescan` to refresh)."""
        return list(self._cache.values())

    def get(self, plugin_id: str) -> PluginInfo:
        info = self._cache.get(plugin_id)
        if info is None:
            self.rescan()
            info = self._cache.get(plugin_id)
        if info is None:
            raise NotFoundError(f"plugin {plugin_id!r} not found")
        return info

    # -- on / off ----------------------------------------------------------------------------

    def enable(
        self, plugin_id: str, *, acknowledge_code: bool, actor: str | None = None
    ) -> PluginInfo:
        """Turn a plugin on and approve its current code (PLG-03)."""
        if not acknowledge_code:
            raise PluginError("confirm that this plugin runs Python code on the server")
        self.rescan()
        info = self.get(plugin_id)
        if info.status == "invalid" or info.sha256 is None:
            raise PluginError(info.error or "plugin is invalid")
        with self._db.session() as session:
            state = session.get(PluginState, plugin_id) or PluginState(id=plugin_id)
            state.enabled = True
            state.approved_sha256 = info.sha256
            state.updated_at = utcnow()
            session.add(state)
        self._audit.record(
            "plugin.enable",
            "success",
            actor=actor,
            target=plugin_id,
            details={
                "sha256": info.sha256,
                "version": info.manifest.version if info.manifest else None,
            },
        )
        self.rescan()
        return self.get(plugin_id)

    def disable(self, plugin_id: str, *, actor: str | None = None) -> PluginInfo:
        """Turn a plugin off."""
        with self._db.session() as session:
            state = session.get(PluginState, plugin_id)
            if state is not None:
                state.enabled = False
                state.updated_at = utcnow()
        self._audit.record("plugin.disable", "success", actor=actor, target=plugin_id)
        self.rescan()
        return self.get(plugin_id)

    # -- tools -------------------------------------------------------------------------------

    def tools(self) -> list[Tool]:
        """Tools of plugins that are on and unchanged."""
        tools: list[Tool] = []
        for info in self._cache.values():
            if info.status != "on" or info.manifest is None:
                continue
            for decl in info.manifest.tools:
                tools.append(self._tool(info, decl))
        return tools

    def _tool(self, info: PluginInfo, decl: ToolDecl) -> Tool:
        folder = Path(info.folder)
        approved = info.sha256
        timeout = (
            min(info.manifest.timeout_seconds or self.timeout, self.timeout)
            if info.manifest
            else self.timeout
        )

        async def handler(args: dict[str, Any], _: ToolContext) -> str:
            current = await asyncio.to_thread(_digest, folder)
            if current != approved:
                await asyncio.to_thread(self.rescan)
                raise ToolError("plugin files changed since approval; approve it again")
            return await self.run(folder, decl.name, args, timeout)

        return Tool(
            name=safe_name("p", info.id.replace("-", "_"), decl.name),
            description=f"[plugin {info.id}] {decl.description}",
            parameters=decl.parameters,
            level=decl.level,
            source=f"plugin:{info.id}",
            handler=handler,
            path_args=tuple(decl.path_args),
            egress=True,  # plugin code may reach the network; asked after untrusted input
        )

    def _env(self, plugin_id: str, timeout: float) -> dict[str, str]:
        work = self.data_dir / "plugin-data" / plugin_id
        work.mkdir(parents=True, exist_ok=True, mode=0o700)
        return {
            **hostos.system_env(work),
            "PATH": os.environ.get("PATH", hostos.default_path()),
            "LANG": "C.UTF-8",
            "PYTHONIOENCODING": "utf-8",
            "HOME": str(work),
            "EVE_PLUGIN_DATA": str(work),
            "EVE_PLUGIN_MEMORY_MB": str(self.memory_mb),
            "EVE_PLUGIN_CPU_SECONDS": str(int(timeout) + 5),
        }

    async def run(self, folder: Path, tool: str, args: dict[str, Any], timeout: float) -> str:
        """Run one call in a child process and return its text result."""
        payload = json.dumps({"tool": tool, "arguments": args}, ensure_ascii=False).encode()
        cache = self.data_dir / "plugin-data" / folder.name / ".pycache"
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-X",
            "utf8",
            "-X",
            f"pycache_prefix={cache}",
            str(RUNNER),
            str(folder),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(folder),
            env=self._env(folder.name, timeout),
        )

        async def exchange() -> tuple[bytes, bool, int]:
            if process.stdin is not None:
                with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                    process.stdin.write(payload)
                    await process.stdin.drain()
                process.stdin.close()
            err_task = asyncio.ensure_future(_drain(process.stderr))
            out, overflow = await _read_capped(process.stdout, MAX_OUTPUT)
            if overflow:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
            await process.wait()
            return out, overflow, await err_task

        try:
            stdout, overflow, stderr_bytes = await asyncio.wait_for(exchange(), timeout)
        except TimeoutError as exc:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
            raise ToolError(f"plugin timed out after {timeout:.0f} s") from exc
        if overflow:
            raise ToolError(f"plugin output is larger than {MAX_OUTPUT} bytes")
        if stderr_bytes:
            logger.info("plugin stderr", extra={"plugin": folder.name, "bytes": stderr_bytes})
        line = stdout.decode("utf-8", errors="replace").strip().splitlines()
        if not line:
            raise ToolError(f"plugin exited without a result (code {process.returncode})")
        try:
            reply = json.loads(line[-1])
        except json.JSONDecodeError as exc:
            raise ToolError("plugin returned an invalid reply") from exc
        if not reply.get("ok"):
            raise ToolError(str(reply.get("error", "plugin failed"))[:2000])
        result = reply.get("result")
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False, indent=1, default=str)
