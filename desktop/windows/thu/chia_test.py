# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Split the server's test files into shards of about the same size, one path per line.

Usage (in ``server``): python chia_test.py <shard, from 1> <number of shards>
The updater tests are left out: ``deploy/updater`` is a Linux service and the Windows app is
updated by the Microsoft Store.
"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    shard, count = int(sys.argv[1]), int(sys.argv[2])
    files = [
        p for p in Path("tests").glob("test_*.py") if not p.name.startswith("test_eve_updater")
    ]
    files.sort(key=lambda p: (-p.stat().st_size, p.name))
    loads = [0] * count
    mine: list[Path] = []
    for path in files:
        lightest = loads.index(min(loads))
        loads[lightest] += path.stat().st_size
        if lightest == shard - 1:
            mine.append(path)
    print("\n".join(p.as_posix() for p in sorted(mine)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
