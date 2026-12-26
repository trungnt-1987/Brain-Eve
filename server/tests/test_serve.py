# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve serve`` with a page open, in a real process with real sockets: what a browser that goes
away leaves in the log (SEC1-01, DEV1-05), and how the server stops (QA3-01)."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
import websockets

from eve.state import AppState

PASSWORD = "mat khau thu nghiem dai"

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows has no SIGTERM to catch")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def _healthy(client: httpx.AsyncClient, proc: subprocess.Popen[bytes]) -> None:
    for _ in range(300):
        assert proc.poll() is None, "eve serve ended by itself"
        try:
            if (await client.get("/api/health")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        await asyncio.sleep(0.2)
    raise AssertionError("eve serve did not start")


async def _stop_with_a_page_open(base: str, proc: subprocess.Popen[bytes]) -> float:
    headers = {"Origin": base}
    async with httpx.AsyncClient(base_url=base, headers=headers, trust_env=False) as client:
        await _healthy(client, proc)
        signed = await client.post(
            "/api/auth/login", json={"username": "trung", "password": PASSWORD}
        )
        assert signed.status_code == 200, signed.text
        csrf = signed.json()["csrf_token"]
        cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())

        def page() -> websockets.connect:
            return websockets.connect(
                base.replace("http", "ws") + "/ws/chat",
                origin=websockets.Origin(base),
                additional_headers={"Cookie": cookie},
                proxy=None,
            )

        hello = json.dumps({"type": "hello", "csrf": csrf})
        async with page():
            pass  # closed before it said hello
        for frame, code in ((b"\x00\x01", 1003), ("x" * 2_000_000, 1009)):
            async with page() as chat:
                await chat.send(hello)
                await chat.recv()
                await chat.send(frame)
                with pytest.raises(websockets.ConnectionClosed) as closed:
                    await chat.recv()
                assert closed.value.rcvd is not None
                assert closed.value.rcvd.code == code
        async with client.stream("GET", "/api/inbox/stream", timeout=60) as inbox, page() as chat:
            await chat.send(hello)
            assert json.loads(await chat.recv())["type"] == "ready"
            lines = inbox.aiter_lines()
            assert await anext(lines) == "event: ready"
            began = time.monotonic()
            proc.send_signal(signal.SIGTERM)
            async with asyncio.timeout(20):
                rest = [line async for line in lines]
            assert "event: bye" in rest  # the page is told, not cut off
            with pytest.raises(websockets.ConnectionClosed):
                await chat.recv()
        await asyncio.to_thread(proc.wait, 30)
        return time.monotonic() - began


def test_no_schedule_starts_once_the_server_was_told_to_stop(
    app_and_state: tuple[object, AppState],
) -> None:
    _, state = app_and_state

    async def scenario() -> tuple[bool, bool]:
        await state.jobs.start()
        before = state.jobs.jobs.running
        state.core.brains.ending()
        return before, state.jobs.jobs.running

    assert asyncio.run(scenario()) == (True, False)
    assert state.jobs.hub.ending


def test_the_server_stops_at_once_with_a_page_open(tmp_path: Path) -> None:
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("EVE_")}
    env |= {
        "EVE_ENV": "test",
        "EVE_LOG_FORMAT": "text",
        "EVE_DATA_DIR": str(tmp_path / "data"),
        "EVE_STORE_INDEX_URL": "",
        "PYTHONPATH": str(Path(__file__).parent.parent),
    }
    eve = [sys.executable, "-m", "eve"]

    def run(*args: str, stdin: str = "") -> None:
        subprocess.run([*eve, *args], env=env, cwd=tmp_path, input=stdin.encode(), check=True)  # noqa: S603

    run("keys", "init")
    run("db", "upgrade")
    run("owner", "create", "trung", "--password-stdin", stdin=PASSWORD + "\n")
    log = tmp_path / "server.log"
    with log.open("wb") as out:
        proc = subprocess.Popen(  # noqa: S603
            [*eve, "serve", "--host", "127.0.0.1", "--port", str(port)],
            env=env,
            cwd=tmp_path,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    try:
        seconds = asyncio.run(_stop_with_a_page_open(f"http://127.0.0.1:{port}", proc))
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    text = log.read_text(encoding="utf-8")
    assert seconds < 5, text  # Docker kills after 10 when nothing else is said
    assert "eve stopped" in text  # the clean-up ran to its end
    assert "Traceback" not in text, text
    assert "Cancel" not in text  # nothing had to be cut off
    # uvicorn hands the signal on once it is done; as process 1 of a container it exits with 0.
    assert proc.returncode in (0, -signal.SIGTERM)
