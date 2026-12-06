# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Which chat the owner is reading right now, on any device (v0.0.3 Đợt 2, 2E table N4).

A push about a chat ("Eve đã trả lời xong") is pointless while the owner reads that chat, on
this device or another. The service worker only sees the tabs of its own device, so each open
page reports here which chat it shows and whether the owner is in front of it (tab visible, and
the window focused or touched in the last two minutes). A push about a chat is then skipped
while a fresh report says that chat is being read, as ma_nguon-mau's push_presence does (the
code is Eve's own).

Memory only: a restart forgets every tab, which only means the next answer may buzz once. A
report counts for ``FRESH`` seconds; a page reports every 30 seconds while active and says
"inactive" the moment it is hidden.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

FRESH = 75.0
#: A flood of made-up tab ids cannot grow memory without end.
MAX_TABS = 200
SEEN_KEEP = 500
MAX_ID = 64


class Presence:
    """The open pages of the owner, shared by every Brain."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._tabs: dict[str, tuple[str, bool, float]] = {}
        self._seen: dict[str, float] = {}

    def report(self, tab: str, conversation: str | None, active: bool) -> bool:
        """One page says which chat it shows and whether the owner is in front of it. False
        when the tab id is empty."""
        tab = (tab or "").strip()[:MAX_ID]
        if not tab:
            return False
        conv = (conversation or "").strip()[:MAX_ID]
        now = self._clock()
        with self._lock:
            self._tabs.pop(tab, None)
            self._tabs[tab] = (conv, bool(active), now)
            if active and conv:
                self._seen.pop(conv, None)
                self._seen[conv] = now
                while len(self._seen) > SEEN_KEEP:
                    self._seen.pop(next(iter(self._seen)))
            for key in [k for k, (_, _, at) in self._tabs.items() if now - at > FRESH]:
                del self._tabs[key]
            while len(self._tabs) > MAX_TABS:
                self._tabs.pop(next(iter(self._tabs)))
        return True

    def watching(self, conversation: str) -> bool:
        """Some page on some device shows this chat with the owner in front of it."""
        if not conversation:
            return False
        now = self._clock()
        with self._lock:
            return any(
                active and conv == conversation and now - at <= FRESH
                for conv, active, at in self._tabs.values()
            )

    def seen_after(self, conversation: str, ts: float) -> bool:
        """Some page showed this chat to the owner after ``ts`` (since the server started)."""
        with self._lock:
            return self._seen.get(conversation, 0.0) > ts
