# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Agent steps that run as a slot's user after its job has stopped.

* ``killall``: ``kill(-1, SIGKILL)`` stops every process of this user except this one.
* ``gather``: read the files a request named, walking from the job folder one component at a
  time without following links; only regular files with one link and within the byte limits.
  The JSON request comes on stdin, ``{path: {"b64": ...} | {"error": ...}}`` goes to stdout.
* ``clean <job>``: remove everything this user owns in the job folder and in ``/dev/shm``.
"""

from __future__ import annotations

import base64
import contextlib
import errno
import json
import os
import shutil
import signal
import stat
import sys
from pathlib import Path


def killall() -> int:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(-1, signal.SIGKILL)
    return 0


def _read(root_fd: int, rel: str, limit: int) -> bytes:
    parts = rel.split("/")
    fd = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            nxt = os.open(part, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        leaf = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)
    try:
        before = os.fstat(leaf)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise OSError(errno.EINVAL, "not a plain file")
        if before.st_size > limit:
            raise OSError(errno.EFBIG, "too large")
        data = b""
        while len(data) <= before.st_size:
            chunk = os.read(leaf, min(65536, before.st_size + 1 - len(data)))
            if not chunk:
                break
            data += chunk
        after = os.fstat(leaf)
        if (len(data) != before.st_size or after.st_size != before.st_size
                or after.st_ino != before.st_ino or after.st_nlink != 1):
            raise OSError(errno.EAGAIN, "the file changed while it was read")
        return data
    finally:
        os.close(leaf)


def gather() -> int:
    request = json.loads(sys.stdin.buffer.read(1_000_000))
    # O_PATH: the job folder is root's (search only); no link is followed on the way down.
    root_fd = os.open(request["root"], os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    left = int(request["total_max"])
    found: dict[str, object] = {}
    for rel in request["paths"]:
        try:
            data = _read(root_fd, rel, min(int(request["file_max"]), left))
        except FileNotFoundError:
            found[rel] = {"error": "missing"}
            continue
        except OSError as exc:
            found[rel] = {"error": exc.strerror or "could not read"}
            continue
        left -= len(data)
        found[rel] = {"b64": base64.b64encode(data).decode()}
    os.close(root_fd)
    sys.stdout.write(json.dumps(found))
    return 0


def _open_up(path: str, depth: int = 0) -> None:
    """Give this user back every right on its own folders (a job may have chmod'ed them 000)."""
    with contextlib.suppress(OSError):
        os.chmod(path, 0o700)
        if depth > 200:
            return
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    _open_up(entry.path, depth + 1)


def clean(job: str) -> int:
    me = os.getuid()
    root = Path(job)
    for top in (root / "work", root / "src"):
        with contextlib.suppress(OSError):
            if top.is_symlink() or top.lstat().st_uid != me:
                continue
            _open_up(str(top))
            for child in list(top.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    with contextlib.suppress(OSError):
                        child.unlink()
            # Empty and open, so the agent (root without DAC override) can remove it.
            os.chmod(top, 0o755)
    shm = Path("/dev/shm")
    with contextlib.suppress(OSError):
        for entry in shm.iterdir():
            with contextlib.suppress(OSError):
                if entry.lstat().st_uid != me:
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    _open_up(str(entry))
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink()
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "killall":
        return killall()
    if len(argv) >= 2 and argv[1] == "gather":
        return gather()
    if len(argv) >= 3 and argv[1] == "clean":
        return clean(argv[2])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
