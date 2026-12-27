# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The few calls that differ between Linux and Windows, in one place (Windows trial, 24/12/2026).

Everything here behaves exactly as before on Linux. On Windows:

- files opened by number are binary: without ``O_BINARY`` the C runtime turns every ``\\n``
  into ``\\r\\n``, which would damage keys, archives and sealed files without any error;
- ``O_NOFOLLOW`` does not exist: :func:`open_fd` looks for a link itself, before and after;
- a program written in Python (Piper of the package) needs the interpreter in front of it;
- one file answers to several names (``GIT~1``, ``name.``): :func:`plain_name` refuses those;
- file locks go through ``msvcrt`` instead of ``fcntl``;
- a child process is stopped together with everything it started through ``taskkill``;
- a child that reads untrusted files caps its own memory and CPU time through a job object,
  the Windows counterpart of ``setrlimit``;
- a file that is being read cannot be replaced: :func:`replace` asks again for a moment;
- folders with read-only files in them (every git vault) can still be deleted;
- child processes keep the variables Windows itself needs (``SYSTEMROOT``...), because
  without them a program cannot open a network connection.
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import signal
import stat
import subprocess  # nosec B404  # fixed argv, no shell
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

WINDOWS = os.name == "nt"
O_BINARY: int = getattr(os, "O_BINARY", 0)
#: On Windows a mark of our own that never reaches the system: :func:`open_fd` acts on it.
O_NOFOLLOW: int = getattr(os, "O_NOFOLLOW", 1 << 30)
O_CLOEXEC: int = getattr(os, "O_CLOEXEC", 0)
#: Unset on Windows, where ``TerminateProcess`` is the only way to end a program.
SIGKILL: signal.Signals = getattr(signal, "SIGKILL", signal.SIGTERM)

#: ``creationflags`` that give a child program a window of its own. Nothing on Linux.
NEW_CONSOLE: int = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

#: What a Windows program needs from the system. No user data and no secret.
_SYSTEM_ENV = (
    "SYSTEMROOT",
    "WINDIR",
    "SYSTEMDRIVE",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
)
_LOCK_POLL_S = 0.05
_HELD_TRIES = 40
#: Other names of a file on Windows: the short one (``GIT~1`` is ``.git``), a device whatever
#: the ending (``nul.md``), a name whose last dots or blanks Windows drops, a data stream.
_SHORT_NAME = re.compile(r"^(?=[^.]{2,8}(\.|$))[^.]*~\d+(\.[^.]{0,3})?$")
_DEVICE = re.compile(
    r"^(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9\u00b9\u00b2\u00b3])\s*(\.|$)", re.I
)
#: Set by Eve for Windows: ends the server the polite way (there is no SIGTERM to catch).
stop_hook: Callable[[], None] | None = None


def stop_self() -> None:
    """Ask this server to stop; whoever started it (Docker, the Eve window) starts it again."""
    if stop_hook is not None:
        stop_hook()
    else:
        os.kill(os.getpid(), signal.SIGTERM)


def plain_name(part: str) -> bool:
    """Whether a file or folder name means only itself. Every check that refuses names (``.git``,
    ``..``, key files) asks this too: on Windows one file answers to several names. Always true
    on Linux, where a name is just bytes."""
    if not WINDOWS:
        return True
    return not (
        part != part.rstrip(". ") or ":" in part or _SHORT_NAME.match(part) or _DEVICE.match(part)
    )


def name_fits(part: str) -> bool:
    """Whether the disk takes a file or folder name this long: Linux counts 255 bytes (86
    Japanese letters), Windows 255 characters, which every check of names already keeps."""
    return WINDOWS or len(part.encode("utf-8", "surrogatepass")) <= 255


def nowhere(posix: str) -> str:
    """A place that does not exist and that nobody else can make, for git's hooks and home. On
    Windows ``/dev/null`` is the folder ``C:\\dev\\null``, which any account may create; a
    folder inside Eve's own Python is as well guarded as Eve's program itself."""
    return (Path(sys.prefix) / "eve-nowhere").as_posix() if WINDOWS else posix


