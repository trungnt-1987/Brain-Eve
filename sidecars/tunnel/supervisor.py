# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Runs cloudflared for Eve's "Truy cập từ xa" (v0.1.0, as ma_nguon-mau's remote_tunnel).

Eve has no Docker socket and a read-only root, so it cannot start cloudflared itself. This
container does, following ``config.json`` that Eve writes in the shared folder:

* ``{"mode": "off"}`` or no file: nothing runs (the container idles, no connection made);
* ``{"mode": "quick"}``: ``cloudflared tunnel --url`` gives a random trycloudflare.com address;
* ``{"mode": "token", "token": "eyJ..."}``: the owner's named tunnel; the token goes through
  the ``TUNNEL_TOKEN`` environment variable, never the command line.

It writes ``status.json`` back: state, the address (read from cloudflared's own log lines) and
the last error line, plus ``rev`` so Eve knows the status belongs to its latest config.
cloudflared is restarted with a growing pause when it stops, and stopped when the config
changes. Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

FOLDER = Path(os.environ.get("EVE_TUNNEL_DIR", "/tunnel"))
TARGET = os.environ.get("EVE_TUNNEL_TARGET", "http://eve-web:8080")
BINARY = os.environ.get("EVE_CLOUDFLARED", "/usr/local/bin/cloudflared")
#: Port 0 on Windows: any free one, the computer may run a cloudflared of its own.
METRICS = "127.0.0.1:0" if os.name == "nt" else "127.0.0.1:20241"
CONFIG_FILE = "config.json"
STATUS_FILE = "status.json"
MODES = ("quick", "token")
#: The rest is what a Windows program needs to reach the network (Eve for Windows).
PASSED = ("PATH", "HOME", "TZ", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "USERPROFILE",
          "HTTPS_PROXY", "NO_PROXY") if os.name == "nt" else ("PATH", "HOME", "TZ")

QUICK_URL_RE = re.compile(r"https://([a-z0-9-]+\.trycloudflare\.com)", re.I)
# cloudflared logs the remote configuration of a named tunnel as escaped JSON:
# config="{\"ingress\":[{\"hostname\":\"eve.example.com\",\"service\":\"http://eve-web:8080\"}...
HOSTNAME_RE = re.compile(r'\\?"hostname\\?"\s*:\s*\\?"([A-Za-z0-9.-]+)\\?"')
CONNECTED = ("Registered tunnel connection", "Connection registered")
TOKEN_RE = re.compile(r"eyJ[A-Za-z0-9+/_=-]{20,}")
BACKOFF = (3, 10, 30, 60)
STABLE_AFTER = 120.0


def read_config(folder: Path = FOLDER) -> dict[str, Any] | None:
    """The tunnel Eve asks for, or None for "off" (also when the file is missing or bad)."""
    try:
        data = json.loads((folder / CONFIG_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("mode") not in MODES:
        return None
    if data["mode"] == "token" and not isinstance(data.get("token"), str):
        return None
    return {
        "mode": data["mode"],
        "token": data.get("token") or "",
        "rev": data.get("rev") if isinstance(data.get("rev"), int) else 0,
    }


def command(config: dict[str, Any], target: str = TARGET) -> tuple[list[str], dict[str, str]]:
    """cloudflared's arguments and environment for ``config`` (the token never in argv)."""
    base = [BINARY, "tunnel", "--no-autoupdate", "--metrics", METRICS]
    env = {k: v for k, v in os.environ.items() if k in PASSED}
    if config["mode"] == "quick":
        return [*base, "--url", target], env
    return [*base, "run"], {**env, "TUNNEL_TOKEN": config["token"]}


def clean_line(line: str) -> str:
    """A log line safe to show the owner: no token, no control characters, short."""
    line = TOKEN_RE.sub("[token]", line)
    return "".join(ch for ch in line if ch.isprintable())[:300]


class Supervisor:
    def __init__(self, folder: Path = FOLDER) -> None:
        self.folder = folder
        self.proc: subprocess.Popen[str] | None = None
        self.config: dict[str, Any] | None = None
        self.status: dict[str, Any] = {"state": "off"}
        self.lock = threading.Lock()
        self.failures = 0
        self.started = 0.0
        self.retry_at = 0.0
        self.first = True

    # -- status --------------------------------------------------------------------------------

    def write_status(self, **changes: Any) -> None:
        with self.lock:
            self.status.update(changes)
            body = json.dumps({**self.status, "updated": int(time.time())})
            tmp = self.folder / f".{STATUS_FILE}.tmp"
            try:
                tmp.write_text(body, encoding="utf-8")
                os.chmod(tmp, 0o644)
                os.replace(tmp, self.folder / STATUS_FILE)
            except OSError as exc:
                print(f"tunnel: cannot write status: {exc}", file=sys.stderr, flush=True)

    def note(self, line: str) -> None:
        """One line of cloudflared's log: pick out the address, connection and errors."""
        if self.config is None:
            return
        if self.config["mode"] == "quick":
            found = QUICK_URL_RE.search(line)
            if found and "api.trycloudflare.com" not in found.group(1).lower():
                self.write_status(hostname=found.group(1).lower())
        else:
            found = HOSTNAME_RE.search(line)
            if found and "ingress" in line:
                self.write_status(hostname=found.group(1).lower())
        if any(marker in line for marker in CONNECTED):
            self.write_status(state="connected", error="")
        elif " ERR " in f" {line} " and self.status.get("state") != "connected":
            self.write_status(error=clean_line(line))

    # -- process -------------------------------------------------------------------------------

    def _read(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.rstrip()
            print(clean_line(line), flush=True)
            self.note(line)

    def start(self) -> None:
        assert self.config is not None
        args, env = command(self.config)
        self.write_status(state="starting", mode=self.config["mode"], rev=self.config["rev"],
                          hostname="", error="")
        try:
            self.proc = subprocess.Popen(  # noqa: S603 - fixed binary, no shell
                args,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            self.proc = None
            self.write_status(state="error", error=clean_line(f"cannot start cloudflared: {exc}"))
            return
        self.started = time.monotonic()
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(3)

    def step(self) -> None:
        """One look at the config and the process (called every second)."""
        wanted = read_config(self.folder)
        if wanted != self.config or self.first:
            self.first = False
            self.stop()
            self.config = wanted
            self.failures = 0
            self.retry_at = 0.0
            if wanted is None:
                rev = self._rev_off()
                self.write_status(state="off", mode="off", rev=rev, hostname="", error="")
                return
            self.start()
            return
        if self.config is None:
            return
        if self.proc is not None and self.proc.poll() is None:
            if self.failures and time.monotonic() - self.started > STABLE_AFTER:
                self.failures = 0
            return
        now = time.monotonic()
        if self.proc is not None:  # it just stopped
            code = self.proc.returncode
            self.proc = None
            pause = BACKOFF[min(self.failures, len(BACKOFF) - 1)]
            self.failures += 1
            self.retry_at = now + pause
            self.write_status(
                state="error",
                error=self.status.get("error") or f"cloudflared stopped (exit {code})",
            )
            return
        if now >= self.retry_at:
            self.start()

    def _rev_off(self) -> int:
        try:
            data = json.loads((self.folder / CONFIG_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        rev = data.get("rev") if isinstance(data, dict) else 0
        return rev if isinstance(rev, int) else 0

    def run(self) -> None:
        stopping = threading.Event()

        def ask_stop(*_: object) -> None:
            stopping.set()

        signal.signal(signal.SIGTERM, ask_stop)
        signal.signal(signal.SIGINT, ask_stop)
        print("tunnel: waiting for Eve's Remote access setting", flush=True)
        while not stopping.is_set():
            try:
                self.step()
            except Exception as exc:  # never die: Eve shows the error
                print(f"tunnel: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            stopping.wait(1.0)
        self.stop()


if __name__ == "__main__":
    Supervisor().run()
