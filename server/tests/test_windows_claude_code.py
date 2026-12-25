# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Claude Code for Windows: fetched by Eve, only the known file, kept over updates of Eve."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import io
import json
import os
import shutil
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.desktop import claude_code
from eve.desktop.claude_code import INSIDE, About, ClaudeCode, read_about
from eve.desktop.host import Desktop
from eve.providers import claude_signin
from eve.providers.base import Message, ProgramMissingError, ProviderRequest, Role
from eve.providers.claude_code import ClaudeCodeProvider
from tests.test_desktop import desktop, enter, settings, window  # noqa: F401

PROGRAM = b"MZ claude " + bytes(range(256)) * 9000


def wheel(program: bytes = PROGRAM) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("claude_agent_sdk/__init__.py", "")
        archive.writestr(INSIDE, program)
    return out.getvalue()


WHEEL = wheel()


def about(version: str = "0.2.205", data: bytes = WHEEL, **values: Any) -> About:
    return About(
        **{
            "version": version,
            "url": f"https://files.pythonhosted.org/packages/ab/claude_agent_sdk-{version}.whl",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "program_size": len(PROGRAM),
            "program_sha256": hashlib.sha256(PROGRAM).hexdigest(),
            **values,
        }
    )


class PyPI:
    def __init__(self, data: bytes = WHEEL) -> None:
        self.data = data
        self.asked: list[str | None] = []
        self.cut_at: int | None = None
        self.off = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.headers.get("Range"))
        if self.off:
            raise httpx.ConnectError("no network")
        start = int(request.headers.get("Range", "bytes=0-")[6:-1])
        data = self.data[start : self.cut_at]
        return httpx.Response(206 if start else 200, content=data)


def claude(tmp_path: Path, pypi: PyPI, what: About | None = None) -> ClaudeCode:
    return ClaudeCode(
        what or about(), tmp_path / "claude-code", transport=httpx.MockTransport(pypi)
    )


async def until(ready: Any) -> None:
    async with asyncio.timeout(10):
        while not ready():
            await asyncio.sleep(0.01)


def run_until(tool: ClaudeCode, ready: Any) -> None:
    async def go() -> None:
        task = asyncio.create_task(tool.run())
        try:
            await until(ready)
        finally:
            task.cancel()

    asyncio.run(go())


def test_nothing_is_fetched_unless_wanted(tmp_path: Path) -> None:
    pypi = PyPI()
    tool = claude(tmp_path, pypi)

    async def go() -> None:
        task = asyncio.create_task(tool.run())
        await asyncio.sleep(0.1)
        assert (tool.phase, pypi.asked) == ("absent", [])
        tool.want()  # "Tải Claude Code" on the Models page
        await until(lambda: tool.phase == "ready")
        task.cancel()

    asyncio.run(go())
    assert len(pypi.asked) == 1


def test_the_folder_of_the_setup_is_enough(tmp_path: Path) -> None:
    (tmp_path / "claude-code").mkdir()  # what the setup does
    tool = claude(tmp_path, PyPI())
    assert (tool.phase, tool.program()) == ("waiting", None)
    run_until(tool, lambda: tool.phase == "ready" and len(list(tool.folder.iterdir())) == 1)
    assert Path(str(tool.program())).read_bytes() == PROGRAM
    assert [p.name for p in tool.folder.iterdir()] == ["0.2.205"]  # the wheel is gone


def test_a_cut_download_goes_on(tmp_path: Path) -> None:
    pypi = PyPI()
    pypi.cut_at = 100_000
    tool = claude(tmp_path, pypi)
    tool.want()
    asyncio.run(tool._get())
    assert (tool.phase, tool.problem, tool.done) == ("failed", "network", 100_000)
    pypi.cut_at = None
    asyncio.run(tool._get())
    assert tool.phase == "ready"
    assert pypi.asked == [None, "bytes=100000-"]


def test_only_the_known_file_is_taken(tmp_path: Path) -> None:
    other = wheel(b"MZ something else" + PROGRAM[17:])
    tool = claude(tmp_path, PyPI(other), about(size=len(other)))
    tool.want()
    asyncio.run(tool._get())
    assert (tool.phase, tool.problem, tool.program()) == ("failed", "damaged", None)
    assert list(tool.folder.iterdir()) == []
    # A known wheel with another program inside is a package that was built wrong.
    tool = claude(tmp_path, PyPI(other), about(data=other))
    asyncio.run(tool._get())
    assert (tool.problem, tool.program()) == ("damaged", None)


