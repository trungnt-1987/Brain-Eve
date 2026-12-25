# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Start one program with hard limits: ``python -I -B -m eve.meetings.limited <program> <args>``.

The limits are set here, in the new process, right before it becomes the program. Setting them
from the server with ``preexec_fn`` is not safe while other threads run.
"""

from __future__ import annotations

import os
import sys

MEMORY_BYTES = 1024 * 1024 * 1024
#: Three hours of sound take one to two minutes; a slow machine gets far more.
CPU_SECONDS = 1800
OPEN_FILES = 64


def limit(memory: int = MEMORY_BYTES, cpu: int = CPU_SECONDS, file_size: int = 0) -> None:
    """Cap memory, CPU time, open files and written files (none by default); no memory dump."""
    try:
        import resource  # POSIX only
    except ImportError:  # pragma: no cover - Windows development machines
        return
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
    limit()
    try:
        os.execv(argv[0], argv)  # noqa: S606  # nosec B606  # fixed argv, no shell
    except OSError:
        return 69


if __name__ == "__main__":  # pragma: no cover - exercised through eve.meetings.audio
    raise SystemExit(main(sys.argv[1:]))
