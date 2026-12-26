# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Read-only file tools limited to ``EVE_TOOLS_FILE_ROOTS`` and checked by the secret guard.

``files_list`` and ``files_read`` exist so the owner can let Eve read a notes or documents
folder. They never write. Both refuse paths outside the configured roots (also through
symlinks) and anything the secret guard protects (EVE-030). When a root holds the Brain folder, a
chat inside a project does not see the other projects there either (:mod:`eve.projects.scope`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from eve.mcp.guard import SecretGuard
from eve.mcp.types import Level, Tool, ToolContext, ToolError

MAX_READ_BYTES = 2_000_000
MAX_ENTRIES = 500


class FileTools:
    """Path checks shared by the two tools."""

    def __init__(self, roots: Sequence[Path], guard: SecretGuard) -> None:
        self.roots = [r.expanduser().resolve() for r in roots]
        self.guard = guard
        #: Set by AppState: for one caller, the paths of other projects it must not see.
        self.hidden_for: Callable[[ToolContext], Callable[[Path], bool]] | None = None

    def _hidden(self, ctx: ToolContext) -> Callable[[Path], bool]:
        return self.hidden_for(ctx) if self.hidden_for is not None else lambda path: False

    def resolve(self, raw: str) -> Path:
        """Resolve ``raw`` (absolute, or relative to the first root) inside a root."""
        if not self.roots:
            raise ToolError("file tools are not configured")
        reason = self.guard.check_path(raw)
        if reason:
            raise ToolError(f"blocked by the secret guard: {reason}")
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = self.roots[0] / candidate
        resolved = candidate.resolve()
        if not any(resolved == r or r in resolved.parents for r in self.roots):
            raise ToolError("path is outside the folders Eve may read")
        reason = self.guard.check_path(str(resolved))
        if reason:
            raise ToolError(f"blocked by the secret guard: {reason}")
        return resolved

    def list_dir(self, raw: str, ctx: ToolContext) -> str:
        path = self.resolve(raw or str(self.roots[0]))
        hidden = self._hidden(ctx)
        if hidden(path) or not path.is_dir():
            raise ToolError("not a folder")
        lines = []
        # Through ``resolve`` as in a direct read: a link into another project stays unseen too.
        entries = [p for p in path.iterdir() if not hidden(p) and not hidden(p.resolve())]
        for i, entry in enumerate(sorted(entries, key=lambda p: p.name.lower())):
            if i >= MAX_ENTRIES:
                lines.append("…")
                break
            if self.guard.check_path(str(entry)):
                continue
            kind = "dir " if entry.is_dir() else f"{entry.stat().st_size:>10} "
            lines.append(f"{kind} {entry.name}")
        return f"{path}\n" + "\n".join(lines)

    def read(self, raw: str, offset: int, max_chars: int, ctx: ToolContext) -> str:
        path = self.resolve(raw)
        if self._hidden(ctx)(path) or not path.is_file():
            raise ToolError("not a file")
        with path.open("rb") as handle:
            data = handle.read(MAX_READ_BYTES)
            cut = bool(handle.read(1))
        if b"\x00" in data[:4096]:
            raise ToolError("binary files are not supported")
        text = data.decode("utf-8", errors="replace")
        page = text[max(offset, 0) : max(offset, 0) + max_chars]
        said = f"{len(text)} characters"
        if cut:
            said = (
                f"the first {len(text)} characters: the file has {path.stat().st_size} bytes and "
                f"only the first {MAX_READ_BYTES} can be read, so its end is missing here"
            )
        return f"{path} ({said})\n\n{page}"

    def tools(self) -> list[Tool]:
        """The two tools, or none when no roots are configured."""
        if not self.roots:
            return []

        async def list_handler(args: dict[str, Any], ctx: ToolContext) -> str:
            return await asyncio.to_thread(self.list_dir, str(args.get("path", "")), ctx)

        async def read_handler(args: dict[str, Any], ctx: ToolContext) -> str:
            try:
                offset = int(args.get("offset", 0))
                max_chars = max(1, min(int(args.get("max_chars", 20000)), 200_000))
            except (TypeError, ValueError) as exc:
                raise ToolError("offset and max_chars must be integers") from exc
            path = str(args.get("path", ""))
            return await asyncio.to_thread(self.read, path, offset, max_chars, ctx)

        roots = ", ".join(str(r) for r in self.roots)
        return [
            Tool(
                name="files_list",
                description=f"List a folder. Allowed folders: {roots}.",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                },
                level=Level.READONLY,
                source="builtin",
                handler=list_handler,
                path_args=("path",),
            ),
            Tool(
                name="files_read",
                description=f"Read a text file. Allowed folders: {roots}.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "offset": {"type": "integer", "minimum": 0},
                        "max_chars": {"type": "integer", "minimum": 1, "maximum": 200000},
                    },
                    "required": ["path"],
                },
                level=Level.READONLY,
                source="builtin",
                handler=read_handler,
                path_args=("path",),
            ),
        ]
