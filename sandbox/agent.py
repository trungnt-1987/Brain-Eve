# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""eve-sandbox: run untrusted commands for Eve with no network (v0.0.3 Đợt 2, PR 2F; V5).

One shared container runs this agent. It has no network at all (``network_mode: none``), a
read-only root file system, only the CHOWN, SETUID, SETGID and KILL capabilities and fixed
memory, CPU and process limits. eve-server talks to it over a Unix socket in a volume that only
these two containers mount.

A request is one JSON line followed by a tar archive of the input files. For each job the agent:

1. takes a free slot; each slot has its own user id, so jobs never share files or processes;
2. unpacks the archive into a fresh folder in the size-limited ``/scratch`` tmpfs (the ``data``
   filter: no absolute paths, no ``..``, no links that leave the folder, no devices). The input is
   read-only for the job unless the request asks for a writable copy;
3. starts the command as the slot's user in an empty environment (``PATH``, ``HOME``,
   ``TMPDIR``, ``LANG`` and the allowed names the request passed), in its own process group,
   with resource limits set by :mod:`limits` before ``exec``;
4. keeps only the end of the output (``tail`` characters), and stops the command at the time
   limit;
5. kills every process left under the slot's user id, reads the files the request named (as
   that user, never following links, regular files within a byte limit) and removes the folder.

A job may leave processes behind whose parent is gone. In a container they are handed to
process 1, and a process that has ended stays in the process table (and counts against the
user's and the container's process limits) until its parent collects it. So when the agent is
started as process 1 it splits in two (:func:`become_init`): process 1 only collects ended
processes and passes signals on, and the agent itself runs as its child. After each job the
agent also checks that the slot's user has no process left, ended or not; a slot for which that
does not hold is retired, which restarts the container (SEC3-001).

Only the Python standard library is used, so the image needs nothing from PyPI.
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import grp
import io
import json
import os
import re
import secrets
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

VERSION = "1"
HERE = Path(__file__).resolve().parent
SOCKET = os.environ.get("SANDBOX_SOCKET", "/run/eve-sandbox/agent.sock")
SCRATCH = Path(os.environ.get("SANDBOX_SCRATCH", "/scratch"))
SLOTS = max(1, min(8, int(os.environ.get("SANDBOX_SLOTS", "2"))))
FIRST_UID = int(os.environ.get("SANDBOX_FIRST_UID", "20001"))
#: The group allowed to connect (eve-server's group in its image).
CLIENT_GID = int(os.environ.get("SANDBOX_CLIENT_GID", "10001"))
MAX_TIMEOUT = max(5, min(3600, int(os.environ.get("SANDBOX_MAX_TIMEOUT", "600"))))
MAX_INPUT = max(1, int(os.environ.get("SANDBOX_MAX_INPUT_MB", "200"))) * 1024 * 1024
MAX_MEMBERS = 20_000
HEADER_MAX = 64 * 1024
TAIL_DEFAULT = 4000
TAIL_MAX = 20_000
COLLECT_FILES = 16
COLLECT_FILE_MAX = 2 * 1024 * 1024
COLLECT_TOTAL = 8 * 1024 * 1024
QUEUE_WAIT = 60.0
#: How long a job's leftover processes get to disappear after they were killed.
SETTLE_WAIT = 5.0
#: How often a running job looks whether its caller is still there ("Dừng" in a chat).
GONE_CHECK = 0.5
#: Processes and threads one job may have, and how many of the container's places stay free for
#: the agent, whatever the jobs do (SEC2-01). deploy/docker-compose.yml: ``pids_limit``.
JOB_PROCESSES = 128
AGENT_PROCESSES = 64
#: Exit code that asks Docker for a restart (a fresh /scratch tmpfs): a job left files that
#: could not be removed (security review 2F, finding 3).
EXIT_RESTART = 3
PATH_VALUE = "/usr/local/bin:/usr/bin:/bin"
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
#: Names a request may never set: they change how programs load code or where they write.
ENV_DENY = re.compile(
    r"^(LD_|PYTHON|NODE_|NPM_|DYLD_)|^(PATH|HOME|TMPDIR|TEMP|TMP|SHELL|IFS|BASH_ENV|ENV|LANG|LC_ALL)$"
)
REL = re.compile(r"^(?!/)(?!.*(^|/)\.\.(/|$))[\w .@+=,-]+(/[\w .@+=,-]+){0,15}$")


