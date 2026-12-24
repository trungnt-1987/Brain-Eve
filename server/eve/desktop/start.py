# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve desktop``: everything the Docker entrypoint and the installer do, for Windows, in one
process (ADR 0027). The Eve window starts it with its key on standard input and watches it.

In order: folders only this Windows account can open, room on the disk, a restore that waits,
keys (made once, never over existing data), a backup before a newer version changes the data,
migrations (only when something changed) and then the server. What went wrong is written to
``start.json`` as a short code: the window shows the matching sentence.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import shutil
import socket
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
    from eve.core.config import Settings

logger = logging.getLogger(__name__)

#: Exit codes the window understands.
STOPPED, RESTART, CANNOT_START = 0, 75, 78
MIN_FREE_MB = 1024
STATE_FILE = "start.json"
VERSION_FILE = "version.json"
FOLDERS = ("data", "keys", "backups", "logs", "tunnel", "zalo-link", "zalo-data", "work")
KEY_CHARS = 64
#: Idle loops look three times less often than on a server, uvicorn's own twice a second.
SLOWER = 3.0
SERVER_LOOK_S = 0.5


class CannotStartError(Exception):
    """Something the owner can act on. ``reason``: disk, key, newer or data."""

    def __init__(self, reason: str, **details: object) -> None:
        super().__init__(reason)
        self.reason = reason
        self.details = details


def write_state(home: Path, phase: str, **details: object) -> None:
    """What the window reads while it waits, and when the server ended."""
    with contextlib.suppress(OSError):
        tmp = home / f".{STATE_FILE}.tmp"
        tmp.write_text(json.dumps({"phase": phase, **details}), encoding="utf-8", newline="\n")
        os.replace(tmp, home / STATE_FILE)


def environment(home: Path, app: Path, *, port: int, zalo_port: int) -> dict[str, str]:
    """Eve's settings on Windows: what docker-compose.yml sets for the containers."""
    programs = {
        "EVE_WEB_DIR": app / "web",
        "EVE_CODEX_BIN": app / "codex" / "codex.exe",
        "EVE_PIPER_BIN": app / "piper" / "piper.exe",
        "EVE_PIPER_VOICES_DIR": app / "piper" / "voices",
        "EVE_RCLONE_BIN": app / "rclone" / "rclone.exe",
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
        "EVE_LOCAL_URL": f"http://127.0.0.1:{port}",
        "EVE_ZALO_PERSONAL_URL": f"http://127.0.0.1:{zalo_port}",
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
        [str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"], **quiet
    ).stdout
    sid = who.strip().rsplit(",", 1)[-1].strip('" ')
    if not sid.startswith("S-1-"):
        raise OSError("this Windows account has no SID")
    grants = [f"*{who}:(OI)(CI)F" for who in (sid, "S-1-5-18", "S-1-5-32-544")]
    subprocess.run(  # noqa: S603  # nosec B603
        [str(system / "icacls.exe"), str(home), "/inheritance:r", "/grant:r", *grants], **quiet
    )


def prepare(home: Path) -> None:
    """Folders and room on the disk."""
    if not home.exists():
        home.mkdir(parents=True)
        make_private(home)
    for name in FOLDERS:
        (home / name).mkdir(exist_ok=True)
    free = shutil.disk_usage(home).free // 1_048_576
    if free < MIN_FREE_MB:
        raise CannotStartError("disk", free_mb=free, need_mb=MIN_FREE_MB)


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdigit())


