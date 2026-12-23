# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Files Eve writes by itself about all its work: raw logs, never memories (v0.1.29, H5)."""

from __future__ import annotations

#: The daily chat log and the log of the loops mix the work of every project. So does the raw
#: run log of each assistant (``memory/agents/<name>/runs/``).
CHAT_LOG = ("memory", "conversations")
LOOP_LOG = ("loops", "log")


def is_log(path: str) -> bool:
    """Whether the vault-relative ``path`` is in a log Eve writes by itself about all its work."""
    low = [p.casefold() for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if tuple(low[:2]) in (CHAT_LOG, LOOP_LOG):
        return True
    return low[:2] == ["memory", "agents"] and len(low) > 3 and low[3] == "runs"