def _is_link(info: os.stat_result) -> bool:
    """A symbolic link, or a junction (which needs no special right on Windows)."""
    tag = getattr(info, "st_reparse_tag", 0)
    return stat.S_ISLNK(info.st_mode) or tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def open_fd(path: str | os.PathLike[str], flags: int, mode: int = 0o600) -> int:
    """``os.open`` that never rewrites line ends and knows ``O_NOFOLLOW`` everywhere."""
    if not WINDOWS or not flags & O_NOFOLLOW:
        return os.open(path, flags | O_BINARY, mode)
    with contextlib.suppress(FileNotFoundError):
        if _is_link(os.lstat(path)):
            raise OSError(errno.ELOOP, "a link is not followed", os.fspath(path))
    fd = os.open(path, (flags & ~O_NOFOLLOW) | O_BINARY, mode)
    try:
        # A link put there in between: the open file is then not the one the name stands for.
        named, opened = os.lstat(path), os.fstat(fd)
        if _is_link(named) or (named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino):
            raise OSError(errno.ELOOP, "a link is not followed", os.fspath(path))
    except BaseException:
        os.close(fd)
        raise
    return fd


def program(path: Path) -> list[str]:
    """The start of a command line for a helper program: itself, or Python for a ``.py`` file
    on Windows, where a file cannot name its own interpreter."""
    if WINDOWS and path.suffix == ".py":
        return [sys.executable, "-I", "-X", "utf8", str(path)]
    return [str(path)]


def lock(fd: int, *, wait: bool = True) -> None:
    """Take the exclusive lock on ``fd``; ``BlockingIOError`` when it is held and not ``wait``.

    The system drops the lock when ``fd`` is closed or the process ends.
    """
    if sys.platform == "win32":
        import msvcrt

        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError as exc:
                if not wait:
                    raise BlockingIOError("the file is locked") from exc
                time.sleep(_LOCK_POLL_S)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)


