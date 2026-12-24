# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Technical trial on Windows (stage 0): start Eve without Docker, use it and measure it.

Prints one JSON object. Needs ``psutil`` (trial only, never shipped).
Usage: python do_may_chu.py <empty work folder> [--idle SECONDS] [--web DIST] [--piper EXE]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import psutil

PORT = 8931
BASE = f"http://127.0.0.1:{PORT}"


def get(path: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(BASE + path, timeout=5) as reply:  # noqa: S310  # own address
            return reply.status, reply.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def tree(pid: int) -> list[psutil.Process]:
    root = psutil.Process(pid)
    return [root, *root.children(recursive=True)]


def usage(pid: int) -> dict[str, Any]:
    procs = tree(pid)
    infos = [p.memory_info() for p in procs]
    return {
        "rss_mb": round(sum(i.rss for i in infos) / 1048576, 1),
        "private_mb": round(sum(getattr(i, "private", i.vms) for i in infos) / 1048576, 1),
        "cpu_s": sum(sum(p.cpu_times()[:2]) for p in procs),
        "processes": [p.name() for p in procs],
        "handles": sum(p.num_handles() for p in procs) if os.name == "nt" else None,
    }


def attempt(out: dict[str, Any], name: str, work: Any) -> None:
    """Run one check; a failure is a result of the trial, not the end of it."""
    started = time.monotonic()
    try:
        out[name] = {"ok": True, "result": work()}
    except BaseException as exc:
        out[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:600]}
    out[name]["seconds"] = round(time.monotonic() - started, 1)


def server(work: Path, idle: int, web: Path | None) -> dict[str, Any]:
    env = dict(os.environ, EVE_DATA_DIR=str(work / "Dữ liệu Eve"), EVE_PORT=str(PORT))
    if web:
        env["EVE_WEB_DIR"] = str(web)
    eve = [sys.executable, "-X", "utf8", "-m", "eve"]
    for step in (["keys", "init"], ["db", "upgrade"]):
        subprocess.run([*eve, *step], env=env, check=True, capture_output=True)  # noqa: S603
    log = (work / "server.log").open("wb")
    result: dict[str, Any] = {}
    for run in ("first_start_s", "second_start_s"):
        started = time.monotonic()
        proc = subprocess.Popen([*eve, "serve"], env=env, stdout=log, stderr=log)  # noqa: S603
        while True:
            if proc.poll() is not None:
                raise RuntimeError(f"eve stopped with {proc.returncode}")
            try:
                if get("/api/health")[0] == 200:
                    break
            except OSError:
                pass
            if time.monotonic() - started > 120:
                proc.kill()
                raise TimeoutError("no answer after 120 s")
            time.sleep(0.1)
        result[run] = round(time.monotonic() - started, 1)
        if run == "first_start_s":
            for child in reversed(tree(proc.pid)):
                child.kill()
            proc.wait(10)
    result["health"] = json.loads(get("/api/health")[1])
    if web:
        status, page = get("/")
        result["web"] = {"status": status, "is_eve": b"<div id=" in page}
    time.sleep(15)
    before = usage(proc.pid)
    time.sleep(idle)
    after = usage(proc.pid)
    cpu = after["cpu_s"] - before["cpu_s"]
    result["idle"] = {
        "seconds": idle,
        "cpu_percent_of_one_core": round(100 * cpu / idle, 2),
        "before": before,
        "after": after,
    }
    children = tree(proc.pid)
    for child in reversed(children):
        child.kill()
    psutil.wait_procs(children, 10)
    result["left_running"] = [p.pid for p in children if p.is_running()]
    return result


def claude_version() -> str:
    from eve.providers.claude_signin import find_cli

    cli = find_cli()
    if cli is None:
        raise FileNotFoundError("claude is not installed")
    done = subprocess.run(  # noqa: S603
        [cli, "--version"], capture_output=True, text=True, timeout=90
    )
    return f"{done.stdout.strip()} ({Path(cli).stat().st_size // 1048576} MB)"


def claude_link(work: Path) -> str:
    """The claude.ai sign-in of the Models page, up to its link (no account is used)."""
    from eve.providers.claude_login import ClaudeLogin, ClaudeSessions

    login = ClaudeLogin(ClaudeSessions(work / "claude"))
    try:
        _, link = login.start()
        return link.split("?")[0]
    finally:
        login.stop()


def codex_start(binary: Path, work: Path) -> str:
    """Codex's app server answers ``initialize`` over its pipes, then ends with its children."""
    import asyncio

    from eve.providers.codex_app import CodexProcess
    from eve.providers.codex_run import _env
    from eve.providers.codex_setup import CodexHome

    home = CodexHome(work / "codex")
    home.workspace.mkdir(parents=True)

    async def run() -> str:
        proc = await CodexProcess.start(
            [str(binary), "app-server"],
            env=_env(home, None),
            cwd=home.workspace,
            mcp_key="",
            fingerprint="",
        )
        await asyncio.sleep(3)
        rss = usage(proc.proc.pid)["rss_mb"]
        started = time.monotonic()
        await proc.close()
        closed = round(time.monotonic() - started, 1)
        return f"{rss} MB, closed in {closed} s, exit {proc.proc.returncode}"

    return asyncio.run(run())


def piper(binary: Path, voices: Path) -> str:
    import asyncio

    from eve.voice.mouth import PiperVoice

    engine = PiperVoice(binary, voices)
    text = "Xin chào, đây là Eve chạy trên Windows."
    data = asyncio.run(engine.speak(text, voice="", rate=1.0))
    return f"{len(data)} bytes, {data[:4]!r}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("--idle", type=int, default=120)
    parser.add_argument("--web", type=Path)
    parser.add_argument("--piper", type=Path)
    parser.add_argument("--voices", type=Path)
    parser.add_argument("--codex", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    out: dict[str, Any] = {"python": sys.version, "windows": sys.platform == "win32"}
    if os.name == "nt":
        out["os"] = list(sys.getwindowsversion())
    out["cpu"] = psutil.cpu_count()
    out["ram_mb"] = psutil.virtual_memory().total // 1048576
    attempt(out, "server", lambda: server(work, args.idle, args.web))
    attempt(out, "claude_version", claude_version)
    attempt(out, "claude_sign_in_link", lambda: claude_link(work))
    if args.codex:
        attempt(out, "codex", lambda: codex_start(args.codex, work))
    if args.piper:
        attempt(out, "piper", lambda: piper(args.piper, args.voices))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    log = work / "server.log"
    if log.exists():
        print("\n".join(log.read_text("utf-8", "replace").splitlines()[-25:]), file=sys.stderr)
    return 0 if out["server"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
