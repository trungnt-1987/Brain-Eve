# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Python plugins (EVE-027): discovery, approval, isolation, hot on/off."""

from __future__ import annotations

import asyncio
import textwrap
from pathlib import Path

import pytest

from eve.core.errors import NotFoundError
from eve.mcp.types import Mode, ToolContext
from eve.plugins.manager import PluginError, PluginManager
from eve.providers.base import ToolCall
from eve.state import AppState

MANIFEST = """\
id: {id}
name: Hello
version: 0.1.0
description: test plugin
license: MIT
timeout_seconds: 20
tools:
  - name: greet
    description: Say hello
    level: readonly
    parameters:
      type: object
      properties:
        name: {{type: string}}
  - name: info
    description: Structured result
    level: safe
  - name: fail
    description: Raises
    level: safe
  - name: hang
    description: Sleeps
    level: safe
  - name: hog
    description: Uses memory
    level: safe
"""

CODE = """\
import asyncio
import os
import sys


def greet(args):
    print("noise on stdout")
    return f"Xin chào {args.get('name', 'anh')}"


async def info(args):
    await asyncio.sleep(0)
    return {"env_has_eve_key": any(k.startswith("EVE_") and "KEY" in k and "PLUGIN" not in k
                                   for k in os.environ),
            "cwd": os.getcwd(), "isolated": sys.flags.isolated}


def fail(args):
    raise ValueError("nope")


def hang(args):
    import time
    time.sleep(30)


def hog(args):
    data = bytearray(4 * 1024 * 1024 * 1024)
    return len(data)
"""


def write_plugin(
    root: Path, plugin_id: str = "hello", manifest: str = MANIFEST, code: str = CODE
) -> Path:
    folder = root / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.yaml").write_text(manifest.format(id=plugin_id), encoding="utf-8")
    (folder / "plugin.py").write_text(code, encoding="utf-8")
    return folder


@pytest.fixture
def manager(state: AppState) -> PluginManager:
    write_plugin(state.settings.resolved_plugins_dir)
    plugins = state.tooling.plugins
    plugins.rescan()
    return plugins


def call(state: AppState, name: str, args: dict[str, object] | None = None) -> tuple[str, str]:
    out = asyncio.run(
        state.tooling.hub.call(ToolCall("1", name, args or {}), ToolContext(), Mode.SAFE)
    )
    return out.status, out.text


def test_new_plugin_is_off(manager: PluginManager, state: AppState) -> None:
    info = manager.get("hello")
    assert info.status == "off"
    assert manager.tools() == []
    with pytest.raises(PluginError):
        manager.enable("hello", acknowledge_code=False)
    with pytest.raises(NotFoundError):
        manager.get("missing")


def test_enable_run_and_disable(manager: PluginManager, state: AppState) -> None:
    info = manager.enable("hello", acknowledge_code=True, actor="trung")
    assert info.status == "on"
    names = {t.name for t in state.tooling.hub.tools(Mode.SAFE)}
    assert "p__hello__greet" in names
    assert call(state, "p__hello__greet", {"name": "Trung"}) == ("ok", "Xin chào Trung")
    status, text = call(state, "p__hello__info")
    assert status == "ok"
    assert '"env_has_eve_key": false' in text
    assert '"isolated": 1' in text
    assert "plugins/hello" in text.replace("\\\\", "/")
    status, text = call(state, "p__hello__fail")
    assert status == "error"
    assert "ValueError: nope" in text
    manager.disable("hello")
    assert "p__hello__greet" not in {t.name for t in state.tooling.hub.tools(Mode.SAFE)}
    actions = [e.action for e in state.audit.recent(50)]
    assert "plugin.enable" in actions
    assert "plugin.disable" in actions


def test_timeout_and_memory_limit(manager: PluginManager, state: AppState) -> None:
    manager.enable("hello", acknowledge_code=True)
    manager.timeout = 1
    manager.rescan()
    status, text = call(state, "p__hello__hang")
    assert status == "error"
    assert "timed out" in text
    manager.timeout = 10
    manager.memory_mb = 256
    manager.rescan()
    status, _ = call(state, "p__hello__hog")
    assert status == "error"


def test_changed_code_needs_approval(manager: PluginManager, state: AppState) -> None:
    folder = Path(manager.enable("hello", acknowledge_code=True).folder)
    tool = next(t for t in manager.tools() if t.name == "p__hello__greet")
    (folder / "plugin.py").write_text(CODE + "\n# changed\n", encoding="utf-8")
    from eve.mcp.types import ToolError

    with pytest.raises(ToolError, match="changed"):
        asyncio.run(tool.handler({}, ToolContext()))
    assert manager.get("hello").status == "changed"
    assert manager.tools() == []
    assert manager.enable("hello", acknowledge_code=True).status == "on"


