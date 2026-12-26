# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Smoke test of the eve-sandbox image (v0.0.3 2F), run inside the eve-server image with the
sandbox's socket volume mounted, as in deploy/docker-compose.yml. See smoke.sh."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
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

# SEC3-001: a job that leaves children behind when it ends. They are handed to process 1 of the
# container; until v0.1.27 nobody collected them, so they filled the user's process places and
# every later job of that slot failed with "Cannot fork".
ORPHANS = b"""
import os, time
left = 0
for _ in range(126):
    try:
        if os.fork() == 0:
            time.sleep(1.0)
            os._exit(0)
        left += 1
    except OSError:
        break
print("left", left)
"""
COUNT = b"""
import collections, glob
seen = collections.Counter()
for path in glob.glob("/proc/[0-9]*/stat"):
    try:
        seen[open(path).read().rsplit(")", 1)[1].split()[0]] += 1
    except OSError:
        pass
print("ended", seen["Z"])
"""


# SEC2-01: jobs that take every process they may have, at the same time in every slot. The agent
# must still have places of its own to stop them and to clean up.
HOG = b"""
import os, time
made = 0
while made < 2000:
    try:
        if os.fork() == 0:
            os.setsid()
            while True:  # takes every place that gets free
                try:
                    os.fork()
                except OSError:
                    time.sleep(0.005)
        made += 1
    except OSError:
        break
time.sleep(3)
print("made", made, flush=True)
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

    for turn in (1, 2):  # twice, so that both slots have had such a job
        made = client.run(SandboxJob(["python3", "o.py"], inputs={"o.py": ORPHANS}, timeout=30))
        check(made.passed and "left 1" in made.output, f"a job leaves children behind ({turn})")
    for turn in range(1, 5):  # more jobs than slots: every slot runs a pipeline again
        pipe = client.run(SandboxJob(["sh", "-c", "id -u; echo ok | cat; ls / | wc -l"], timeout=30))
        check(pipe.passed and "ok" in pipe.output, f"the slot still starts processes ({turn})")
    seen = client.run(SandboxJob(["python3", "c.py"], inputs={"c.py": COUNT}, timeout=30))
    check(seen.passed and "ended 0" in seen.output, "no ended process is left uncollected")
    check(client.status().slots == status.slots, "no slot was lost")

    hog = SandboxJob(["python3", "h.py"], inputs={"h.py": HOG}, timeout=30)
    with ThreadPoolExecutor(status.slots) as pool:
        for done in pool.map(client.run, [hog] * status.slots):
            check(done.passed and "made" in done.output, "a job at its process limit ends well")
    for turn in range(status.slots * 2):
        after = client.run(SandboxJob(["sh", "-c", "echo ok | cat"], timeout=30))
        check(after.passed and "ok" in after.output, f"the next job runs ({turn + 1})")
    check(client.status().slots == status.slots, "every slot was cleaned")
    print("sandbox smoke test passed")


if __name__ == "__main__":
    main()
