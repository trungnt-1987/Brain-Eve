# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Kết nối Claude, step 1: the full claude.ai sign-in (M12 D2-17, as in the latest ma_nguon-mau).

The owner asked for the two steps of the latest sample: step 1 signs Claude Code in with the
whole claude.ai session (what ``claude auth login --claudeai`` keeps), step 2 is the long-lived
token of ``claude setup-token`` (:mod:`eve.providers.claude_signin`), kept as the backup. Runs
use the session first and the token when the session is refused.

Eve runs ``claude auth login --claudeai`` in its own container with plain pipes, shows the
claude.ai link it prints, and types back the code the sign-in page shows. The command keeps the
session in a folder of its own (``CLAUDE_CONFIG_DIR``), one folder per account under
``data/claude-sessions/`` (mode 700). The session is the command's own file: Eve never reads the
tokens in it and never sends them anywhere, it only hands the folder to Claude Code when it runs.
The owner accepted that this file is not encrypted by Eve (card of 03/12/2026).

A sign-in writes into a new folder; only once ``claude auth status`` confirms a claude.ai login
in it does the folder replace the account's old one, so a failed sign-in never loses a working
session. One sign-in runs at a time; a new one stops the old. Written for Eve, no code copied.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import signal
import subprocess  # nosec B404  # runs claude auth with a fixed argument list
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from eve.core import hostos
from eve.providers.claude_signin import (
    _KEEP_ENV,
    SignInFailedError,
    SignInUnavailableError,
    _last_words,
    clean_code,
    find_cli,
    plain,
    readable,
    sign_in_link,
)

logger = logging.getLogger(__name__)

#: Account ids as the Models page makes them: a folder name that can never leave the root.
_ACCOUNT = re.compile(r"^(main|[a-z0-9]{8})$")
#: What the command prints once the session is saved.
_DONE = "login successful"
#: What it prints for a code it does not take.
_REFUSED = ("invalid code", "wasn't accepted", "login failed", "oauth error", "error:")
#: The plan as ``claude auth status`` names it: a short word, shown on the card.
_PLAN = re.compile(r"^[A-Za-z0-9 _-]{1,40}$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,128}$")

START_WAIT_S = 20.0
CODE_WAIT_S = 45.0
STATUS_WAIT_S = 20.0
#: A sign-in left open longer than this is stopped (its link has run out by then).
SESSION_S = 15 * 60.0
OUTPUT_MAX = 100_000
TICK_S = 0.2
STOP_WAIT_S = 3.0
END_WAIT_S = 10.0
#: The file the command keeps the session in, inside the account's folder.
CREDENTIALS = ".credentials.json"


@dataclass(frozen=True)
class LoginStatus:
    """What ``claude auth status`` says about one folder. Never a token."""

    logged_in: bool
    email: str = ""
    plan: str = ""


@dataclass(frozen=True)
class LoginResult:
    """A finished sign-in: its folder is waiting for :meth:`ClaudeSessions.adopt`."""

    folder: Path
    account: str | None
    label: str
    email: str
    plan: str


def _env(folder: Path) -> dict[str, str]:
    """Only what the command needs: never Eve's own settings, a key or a token, so the CLI
    can only use the session in ``folder``."""
    env = {key: value for key, value in os.environ.items() if _KEEP_ENV.fullmatch(key)}
    env.update(hostos.system_env(folder))
    env.update(
        HOME=str(folder),
        CLAUDE_CONFIG_DIR=str(folder),
        # Nothing to open on a server: the link goes to the page instead.
        BROWSER="true",
        DISABLE_AUTOUPDATER="1",
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
    )
    return env


def _plan_name(raw: object) -> str:
    value = str(raw or "").strip()
    if not _PLAN.fullmatch(value):
        return ""
    return value[:1].upper() + value[1:]