def signal_group(pid: int, sig: int) -> None:
    """Signal a child started with ``start_new_session=True`` and everything it started.

    Windows has no polite signal for a program without a window: the whole tree is ended.
    """
    if sys.platform == "win32":
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        with contextlib.suppress(subprocess.TimeoutExpired):
            subprocess.run(  # noqa: S603  # nosec B603  # fixed argv, no shell
                # nosemgrep  # Windows' own program, in its own folder
                [str(Path(root) / "System32" / "taskkill.exe"), "/PID", str(pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
    else:
        os.killpg(pid, sig)


def pipe_ready(fd: int, timeout: float) -> bool:
    """Whether the pipe ``fd`` has something to read (or has ended) within ``timeout`` seconds.

    ``poll`` rather than ``select`` on Linux: select refuses descriptors numbered 1024 or more,
    which a busy server reaches. Windows can wait on neither, so the pipe is looked at.
    """
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        handle = ctypes.c_void_p(msvcrt.get_osfhandle(fd))
        waiting = ctypes.c_ulong(0)
        until = time.monotonic() + timeout
        while True:
            peek = ctypes.windll.kernel32.PeekNamedPipe
            if not peek(handle, None, 0, None, ctypes.byref(waiting), None):
                return True  # the other end is closed: reading gives the end of the output
            if waiting.value:
                return True
            if time.monotonic() >= until:
                return False
            time.sleep(_LOCK_POLL_S)
    else:
        import select

        poller = select.poll()
        poller.register(fd, select.POLLIN | select.POLLHUP | select.POLLERR)
        return bool(poller.poll(max(0, int(timeout * 1000))))


def replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
    """``os.replace`` that waits up to two seconds on Windows, where a file cannot be replaced
    while another thread or a virus scanner reads it."""
    for left in reversed(range(_HELD_TRIES if WINDOWS else 1)):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(_LOCK_POLL_S)


def rmtree(path: str | os.PathLike[str], *, ignore_errors: bool = False) -> None:
    """``shutil.rmtree`` that also removes read-only files on Windows.

    Git marks every object read-only, and Windows refuses to delete such a file.
    """
    if not WINDOWS:
        shutil.rmtree(path, ignore_errors=ignore_errors)
        return

    def retry(function: Callable[..., Any], name: str, error: BaseException) -> None:
        try:
            if not isinstance(error, PermissionError):
                raise error
            os.chmod(name, stat.S_IWRITE)
            function(name)
        except OSError:
            if not ignore_errors:
                raise

    shutil.rmtree(path, onexc=retry)


#: Most memory (MB) of one program that opens a recording or a stranger's file, where Eve and
#: all it starts share one limit (Windows). Set by ``eve.desktop.start``.
FILE_MEMORY = "EVE_FILE_MEMORY_MB"
#: How Windows ends a process that used up its CPU time (ERROR_NOT_ENOUGH_QUOTA).
_OUT_OF_TIME = 1816


def ended_by_limit(returncode: int) -> bool:
    """Whether a program did not end by itself: a limit, or whoever stopped it."""
    return returncode == _OUT_OF_TIME if WINDOWS else returncode < 0


def limit_self(memory_bytes: int, cpu_seconds: int, processes: int = 0) -> None:
    """Cap this process's own memory and CPU time on Windows. Does nothing on Linux.

    The process joins a new job object that nothing else can open. The limits stay for as long
    as it lives; a process over the CPU time is ended by Windows. What it starts lives under the
    same limits and ends with it. ``processes``: how many may live at once, this one included
    (0: any number).
    """
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_longlong),  # in 100 ns
            ("job_time", ctypes.c_longlong),
            ("flags", wintypes.DWORD),
            ("min_working_set", ctypes.c_size_t),
            ("max_working_set", ctypes.c_size_t),
            ("active_processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("basic", Basic),
            ("io", ctypes.c_ulonglong * 6),
            ("process_memory", ctypes.c_size_t),
            ("job_memory", ctypes.c_size_t),
            ("peak_process_memory", ctypes.c_size_t),
            ("peak_job_memory", ctypes.c_size_t),
        ]

    process_time, active_process, process_memory, with_me = 0x2, 0x8, 0x100, 0x2000
    extended_info = 9
    limits = Extended()
    limits.basic.flags = process_time | process_memory | with_me
    limits.basic.process_time = cpu_seconds * 10_000_000
    limits.process_memory = memory_bytes
    if processes:
        limits.basic.flags |= active_process
        limits.basic.active_processes = processes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    job = kernel32.CreateJobObjectW(None, None)
    if (
        not job
        or not kernel32.SetInformationJobObject(
            job, extended_info, ctypes.byref(limits), ctypes.sizeof(limits)
        )
        or not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
    ):
        raise ctypes.WinError(ctypes.get_last_error())


#: Where files with a person's own data wait while a program reads them. ``None``: the usual
#: place of the system. Eve for Windows sets a folder only this account may open, emptied at
#: every start: TEMP may be shared there and Windows never tidies it.
private_temp: str | None = None


def bare_env() -> dict[str, str]:
    """For a program that opens a stranger's file: nothing of Eve's own environment."""
    env = {"PATH": default_path(), "LC_ALL": "C.UTF-8", **system_env()}
    if WINDOWS and (most := os.environ.get(FILE_MEMORY)):
        env[FILE_MEMORY] = most
    return env


def bare_folder() -> str:
    """A folder to start such a program in. On Windows ``/`` is the top of a disk where other
    accounts may put files, and programs look for their libraries where they are started."""
    return os.environ.get("SYSTEMROOT", r"C:\Windows") if WINDOWS else "/"


def default_path() -> str:
    """The ``PATH`` for a child process when Eve's own environment has none."""
    if WINDOWS:
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        return os.pathsep.join([str(Path(root) / "System32"), root])
    return "/usr/bin:/bin"


def system_env(home: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """Variables to add to a hand-made child environment. Empty on Linux."""
    if not WINDOWS:
        return {}
    env = {name: os.environ[name] for name in _SYSTEM_ENV if os.environ.get(name)}
    if home is not None:
        # Windows programs read these instead of HOME.
        env["USERPROFILE"] = str(home)
        env["APPDATA"] = str(Path(home) / "AppData" / "Roaming")
        env["LOCALAPPDATA"] = str(Path(home) / "AppData" / "Local")
    return env


def memory_mb() -> tuple[int, int] | None:
    """``(total, available)`` RAM in MB on Windows; ``None`` elsewhere or when unknown."""
    if sys.platform != "win32":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            ("total", ctypes.c_ulonglong),
            ("available", ctypes.c_ulonglong),
            ("total_page", ctypes.c_ulonglong),
            ("available_page", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("available_virtual", ctypes.c_ulonglong),
            ("extended", ctypes.c_ulonglong),
        ]

    status = Status()
    status.length = ctypes.sizeof(Status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.total // 1048576, status.available // 1048576
