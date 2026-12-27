# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Talk to the shared eve-sandbox container (v0.0.3 Đợt 2, PR 2F; V5, Đợt 4 S2).

The sandbox has no network, so eve-server reaches it over a Unix socket in a volume only the
two containers mount (``EVE_SANDBOX_SOCKET``). A job is sent as one JSON line and a tar archive
of its input; the input becomes a fresh folder ``src/`` the command reads (a writable copy when
``writable`` is set, as Team acceptance commands need), next to an empty writable ``work/``.

What comes back is what Đợt 4 S2 asked for: the exit code and the end of the output (4,000
characters by default), plus small files the job was asked to leave in ``work/``.

Everything here is blocking; tools and routes call it with ``asyncio.to_thread``.
"""

from __future__ import annotations

import base64
import io
import json
import os
import socket
import stat
import tarfile
import tempfile
import threading
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from eve.core.errors import EveError
from eve.core.hostos import WINDOWS
from eve.mcp.guard import SecretGuard

#: Default end of the output kept (Đợt 4 S2: "giữ mã thoát + 4000 ký tự cuối").
TAIL = 4000
#: Input the server sends at most (the sandbox has its own limit too).
MAX_INPUT_BYTES = 200 * 1024 * 1024
MAX_INPUT_FILES = 20_000
CONNECT_TIMEOUT = 5.0


class SandboxError(EveError):
    """The sandbox is missing, busy or refused the job; the message says which."""

    code = "sandbox_error"
    status_code = 503


@dataclass(frozen=True)
class SandboxStatus:
    ok: bool
    detail: str = ""
    #: Why it does not answer, as a code the page has a sentence for in each language:
    #: ``windows``, ``not_started``, ``unreachable`` or ``no_answer``.
    reason: str = ""
    python: str = ""
    node: str = ""
    slots: int = 0
    busy: int = 0
    max_timeout: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "detail": self.detail,
            "reason": self.reason,
            "python": self.python,
            "node": self.node,
            "slots": self.slots,
            "busy": self.busy,
            "max_timeout": self.max_timeout,
            "network": False,
        }


@dataclass
class SandboxJob:
    """One command. ``inputs`` maps a path inside ``src/`` to a file or folder on this host,
    or to bytes. ``cwd`` is ``src``, ``work`` or a folder under one of them."""

    argv: list[str]
    inputs: dict[str, Path | bytes] = field(default_factory=dict)
    cwd: str = "src"
    timeout: int = 120
    tail: int = TAIL
    writable: bool = False
    env: dict[str, str] = field(default_factory=dict)
    #: Files to bring back, relative to the job folder (``work/out.json``).
    collect: list[str] = field(default_factory=list)
    #: Folder names never sent (version control, dependencies, caches).
    skip_dirs: frozenset[str] = frozenset({".git", ".hg", ".svn"})


class JobStop:
    """Lets another thread give up a job that runs: the closed connection tells the sandbox,
    which then ends the command."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._stopped = False

    def watch(self, sock: socket.socket) -> None:
        with self._lock:
            self._sock = sock
            if self._stopped:
                self._shut()

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._shut()

    def _shut(self) -> None:
        if self._sock is not None:
            with suppress(OSError):  # the job has ended
                self._sock.shutdown(socket.SHUT_RDWR)


@dataclass(frozen=True)
class SandboxResult:
    exit_code: int | None
    signal: int | None
    timed_out: bool
    seconds: float
    output: str
    truncated: bool
    files: dict[str, bytes]
    file_errors: dict[str, str]

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def summary(self) -> str:
        if self.timed_out:
            head = f"Hết thời gian sau {self.seconds:.0f} giây."
        elif self.signal is not None:
            head = f"Lệnh bị dừng (tín hiệu {self.signal}) sau {self.seconds:.1f} giây."
        else:
            head = f"Mã thoát {self.exit_code}, {self.seconds:.1f} giây."
        cut = " (đầu ra đã cắt, đây là phần cuối)" if self.truncated else ""
        return f"{head}\nĐầu ra{cut}:\n{self.output}"


def _arcname(raw: str) -> str:
    path = PurePosixPath(raw.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(p in ("", ".", "..") for p in path.parts):
        raise SandboxError(f"input path {raw!r} must be a plain relative path")
    return str(path)


#: Secret files (``.env``, private keys ...) of a folder input never travel to the sandbox: the
#: model may read only their names (security review 2F, finding 6).
_SECRETS = SecretGuard()


def build_archive(
    job: SandboxJob, limit: int = MAX_INPUT_BYTES
) -> tempfile.SpooledTemporaryFile[bytes]:
    """The job's input as a tar archive: regular files and folders only (links are left out,
    so nothing outside the chosen folders can travel)."""
    spool = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)  # noqa: SIM115
    count = 0
    size = 0
    with tarfile.open(fileobj=spool, mode="w", format=tarfile.PAX_FORMAT) as tar:

        def add_bytes(name: str, data: bytes) -> None:
            nonlocal count, size
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
            count += 1
            size += len(data)

        def add_file(name: str, path: Path, st: os.stat_result) -> None:
            nonlocal count, size
            info = tarfile.TarInfo(name)
            info.size = st.st_size
            info.mode = 0o755 if st.st_mode & 0o100 else 0o644
            info.mtime = int(st.st_mtime)
            with path.open("rb") as handle:
                tar.addfile(info, handle)
            count += 1
            size += st.st_size

        for raw, source in job.inputs.items():
            name = _arcname(raw)
            if isinstance(source, bytes):
                add_bytes(name, source)
            else:
                for rel, path, st in _walk(source, job.skip_dirs):
                    if count >= MAX_INPUT_FILES:
                        raise SandboxError(f"the input has more than {MAX_INPUT_FILES} files")
                    if size + st.st_size > limit:
                        raise SandboxError(f"the input is larger than {limit // 1048576} MB")
                    if rel and not stat.S_ISDIR(st.st_mode) and _SECRETS.check_path(rel):
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        info = tarfile.TarInfo(f"{name}/{rel}" if rel else name)
                        info.type = tarfile.DIRTYPE
                        info.mode = 0o755
                        tar.addfile(info)
                    else:
                        add_file(f"{name}/{rel}" if rel else name, path, st)
            if size > limit:
                raise SandboxError(f"the input is larger than {limit // 1048576} MB")
    spool.seek(0, os.SEEK_END)
    return spool