class JobError(Exception):
    """A request that cannot run; the message goes back to eve-server."""


def job_processes(files: tuple[str, ...] = ("/sys/fs/cgroup/pids.max",
                                            "/sys/fs/cgroup/pids/pids.max")) -> int:
    """The process limit of one job, lower than usual when the container's own limit has no room
    for every slot at once and the agent (an older compose file, many slots)."""
    for file in files:
        with contextlib.suppress(OSError, ValueError):
            room = (int(Path(file).read_text(encoding="ascii")) - AGENT_PROCESSES) // SLOTS
            return max(16, min(JOB_PROCESSES, room))
    return JOB_PROCESSES


# ----------------------------------------------------------------------------------- slots
class Slots:
    def __init__(self, count: int, first_uid: int, same_uid: bool) -> None:
        self.same_uid = same_uid
        self.free = collections.deque(range(count))
        self.cond = threading.Condition()
        self.first_uid = first_uid
        self.busy = 0
        #: Slots whose folder could not be emptied, or whose user still has processes: never
        #: used again until the restart.
        self.retired: set[int] = set()

    def uid(self, slot: int) -> int:
        return os.getuid() if self.same_uid else self.first_uid + slot

    @contextlib.contextmanager
    def take(self):
        deadline = time.monotonic() + QUEUE_WAIT
        with self.cond:
            while not self.free:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise JobError("busy: every sandbox slot is in use")
                self.cond.wait(left)
            slot = self.free.popleft()
            self.busy += 1
        try:
            yield slot
        finally:
            with self.cond:
                if slot not in self.retired:
                    self.free.append(slot)
                self.busy -= 1
                self.cond.notify()

    def retire(self, slot: int) -> None:
        with self.cond:
            self.retired.add(slot)

    def restart_due(self) -> bool:
        """A slot is retired and no job runs any more: time to restart with a clean tmpfs."""
        with self.cond:
            return bool(self.retired) and self.busy == 0


# ------------------------------------------------------------------------------- helpers
def _as_user(uid: int, same_uid: bool, args: list[str], *, data: bytes | None = None,
             timeout: float = 60.0) -> subprocess.CompletedProcess[bytes]:
    """Run trusted agent code (``python3 -I``) as a slot's user, in an empty environment."""
    kwargs: dict[str, Any] = {}
    if not same_uid:
        kwargs = {"user": uid, "group": uid, "extra_groups": []}
    return subprocess.run(  # fixed interpreter and agent code, no shell  # nosemgrep
        [sys.executable, "-I", "-S", *args],
        input=data,
        capture_output=True,
        timeout=timeout,
        env={"PATH": PATH_VALUE, "LANG": "C.UTF-8"},
        check=False,
        **kwargs,
    )


def kill_all(uid: int, same_uid: bool, group: int | None) -> None:
    """Stop every process of the slot's user (``kill(-1)`` from that user)."""
    if group is not None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(group, signal.SIGKILL)
    if same_uid:
        return  # test mode: only the process group, never the agent's own user
    for _ in range(3):
        try:
            _as_user(uid, same_uid, [str(HERE / "helpers.py"), "killall"], timeout=20)
        except (OSError, subprocess.SubprocessError) as exc:
            # No place for one more process, or no memory: the agent does it itself.
            print(f"eve-sandbox: no helper to stop user {uid} ({exc}); stopping it directly",
                  file=sys.stderr, flush=True)
            kill_directly(uid)


def kill_directly(uid: int) -> None:
    """Stop the user's processes one by one, starting none. The user of each is read again once
    the kernel holds on to it, so a number given to another process meanwhile is never hit."""
    for _ in range(3):
        for pid in uid_pids(uid):
            with contextlib.suppress(OSError):
                handle = os.pidfd_open(pid)
                try:
                    if _is_of(pid, uid):
                        signal.pidfd_send_signal(handle, signal.SIGKILL)
                finally:
                    os.close(handle)


def _is_of(pid: int, uid: int, proc: str = "/proc") -> bool:
    try:
        with open(os.path.join(proc, str(pid), "status"), encoding="ascii", errors="replace") as fh:
            for line in fh:
                if line.startswith("Uid:"):
                    return str(uid) in line.split()[1:]
    except (FileNotFoundError, ProcessLookupError):
        pass  # gone meanwhile; any other error means "not known", never "nothing there"
    return False


