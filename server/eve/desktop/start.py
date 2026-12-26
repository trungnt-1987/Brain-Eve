# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve desktop``: everything the Docker entrypoint and the installer do, for Windows, in one
process (ADR 0029). The Eve window starts it with its key on standard input and watches it.

In order: folders only this Windows account can open, room on the disk, Eve's address (taken
before anything else is told where it is), a restore that waits, keys (made once, never over
existing data), a backup before a newer version changes the data, migrations (only when
something changed) and then the server. What went wrong is written to
``start.json`` as a short code: the window shows the matching sentence.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import json
import logging
import os
import shutil
import socket
import sqlite3
import subprocess  # nosec B404  # fixed argv, no shell
import sys
import threading
import time
from argparse import Namespace
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

from eve import __version__
from eve.core import hostos, load

if TYPE_CHECKING:
    from eve.backup.restore import RecoveryFile
    from eve.core.config import Settings
    from eve.core.migrate import Tree

logger = logging.getLogger(__name__)

#: Exit codes the window understands.
STOPPED, RESTART, CANNOT_START = 0, 75, 78
MIN_FREE_MB = 1024
STATE_FILE = "start.json"
VERSION_FILE = "version.json"
#: Says that the folder was closed to other accounts.
PRIVATE_FILE = ".rieng"
TEMP_FOLDER = "tam"
RECOVERY_FILES = "eve-tep-khoa-khoi-phuc-*.json"
FOLDERS = ("data", "keys", "backups", "logs", "tunnel", "zalo-link", "zalo-data", "work")
UPDATES_FOLDER = "updates"
KEY_CHARS = 64
#: Idle loops look three times less often than on a server, uvicorn's own twice a second.
SLOWER = 3.0
SERVER_LOOK_S = 0.5


class CannotStartError(Exception):
    """Something the owner can act on. ``reason``: disk, private, key, newer, no_backup, data."""

    def __init__(self, reason: str, **details: object) -> None:
        super().__init__(reason)
        self.reason = reason
        self.details = details


def write_state(home: Path, phase: str, **details: object) -> None:
    """What the window reads while it waits, and when the server ended."""
    with contextlib.suppress(OSError):
        tmp = home / f".{STATE_FILE}.tmp"
        tmp.write_text(json.dumps({"phase": phase, **details}), encoding="utf-8", newline="\n")
        hostos.replace(tmp, home / STATE_FILE)


def environment(home: Path, app: Path, *, port: int) -> dict[str, str]:
    """Eve's settings on Windows: what docker-compose.yml sets for the containers."""
    programs = {
        "EVE_WEB_DIR": app / "web",
        "EVE_CODEX_BIN": app / "codex" / "codex.exe",
        "EVE_PIPER_BIN": app / "piper" / "piper.py",
        "EVE_PIPER_VOICES_DIR": app / "piper" / "voices",
        "EVE_RCLONE_BIN": app / "rclone" / "rclone.exe",
        "EVE_FFMPEG_BIN": app / "ffmpeg" / "ffmpeg.exe",
    }
    values = {
        "EVE_DATA_DIR": home / "data",
        "EVE_MASTER_KEY_FILE": home / "keys" / "master.key",
        "EVE_BACKUP_DIR": home / "backups",
        "EVE_WORK_ROOTS": home / "work",
        "EVE_TUNNEL_DIR": home / "tunnel",
        "EVE_ZALO_LINK_DIR": home / "zalo-link",
        "EVE_HOST": "127.0.0.1",
        "EVE_PORT": port,
        # Written by eve.desktop.update, read by the bell and the release notes.
        "EVE_UPDATER_STATE_DIR": home / UPDATES_FOLDER,
        "EVE_LOCAL_URL": f"http://127.0.0.1:{port}",
        # Only the window's own address; Remote access adds its own while it is on. Any other
        # name would make a program on this computer look like a visitor from outside.
        "EVE_STRICT_HOSTS": "true",
        "EVE_ALLOWED_HOSTS": "127.0.0.1,localhost",
        "EVE_ALLOWED_ORIGINS": f"http://127.0.0.1:{port},http://localhost:{port}",
        # Remote access: cloudflared runs on this computer and says who is really asking.
        "EVE_TRUSTED_PROXY_HEADER": "CF-Connecting-IP",
        "EVE_TRUSTED_PROXY_CIDRS": "127.0.0.1/32",
        **{name: path for name, path in programs.items() if path.exists()},
    }
    return {name: str(value) for name, value in values.items()}


