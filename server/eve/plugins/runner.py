# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Child-process entry point that runs one plugin tool call (EVE-027).

Started by :mod:`eve.plugins.manager` as ``python -I runner.py <plugin_dir>`` with a minimal
environment. It reads ``{"tool": ..., "arguments": {...}}`` from stdin and writes exactly one
JSON line ``{"ok": true, "result": ...}`` or ``{"ok": false, "error": "..."}`` to stdout.

This file must not import anything from ``eve``: the child has no access to Eve's settings,
database or master key, and a crash here can only end this process (PLG-02).
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import inspect
import io
import json
import os
import sys
from typing import Any

MAX_INPUT = 1_000_000


def _limit_resources() -> None:
    memory_mb = int(os.environ.get("EVE_PLUGIN_MEMORY_MB", "512"))
    cpu = int(os.environ.get("EVE_PLUGIN_CPU_SECONDS", "60"))
    try:
        import resource
    except ImportError:  # pragma: no cover - Windows
        from eve.core import hostos

        with contextlib.suppress(OSError):
            hostos.limit_self(memory_mb * 1024 * 1024, cpu)
        return
    limits = (
        (resource.RLIMIT_AS, memory_mb * 1024 * 1024),
        (resource.RLIMIT_CPU, cpu),
        (resource.RLIMIT_CORE, 0),
    )
    for which, value in limits:
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(which, (value, value))


def _emit(stream: io.TextIOBase | Any, payload: dict[str, Any]) -> None:
    stream.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    stream.flush()


def main(argv: list[str]) -> int:
    out = sys.stdout
    if len(argv) != 2:
        _emit(out, {"ok": False, "error": "usage: runner.py <plugin_dir>"})
        return 2
    plugin_dir = argv[1]
    _limit_resources()
    try:
        request = json.loads(sys.stdin.read(MAX_INPUT))
        tool = str(request["tool"])
        arguments = request.get("arguments") or {}
    except (ValueError, KeyError, TypeError):
        _emit(out, {"ok": False, "error": "bad request"})
        return 2
    # Anything the plugin prints goes to stderr so it cannot corrupt the reply line.
    sys.stdout = sys.stderr
    try:
        sys.path.insert(0, plugin_dir)
        spec = importlib.util.spec_from_file_location(
            "eve_plugin", os.path.join(plugin_dir, "plugin.py")
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("plugin.py not found")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        func = getattr(module, tool, None)
        if not callable(func) or tool.startswith("_"):
            raise RuntimeError(f"plugin has no function {tool!r}")
        result = func(arguments)
        if inspect.isawaitable(result):
            result = asyncio.run(_await(result))
    except Exception as exc:
        sys.stdout = out
        _emit(out, {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:2000]})
        return 1
    sys.stdout = out
    _emit(out, {"ok": True, "result": result})
    return 0


async def _await(value: Any) -> Any:
    return await value


if __name__ == "__main__":
    sys.exit(main(sys.argv))