def uid_pids(uid: int, proc: str = "/proc") -> list[int]:
    """The user's processes, counting those that have ended but were not collected by their
    parent yet: they still take one of the user's process places."""
    pids = [int(entry.name) for entry in os.scandir(proc) if entry.name.isdigit()]
    return [pid for pid in pids if _is_of(pid, uid, proc)]


def settle(uid: int, same_uid: bool, group: int | None, wait: float = SETTLE_WAIT) -> bool:
    """Kill what the slot's user still runs and wait until nothing of it is left in the process
    table. False when something stays: the next job of this slot could not start its own
    processes then, so the slot must not be used again (SEC3-001)."""
    kill_all(uid, same_uid, group)
    if same_uid:
        return True  # test mode: the user is the agent's own
    deadline = time.monotonic() + wait
    again = time.monotonic() + 1.0
    while uid_pids(uid):
        now = time.monotonic()
        if now >= deadline:
            return False
        if now >= again:
            kill_all(uid, same_uid, group)
            again = now + 1.0
        time.sleep(0.02)
    return True


def unpack(blob: io.BufferedIOBase, dest: Path) -> int:
    """Unpack the input archive with the ``data`` filter; returns the number of members."""
    count = 0
    with tarfile.open(fileobj=blob, mode="r|*") as tar:
        for member in tar:
            count += 1
            if count > MAX_MEMBERS:
                raise JobError(f"the input has more than {MAX_MEMBERS} entries")
            try:
                tar.extract(member, dest, filter="data")
            except (tarfile.FilterError, OSError) as exc:
                raise JobError(f"refused input entry {member.name!r}: {exc}") from exc
    return count


def chown_tree(root: Path, uid: int) -> None:
    """Children first: once a folder is the job's (0700), root can no longer look inside."""
    for current, dirs, files in os.walk(root, topdown=False):
        for name in files + dirs:
            os.lchown(os.path.join(current, name), uid, uid)
    os.lchown(root, uid, uid)


def open_tree(root: Path) -> None:
    """A read-only input stays root's but every job may read it (and run what was executable)."""
    for path in [root, *root.rglob("*")]:
        if path.is_symlink():
            continue
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            os.chmod(path, 0o755)  # nosemgrep
        elif stat.S_ISREG(mode):
            os.chmod(path, 0o755 if mode & 0o100 else 0o644)


def env_for(request: dict[str, Any], home: Path) -> dict[str, str]:
    env = {
        "PATH": PATH_VALUE,
        "HOME": str(home),
        "TMPDIR": str(home / "tmp"),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "npm_config_offline": "true",
    }
    extra = request.get("env") or {}
    if not isinstance(extra, dict) or len(extra) > 32:
        raise JobError("env must be an object of at most 32 names")
    for key, value in extra.items():
        if not (isinstance(key, str) and ENV_NAME.match(key)) or ENV_DENY.search(key):
            raise JobError(f"env name {key!r} is not allowed")
        if not isinstance(value, str) or len(value) > 4096 or "\x00" in value:
            raise JobError(f"env value for {key} is not allowed")
        env[key] = value
    return env


def rel_path(raw: Any, what: str) -> str:
    if not isinstance(raw, str) or not REL.match(raw) or raw.startswith("-"):
        raise JobError(f"{what} {raw!r} is not a plain relative path")
    return raw


# ------------------------------------------------------------------------------------ job
def hung_up(conn: socket.socket) -> bool:
    """Whether the caller has closed its connection: nobody waits for this job any more."""
    try:
        ready, _, _ = select.select([conn], [], [], 0)
        return bool(ready) and conn.recv(1, socket.MSG_PEEK) == b""
    except (OSError, ValueError):
        return True


