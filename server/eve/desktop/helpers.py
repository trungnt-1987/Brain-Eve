# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The two side programs of the Docker install, on Windows (ADR 0029).

Docker keeps ``zalo-personal`` and ``tunnel`` running all the time and they idle until the owner
turns them on. On a personal computer each one starts only when its switch in Eve is on, and
stops when it is turned off, so a feature nobody uses costs no memory. They talk with Eve exactly
as in Docker: a small file in a folder of their own, and HTTP on this computer.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import subprocess  # nosec B404  # fixed argv, no shell
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from eve.channels.zalo_personal import read_link
from eve.core import hostos

logger = logging.getLogger(__name__)

LOOK_S = 3.0
PAUSES = (3.0, 10.0, 30.0, 60.0)
#: Running this long means the last start was good: the next pause is short again.
STABLE_S = 120.0
STOP_S = 5.0
#: Beyond what Windows needs, only the way out to the Internet and the language and time zone.
_PASSED = ("PATH", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "LANG", "TZ")


@dataclass
class Helper:
    """One side program: when it should run, and how."""

    name: str
    argv: list[str]
    cwd: Path
    env: dict[str, str]
    #: What the program was asked to do, or ``None`` for "off". It starts again when it changes.
    wanted: Callable[[], str | None]
    #: Where the program writes the port it got from Windows, in a folder only the owner opens.
    port_file: Path | None = None
    proc: subprocess.Popen[bytes] | None = None
    running_for: str | None = None
    failures: int = 0
    started: float = 0.0
    retry_at: float = 0.0


def _environment(home: Path, **extra: str) -> dict[str, str]:
    env = {name: os.environ[name] for name in _PASSED if os.environ.get(name)}
    env.update(hostos.system_env(home))
    env.update(extra)
    return env


def zalo_helper(app: Path, home: Path, *, eve_port: int, on: Callable[[], bool]) -> Helper:
    """Zalo cá nhân: runs while a Brain uses it. Its link stays when the channel is switched off,
    so the link alone says nothing."""
    link, data = home / "zalo-link", home / "zalo-data"

    def wanted() -> str | None:
        secret = read_link(link).get("secret")
        return secret if secret and on() else None

    return Helper(
        name="zalo-personal",
        argv=[str(app / "node" / "node.exe"), str(app / "zalo-personal" / "src" / "main.js")],
        cwd=app / "zalo-personal",
        env=_environment(
            data,
            NODE_ENV="production",
            HOST="127.0.0.1",
            PORT="0",
            EVE_PORT_FILE=str(data / "port.json"),
            DATA_DIR=str(data),
            EVE_LINK_FILE=str(link / "link.json"),
            EVE_URL=f"http://127.0.0.1:{eve_port}",
        ),
        wanted=wanted,
        port_file=data / "port.json",
    )


def tunnel_helper(app: Path, home: Path, *, eve_port: int) -> Helper:
    """Truy cập từ xa: runs while the owner has it on."""
    folder = home / "tunnel"

    def wanted() -> str | None:
        try:
            mode = json.loads((folder / "config.json").read_text(encoding="utf-8")).get("mode")
        except (OSError, ValueError, AttributeError):
            return None
        return "on" if mode in ("quick", "token") else None  # it follows every other change

    return Helper(
        name="tunnel",
        argv=[sys.executable, "-I", "-X", "utf8", str(app / "tunnel" / "supervisor.py")],
        cwd=folder,
        env=_environment(
            folder,
            EVE_TUNNEL_DIR=str(folder),
            EVE_TUNNEL_TARGET=f"http://127.0.0.1:{eve_port}",
            EVE_CLOUDFLARED=str(app / "tunnel" / "cloudflared.exe"),
        ),
        wanted=wanted,
    )


@dataclass
class Helpers:
    """Starts, watches and stops them. The job object of the window ends them in any case."""

    log: Path
    items: list[Helper] = field(default_factory=list)
    clock: Callable[[], float] = time.monotonic

    def _start(self, helper: Helper, wanted: str) -> None:
        helper.started = self.clock()
        helper.running_for = wanted
        if helper.port_file is not None:
            helper.port_file.unlink(missing_ok=True)  # the last run's: somebody else's by now
        try:
            with (self.log / f"{helper.name}.log").open("ab") as out:
                helper.proc = subprocess.Popen(  # noqa: S603  # nosec B603  # fixed argv, no shell
                    helper.argv,
                    cwd=helper.cwd,
                    env=helper.env,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=subprocess.STDOUT,
                    close_fds=True,
                )
        except OSError as exc:
            logger.warning("%s could not start: %s", helper.name, type(exc).__name__)
            self._failed(helper)
            return
        logger.info("%s started", helper.name)

    def _failed(self, helper: Helper) -> None:
        now = self.clock()
        if now - helper.started > STABLE_S:
            helper.failures = 0
        helper.retry_at = now + PAUSES[min(helper.failures, len(PAUSES) - 1)]
        helper.failures += 1
        helper.proc = None

    def _stop(self, helper: Helper) -> None:
        proc, helper.proc, helper.running_for = helper.proc, None, None
        helper.failures, helper.retry_at = 0, 0.0
        if proc is None or proc.poll() is not None:
            return
        # The whole tree: the tunnel's supervisor has cloudflared under it.
        with contextlib.suppress(OSError):
            if hostos.WINDOWS:
                hostos.signal_group(proc.pid, 0)
            else:
                proc.terminate()
        try:
            proc.wait(STOP_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(STOP_S)
        logger.info("%s stopped", helper.name)

    def address(self, name: str) -> str | None:
        """Where the program listens, while it runs. It chose the port itself and said so in its
        own folder: no other program can stand there and be told what was meant for it."""
        for helper in self.items:
            proc = helper.proc
            if helper.name != name or helper.port_file is None:
                continue
            if proc is None or proc.poll() is not None:
                return None
            try:
                said = json.loads(helper.port_file.read_text(encoding="utf-8"))
                return f"http://127.0.0.1:{int(said['port'])}" if said["pid"] == proc.pid else None
            except (OSError, ValueError, KeyError, TypeError):
                return None  # it is still starting
        return None

    def failing(self, name: str) -> bool:
        return any(helper.name == name and helper.failures for helper in self.items)

    def step(self) -> None:
        """One look at every switch and every program (blocking)."""
        for helper in self.items:
            wanted = helper.wanted()
            if helper.proc is not None and helper.proc.poll() is not None:
                logger.warning("%s ended with code %s", helper.name, helper.proc.returncode)
                self._failed(helper)
            if helper.running_for is not None and wanted != helper.running_for:
                self._stop(helper)
            if wanted is not None and helper.proc is None and self.clock() >= helper.retry_at:
                self._start(helper, wanted)

    def stop(self) -> None:
        for helper in self.items:
            self._stop(helper)

    async def run(self) -> None:
        """Until cancelled."""
        try:
            while True:
                try:
                    await asyncio.to_thread(self.step)
                except Exception:
                    logger.exception("a side program could not be looked after")
                await asyncio.sleep(LOOK_S)
        finally:
            self.stop()
