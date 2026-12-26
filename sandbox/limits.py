# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Set the job's resource limits, then become the command (``exec``).

Runs as the slot's user, already in the job's own process group and empty environment:
``limits.py '<json>' -- <command> [args...]``. Limits can only be lowered by an ordinary user,
so the command cannot raise them again.
"""

from __future__ import annotations

import contextlib
import json
import os
import resource
import shutil
import sys

MB = 1024 * 1024


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        print("usage: limits.py '<json>' -- command [args]", file=sys.stderr)
        return 126
    wanted = json.loads(argv[1])
    cpu = int(wanted.get("cpu", 120))
    # Enter the job's folder as the job's own user, never through a link out of it.
    if wanted.get("cwd"):
        root = os.path.realpath(str(wanted["root"]))
        try:
            os.chdir(os.path.join(root, str(wanted["cwd"])))
        except OSError as exc:
            print(f"eve-sandbox: cannot enter {wanted['cwd']}: {exc.strerror}", file=sys.stderr)
            return 126
        if not os.getcwd().startswith(root + os.sep):
            print("eve-sandbox: the working folder leaves the job", file=sys.stderr)
            return 126
    for limit, value in (
        (resource.RLIMIT_CPU, cpu),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_FSIZE, int(os.environ.get("SANDBOX_FILE_MB", "256")) * MB),
        (resource.RLIMIT_NOFILE, 512),
        (resource.RLIMIT_NPROC, int(wanted.get("nproc", 128))),
    ):
        resource.setrlimit(limit, (value, value))
    os.umask(0o077)
    # No RLIMIT_DATA/RLIMIT_AS: Node (V8) reserves large writable ranges at start and dies
    # under them. The container's memory limit is the bound; when it is hit, the kernel picks
    # the job using the most memory, and the job, never the agent.
    with contextlib.suppress(OSError), open(
        "/proc/self/oom_score_adj", "w", encoding="ascii"
    ) as handle:
        handle.write("1000")
    command = argv[3:]
    found = shutil.which(command[0]) if "/" not in command[0] else command[0]
    if not found:
        print(f"eve-sandbox: command not found: {command[0]}", file=sys.stderr)
        return 127
    try:
        os.execve(found, command, dict(os.environ))  # the sandboxed command itself  # nosemgrep
    except OSError as exc:
        print(f"eve-sandbox: cannot run {command[0]}: {exc.strerror}", file=sys.stderr)
        return 126
    return 0  # not reached


if __name__ == "__main__":
    sys.exit(main(sys.argv))
