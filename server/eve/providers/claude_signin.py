# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Kết nối Claude (EVE-100 part (c), round 14 question B1, as in ma_nguon-mau).

The Claude Code card gets its token without a terminal: Eve runs ``claude setup-token`` inside
its own container, shows the claude.ai sign-in link it prints, types back the code the sign-in
page shows, and keeps the token the command prints (one year). The token goes straight to the
encrypted secret store through the Models service; it never reaches the page or a log.

``setup-token`` draws a full-screen terminal interface and prints nothing without one, so it
runs in a pseudo-terminal (Linux and macOS only), wide enough that the token is never wrapped.
It runs with an empty, throw-away Claude config folder and without any token or API key in its
environment, so it signs in fresh and leaves no login behind. One sign-in runs at a time; a new
one stops the old. Written for Eve, no code copied.
"""

from __future__ import annotations

import contextlib
import importlib.util
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess  # nosec B404  # runs claude setup-token with a fixed argument list
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from eve.core import hostos
from eve.core.errors import EveError

logger = logging.getLogger(__name__)

#: The claude.ai (or Anthropic) sign-in link; any other host is never shown as a link.
SIGNIN_URL = re.compile(
    r"https://(?:[a-z0-9-]+\.)*(?:claude\.ai|claude\.com|anthropic\.com)/"
    r"[^\s\x07\x1b\"'<>]*oauth/authorize\?[^\s\x07\x1b\"'<>]+"
)
#: A long-lived Claude token as ``setup-token`` prints it.
TOKEN = re.compile(r"sk-ant-oat01-[A-Za-z0-9_-]{20,}")
#: Terminal escapes: OSC (titles, hyperlinks), CSI (colours, cursor) and the two-byte ones.
_ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b[@-_]")
#: Cursor moves: the command places each word with one instead of a space.
_MOVES = re.compile(r"\x1b\[[0-9;]*[CGHf]")
#: The target of a terminal hyperlink (OSC 8): never cut by the screen width.
_LINK_TARGET = re.compile(r"\x1b\]8;[^;\x07\x1b]*;([^\x07\x1b]*)(?:\x07|\x1b\\)")
#: The code the sign-in page shows: printable characters only. A line break or a control
#: character would type more than the code into the command, so they are refused.
_CODE = re.compile(r"[\x21-\x7e]{8,1024}")
#: The only server settings the command gets: where programs are, language, time zone and the
#: proxy and CA bundle it needs to reach claude.ai. Never Eve's own (EVE_*) or any key.
_KEEP_ENV = re.compile(
    r"PATH|LANG|LANGUAGE|LC_[A-Z]+|TZ|(?:https?|no|all)_proxy|(?:HTTPS?|NO|ALL)_PROXY"
    r"|SSL_CERT_FILE|SSL_CERT_DIR|NODE_EXTRA_CA_CERTS|REQUESTS_CA_BUNDLE"
)
#: A web address with a name and password in it (``http://user:pass@proxy``).
_USERINFO = re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/@]+@", re.IGNORECASE)
#: What the command says when it does not take a code.
_REFUSED = ("invalid code", "invalid authorization", "oauth error", "error:", "expired", "failed")

COLUMNS, ROWS = 400, 50
START_WAIT_S = 20.0
CODE_WAIT_S = 45.0
#: A sign-in left open longer than this is stopped (its link has run out by then).
SESSION_S = 15 * 60.0
OUTPUT_MAX = 200_000
#: How often the reader looks whether to stop, and how long the command gets to stop.
TICK_S = 0.2
STOP_WAIT_S = 3.0
#: How long ending a sign-in waits for the reader to have cleaned up.
END_WAIT_S = 10.0


def readable(fd: int, timeout: float) -> bool:
    """Whether ``fd`` has something to read within ``timeout`` seconds. ``poll`` rather than
    ``select``: select refuses descriptors numbered 1024 or more, which a busy server reaches
    (the sign-in then ended at once with no link)."""
    return hostos.pipe_ready(fd, timeout)


class SignInUnavailableError(EveError):
    """This server cannot run ``claude setup-token`` (no Claude Code, or no terminal support):
    the owner pastes a token made elsewhere instead."""

    status_code = 409
    code = "models_signin_unavailable"


class SignInFailedError(EveError):
    """The sign-in did not give a token. ``details.reason``: ``no_link``, ``no_session``,
    ``bad_code``, ``refused``, ``timeout`` or ``ended``."""

    status_code = 422
    code = "models_signin_failed"


def supported() -> bool:
    """Whether a pseudo-terminal can be opened here (not on Windows)."""
    if os.name != "posix":
        return False
    return importlib.util.find_spec("pty") is not None


#: Set by Eve for Windows, which fetches Claude Code itself (eve.desktop.claude_code): the program
#: to run, or ``None`` while it has not arrived. No other one is looked for then.
own_cli: Callable[[], str | None] | None = None


def find_cli() -> str | None:
    """The ``claude`` command: the one inside claude-agent-sdk (what the Claude Code card runs),
    else one on the PATH."""
    if own_cli is not None:
        return own_cli()
    spec = importlib.util.find_spec("claude_agent_sdk")
    if spec and spec.origin:
        name = "claude.exe" if os.name == "nt" else "claude"
        bundled = Path(spec.origin).parent / "_bundled" / name
        if bundled.is_file() and os.access(bundled, os.X_OK):
            return str(bundled)
    return shutil.which("claude")


def plain(raw: str) -> str:
    """Terminal output without escapes; a hyperlink keeps its visible text and a cursor move
    counts as a space."""
    return _ESCAPES.sub("", _MOVES.sub(" ", raw))


def sign_in_link(raw: str) -> str:
    """The sign-in link: a hyperlink's target first (whole even on a narrow screen), else the
    visible text."""
    for target in _LINK_TARGET.findall(raw):
        found = SIGNIN_URL.search(target)
        if found:
            return found.group(0)
    found = SIGNIN_URL.search(plain(raw))
    return found.group(0) if found else ""


def printed_token(raw: str, *, finished: bool = False) -> str:
    """The token, once the line that holds it is complete (output comes in pieces and one may
    end inside the token). ``finished``: the command exited, so its last line is complete too."""
    text = plain(raw).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not finished:
        lines = lines[:-1]
    for line in lines:
        found = TOKEN.search(line)
        if found:
            return found.group(0)
    return ""


def clean_code(code: str) -> str:
    """The pasted code without the spaces a copy brings along; refused when it holds anything a
    code never has."""
    value = "".join(code.split())
    if not _CODE.fullmatch(value):
        raise SignInFailedError("this is not a sign-in code", reason="bad_code")
    return value


@dataclass
class _Run:
    proc: subprocess.Popen[bytes]
    fd: int
    home: tempfile.TemporaryDirectory[str]
    started: float
    #: The account whose token this replaces; None adds a new account.
    account: str | None
    label: str
    #: Names this sign-in for the page: a box only ever acts on the sign-in it started.
    id: str = field(default_factory=lambda: secrets.token_urlsafe(12))
    output: str = ""
    link: str = ""
    token: str = ""
    refused: str = ""
    code_sent: bool = False
    #: Set once the sign-in is over: the reader thread then stops the command.
    ended: bool = False
    #: The reader thread owns the terminal and the folder and is the only one to close or
    #: remove them, once. Typing holds this lock and checks ``fd_open``, so a code is never
    #: written to a number the system has meanwhile given to another file.
    fd_lock: threading.Lock = field(default_factory=threading.Lock)
    fd_open: bool = True
    #: The reader thread has finished: the command is gone, the terminal closed, the folder removed.
    done: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class SignInState:
    """What the page shows about the running sign-in. Never the code or the token."""

    state: str  # "idle", "waiting" or "ended"
    link: str = ""
    account: str | None = None
    reason: str = ""
    run: str = ""


class ClaudeSignIn:
    """At most one ``claude setup-token`` at a time, for the Claude Code card."""

    def __init__(
        self,
        *,
        cli: Callable[[], str | None] = find_cli,
        clock: Callable[[], float] = time.monotonic,
        start_wait: float = START_WAIT_S,
        code_wait: float = CODE_WAIT_S,
        session: float = SESSION_S,
    ) -> None:
        self._cli = cli
        self._clock = clock
        self._start_wait = start_wait
        self._code_wait = code_wait
        self._session = session
        self._lock = threading.Lock()
        #: Two starts at once (two tabs, two account rows) take turns: the later one ends the
        #: earlier one, so no command is ever left running unseen.
        self._starting = threading.Lock()
        self._run: _Run | None = None

    def available(self) -> bool:
        return supported() and self._cli() is not None

    # ---- start --------------------------------------------------------------------------

    def start(self, *, account: str | None = None, label: str = "") -> tuple[str, str]:
        """Run ``claude setup-token`` and wait for its sign-in link (blocking). Returns the
        sign-in's id (the page sends it back with the code) and the link."""
        if not supported():
            raise SignInUnavailableError(
                "this server cannot run claude setup-token: paste a token instead"
            )
        cli = self._cli()
        if not cli:
            raise SignInUnavailableError(
                "Claude Code is not installed on the Eve server: paste a token instead"
            )
        with self._starting:
            self.stop()
            run = self._spawn(cli, account, label)
        deadline = self._clock() + self._start_wait
        while self._clock() < deadline:
            with self._lock:
                if run.ended:
                    break
                if run.link or run.token:
                    return run.id, run.link
            if run.done.wait(0.1):
                break
        with self._lock:
            if run.ended:
                raise SignInFailedError("a newer sign-in replaced this one", reason="ended")
            if run.link or run.token:
                return run.id, run.link
            said = _last_words(run.output)
        self._end(run)
        raise SignInFailedError("Claude Code gave no sign-in link", reason="no_link", said=said)

    def _spawn(self, cli: str, account: str | None, label: str) -> _Run:
        import fcntl
        import pty
        import struct
        import termios

        home = tempfile.TemporaryDirectory(prefix="eve-claude-signin-")
        master, slave = pty.openpty()
        with contextlib.suppress(OSError):
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
        # A fresh sign-in only: never a token, key or login the server already holds.
        env = {key: value for key, value in os.environ.items() if _KEEP_ENV.fullmatch(key)}
        env.update(
            TERM="xterm-256color",
            COLUMNS=str(COLUMNS),
            LINES=str(ROWS),
            HOME=home.name,
            CLAUDE_CONFIG_DIR=str(Path(home.name) / ".claude"),
            # Only the sign-in: no update check, no telemetry or other calls on the side.
            DISABLE_AUTOUPDATER="1",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        )
        try:
            proc = subprocess.Popen(  # noqa: S603  # nosec B603  # fixed argv, no shell
                [cli, "setup-token"],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                env=env,
                cwd=home.name,
                start_new_session=True,
                close_fds=True,
            )
        except OSError as exc:
            os.close(master)
            os.close(slave)
            home.cleanup()
            raise SignInUnavailableError(
                f"Claude Code could not start: {type(exc).__name__}"
            ) from exc
        os.close(slave)
        run = _Run(
            proc=proc, fd=master, home=home, started=self._clock(), account=account, label=label
        )
        with self._lock:
            self._run = run
        threading.Thread(
            target=self._read, args=(run,), daemon=True, name="eve-claude-signin"
        ).start()
        return run

    def _read(self, run: _Run) -> None:
        """Collect what the command prints, and stop it once the sign-in is over. Owns the
        terminal and the folder. As in ma_nguon-mau, a sign-in past its time ends when the
        page next asks or the next one starts (Trung, table (c) V2)."""
        stopping: float | None = None
        try:
            while True:
                if stopping is None and run.ended:
                    _signal(run, signal.SIGTERM)
                    stopping = time.monotonic()
                if stopping is not None and time.monotonic() - stopping > STOP_WAIT_S:
                    break
                try:
                    ready = readable(run.fd, TICK_S)
                except (OSError, ValueError):
                    break
                if not ready:
                    continue
                try:
                    chunk = os.read(run.fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                self._take(run, chunk.decode("utf-8", "replace"))
        finally:
            with run.fd_lock:
                run.fd_open = False
                with contextlib.suppress(OSError):
                    os.close(run.fd)
            _reap(run)
            with self._lock:
                if not run.token and not run.ended:
                    run.token = printed_token(run.output, finished=True)
            try:
                run.home.cleanup()
            except OSError:
                logger.warning("the sign-in folder could not be removed", exc_info=sys.exc_info())
            run.done.set()

    def _take(self, run: _Run, text: str) -> None:
        with self._lock:
            if run.ended:
                return
            run.output = (run.output + text)[-OUTPUT_MAX:]
            if not run.link:
                run.link = sign_in_link(run.output)
            if not run.token:
                run.token = printed_token(run.output)
            if run.code_sent and not run.token:
                said = " ".join(plain(text).lower().split())
                if any(word in said for word in _REFUSED):
                    run.refused = _last_words(run.output)

    # ---- the code -----------------------------------------------------------------------

    def send_code(self, code: str, run_id: str) -> tuple[str, str | None, str]:
        """Type the code into the command of sign-in ``run_id`` and wait for the token
        (blocking). Returns the token, the account it replaces (None: a new account) and the
        name for a new account. The command is stopped and its output forgotten either way."""
        value = clean_code(code)
        with self._lock:
            run = self._run
            if run is None or run.ended or not secrets.compare_digest(run.id, run_id):
                raise SignInFailedError(
                    "no sign-in is running: start one first", reason="no_session"
                )
            run.refused = ""
            run.code_sent = True
        if self._expired(run):
            self._end(run)
            raise SignInFailedError("this sign-in has ended: start a new one", reason="ended")
        typed = False
        with run.fd_lock:
            if run.fd_open and not run.ended:
                try:
                    os.write(run.fd, value.encode("ascii"))
                    time.sleep(0.15)
                    os.write(run.fd, b"\r")
                    typed = True
                except OSError:
                    typed = False
        if not typed:
            self._end(run)
            raise SignInFailedError("the code could not be typed", reason="ended")
        deadline = self._clock() + self._code_wait
        while True:
            with self._lock:
                token, refused, ended = run.token, run.refused, run.ended
            if ended:
                raise SignInFailedError("this sign-in was stopped", reason="ended")
            if token:
                self._end(run)
                return token, run.account, run.label
            if refused:
                # The command now waits for Enter and a new sign-in: a new link is the retry.
                self._end(run)
                raise SignInFailedError(
                    "Claude did not take this code", reason="refused", said=refused
                )
            if run.done.is_set():
                self._end(run)
                raise SignInFailedError("the sign-in ended without a token", reason="ended")
            if self._clock() >= deadline:
                self._end(run)
                raise SignInFailedError(
                    "Claude gave no token in time: start a new sign-in", reason="timeout"
                )
            run.done.wait(0.1)

    # ---- state and stop -----------------------------------------------------------------

    def state(self, run_id: str | None = None) -> SignInState:
        """The running sign-in; with ``run_id``, whether that one still waits (a newer
        sign-in or a stop has ended it)."""
        with self._lock:
            run = self._run
        if run is None:
            return SignInState("ended" if run_id else "idle", reason="ended" if run_id else "")
        if run_id is not None and not secrets.compare_digest(run.id, run_id):
            return SignInState("ended", reason="ended")
        if self._expired(run) or (run.done.is_set() and not run.token):
            self._end(run)
            return SignInState("ended", account=run.account, reason="ended")
        return SignInState("waiting", link=run.link, account=run.account, run=run.id)

    def stop(self, run_id: str | None = None) -> None:
        """End the running sign-in (only if it is ``run_id``, when given) and forget its output."""
        with self._lock:
            run = self._run
        if run is None:
            return
        if run_id is not None and not secrets.compare_digest(run.id, run_id):
            return
        self._end(run)

    def _expired(self, run: _Run) -> bool:
        return self._clock() - run.started > self._session

    def _end(self, run: _Run) -> None:
        """Mark the sign-in over and forget its output; the reader thread stops the command,
        closes the terminal and removes the folder. Safe to call more than once."""
        with self._lock:
            if self._run is run:
                self._run = None
            run.ended = True
            run.output = ""
            run.token = ""  # nosec B105  # forget the token, not a password
        if not run.done.wait(END_WAIT_S):
            logger.warning("the sign-in command is slow to stop")


def _signal(run: _Run, sig: signal.Signals) -> None:
    """Signal the command's whole process group, while it has not been reaped (so its number
    cannot belong to another program yet)."""
    if run.proc.poll() is not None:
        return
    try:
        hostos.signal_group(run.proc.pid, sig)
    except OSError:
        with contextlib.suppress(OSError):
            run.proc.send_signal(sig)


def _reap(run: _Run) -> None:
    """Make sure the command is gone: asked politely first, then killed."""
    _signal(run, signal.SIGTERM)
    try:
        run.proc.wait(timeout=STOP_WAIT_S)
    except subprocess.TimeoutExpired:
        _signal(run, hostos.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            run.proc.wait(timeout=STOP_WAIT_S)


def _last_words(raw: str) -> str:
    """What the command said last, without the link, the token or terminal drawing."""
    said: list[str] = []
    for line in plain(raw).replace("\r", "\n").split("\n"):
        line = " ".join(line.split()).strip("│┃|*•·>✗✘- ")
        if len(line) < 4 or not any(ch.isalpha() for ch in line):
            continue
        if SIGNIN_URL.search(line) or TOKEN.search(line) or "sk-ant-" in line:
            continue
        # A proxy address with a name and password never reaches the page.
        said.append(_USERINFO.sub(r"\1***@", line))
    text = " ".join(said[-2:])
    # "Press Enter to retry" speaks to someone at a terminal; on the card a new link is the retry.
    cut = re.search(r"\bpress\s+enter\b", text, re.IGNORECASE)
    return (text[: cut.start()] if cut else text).strip(" .")[:200]