def test_no_network_and_a_full_disk_are_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pypi = PyPI()
    pypi.off = True
    tool = claude(tmp_path, pypi)
    tool.want()
    asyncio.run(tool._get())
    problems = [tool.problem]
    pypi.off = False
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=1000))
    asyncio.run(tool._get())
    assert [*problems, tool.problem] == ["network", "disk"]
    assert len(pypi.asked) == 1  # nothing was fetched for a full disk


def test_a_scanner_that_blocks_the_file_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_: object) -> None:
        raise PermissionError(5, "Access is denied")

    tool = claude(tmp_path, PyPI())
    tool.want()
    monkeypatch.setattr(os, "replace", refused)
    asyncio.run(tool._get())
    assert (tool.phase, tool.problem) == ("failed", "blocked")


def test_a_full_disk_on_the_way_is_not_called_a_scanner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    tool = claude(tmp_path, PyPI())
    tool.want()
    monkeypatch.setattr(tool, "_unpack", full)
    asyncio.run(tool._get())
    assert tool.problem == "disk"


def test_a_scanner_that_takes_it_later_does_not_cost_a_download_a_minute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claude_code, "LOOK_S", 0.01)
    pypi = PyPI()
    tool = claude(tmp_path, pypi)
    tool.want()

    async def go() -> None:
        task = asyncio.create_task(tool.run())
        await until(lambda: tool.phase == "ready")
        tool._newest().unlink()
        await until(lambda: tool.phase == "failed")
        await asyncio.sleep(0.2)
        assert (tool.problem, len(pypi.asked)) == ("blocked", 1)
        tool._newest().write_bytes(PROGRAM)  # out of quarantine
        await until(lambda: tool.phase == "ready" and tool.problem is None)
        tool._newest().unlink()
        await until(lambda: tool.phase == "failed")
        tool.want()  # "Thử lại"
        await until(lambda: tool.phase == "ready")
        task.cancel()

    asyncio.run(go())
    assert len(pypi.asked) == 2
    # The next start does not fetch it either.
    tool._newest().unlink()
    again = claude(tmp_path, pypi)
    run_until(again, lambda: again.problem == "blocked")
    assert len(pypi.asked) == 2


def test_a_file_that_is_always_wrong_is_not_fetched_for_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claude_code, "PAUSES", (0.01,))
    monkeypatch.setattr(claude_code, "LOOK_S", 0.01)
    pypi = PyPI(b"x" * len(WHEEL))
    tool = claude(tmp_path, pypi)
    tool.want()

    async def go() -> None:
        task = asyncio.create_task(tool.run())
        await until(lambda: len(pypi.asked) == 3)
        await asyncio.sleep(0.1)
        assert (len(pypi.asked), tool.problem) == (3, "damaged")

        # The same when the right one is spoiled again and again.
        def spoiled() -> bool:
            if tool.phase == "ready":
                tool._newest().write_bytes(b"")
            return tool.problem is not None

        pypi.data = WHEEL
        tool.want()
        await until(spoiled)
        await asyncio.sleep(0.1)
        assert (len(pypi.asked), tool.problem) == (6, "blocked")
        task.cancel()

    asyncio.run(go())


def test_a_download_that_comes_further_is_tried_again_soon(tmp_path: Path) -> None:
    pypi = PyPI()
    tool = claude(tmp_path, pypi)
    tool.want()
    for end in (100_000, 200_000, 300_000):
        pypi.cut_at = end
        asyncio.run(tool._get())
        assert (tool.done, tool._failures) == (end, 1)
    pypi.off = True
    asyncio.run(tool._get())
    assert tool._failures == 2