def last_version(home: Path) -> str:
    """The version that last opened this data, or empty."""
    try:
        found = json.loads((home / VERSION_FILE).read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return ""
    return found if isinstance(found, str) else ""


def ready_data(settings: Settings, home: Path) -> bool:
    """Keys, backup and migrations. Returns whether a restore was just applied."""
    from eve.backup.restore import apply_pending
    from eve.security import vault

    restored = apply_pending(settings) is not None
    key = settings.resolved_master_key_file
    core_db = settings.data_dir / "core.db"
    before = last_version(home)
    if not key.exists():
        if core_db.exists():
            # A new key would make every saved password and token unreadable for good.
            raise CannotStartError("key")
        vault.init_master_key(key)
    if core_db.exists() and before and _number(before) > _number(__version__):
        raise CannotStartError("newer", data=before, program=__version__)
    if core_db.exists() and before == __version__ and not restored:
        return False  # opened by this very version: nothing to migrate
    from eve.__main__ import _backup_service, cmd_db

    if core_db.exists() and not restored:
        write_state(home, "backup")
        service = _backup_service()
        with service.lock():
            service.create(actor="upgrade")
    write_state(home, "upgrade")
    cmd_db(Namespace(action="upgrade", core=False, brain=None, revision=None))
    (home / VERSION_FILE).write_text(
        json.dumps({"version": __version__}), encoding="utf-8", newline="\n"
    )
    return restored


def restore_latest(settings: Settings) -> str:
    """The error screen's "Khôi phục bản sao lưu": put the newest good archive in place at this
    start. What is there now is kept aside, as with a restore from the Backup screen."""
    from eve.backup import restore
    from eve.backup.archive import list_backups

    problem: Exception | None = None
    for item in sorted(
        list_backups(settings.resolved_backup_dir), key=lambda b: b.created, reverse=True
    ):
        try:
            restore.unstage(settings)
            restore.stage(settings, item.path, None, actor="windows", source="local")
            return item.path.name
        except restore.RestoreError as exc:
            problem = exc
    raise CannotStartError("no_backup") from problem


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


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
    from eve.core.errors import EveError

    try:
        yield
    except CannotStartError as exc:
        write_state(home, "failed", reason=exc.reason, **exc.details)
        print(f"eve desktop: cannot start: {exc.reason} {exc.details}", file=sys.stderr)
        raise SystemExit(CANNOT_START) from exc
    except (EveError, OSError, RuntimeError, ValueError) as exc:
        reason = "disk" if isinstance(exc, OSError) and exc.errno == 28 else "data"
        write_state(home, "failed", reason=reason)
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
        write_state(home, "starting")
        zalo_port = free_port()
        os.environ.update(environment(home, app, port=args.port, zalo_port=zalo_port))
        from eve.desktop.host import LEVEL_CODEX_MB, LEVEL_TURNS, read_settings

        level = read_settings(home).level
        load.background.limit = LEVEL_TURNS[level]
        load.slower = SLOWER
        os.environ["EVE_CODEX_POOL_MB"] = str(LEVEL_CODEX_MB[level])
        add_programs(app)
        from eve.core.config import get_settings

        settings = get_settings()
        if args.restore_latest:
            write_state(home, "restore")
            restore_latest(settings)
        restored = ready_data(settings, home)
        import uvicorn

        from eve.app import build_app
        from eve.desktop.helpers import Helpers, tunnel_helper, zalo_helper
        from eve.desktop.host import Desktop

        class Server(uvicorn.Server):
            """Stops when told to, by the pipe or a restore: Windows has no signals to catch."""

            @contextlib.contextmanager
            def capture_signals(self) -> Iterator[None]:
                yield

            async def main_loop(self) -> None:
                step = round(SERVER_LOOK_S * 10)  # uvicorn counts in tenths of a second
                counter = 0
                while not await self.on_tick(counter):
                    await asyncio.sleep(SERVER_LOOK_S)
                    counter = (counter + step) % 864_000

        application, state = build_app(settings)
    core = state.core
    core.desktop = Desktop(key, home, core.auth, port=args.port, start_locked=restored)
    core.push.on_this_computer = core.desktop.notice
    core.helpers = Helpers(
        home / "logs",
        [
            helper
            for helper in (
                zalo_helper(app, home, eve_port=args.port, port=zalo_port),
                tunnel_helper(app, home, eve_port=args.port),
            )
            if Path(helper.argv[-1]).exists()
        ],
    )

    server = Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            server_header=False,
            log_config=None,
            timeout_graceful_shutdown=5,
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
    write_state(home, "serving", port=args.port)
    server.run()
    write_state(home, "stopped" if server.started else "failed", reason="port")
    return code if server.started else CANNOT_START