def add_programs(app: Path) -> None:
    """Git and Claude Code of the package come before anything installed on the computer."""
    folders = [app / "git" / "cmd", app / "python" / "Scripts"]
    found = [str(folder) for folder in folders if folder.is_dir()]
    if found:
        os.environ["PATH"] = os.pathsep.join([*found, os.environ.get("PATH", "")])


def make_private(home: Path) -> None:
    """Only this Windows account, administrators and Windows itself may open the folder, also
    when the user's own folder is shared more widely. Done once, when the folder is made."""
    if sys.platform != "win32":
        home.chmod(0o700)
        return
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    quiet = {"capture_output": True, "text": True, "timeout": 30, "check": True}
    who = subprocess.run(  # noqa: S603  # nosec B603
        # nosemgrep  # Windows' own program, in its own folder
        [str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        **quiet,
    ).stdout
    sid = who.strip().rsplit(",", 1)[-1].strip('" ')
    if not sid.startswith("S-1-"):
        raise OSError("this Windows account has no SID")
    grants = [f"*{who}:(OI)(CI)F" for who in (sid, "S-1-5-18", "S-1-5-32-544")]
    subprocess.run(  # noqa: S603  # nosec B603
        # nosemgrep  # Windows' own program, in its own folder
        [str(system / "icacls.exe"), str(home), "/inheritance:r", "/grant:r", *grants],
        **quiet,
    )


def prepare(home: Path) -> None:
    """Folders and room on the disk."""
    from eve.backup.restore import PENDING, STAGING

    home.mkdir(parents=True, exist_ok=True)
    closed = home / PRIVATE_FILE
    if not closed.exists():
        try:
            make_private(home)
        except (OSError, subprocess.SubprocessError) as exc:
            # Asked again at the next start: never "it worked the second time" while the folder
            # is open to other accounts.
            raise CannotStartError("private", home=str(home)) from exc
        closed.touch()
    for name in FOLDERS:
        (home / name).mkdir(exist_ok=True)
    if not (home / "backups" / PENDING).exists():
        # Half an unpacked backup, from a restore that ran out of room: it would keep Eve shut.
        hostos.rmtree(home / "backups" / STAGING, ignore_errors=True)
    free = shutil.disk_usage(home).free // 1_048_576
    if free < MIN_FREE_MB:
        raise CannotStartError("disk", free_mb=free, need_mb=MIN_FREE_MB)


def own_temp(home: Path) -> Path:
    """An empty folder for files with somebody's data in them, as closed as the data itself."""
    folder = home / TEMP_FOLDER
    hostos.rmtree(folder, ignore_errors=True)  # what a power cut left behind
    folder.mkdir(exist_ok=True)
    return folder


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdigit())