def test_any_file_in_the_folder_needs_reapproval(manager: PluginManager, state: AppState) -> None:
    """SR-04: a helper module imported by plugin.py is part of what the owner approved."""
    folder = Path(manager.enable("hello", acknowledge_code=True).folder)
    (folder / "helper.py").write_text("X = 1\n", encoding="utf-8")
    manager.rescan()
    assert manager.get("hello").status == "changed"
    assert manager.enable("hello", acknowledge_code=True).status == "on"
    (folder / "helper.py").write_text("X = 2\n", encoding="utf-8")
    manager.rescan()
    assert manager.get("hello").status == "changed"
    manager.enable("hello", acknowledge_code=True)
    # Bytecode caches next to the source are ignored, both for the hash and when running.
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__" / "helper.cpython-313.pyc").write_bytes(b"junk")
    manager.rescan()
    assert manager.get("hello").status == "on"


def test_symlinks_make_a_plugin_invalid(
    manager: PluginManager, state: AppState, tmp_path: Path
) -> None:
    """NR-01: a link could point at code outside the approved folder."""
    folder = Path(manager.enable("hello", acknowledge_code=True).folder)
    outside = tmp_path / "outside.py"
    outside.write_text("X = 1\n", encoding="utf-8")
    (folder / "helper.py").symlink_to(outside)
    manager.rescan()
    info = manager.get("hello")
    assert info.status == "invalid"
    assert "symlink" in (info.error or "")
    assert manager.tools() == []
    (folder / "helper.py").unlink()
    (folder / "__pycache__").symlink_to(tmp_path)  # skipped dirs may not be links either
    manager.rescan()
    assert manager.get("hello").status == "invalid"


def test_huge_output_is_cut_off(manager: PluginManager, state: AppState) -> None:
    """SR-05: Eve stops reading and kills the child once the reply passes MAX_OUTPUT."""
    import eve.plugins.manager as plugin_module

    folder = Path(manager.enable("hello", acknowledge_code=True).folder)
    (folder / "plugin.py").write_text(
        CODE + "\n\ndef spam(args):\n    return 'x' * 3_000_000\n", encoding="utf-8"
    )
    manifest = (folder / "plugin.yaml").read_text(encoding="utf-8")
    (folder / "plugin.yaml").write_text(
        manifest + "  - {name: spam, description: big, level: safe}\n", encoding="utf-8"
    )
    manager.enable("hello", acknowledge_code=True)
    assert plugin_module.MAX_OUTPUT < 3_000_000
    status, text = call(state, "p__hello__spam")
    assert status == "error"
    assert "larger than" in text


@pytest.mark.parametrize(
    ("manifest", "code", "error"),
    [
        ("id: [", CODE, "invalid plugin.yaml"),
        (
            "id: other\nname: x\nversion: '1'\ntools:\n  - {name: a, description: b}\n",
            CODE,
            "folder name",
        ),
        (
            "id: bad\nname: x\nversion: '1'\nextra: 1\ntools:\n  - {name: a, description: b}\n",
            CODE,
            "invalid",
        ),
    ],
)
def test_invalid_plugins_are_listed_not_fatal(
    state: AppState, manifest: str, code: str, error: str
) -> None:
    root = state.settings.resolved_plugins_dir
    folder = root / "bad"
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text(manifest, encoding="utf-8")
    (folder / "plugin.py").write_text(code, encoding="utf-8")
    (root / "lonely").mkdir()
    infos = {p.id: p for p in state.tooling.plugins.rescan()}
    assert infos["bad"].status == "invalid"
    assert error in (infos["bad"].error or "")
    assert infos["lonely"].status == "invalid"
    with pytest.raises(PluginError):
        state.tooling.plugins.enable("bad", acknowledge_code=True)


def test_missing_function_and_bad_reply(state: AppState) -> None:
    root = state.settings.resolved_plugins_dir
    manifest = (
        "id: {id}\nname: x\nversion: '1'\n"
        "tools:\n  - {{name: absent, description: b, level: safe}}\n"
    )
    write_plugin(root, "odd", manifest, "import sys\nsys.__stdout__.write('garbage')\n")
    plugins = state.tooling.plugins
    plugins.rescan()
    plugins.enable("odd", acknowledge_code=True)
    assert call(state, "p__odd__absent")[0] == "error"
    write_plugin(root, "odd", manifest, textwrap.dedent("def absent(args):\n    return 1\n"))
    plugins.enable("odd", acknowledge_code=True)
    assert call(state, "p__odd__absent") == ("ok", "1")