def run_job(request: dict[str, Any], blob: io.BufferedIOBase, slots: Slots,
            gone: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    argv = request.get("argv")
    if not (isinstance(argv, list) and 0 < len(argv) <= 64
            and all(isinstance(a, str) and len(a) <= 4096 and "\x00" not in a for a in argv)):
        raise JobError("argv must be a list of 1 to 64 strings")
    timeout = request.get("timeout", 120)
    if not isinstance(timeout, (int, float)) or not 1 <= timeout <= MAX_TIMEOUT:
        raise JobError(f"timeout must be 1 to {MAX_TIMEOUT} seconds")
    tail = request.get("tail", TAIL_DEFAULT)
    if not isinstance(tail, int) or not 100 <= tail <= TAIL_MAX:
        raise JobError(f"tail must be 100 to {TAIL_MAX}")
    cwd_rel = rel_path(request.get("cwd") or "src", "cwd")
    if cwd_rel.split("/", 1)[0] not in ("src", "work"):
        raise JobError("cwd must be src, work or a folder under one of them")
    writable = bool(request.get("writable"))
    collect = request.get("collect") or []
    if not isinstance(collect, list) or len(collect) > COLLECT_FILES:
        raise JobError(f"collect takes at most {COLLECT_FILES} paths")
    collect = [rel_path(p, "collect path") for p in collect]

    with slots.take() as slot:
        if gone():
            raise JobError("the caller has gone")
        uid = slots.uid(slot)
        # The slot folder is root's and only this slot's group may pass (0710); the name is
        # random too (security review 2F, finding 1: another job guessed a timestamp name).
        job = SCRATCH / f"slot{slot}" / f"job-{secrets.token_hex(16)}"
        group: int | None = None
        started = time.monotonic()
        try:
            job.mkdir(parents=True, mode=0o711)
            src, work = job / "src", job / "work"
            src.mkdir(mode=0o755)
            unpack(blob, src)
            while blob.read(64 * 1024):
                pass  # the padding of the archive: after it only a closed connection is news
            work.mkdir(mode=0o700)
            (work / "tmp").mkdir(mode=0o700)
            if not slots.same_uid:
                chown_tree(work, uid)
                if writable:
                    chown_tree(src, uid)
                else:
                    open_tree(src)
            env = env_for(request, work)
            # limits.py changes into the folder as the job's user: root without
            # DAC_READ_SEARCH cannot enter the job's own 0700 work/ folder.
            limits = json.dumps({
                "cpu": int(timeout) + 5, "cwd": cwd_rel, "root": str(job),
                "nproc": job_processes(),
            })
            kwargs: dict[str, Any] = {}
            if not slots.same_uid:
                kwargs = {"user": uid, "group": uid, "extra_groups": []}
            try:
                proc = subprocess.Popen(  # the job IS the untrusted command, sandboxed  # nosemgrep
                    [sys.executable, "-I", "-S", str(HERE / "limits.py"), limits, "--", *argv],  # nosemgrep
                    cwd=job,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    process_group=0,
                    **kwargs,
                )
            except OSError as exc:
                raise JobError(f"could not start the command: {exc}") from exc
            group = proc.pid
            buffer: collections.deque[bytes] = collections.deque()
            kept = [0, 0]  # bytes kept, bytes seen

            def pump() -> None:
                assert proc.stdout is not None
                for chunk in iter(lambda: proc.stdout.read(4096), b""):
                    kept[1] += len(chunk)
                    buffer.append(chunk)
                    kept[0] += len(chunk)
                    while kept[0] - len(buffer[0]) >= tail * 4:
                        kept[0] -= len(buffer.popleft())

            reader = threading.Thread(target=pump, daemon=True)
            reader.start()
            timed_out = False
            deadline = time.monotonic() + timeout
            while proc.poll() is None and not gone():
                left = deadline - time.monotonic()
                if left <= 0:
                    timed_out = True
                    break
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=min(left, GONE_CHECK))
            kill_all(uid, slots.same_uid, group)
            proc.wait(timeout=10)
            reader.join(timeout=5)
            text = b"".join(buffer).decode("utf-8", "replace")
            files: dict[str, Any] = {}
            if collect:
                files = gather(uid, slots.same_uid, job, collect)
            code = proc.returncode
            return {
                "ok": True,
                "exit": code if code is not None and code >= 0 else None,
                "signal": -code if code is not None and code < 0 else None,
                "timed_out": timed_out,
                "seconds": round(time.monotonic() - started, 2),
                "output": text[-tail:],
                "truncated": kept[1] > len(text[-tail:].encode("utf-8", "replace")),
                "files": files,
            }
        finally:
            # Fail closed: the slot is used again only when both steps say that nothing is left.
            # A step that breaks (no process place, no memory, a time limit) counts as a no.
            if not (_done(slot, "settle", settle, uid, slots.same_uid, group)
                    & _done(slot, "clean", clean, uid, slots.same_uid, job)):
                slots.retire(slot)