def test_a_broken_file_is_replaced_and_files_of_others_stay(tmp_path: Path) -> None:
    pypi = PyPI()
    folder = tmp_path / "claude-code"
    (folder / "0.2.205").mkdir(parents=True)
    (folder / "0.2.205" / "claude.exe").write_bytes(bytes(len(PROGRAM)))
    (folder / "0.2.100").mkdir()
    (folder / "ảnh.jpg").write_bytes(b"x")
    (folder / "Hồ sơ").mkdir()
    tool = claude(tmp_path, pypi)
    run_until(tool, lambda: pypi.asked and tool.phase == "ready" and len(names(folder)) == 3)
    assert names(folder) == ["0.2.205", "Hồ sơ", "ảnh.jpg"]
    assert Path(str(tool.program())).read_bytes() == PROGRAM


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def test_it_tries_again_by_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_code, "PAUSES", (0.02,))
    pypi = PyPI()
    pypi.off = True
    tool = claude(tmp_path, pypi)
    tool.want()

    async def go() -> None:
        task = asyncio.create_task(tool.run())
        await until(lambda: len(pypi.asked) > 2)
        pypi.off = False
        await until(lambda: tool.phase == "ready")
        task.cancel()

    asyncio.run(go())
    assert tool.problem is None


def test_an_update_of_eve_keeps_it(tmp_path: Path) -> None:
    pypi = PyPI()
    tool = claude(tmp_path, pypi)
    tool.want()
    run_until(tool, lambda: tool.phase == "ready")
    again = claude(tmp_path, pypi)
    run_until(again, lambda: again.phase == "ready")
    assert len(pypi.asked) == 1  # the same version: nothing to fetch
    # The next Eve wants a newer one: the old one works until that is there.
    pypi.off = True
    newer = claude(tmp_path, pypi, about("0.2.206"))
    run_until(newer, lambda: newer.problem == "network")
    assert newer.phase == "ready"
    assert "0.2.205" in str(newer.program())
    pypi.off = False
    newer.want()
    run_until(newer, lambda: [p.name for p in newer.folder.iterdir()] == ["0.2.206"])
    assert "0.2.206" in str(newer.program())


def test_the_text_in_the_package(tmp_path: Path) -> None:
    assert read_about(tmp_path) is None
    path = tmp_path / "claude-code.json"
    path.write_text(about().model_dump_json(), encoding="utf-8")
    assert read_about(tmp_path) == about()
    path.write_text(json.dumps({**about().model_dump(), "url": "https://example.com/a.whl"}))
    assert read_about(tmp_path) is None


@pytest.fixture
def own_cli() -> Iterator[None]:
    yield
    claude_signin.own_cli = None


def test_eve_runs_that_one_and_no_other(
    tmp_path: Path, own_cli: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = claude(tmp_path, PyPI())
    claude_signin.own_cli = tool.program
    monkeypatch.setattr(shutil, "which", lambda name: "C:\\somewhere\\claude.exe")
    assert claude_signin.find_cli() is None
    seen: list[Any] = []

    async def query(*, prompt: Any, options: Any) -> Any:
        seen.append(options.cli_path)
        return
        yield

    provider = ClaudeCodeProvider(
        credential_env={"CLAUDE_CODE_OAUTH_TOKEN": "x"},
        default_model="claude-sonnet-5",
        context_window=1000,
        timeout=5,
        workspace=tmp_path / "w",
        query_fn=query,
    )
    request = ProviderRequest(
        messages=[Message(role=Role.USER, content="hi")], model="claude-sonnet-5"
    )

    async def chat() -> None:
        async for _ in provider._run(request, {}):
            pass

    # No rest for the card and the next one answers, in a chat too (Router.failed).
    with pytest.raises(ProgramMissingError, match="not been downloaded"):
        asyncio.run(chat())
    tool.want()
    asyncio.run(tool._get())
    asyncio.run(chat())
    assert seen == [tool.program()]


def test_the_page_sees_it_and_asks_for_it(
    window: TestClient,  # noqa: F811
    desktop: Desktop,  # noqa: F811
    tmp_path: Path,
) -> None:
    enter(window)
    assert window.get("/api/desktop/claude-code").status_code == 404  # comes with this package
    desktop.claude = claude(tmp_path, PyPI())
    size = round(len(WHEEL) / 1e6)
    body = {"phase": "absent", "problem": None, "size_mb": size, "done_mb": 0}
    assert window.get("/api/desktop/claude-code").json() == body
    asked = window.post("/api/desktop/claude-code")
    assert asked.json() == {**body, "phase": "waiting"}
    assert desktop.claude.folder.is_dir()
