# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Agent steps that run as a slot's user after its job has stopped.

* ``killall``: ``kill(-1, SIGKILL)`` stops every process of this user except this one.
* ``gather``: read the files a request named, walking from the job folder one component at a
  time without following links; only regular files with one link and within the byte limits.
  The JSON request comes on stdin, ``{path: {"b64": ...} | {"error": ...}}`` goes to stdout.
* ``clean <job>``: remove everything this user owns in the job folder, in ``/dev/shm`` and
  ``/dev/mqueue``, and its System V IPC objects; exit 1 when something could not be removed.
"""

from __future__ import annotations

import base64
import contextlib
import errno
import json
import os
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


def _wipe_dir(top: str) -> None:
    """Empty a folder this user owns, however deep or locked the tree inside is.

    No recursion and no open folder per level (a job may nest folders thousands deep and
    ``chmod 000`` them; security review 2F, finding 3): the sub-folders of each child are moved
    up next to it, so the tree flattens while it is removed.
    """
    me = os.getuid()
    with contextlib.suppress(OSError):
        os.chmod(top, 0o700)  # the job may have locked its own top folder too  # nosemgrep
    top_fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(top_fd).st_uid != me:
            return
        os.fchmod(top_fd, 0o700)  # nosemgrep
        counter = 0
        while True:
            names = os.listdir(top_fd)
            if not names:
                return
            progress = False
            for name in names:
                try:
                    st = os.stat(name, dir_fd=top_fd, follow_symlinks=False)
                except OSError:
                    continue
                if not stat.S_ISDIR(st.st_mode):
                    with contextlib.suppress(OSError):
                        os.unlink(name, dir_fd=top_fd)
                        progress = True
                    continue
                if st.st_uid != me:
                    continue
                with contextlib.suppress(OSError):
                    # Every process of this user is dead: nothing can swap it for a link.
                    os.chmod(name, 0o700, dir_fd=top_fd)  # nosemgrep
                try:
                    os.rmdir(name, dir_fd=top_fd)
                    progress = True
                    continue
                except OSError:
                    pass
                try:
                    sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                  dir_fd=top_fd)
                except OSError:
                    continue
                try:
                    for child in os.listdir(sub):
                        with contextlib.suppress(OSError):
                            cst = os.stat(child, dir_fd=sub, follow_symlinks=False)
                            if stat.S_ISDIR(cst.st_mode):
                                # Moving a folder needs write on it (its ".." changes).
                                with contextlib.suppress(OSError):
                                    os.chmod(child, 0o700, dir_fd=sub)  # nosemgrep
                                counter += 1
                                os.rename(child, f".wipe-{counter}", src_dir_fd=sub,
                                          dst_dir_fd=top_fd)
                            else:
                                os.unlink(child, dir_fd=sub)
                            progress = True
                finally:
                    os.close(sub)
            if not progress:
                return
    finally:
        os.close(top_fd)


#: ``ipcrm`` without the binary: (proc file, id column, libc call taking ``(id, IPC_RMID, 0)``).
_IPC = (("shm", "shmid", "shmctl"), ("msg", "msqid", "msgctl"), ("sem", "semid", "semctl"))
IPC_RMID = 0


def _remove_ipc() -> None:
    """Remove the System V shared memory, queues and semaphores this user made or owns, and its
    POSIX queues: they outlive the job and are visible to other jobs (security review 2F, 2)."""
    me = str(os.getuid())
    libc = None
    with contextlib.suppress(OSError):
        import ctypes  # only here, after the job

        libc = ctypes.CDLL(None, use_errno=True)
    for kind, id_col, call in _IPC:
        try:
            lines = Path(f"/proc/sysvipc/{kind}").read_text(encoding="ascii").splitlines()
        except OSError:
            continue
        if not lines or libc is None:
            continue
        head = lines[0].split()
        for line in lines[1:]:
            row = dict(zip(head, line.split(), strict=False))
            if me in (row.get("uid"), row.get("cuid")) and row.get(id_col, "").isdigit():
                if kind == "sem":
                    getattr(libc, call)(int(row[id_col]), 0, IPC_RMID)
                else:
                    getattr(libc, call)(int(row[id_col]), IPC_RMID, None)
    with contextlib.suppress(OSError):
        for entry in Path("/dev/mqueue").iterdir():
            with contextlib.suppress(OSError):
                if entry.lstat().st_uid == int(me):
                    entry.unlink()


def clean(job: str) -> int:
    me = os.getuid()
    root = Path(job)
    left = False
    for top in (root / "work", root / "src"):
        with contextlib.suppress(FileNotFoundError):
            if top.is_symlink() or top.lstat().st_uid != me:
                continue
            _wipe_dir(str(top))
            if any(os.scandir(top)):
                left = True
            # Empty and open, so the agent (root without DAC override) can remove it.
            os.chmod(top, 0o755)  # nosemgrep
    shm = Path("/dev/shm")
    with contextlib.suppress(OSError):
        for entry in shm.iterdir():
            with contextlib.suppress(OSError):
                if entry.lstat().st_uid != me:
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    _wipe_dir(str(entry))
                    entry.rmdir()
                else:
                    entry.unlink()
    _remove_ipc()
    return 1 if left else 0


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