def _done(slot: int, name: str, step: Callable[..., bool], *args: Any) -> bool:
    try:
        ok = step(*args)
    except Exception as exc:  # whatever broke, the slot counts as not clean
        print(f"eve-sandbox: {name} broke off: {exc!r}", file=sys.stderr, flush=True)
        ok = False
    if not ok:
        print(f"eve-sandbox: slot {slot} is retired: {name} left something behind",
              file=sys.stderr, flush=True)
    return ok


def gather(uid: int, same_uid: bool, job: Path, paths: list[str]) -> dict[str, Any]:
    request = json.dumps({"root": str(job), "paths": paths, "file_max": COLLECT_FILE_MAX,
                          "total_max": COLLECT_TOTAL}).encode()
    done = _as_user(uid, same_uid, [str(HERE / "helpers.py"), "gather"], data=request)
    if done.returncode != 0:
        return {p: {"error": "could not read"} for p in paths}
    try:
        found = json.loads(done.stdout)
    except ValueError:
        return {p: {"error": "could not read"} for p in paths}
    return found if isinstance(found, dict) else {}


def clean(uid: int, same_uid: bool, job: Path) -> bool:
    """Remove the job folder and the user's IPC objects; False when something was left."""
    done = _as_user(uid, same_uid, [str(HERE / "helpers.py"), "clean", str(job)], timeout=300)
    if done.returncode != 0:
        print(f"eve-sandbox: clean failed: {done.stderr[-500:]!r}", file=sys.stderr, flush=True)
    shutil.rmtree(job, ignore_errors=True)
    if job.exists() or (done.returncode != 0 and not same_uid):
        print(f"eve-sandbox: could not clean {job}; the slot is retired", file=sys.stderr,
              flush=True)
        return False
    return True


# -------------------------------------------------------------------------------- server
def versions() -> dict[str, str]:
    found = {"python": sys.version.split()[0]}
    node = shutil.which("node", path=PATH_VALUE)
    if node:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            out = subprocess.run([node, "--version"], capture_output=True, timeout=10,  # nosemgrep
                                 check=False, env={"PATH": PATH_VALUE})
            found["node"] = out.stdout.decode().strip().lstrip("v")
    return found


