# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Smoke test of the eve-sandbox image (v0.0.3 2F), run inside the eve-server image with the
sandbox's socket volume mounted, as in deploy/docker-compose.yml. See smoke.sh."""

from __future__ import annotations

import sys
from pathlib import Path

from eve.sandbox.client import SandboxClient, SandboxJob

PROBE = b"""
import os, socket
print("uid", os.getuid())
try:
    socket.create_connection(("1.1.1.1", 53), timeout=3)
    print("network yes")
except OSError:
    print("network no")
try:
    os.listdir("/scratch")
    print("scratch listable")
except OSError:
    print("scratch hidden")
try:
    s = socket.socket(socket.AF_UNIX)
    s.connect("/run/eve-sandbox/agent.sock")
    print("agent reachable")
except OSError:
    print("agent unreachable")
open("../work/out.txt", "w").write("ok")
"""


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        sys.exit(1)


def main() -> None:
    sock = Path(sys.argv[1] if len(sys.argv) > 1 else "/run/eve-sandbox/agent.sock")
    client = SandboxClient(sock, max_timeout=60)
    status = client.status()
    print(status.as_dict())
    check(status.ok, "agent answers")
    check(bool(status.node), "node is present")

    result = client.run(
        SandboxJob(
            ["python3", "probe.py"],
            inputs={"probe.py": PROBE},
            timeout=30,
            collect=["work/out.txt"],
        )
    )
    print(result.summary())
    out = result.output
    check(result.passed, "probe exits 0")
    uid = int(out.split("uid ", 1)[1].split()[0])
    check(uid >= 20001, f"job runs as its own uid ({uid})")
    check("network no" in out, "no network")
    check("scratch hidden" in out, "other jobs' folders hidden")
    check("agent unreachable" in out, "job cannot reach the agent socket")
    check(result.files.get("work/out.txt") == b"ok", "output file comes back")

    node = client.run(SandboxJob(["node", "-e", "console.log(6*7)"], timeout=30))
    check(node.passed and "42" in node.output, "node runs")

    work = client.run(SandboxJob(["sh", "-c", "echo hi > x && cat x"], cwd="work", timeout=30))
    check(work.passed and "hi" in work.output, "a job may run in its own work folder")

    late = client.run(SandboxJob(["sh", "-c", "sleep 30"], timeout=2))
    check(late.timed_out, "timeout stops the job")
    print("sandbox smoke test passed")


if __name__ == "__main__":
    main()
