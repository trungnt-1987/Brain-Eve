# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Start one program with hard limits: ``python -I -B -m eve.meetings.limited <program> <args>``.

The limits are set here, in the new process, right before it becomes the program. Setting them
from the server with ``preexec_fn`` is not safe while other threads run.

A Windows program cannot become another one: there this process stays, in a job object with the
limits, waits for the program and hands its exit code on. Ending this process ends both.
"""

from __future__ import annotations

import os
import subprocess  # nosec B404  # fixed argv, no shell
import sys

from eve.core import hostos

MEMORY_BYTES = 1024 * 1024 * 1024
#: Three hours of sound take one to two minutes; a slow machine gets far more.
CPU_SECONDS = 1800
OPEN_FILES = 64


def limit(
    memory: int = MEMORY_BYTES, cpu: int = CPU_SECONDS, file_size: int = 0, processes: int = 1
) -> None:
    """Cap memory, CPU time, open files and written files (none by default); no memory dump."""
    if sys.platform == "win32":
        # No cap on open and written files there; ffmpeg is told to write to its output only.
        # `processes` is only for there: here a program that opens files starts none.
        shared = int(os.environ.get(hostos.FILE_MEMORY) or 0) * 1024 * 1024
        hostos.limit_self(min(memory, shared or memory), cpu, processes)
        return
    import resource

    for what, value in (
        (resource.RLIMIT_AS, memory),
        (resource.RLIMIT_CPU, cpu),
        (resource.RLIMIT_NOFILE, OPEN_FILES),
        (resource.RLIMIT_FSIZE, file_size),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(what, (value, value))
    os.nice(10)


def main(argv: list[str]) -> int:
    """Limit this process, then become the program."""
    if not argv or not os.path.isabs(argv[0]):
        return 64
    limit(processes=3)  # this one, the program and the hidden console Windows gives it
    if sys.platform == "win32":
        # The three streams are named, or else Windows does not hand them on.
        quiet = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
        try:
            return subprocess.run(  # noqa: S603  # nosec B603
                argv, stdin=0, stdout=1, stderr=2, creationflags=quiet, check=False
            ).returncode
        except OSError:
            return 69
    try:
        os.execv(argv[0], argv)  # noqa: S606  # nosec B606  # fixed argv, no shell
    except OSError:
        return 69


if __name__ == "__main__":  # pragma: no cover - exercised through eve.meetings.audio
    raise SystemExit(main(sys.argv[1:]))