class Server:
    def __init__(self, path: str, slots: Slots) -> None:
        self.path = path
        self.slots = slots
        self.versions = versions()

    def handle(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(MAX_TIMEOUT + 120)
            stream = conn.makefile("rb")
            try:
                line = stream.readline(HEADER_MAX + 1)
                if not line.endswith(b"\n"):
                    raise JobError("the request header is missing or too long")
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise JobError("the request must be a JSON object")
                op = request.get("op", "run")
                if op == "status":
                    reply: dict[str, Any] = {
                        "ok": len(self.slots.retired) < SLOTS, "version": VERSION,
                        "slots": SLOTS - len(self.slots.retired), "busy": self.slots.busy,
                        "max_timeout": MAX_TIMEOUT, "max_input_mb": MAX_INPUT // (1024 * 1024),
                        "network": False, **self.versions,
                    }
                elif op == "run":
                    size = request.get("tar_bytes")
                    if not isinstance(size, int) or not 0 <= size <= MAX_INPUT:
                        raise JobError(f"tar_bytes must be 0 to {MAX_INPUT}")
                    blob: io.BufferedIOBase = (
                        Limited(stream, size) if size else io.BytesIO(_empty_tar())
                    )
                    reply = run_job(request, blob, self.slots, lambda: hung_up(conn))
                else:
                    raise JobError(f"unknown op {op!r}")
            except JobError as exc:
                reply = {"ok": False, "error": str(exc)}
            except (ValueError, tarfile.TarError) as exc:
                reply = {"ok": False, "error": f"bad request: {exc}"}
            except Exception as exc:  # one bad job never stops the agent
                print(f"eve-sandbox: job failed: {exc!r}", file=sys.stderr, flush=True)
                traceback.print_exc()
                reply = {"ok": False, "error": f"sandbox error: {type(exc).__name__}"}
            with contextlib.suppress(OSError):
                conn.sendall(json.dumps(reply).encode() + b"\n")
        if not self.slots.same_uid and self.slots.restart_due():
            print("eve-sandbox: restarting for a clean /scratch", file=sys.stderr, flush=True)
            os._exit(EXIT_RESTART)

    def serve(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            server.bind(self.path)
        finally:
            os.umask(old)
        if not self.slots.same_uid:
            os.chown(self.path, 0, CLIENT_GID)
            os.chmod(self.path, 0o660)  # nosemgrep
        server.listen(16)
        print(f"eve-sandbox {VERSION} listening on {self.path} ({SLOTS} slots)", flush=True)
        while True:
            conn, _ = server.accept()
            try:
                threading.Thread(target=self.handle, args=(conn,), daemon=True).start()
            except RuntimeError as exc:  # no place for a thread: this caller only, not the agent
                print(f"eve-sandbox: request refused: {exc}", file=sys.stderr, flush=True)
                conn.close()


class Limited(io.RawIOBase):
    """Exactly ``size`` bytes of the request stream: the archive cannot read past its end."""

    def __init__(self, stream: Any, size: int) -> None:
        self.stream = stream
        self.left = size

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        if self.left <= 0:
            return 0
        chunk = self.stream.read(min(len(buffer), self.left))
        if not chunk:
            raise JobError("the input ended early")
        buffer[: len(chunk)] = chunk
        self.left -= len(chunk)
        return len(chunk)


def _empty_tar() -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w"):
        pass
    return data.getvalue()


def prepare(same_uid: bool) -> None:
    """Folders in the scratch tmpfs: one per slot, owned by root, not listable by jobs."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    for slot in range(SLOTS):
        path = SCRATCH / f"slot{slot}"
        path.mkdir(mode=0o711, exist_ok=True)
        for leftover in path.iterdir():
            shutil.rmtree(leftover, ignore_errors=True)
        if not same_uid:
            # Only this slot's user (its own group) may pass; nobody may list it.
            os.chown(path, 0, FIRST_UID + slot)
            os.chmod(path, 0o710)  # nosemgrep
    if not same_uid:
        with contextlib.suppress(KeyError):
            grp.getgrgid(CLIENT_GID)


def become_init() -> None:
    """Split into process 1 and the agent (SEC3-001). Returns in the agent, a child of process 1.

    Process 1 of a container inherits every process whose parent has gone, and nobody else can
    collect those when they end. The agent cannot do it itself: collecting "any child" would
    also take the exit codes of the jobs it is waiting for. So process 1 does nothing but
    collect, pass SIGTERM and SIGINT on to the agent, and end with the agent's exit code (3
    still asks Docker for a restart). Standard library only: no init program in the image and
    no ``init: true`` in the compose file is needed, so an install updated in place gets the
    fix with the new image alone."""
    # The handlers are in place before the agent exists: a stop signal that comes in the first
    # instants is kept and passed on, never lost (and outside a container never fatal).
    child = 0
    early: list[int] = []

    def forward(signum: int, _frame: Any) -> None:
        if not child:
            early.append(signum)
            return
        with contextlib.suppress(ProcessLookupError):
            os.kill(child, signum)

    before = {s: signal.signal(s, forward) for s in (signal.SIGTERM, signal.SIGINT)}
    agent = os.fork()
    if agent == 0:
        for signum, handler in before.items():
            signal.signal(signum, handler)
        return
    child = agent
    for signum in early:
        forward(signum, None)
    while True:
        try:
            pid, status = os.wait()
        except ChildProcessError:
            os._exit(1)
        if pid == agent:
            code = os.waitstatus_to_exitcode(status)
            os._exit(code if code >= 0 else 128 - code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eve-sandbox")
    parser.add_argument("command", choices=["serve", "status"], nargs="?", default="serve")
    parser.add_argument(
        "--insecure-same-uid",
        action="store_true",
        help="tests only: run jobs as the agent's own user (no isolation between jobs)",
    )
    args = parser.parse_args(argv)
    if args.command == "status":
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(5)
            sock.connect(SOCKET)
            sock.sendall(b'{"op": "status"}\n')
            reply = json.loads(sock.makefile("rb").readline())
        print(json.dumps(reply))
        return 0 if reply.get("ok") else 1
    if os.getuid() != 0 and not args.insecure_same_uid:
        print("eve-sandbox must start as root (it drops to one user id per job)", file=sys.stderr)
        return 2
    if os.getuid() == 0 and args.insecure_same_uid:
        print("--insecure-same-uid is for tests and never runs as root", file=sys.stderr)
        return 2
    if os.getpid() == 1:
        become_init()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    prepare(args.insecure_same_uid)
    Server(SOCKET, Slots(SLOTS, FIRST_UID, args.insecure_same_uid)).serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())