class ClaudeSessions:
    """The folders of the claude.ai sessions, one per Claude Code account."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _ready(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            self.root.chmod(0o700)

    def folder(self, account: str) -> Path:
        if not _ACCOUNT.fullmatch(account):
            raise ValueError("bad account id")
        return self.root / account

    def has(self, account: str) -> bool:
        """Whether the account has a saved session (the command's file is there)."""
        try:
            return (self.folder(account) / CREDENTIALS).is_file()
        except ValueError:
            return False

    def stamp(self, account: str) -> tuple[int, int] | None:
        """Changes whenever the command writes the session again (a new sign-in, a refresh)."""
        try:
            info = (self.folder(account) / CREDENTIALS).stat()
        except (OSError, ValueError):
            return None
        return (info.st_mtime_ns, info.st_size)

    def new_folder(self) -> Path:
        """An empty folder for a sign-in, mode 700."""
        self._ready()
        folder = self.root / f".login-{secrets.token_hex(8)}"
        folder.mkdir(mode=0o700)
        return folder

    def adopt(self, folder: Path, account: str) -> None:
        """Make the signed-in ``folder`` the account's session, replacing an older one."""
        target = self.folder(account)
        if folder.parent != self.root or not folder.name.startswith(".login-"):
            raise ValueError("not a sign-in folder")
        if not folder.is_dir():
            raise FileNotFoundError("the sign-in folder is gone")
        old = self.root / f".old-{account}-{secrets.token_hex(4)}"
        moved = target.exists()
        if moved:
            hostos.replace(target, old)
        try:
            hostos.replace(folder, target)
        except OSError:
            if moved:
                hostos.replace(old, target)  # the working session stays
            raise
        hostos.rmtree(old, ignore_errors=True)

    def remove(self, account: str) -> None:
        with contextlib.suppress(ValueError):
            hostos.rmtree(self.folder(account), ignore_errors=True)

    def discard(self, folder: Path) -> None:
        if folder.parent == self.root and folder.name.startswith(".login-"):
            hostos.rmtree(folder, ignore_errors=True)

    def clean(self, older_than: float = SESSION_S + 60) -> None:
        """Remove what a stopped server left behind (unfinished sign-ins, replaced sessions).
        Only entries older than any sign-in can be, so a sign-in running in the server is
        never touched when an ``eve`` command starts."""
        if not self.root.is_dir():
            return
        now = time.time()
        for path in self.root.iterdir():
            if not path.name.startswith((".login-", ".old-")):
                continue
            with contextlib.suppress(OSError):
                if now - path.lstat().st_mtime > older_than:
                    hostos.rmtree(path, ignore_errors=True)


def read_status(cli: str, folder: Path, *, timeout: float = STATUS_WAIT_S) -> LoginStatus:
    """Ask ``claude auth status`` about ``folder``. A claude.ai login counts only when the
    command's session file is there and the CLI names the account's email."""
    if not (folder / CREDENTIALS).is_file():
        return LoginStatus(False)
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603  # fixed argv, no shell
            [cli, "auth", "status", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_env(folder),
            cwd=str(folder),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return LoginStatus(False)
    out = done.stdout or ""
    start = out.find("{")
    try:
        data = json.loads(out[start:]) if start >= 0 else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data.get("loggedIn"):
        return LoginStatus(False)
    email = str(data.get("email") or "")
    if not _EMAIL.fullmatch(email):
        return LoginStatus(False)
    return LoginStatus(True, email=email, plan=_plan_name(data.get("subscriptionType")))


@dataclass
class _Run:
    proc: subprocess.Popen[bytes]
    folder: Path
    started: float
    account: str | None
    label: str
    id: str = field(default_factory=lambda: secrets.token_urlsafe(12))
    output: str = ""
    link: str = ""
    done: bool = False
    refused: str = ""
    code_sent: bool = False
    ended: bool = False
    #: The folder went to :meth:`ClaudeSessions.adopt`: the reader must not remove it.
    kept: bool = False
    stdin_lock: threading.Lock = field(default_factory=threading.Lock)
    #: Runs in a window of its own (Eve for Windows): nothing to read or type.
    window: bool = False
    finished: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class LoginState:
    """What the page shows about the running sign-in. Never the code or a token."""

    state: str  # "idle", "waiting" or "ended"
    link: str = ""
    account: str | None = None
    reason: str = ""
    run: str = ""


class ClaudeLogin:
    """At most one ``claude auth login --claudeai`` at a time, for the Claude Code card."""

    def __init__(
        self,
        sessions: ClaudeSessions,
        *,
        cli: Callable[[], str | None] = find_cli,
        clock: Callable[[], float] = time.monotonic,
        status: Callable[[str, Path], LoginStatus] = read_status,
        start_wait: float = START_WAIT_S,
        code_wait: float = CODE_WAIT_S,
        session: float = SESSION_S,
    ) -> None:
        self.sessions = sessions
        self._cli = cli
        self._clock = clock
        self._status = status
        self._start_wait = start_wait
        self._code_wait = code_wait
        self._session = session
        self._lock = threading.Lock()
        self._starting = threading.Lock()
        self._run: _Run | None = None

    def available(self) -> bool:
        return self._cli() is not None

    # ---- start --------------------------------------------------------------------------

    def start(self, *, account: str | None = None, label: str = "") -> tuple[str, str]:
        """Run the sign-in and wait for its claude.ai link (blocking). Returns the sign-in's
        id (the page sends it back with the code) and the link."""
        cli = self._cli()
        if not cli:
            raise SignInUnavailableError(
                "Claude Code is not installed on the Eve server: use a token instead"
            )
        with self._starting:
            self.stop()
            run = self._spawn(cli, account, label)
        deadline = self._clock() + self._start_wait
        while self._clock() < deadline:
            with self._lock:
                if run.ended:
                    break
                if run.link:
                    return run.id, run.link
            if run.finished.wait(0.1):
                break
        with self._lock:
            if run.ended:
                raise SignInFailedError("a newer sign-in replaced this one", reason="ended")
            if run.link:
                return run.id, run.link
            said = _last_words(run.output)
        self._end(run)
        raise SignInFailedError("Claude Code gave no sign-in link", reason="no_link", said=said)

    def _spawn(self, cli: str, account: str | None, label: str) -> _Run:
        folder = self.sessions.new_folder()
        try:
            proc = subprocess.Popen(  # noqa: S603  # nosec B603  # fixed argv, no shell
                [cli, "auth", "login", "--claudeai"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=_env(folder),
                cwd=str(folder),
                start_new_session=True,
                close_fds=True,
            )
        except OSError as exc:
            self.sessions.discard(folder)
            raise SignInUnavailableError(
                f"Claude Code could not start: {type(exc).__name__}"
            ) from exc
        run = _Run(proc=proc, folder=folder, started=self._clock(), account=account, label=label)
        with self._lock:
            self._run = run
        threading.Thread(
            target=self._read, args=(run,), daemon=True, name="eve-claude-login"
        ).start()
        return run

    def _read(self, run: _Run) -> None:
        """Collect what the command prints (its prompt has no line end, so it reads raw
        pieces), and stop it once the sign-in is over. Owns the process and, unless the
        sign-in was kept, the folder."""
        out = run.proc.stdout
        assert out is not None  # noqa: S101  # nosec B101  # Popen was given stdout=PIPE
        fd = out.fileno()
        stopping: float | None = None
        try:
            while True:
                if stopping is None and run.ended:
                    _signal(run, signal.SIGTERM)
                    stopping = time.monotonic()
                if stopping is not None and time.monotonic() - stopping > STOP_WAIT_S:
                    break
                try:
                    ready = readable(fd, TICK_S)
                except (OSError, ValueError):
                    break
                if not ready:
                    continue
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                self._take(run, chunk.decode("utf-8", "replace"))
        finally:
            _reap(run)
            with contextlib.suppress(OSError):
                out.close()
            with run.stdin_lock:
                if run.proc.stdin is not None:
                    with contextlib.suppress(OSError):
                        run.proc.stdin.close()
            with self._lock:
                if run.proc.returncode == 0 and not run.ended:
                    run.done = True
                keep = run.kept
            if not keep and (run.ended or not run.done):
                self.sessions.discard(run.folder)
            run.finished.set()

    def _take(self, run: _Run, text: str) -> None:
        with self._lock:
            if run.ended:
                return
            run.output = (run.output + text)[-OUTPUT_MAX:]
            if not run.link:
                run.link = sign_in_link(run.output)
            said = " ".join(plain(text).lower().split())
            # The whole output: the success line may come in two pieces.
            if _DONE in " ".join(plain(run.output[-2000:]).lower().split()):
                run.done = True
            elif run.code_sent and any(word in said for word in _REFUSED):
                run.refused = _last_words(run.output)

    # ---- in a window of its own (Eve for Windows, ADR 0029) --------------------------------

    def start_window(self, *, account: str | None = None, label: str = "") -> str:
        """Run the sign-in in Claude Code's own window: it opens the browser and takes the
        answer itself, so there is no code to copy and Eve sees neither link nor answer.
        Returns the sign-in's id; :meth:`finish_window` tells when it is over."""
        cli = self._cli()
        if not cli:
            raise SignInUnavailableError("Claude Code is not installed")
        with self._starting:
            self.stop()
            folder = self.sessions.new_folder()
            env = _env(folder)
            env.pop("BROWSER", None)
            try:
                proc = subprocess.Popen(  # noqa: S603  # nosec B603  # fixed argv, no shell
                    [cli, "auth", "login", "--claudeai"],
                    env=env,
                    cwd=str(folder),
                    close_fds=True,
                    creationflags=hostos.NEW_CONSOLE,
                )
            except OSError as exc:
                self.sessions.discard(folder)
                raise SignInUnavailableError(
                    f"Claude Code could not start: {type(exc).__name__}"
                ) from exc
            run = _Run(
                proc=proc,
                folder=folder,
                started=self._clock(),
                account=account,
                label=label,
                window=True,
            )
            with self._lock:
                self._run = run
            threading.Thread(
                target=self._watch, args=(run,), daemon=True, name="eve-claude-window"
            ).start()
        return run.id

    def _watch(self, run: _Run) -> None:
        """Wait for the window to close, or close it when the sign-in is stopped."""
        while run.proc.poll() is None and not run.ended:
            with contextlib.suppress(subprocess.TimeoutExpired):
                run.proc.wait(timeout=TICK_S)
        _reap(run)
        with self._lock:
            run.done = not run.ended
            keep = run.kept
        if run.ended and not keep:
            self.sessions.discard(run.folder)
        run.finished.set()

    def finish_window(self, run_id: str) -> LoginResult | None:
        """The saved session once the window closed by itself; ``None`` while it is open.
        Raises :class:`SignInFailedError` when it closed without one."""
        with self._lock:
            run = self._run
        if run is None or not run.window or not secrets.compare_digest(run.id, run_id):
            raise SignInFailedError("this sign-in has ended", reason="ended")
        if self._expired(run):
            self._end(run)
            raise SignInFailedError("this sign-in has ended", reason="ended")
        if not run.finished.is_set():
            return None
        return self._confirm(run)

    # ---- the code -----------------------------------------------------------------------

    def send_code(self, code: str, run_id: str) -> LoginResult:
        """Type the code into sign-in ``run_id`` and wait until the session is saved and
        confirmed (blocking). The caller hands the result to :meth:`keep` or :meth:`drop`."""
        value = clean_code(code)
        with self._lock:
            run = self._run
            if run is None or run.ended or not secrets.compare_digest(run.id, run_id):
                raise SignInFailedError(
                    "no sign-in is running: start one first", reason="no_session"
                )
            if run.code_sent:
                # One code per sign-in: a second press must not save the same session twice.
                raise SignInFailedError("a code is already being checked", reason="busy")
            run.refused = ""
            run.code_sent = True
        if self._expired(run):
            self._end(run)
            raise SignInFailedError("this sign-in has ended: start a new one", reason="ended")
        typed = False
        with run.stdin_lock:
            stdin = run.proc.stdin
            if stdin is not None and not stdin.closed and run.proc.poll() is None:
                try:
                    stdin.write(value.encode("ascii") + b"\n")
                    stdin.flush()
                    typed = True
                except OSError:
                    typed = False
        if not typed and not run.done:
            self._end(run)
            raise SignInFailedError("the code could not be typed", reason="ended")
        deadline = self._clock() + self._code_wait
        while True:
            with self._lock:
                done, refused, ended = run.done, run.refused, run.ended
            if ended:
                raise SignInFailedError("this sign-in was stopped", reason="ended")
            if done:
                # The command exits by itself once it saved the session.
                run.finished.wait(STOP_WAIT_S)
                return self._confirm(run)
            if refused:
                self._end(run)
                raise SignInFailedError(
                    "Claude did not take this code", reason="refused", said=refused
                )
            if run.finished.is_set():
                said = _last_words(run.output)
                self._end(run)
                raise SignInFailedError(
                    "the sign-in ended without a session", reason="ended", said=said
                )
            if self._clock() >= deadline:
                self._end(run)
                raise SignInFailedError(
                    "Claude did not answer in time: start a new sign-in", reason="timeout"
                )
            run.finished.wait(0.1)

    def _confirm(self, run: _Run) -> LoginResult:
        cli = self._cli()
        status = self._status(cli, run.folder) if cli else LoginStatus(False)
        if not status.logged_in:
            said = _last_words(run.output)
            self._end(run)
            raise SignInFailedError(
                "Claude said the sign-in worked but no claude.ai session was saved",
                reason="not_saved",
                said=said,
            )
        with self._lock:
            # A stop or a newer sign-in came while Claude was asked: it wins, nothing is kept.
            stopped = run.ended
            if not stopped:
                run.kept = True
                if self._run is run:
                    self._run = None
                run.ended = True
                run.output = ""
        if stopped:
            self.sessions.discard(run.folder)
            raise SignInFailedError("this sign-in was stopped", reason="ended")
        return LoginResult(
            folder=run.folder,
            account=run.account,
            label=run.label,
            email=status.email,
            plan=status.plan,
        )

    def drop(self, result: LoginResult) -> None:
        """Forget a finished sign-in that could not be saved."""
        self.sessions.discard(result.folder)

    # ---- state and stop -----------------------------------------------------------------

    def state(self, run_id: str | None = None) -> LoginState:
        with self._lock:
            run = self._run
        if run is None:
            return LoginState("ended" if run_id else "idle", reason="ended" if run_id else "")
        if run_id is not None and not secrets.compare_digest(run.id, run_id):
            return LoginState("ended", reason="ended")
        if self._expired(run) or (run.finished.is_set() and not run.done):
            self._end(run)
            return LoginState("ended", account=run.account, reason="ended")
        return LoginState("waiting", link=run.link, account=run.account, run=run.id)

    def stop(self, run_id: str | None = None) -> None:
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
        with self._lock:
            if self._run is run:
                self._run = None
            run.ended = True
            run.output = ""
            kept = run.kept
        if not run.finished.wait(END_WAIT_S):
            logger.warning("the claude.ai sign-in command is slow to stop")
        if not kept:
            self.sessions.discard(run.folder)


def _signal(run: _Run, sig: signal.Signals) -> None:
    if run.proc.poll() is not None:
        return
    try:
        hostos.signal_group(run.proc.pid, sig)
    except OSError:
        with contextlib.suppress(OSError):
            run.proc.send_signal(sig)


def _reap(run: _Run) -> None:
    if run.proc.poll() is not None:
        return
    _signal(run, signal.SIGTERM)
    try:
        run.proc.wait(timeout=STOP_WAIT_S)
    except subprocess.TimeoutExpired:
        _signal(run, hostos.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            run.proc.wait(timeout=STOP_WAIT_S)