def _history(home: Path) -> dict[str, object]:
    """``version``: the one that last opened this data. ``restored``: a backup was put in place
    and no start finished since. ``saved_for``: the version a backup was already made for."""
    try:
        found = json.loads((home / VERSION_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _remember(home: Path, **values: object) -> None:
    tmp = home / f".{VERSION_FILE}.tmp"
    tmp.write_text(json.dumps(values), encoding="utf-8", newline="\n")
    hostos.replace(tmp, home / VERSION_FILE)


def last_version(home: Path) -> str:
    """The version that last opened this data, or empty."""
    found = _history(home).get("version")
    return found if isinstance(found, str) else ""


def _known(core_db: Path, brains: Path) -> bool:
    """Whether this version of Eve can open these databases: a newer one marks them with a step
    this one has never heard of."""
    from alembic.script import ScriptDirectory

    from eve.core.migrate import alembic_config

    found: list[tuple[Path, Tree]] = [(core_db, "core")]
    found += [(path, "brain") for path in sorted(brains.glob("*/brain.db"))]
    for path, tree in found:
        with contextlib.closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            try:
                rows = db.execute("SELECT version_num FROM alembic_version").fetchall()
            except sqlite3.OperationalError:
                continue  # empty: the migrations fill it
        steps = ScriptDirectory.from_config(alembic_config("sqlite://", tree))
        if not {row[0] for row in rows} <= {step.revision for step in steps.walk_revisions()}:
            return False
    return True


def ready_data(settings: Settings, home: Path) -> bool:
    """Keys, backup and migrations. Returns whether the data comes from a restore that no
    start has finished yet."""
    from eve.backup.restore import PENDING, UNDO, apply_pending, has_key
    from eve.security import vault

    if any((settings.resolved_backup_dir / name).exists() for name in (PENDING, UNDO)):
        # Written down before the data changes: whatever ends this start, the next one still
        # has to migrate it.
        was = _history(home)
        _remember(home, restored=True)
        if apply_pending(settings) is None:
            _remember(home, **was)
    history = _history(home)
    restored, before = history.get("restored") is True, last_version(home)
    key = settings.resolved_master_key_file
    core_db = settings.data_dir / "core.db"
    if not has_key(key):
        if core_db.exists() or any((settings.data_dir / "brains").glob("*/brain.db")):
            # A new key would make every saved password and token unreadable for good.
            raise CannotStartError("key")
        key.unlink(missing_ok=True)
        vault.init_master_key(key)
    if not core_db.exists() and before:
        raise CannotStartError("data")  # it was there: never start over without a word
    newer = bool(before) and _number(before) > _number(__version__)
    if core_db.exists() and (newer or not _known(core_db, settings.data_dir / "brains")):
        # A newer Eve that failed half way left no version of its own.
        raise CannotStartError("newer", data=before if newer else "", program=__version__)
    if core_db.exists() and before == __version__:
        if "saved_for" in history:  # back from a newer Eve: its next try gets a new backup
            _remember(home, version=__version__)
        return False  # opened by this very version: nothing to migrate
    from eve.__main__ import _backup_service, cmd_db

    if core_db.exists() and not restored and history.get("saved_for") != __version__:
        write_state(home, "backup")
        service = _backup_service()
        with service.lock():
            service.create(actor="upgrade")
        # One is enough: tries that fail must not push the older backups out.
        _remember(home, **{**history, "saved_for": __version__})
    write_state(home, "upgrade")
    cmd_db(Namespace(action="upgrade", core=False, brain=None, revision=None))
    _remember(home, version=__version__)
    return restored


def _opens(settings: Settings, staged: Path) -> bool:
    """Whether the keys that will be used really open the unpacked data: a wrong one looks just
    as good, and every saved password would be lost to it."""
    from eve.security.vault import Vault, VaultError

    own = staged / "keys"
    master = own / "master.key" if own.is_dir() else settings.resolved_master_key_file
    brains = own / "brains" if own.is_dir() else settings.brain_keys_dir
    found = [(staged / "data" / "core" / "core.db", master)]
    for path in (staged / "data" / "brains").glob("*/brain.db"):
        found.append((path, brains / f"{path.parent.name}.key"))
    for path, key in found:
        with contextlib.closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            try:
                row = db.execute("SELECT ciphertext FROM secrets LIMIT 1").fetchone()
            except sqlite3.OperationalError:
                continue  # an old backup without that table
        try:
            if row is not None:
                Vault.from_file(key).decrypt(row[0])
        except VaultError:
            return False
    return True


def _recovery(home: Path) -> RecoveryFile | None:
    """The recovery file the owner copied into the data folder, the newest first. It holds every
    key as plain text: from now on it waits in the keys folder, where no tool may read."""
    from eve.backup.restore import RestoreError, read_recovery

    keys = home / "keys"
    for path in [
        *sorted(home.glob(RECOVERY_FILES), reverse=True),
        *sorted(keys.glob(RECOVERY_FILES), reverse=True),
    ]:
        with contextlib.suppress(OSError, RestoreError):
            found = read_recovery(path.read_bytes())
            if path.parent != keys:
                with contextlib.suppress(OSError):
                    hostos.replace(path, keys / path.name)
            return found
    return None


def restore_latest(settings: Settings, home: Path) -> str:
    """The error screen's "Khôi phục bản sao lưu": put the newest good archive in place at this
    start. What is there now is kept aside, as with a restore from the Backup screen."""
    from eve.backup import restore
    from eve.backup.archive import list_backups

    if restore.swapping(settings):
        return ""  # one was cut off half way: this start finishes it first
    recovery = _recovery(home)
    ways: list[RecoveryFile | None] = [recovery] if recovery else []
    if restore.has_key(settings.resolved_master_key_file):
        ways.insert(0, None)  # with the keys that are here
    elif not ways:
        raise CannotStartError("key")
    # A backup that was put in place and still did not start is not tried a second time.
    last = (restore.done(settings) if _history(home).get("restored") is True else None) or {}
    failed, had_keys = str(last.get("archive") or ""), last.get("keys") is True
    problem: Exception | None = None
    items = [
        (item, way)
        for item in list_backups(settings.resolved_backup_dir)  # the newest first
        for way in ways
        if not failed
        or item.path.name < failed
        # ... except with the recovery file, when it was tried without.
        or (item.path.name == failed and way is not None and not had_keys)
    ]
    for item, way in items:
        try:
            restore.unstage(settings)
            info = restore.stage(settings, item.path, way, actor="windows", source="local")
        except restore.RestoreError as exc:
            problem = exc
            continue
        staged = settings.resolved_backup_dir / restore.STAGING / str(info["stamp"])
        data = staged / "data"
        try:
            if _known(data / "core" / "core.db", data / "brains") and _opens(settings, staged):
                return item.path.name
        except (sqlite3.DatabaseError, ValueError) as exc:  # damaged already when it was saved
            problem = exc
        restore.unstage(settings)
    raise CannotStartError("no_backup") from problem


def listen(wanted: int) -> socket.socket:
    """Eve's address: the wanted port, or a free one when another program has it. Taken for good
    before the window hears about it, so that nobody can stand there in Eve's place."""
    problem: OSError | None = None
    for port in [*([wanted] * 10 if wanted else []), 0]:
        found = socket.socket()
        if sys.platform == "win32":
            found.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            found.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            found.bind(("127.0.0.1", port))
            found.listen(128)
        except OSError as exc:  # the last run may still be letting go of it
            found.close()
            problem = exc
            time.sleep(0.1)
            continue
        found.set_inheritable(False)
        return found
    raise CannotStartError("data") from problem


def read_key(source: BinaryIO) -> str:
    """The first line the window writes: its key, 64 hexadecimal digits."""
    line = source.readline(KEY_CHARS + 2).strip().decode("ascii", "replace")
    if len(line) != KEY_CHARS or not set(line) <= set("0123456789abcdef"):
        raise SystemExit("eve desktop is started by the Eve window, not by hand")
    return line


def take_stdin() -> BinaryIO:
    """Standard input for ourselves alone: programs Eve starts must not hold the window's pipe,
    or it would stay open after the server ended."""
    mine = os.dup(0)  # not inherited (PEP 446)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    return os.fdopen(mine, "rb", buffering=0)


@contextlib.contextmanager
def _failures(home: Path) -> Iterator[None]:
    """Turn whatever stopped the start into a short code for the window."""
    from alembic.util import CommandError
    from sqlalchemy.exc import SQLAlchemyError

    from eve.core.errors import EveError

    broken = (EveError, OSError, RuntimeError, ValueError, sqlite3.Error)
    try:
        yield
    except CannotStartError as exc:
        write_state(home, "failed", reason=exc.reason, **exc.details)
        print(f"eve desktop: cannot start: {exc.reason} {exc.details}", file=sys.stderr)
        raise SystemExit(CANNOT_START) from exc
    except (*broken, SQLAlchemyError, CommandError) as exc:
        full = isinstance(exc, OSError) and exc.errno == errno.ENOSPC
        full = full or "database or disk is full" in str(exc)
        if full:
            free = shutil.disk_usage(home).free // 1_048_576
            # What did not fit is gone by now: there must be more room than there is.
            need = max(MIN_FREE_MB, free + MIN_FREE_MB)
            write_state(home, "failed", reason="disk", free_mb=free, need_mb=need)
        else:
            write_state(home, "failed", reason="data")
        logger.exception("eve desktop: cannot start")
        raise SystemExit(CANNOT_START) from exc


def run(args: Namespace) -> int:
    """The command itself. Returns the exit code the window looks at."""
    began = time.monotonic()
    home, app = Path(args.home), Path(args.app)
    pipe = take_stdin()
    key = read_key(pipe)
    os.umask(0o077)
    with _failures(home):
        prepare(home)
        hostos.private_temp = str(own_temp(home))
        write_state(home, "starting")
        door = listen(args.port)
        from eve.desktop.helpers import Helpers, tunnel_helper, zalo_helper
        from eve.desktop.host import LEVEL_CODEX_MB, LEVEL_FILE_MB, LEVEL_TURNS, read_settings

        port = int(door.getsockname()[1])
        os.environ.update(environment(home, app, port=port))

        level = read_settings(home).level
        load.background.limit = LEVEL_TURNS[level]
        load.slower = SLOWER
        os.environ["EVE_CODEX_POOL_MB"] = str(LEVEL_CODEX_MB[level])
        os.environ[hostos.FILE_MEMORY] = str(LEVEL_FILE_MB[level])
        add_programs(app)
        from eve.core.config import get_settings

        settings = get_settings()
        if args.restore_latest:
            write_state(home, "restore")
            restore_latest(settings, home)
        restored = ready_data(settings, home)
        import uvicorn

        from eve.app import build_app
        from eve.chat.routes import max_frame
        from eve.desktop.claude_code import ABOUT_FILE, FOLDER, ClaudeCode, read_about
        from eve.desktop.host import Desktop
        from eve.desktop.update import WindowsUpdates
        from eve.providers import claude_signin

        class Server(uvicorn.Server):
            """Stops when told to, by the pipe or a restore: Windows has no signals to catch."""

            @contextlib.contextmanager
            def capture_signals(self) -> Iterator[None]:
                yield

            async def startup(self, sockets: list[socket.socket] | None = None) -> None:
                await super().startup(sockets)
                if self.started:
                    write_state(home, "serving", port=port)

            async def main_loop(self) -> None:
                step = round(SERVER_LOOK_S * 10)  # uvicorn counts in tenths of a second
                counter = 0
                while not await self.on_tick(counter):
                    await asyncio.sleep(SERVER_LOOK_S)
                    counter = (counter + step) % 864_000
                desktop.ending()
                for info in core.brains.infos():
                    core.brains.get(info.id).jobs.hub.end()

        application, state = build_app(settings)
    core = state.core
    core.desktop = desktop = Desktop(key, home, core.auth, port=port, start_locked=restored)
    core.push.on_this_computer = desktop.notice
    desktop.arriving = core.meetings.arriving
    desktop.updates = WindowsUpdates(
        home,
        app,
        run_setup=lambda path, night: desktop.emit("update", file=path.name, night=night),
        quiet=desktop.quiet,
        recording=desktop.recording,
    )
    about = read_about(app)
    if about is not None:
        desktop.claude = ClaudeCode(about, app.parent / FOLDER)
        claude_signin.own_cli = desktop.claude.program
    elif (app / ABOUT_FILE).exists():  # broken: still no other program in its place
        claude_signin.own_cli = lambda: None
    core.helpers = Helpers(
        home / "logs",
        [
            helper
            for helper in (
                zalo_helper(app, home, eve_port=port, on=core.zalo_on),
                tunnel_helper(app, home, eve_port=port),
            )
            if Path(helper.argv[-1]).exists()
        ],
    )

    server = Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            server_header=False,
            log_config=None,
            timeout_graceful_shutdown=3,
            ws_max_size=max_frame(settings) * 4,  # as ``eve serve``
        )
    )
    code = STOPPED

    def restart() -> None:
        nonlocal code
        code = RESTART
        server.should_exit = True

    hostos.stop_hook = restart

    def watch_window() -> None:
        while pipe.read(64):
            pass
        server.should_exit = True  # the window closed the pipe: it is ending

    threading.Thread(target=watch_window, daemon=True, name="eve-window").start()
    logger.info(
        "eve desktop: ready to serve", extra={"seconds": round(time.monotonic() - began, 1)}
    )
    server.run(sockets=[door])
    if server.started:
        write_state(home, "stopped")
    else:
        write_state(home, "failed", reason="data")
    return code if server.started else CANNOT_START
