# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The server's side of the talk with the Eve window (ADR 0029).

The window program ("the shell") starts the server and hands it a random key through standard
input: not through the environment, which Claude Code and plugins would inherit, and not on the
command line, which every program can read. With that key, and only from this machine, it asks
for:

* a **ticket**: one use, 30 seconds. The window opens ``/api/desktop/open?ticket=...`` and gets
  the session cookie, so nobody types a password on a computer Windows already signed in to;
* the **events** meant for it (show a notice, a setting changed, open the data folder), by
  asking and waiting;
* the **lock**, from the tray menu or when Windows locks its screen.

The page in the window never gets the key, nor any command of the window program.
"""

from __future__ import annotations

import asyncio
import contextlib
import getpass
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
from collections import deque
from collections.abc import Callable, Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs

from pydantic import BaseModel, ConfigDict, ValidationError

from eve import __version__
from eve.auth import passwords
from eve.auth.service import AuthService, LoginResult
from eve.core import hostos, load
from eve.core.errors import AuthenticationError, ConflictError
from eve.desktop.claude_code import ClaudeCode
from eve.desktop.update import WindowsUpdates
from eve.jobs.push import PushMessage
from eve.security.web import from_here

logger = logging.getLogger(__name__)

TICKET_S = 30.0
#: How long the window waits for an event before it asks again.
WAIT_S = 25.0
#: How long the settings page waits for fresh numbers from the window.
REPORT_WAIT_S = 1.5
EVENTS_KEPT = 200
SETTINGS_FILE = "windows.json"
#: "Tối nay" waits until nobody has touched the computer for this long.
QUIET_S = 600
#: ... and until no meeting has sent sound for this long: one that is paused goes on later.
MEETING_OVER = timedelta(hours=1)
LOCKED_TITLES = {"vi": "Eve có thông báo mới", "en": "Eve has something new"}

Level = Literal["save", "balanced", "strong"]
#: Most memory Eve and all it starts may use together, in MB. The window sets the limit.
LEVEL_MB: dict[str, int] = {"save": 1024, "balanced": 2048, "strong": 4096}
#: Scheduled and team jobs at the same time (0: no limit), and the memory Codex sessions may
#: keep while they wait for the next question.
LEVEL_TURNS: dict[str, int] = {"save": 1, "balanced": 2, "strong": 0}
LEVEL_CODEX_MB: dict[str, int] = {"save": 300, "balanced": 700, "strong": 1200}
#: Most memory one program that opens a recording or a stranger's file may use: two of them
#: leave room for the server, which shares the limit of the level with them.
LEVEL_FILE_MB: dict[str, int] = {"save": 384, "balanced": 680, "strong": 1024}


class DesktopSettings(BaseModel):
    """``EveBrain\\windows.json``: read by the window before the server runs."""

    model_config = ConfigDict(extra="ignore")

    #: What the X does. ``None``: not asked yet.
    close: Literal["tray", "quit"] | None = None
    lock_with_windows: bool = False
    level: Level = "balanced"


class DesktopReport(BaseModel):
    """What only the window program can know, sent when it is asked for it."""

    model_config = ConfigDict(extra="ignore")

    memory_mb: int = 0
    cpu_percent: float = 0.0
    #: The start-up entry as Windows has it: it may have been switched off in Task Manager.
    autostart: Literal["on", "off", "blocked", "unknown"] = "unknown"
    #: Seconds since anybody touched the keyboard or the mouse.
    idle_s: int = 0


class Desktop:
    """One per server, only in Eve for Windows."""

    def __init__(
        self,
        key: str,
        home: Path,
        auth: AuthService,
        *,
        port: int,
        clock: Callable[[], float] = time.monotonic,
        start_locked: bool = False,
    ) -> None:
        if len(key) < 32:
            raise ValueError("the key of the window is too short")
        self._key = hashlib.sha256(key.encode()).digest()
        self.home = home
        self.port = port
        self._auth = auth
        self._clock = clock
        self._start_locked = start_locked
        self._tickets: dict[str, float] = {}
        self._lock = threading.Lock()
        self._events: deque[tuple[int, dict[str, Any]]] = deque(maxlen=EVENTS_KEPT)
        #: Events count from 2, so that 0 can mean "just started, nothing seen yet".
        self._last = 1
        self._loop: asyncio.AbstractEventLoop | None = None
        self._news = asyncio.Event()
        self._report = DesktopReport()
        #: Set by the start command: nowhere else is there a program folder to replace.
        self.updates: WindowsUpdates | None = None
        self.claude: ClaudeCode | None = None
        #: Whether a meeting is being recorded or uploaded (``MeetingWorker.arriving``).
        self.arriving: Callable[..., bool] = lambda *within: False
        self._reported = asyncio.Event()
        self._ending = False
        self._first = True
        #: The cookies this server gave out on this computer, as hashes.
        self._cookies: deque[bytes] = deque(maxlen=8)
        # A cookie of the last run is worth nothing: between two runs another program of this
        # computer may have stood at Eve's address and been given it.
        auth.forget_desktop_cookies()

    # -- who is asking -------------------------------------------------------------------------

    def key_ok(self, presented: str | None) -> bool:
        """Constant-time check of the ``X-Eve-Desktop`` header."""
        given = hashlib.sha256((presented or "").encode("utf-8", "replace")).digest()
        return hmac.compare_digest(self._key, given)

    def gave(self, token: str) -> None:
        """This cookie was handed to a page on this computer."""
        self._cookies.append(hashlib.sha256(token.encode()).digest())

    def is_own(self, scope: Mapping[str, Any]) -> bool:
        """A request of Eve's own window, by its key, its ticket or its cookie. The general
        limit counts per address, and every program of this computer has the same one."""
        if not from_here(scope):
            return False
        headers = scope.get("headers", [])
        path = scope.get("path", "")
        if path.startswith("/api/desktop/shell/"):
            given = [v for k, v in headers if k == b"x-eve-desktop"]
            return len(given) == 1 and self.key_ok(given[0].decode("latin-1"))
        if path == "/api/desktop/open":
            asked = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("ticket", [])
            with self._lock:
                return len(asked) == 1 and self._tickets.get(asked[0], 0) > self._clock()
        crumbs = b";".join(v for k, v in headers if k == b"cookie")[:8192].split(b";")
        values = [crumb.partition(b"=")[2].strip() for crumb in crumbs if b"eve_session" in crumb]
        return any(hashlib.sha256(value).digest() in self._cookies for value in values[:4])

    def ticket(self) -> str:
        """One use, 30 seconds."""
        now = self._clock()
        value = secrets.token_urlsafe(32)
        with self._lock:
            self._tickets = {t: end for t, end in self._tickets.items() if end > now}
            self._tickets[value] = now + TICKET_S
        return value

    def open(self, ticket: str, *, ip: str | None = None) -> LoginResult:
        """Trade a ticket for a session; the first time also makes the owner account."""
        with self._lock:
            end = self._tickets.pop(ticket, None)
        if end is None or end <= self._clock():
            raise AuthenticationError("this ticket was used or ran out")
        if not self._auth.has_owner():
            with contextlib.suppress(ConflictError):  # two windows at once: one made it
                self._auth.create_owner(
                    name := self._auth.clean_username(account_name()),
                    unknown_password(name),
                    actor="windows",
                    two_factor=False,
                    desktop=True,
                )
        result = self._auth.desktop_sign_in(__version__, ip=ip, opening=self._first)
        self._first = False
        if self._start_locked and self._auth.lock_desktop(reason="restore"):
            logger.info("desktop: the restored data opens locked")
        self._start_locked = False
        return result

    # -- events for the window -----------------------------------------------------------------

    def emit(self, kind: str, **data: Any) -> None:
        """Tell the window something. Safe from any thread; dropped when nobody listens."""
        with self._lock:
            self._last += 1
            self._events.append((self._last, {"kind": kind, **data}))
            loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._news.set)

    async def events(self, after: int, wait: float = WAIT_S) -> tuple[int, list[dict[str, Any]]]:
        """Events newer than ``after``, waiting for one when there is none. ``after`` 0 (a
        window that just started) skips what happened before."""
        deadline = time.monotonic() + (0 if self._ending else wait)
        with self._lock:
            self._loop = asyncio.get_running_loop()
            if after <= 0 or after > self._last:
                after = self._last
        while True:
            self._news.clear()
            with self._lock:
                fresh = [data for number, data in self._events if number > after]
                last = self._last
            left = 0 if self._ending else deadline - time.monotonic()
            if fresh or left <= 0:
                return last if fresh else after, fresh
            try:
                await asyncio.wait_for(self._news.wait(), left)
            except TimeoutError:
                continue

    def ending(self) -> None:
        """The server stops: answer the window's open question now instead of making both wait."""
        self._ending = True
        self._news.set()

    def notice(self, message: PushMessage) -> None:
        """A notice Eve would send to a phone, for the Windows notification area. While Eve is
        locked it says only that there is one."""
        if self._auth.desktop_locked():
            self.emit(
                "notice", title=LOCKED_TITLES[self._language()], body="", url="", tag="locked"
            )
            return
        self.emit(
            "notice",
            title=message.title[:120],
            body=message.body[:300],
            url=message.url,
            tag=(message.tag or "")[:64],
            reminder=message.reminder,
        )

    # -- the numbers of the window ---------------------------------------------------------------

    def reported(self, report: DesktopReport) -> None:
        self._report = report
        self._reported.set()

    async def report(self, wait: float = REPORT_WAIT_S) -> DesktopReport:
        """Fresh numbers, or the last known ones when the window does not answer in time."""
        self._reported.clear()
        self.emit("report")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._reported.wait(), wait)
        return self._report

    async def quiet(self) -> bool:
        """Nobody is at the computer and Eve is not in the middle of something."""
        if load.background.running or any(
            task.get_name() == load.ANSWER_TASK for task in asyncio.all_tasks()
        ):
            return False
        if await asyncio.to_thread(self.arriving, MEETING_OVER):
            return False
        return (await self.report()).idle_s >= QUIET_S

    async def recording(self) -> bool:
        """Closing Eve now would cut a meeting off."""
        return await asyncio.to_thread(self.arriving)

    # -- settings --------------------------------------------------------------------------------

    def _language(self) -> str:
        """The language of the window, as it wrote it down for its own menus."""
        try:
            kept = json.loads((self.home / "window.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "vi"
        return "en" if isinstance(kept, dict) and kept.get("language") == "en" else "vi"

    def settings(self) -> DesktopSettings:
        return read_settings(self.home)

    def change(self, **values: Any) -> DesktopSettings:
        """Save the given settings and tell the window to read them again."""
        with self._lock:
            settings = DesktopSettings.model_validate({**self.settings().model_dump(), **values})
            path = self.home / SETTINGS_FILE
            tmp = path.with_suffix(".tmp")
            tmp.write_text(settings.model_dump_json(indent=2), encoding="utf-8", newline="\n")
            hostos.replace(tmp, path)
        self.emit("settings")
        return settings


def read_settings(home: Path) -> DesktopSettings:
    """The saved settings; a missing or damaged file counts as the defaults."""
    try:
        return DesktopSettings.model_validate(
            json.loads((home / SETTINGS_FILE).read_text(encoding="utf-8"))
        )
    except (OSError, ValueError, ValidationError):
        return DesktopSettings()


def unknown_password(username: str) -> str:
    """A password nobody knows, that Eve's own rules accept (a random text may by chance hold
    a short account name)."""
    while True:
        value = secrets.token_urlsafe(48)
        try:
            passwords.check_policy(value, username)
        except passwords.WeakPasswordError:
            continue
        return value


def windows_name() -> str:
    """The name of the signed-in Windows account, as Windows spells it."""
    try:
        return os.environ.get("USERNAME") or getpass.getuser()
    except (OSError, KeyError):
        return ""


def account_name(name: str | None = None) -> str:
    """A sign-in name made from the Windows account's: Eve's are 3 to 64 of ``a-z 0-9 . _``
    ("Nguyễn Văn Đức" becomes "nguyen.van.duc")."""
    text = (windows_name() if name is None else name).strip().lower().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9._]+", ".", text).strip("._")[:64]
    return text if len(text) >= 3 else f"eve.{text}" if text else "eve"