def _walk(root: Path, skip: frozenset[str]) -> Iterable[tuple[str, Path, os.stat_result]]:
    st = root.lstat()
    if stat.S_ISREG(st.st_mode):
        yield "", root, st
        return
    if not stat.S_ISDIR(st.st_mode):
        return
    yield "", root, st
    for current, dirs, files in os.walk(root, followlinks=False):
        base = Path(current)
        dirs[:] = sorted(d for d in dirs if d not in skip and not (base / d).is_symlink())
        for name in sorted(dirs):
            path = base / name
            yield path.relative_to(root).as_posix(), path, path.lstat()
        for name in sorted(files):
            path = base / name
            st = path.lstat()
            if stat.S_ISREG(st.st_mode):
                yield path.relative_to(root).as_posix(), path, st


class SandboxClient:
    def __init__(self, socket_path: Path, *, max_timeout: int = 600) -> None:
        self.socket_path = Path(socket_path)
        self.max_timeout = max_timeout

    def _connect(self, timeout: float) -> socket.socket:
        if WINDOWS:
            raise SandboxError(
                "Bản Eve cho Windows chưa chạy được script của kỹ năng.", reason="windows"
            )
        if not self.socket_path.exists():
            raise SandboxError(
                "Hộp cát (eve-sandbox) chưa chạy trên máy chủ này: không có lối kết nối "
                f"{self.socket_path}.",
                reason="not_started",
            )
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(CONNECT_TIMEOUT)
        try:
            sock.connect(str(self.socket_path))
        except OSError as exc:
            sock.close()
            raise SandboxError(
                f"Không kết nối được hộp cát: {exc.strerror or exc}", reason="unreachable"
            ) from exc
        sock.settimeout(timeout)
        return sock

    @staticmethod
    def _reply(sock: socket.socket) -> dict[str, Any]:
        line = sock.makefile("rb").readline(32 * 1024 * 1024)
        if not line:
            raise SandboxError("Hộp cát đóng kết nối mà không trả lời.")
        reply = json.loads(line)
        if not isinstance(reply, dict):
            raise SandboxError("Hộp cát trả lời sai khuôn.")
        if not reply.get("ok"):
            raise SandboxError(f"Hộp cát từ chối: {reply.get('error') or 'không rõ lý do'}")
        return reply

    def status(self) -> SandboxStatus:
        try:
            with self._connect(10) as sock:
                sock.sendall(b'{"op": "status"}\n')
                reply = self._reply(sock)
        except (SandboxError, OSError, ValueError) as exc:
            known = exc.details if isinstance(exc, SandboxError) else {}
            return SandboxStatus(
                ok=False,
                detail=getattr(exc, "message", None) or str(exc),
                reason=str(known.get("reason") or "no_answer"),
            )
        return SandboxStatus(
            ok=True,
            python=str(reply.get("python") or ""),
            node=str(reply.get("node") or ""),
            slots=int(reply.get("slots") or 0),
            busy=int(reply.get("busy") or 0),
            max_timeout=int(reply.get("max_timeout") or 0),
        )

    def run(self, job: SandboxJob, stop: JobStop | None = None) -> SandboxResult:
        timeout = max(1, min(int(job.timeout), self.max_timeout))
        header = {
            "op": "run",
            "argv": job.argv,
            "cwd": job.cwd,
            "timeout": timeout,
            "tail": job.tail,
            "writable": job.writable,
            "env": job.env,
            "collect": job.collect,
        }
        with build_archive(job) as archive:
            header["tar_bytes"] = archive.tell()
            archive.seek(0)
            # The sandbox may wait up to a minute for a free slot, then runs the command.
            with self._connect(timeout + 120) as sock:
                if stop is not None:
                    stop.watch(sock)
                try:
                    # A refusal can come before the whole archive is sent: its reason is waiting.
                    with suppress(BrokenPipeError, ConnectionResetError):
                        sock.sendall(json.dumps(header).encode() + b"\n")
                        while chunk := archive.read(1024 * 1024):
                            sock.sendall(chunk)
                    reply = self._reply(sock)
                except (OSError, ValueError) as exc:
                    raise SandboxError(f"Hộp cát không trả lời: {exc}") from exc
        files: dict[str, bytes] = {}
        errors: dict[str, str] = {}
        for name, item in (reply.get("files") or {}).items():
            if isinstance(item, dict) and isinstance(item.get("b64"), str):
                files[name] = base64.b64decode(item["b64"])
            else:
                errors[name] = str((item or {}).get("error") or "could not read")
        return SandboxResult(
            exit_code=reply.get("exit"),
            signal=reply.get("signal"),
            timed_out=bool(reply.get("timed_out")),
            seconds=float(reply.get("seconds") or 0.0),
            output=str(reply.get("output") or ""),
            truncated=bool(reply.get("truncated")),
            files=files,
            file_errors=errors,
        )
