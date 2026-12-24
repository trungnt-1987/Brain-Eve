# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""How much Eve does at the same time while nobody waits for it.

On a server there is no limit beyond each part's own. On a personal computer (ADR 0027) the
owner picks a level, and scheduled jobs and team jobs then take turns, so that Eve never makes
the computer slow. A chat, a "run now" and everything else the owner is looking at never wait.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import deque
from collections.abc import AsyncIterator


class Turns:
    """At most ``limit`` at once, first come first served; 0 means no limit. The limit may
    change while some run."""

    def __init__(self, limit: int = 0) -> None:
        self.limit = limit
        self.running = 0
        self._waiting: deque[asyncio.Future[None]] = deque()

    def _full(self) -> bool:
        return bool(self.limit) and self.running >= self.limit

    def _call_next(self) -> None:
        while self._waiting and not self._full():
            turn = self._waiting.popleft()
            if not turn.done():
                self.running += 1
                turn.set_result(None)

    def change(self, limit: int) -> None:
        """Set another limit, from the event loop's thread."""
        self.limit = limit
        self._call_next()

    @contextlib.asynccontextmanager
    async def turn(self) -> AsyncIterator[None]:
        if self._full() or self._waiting:
            turn = asyncio.get_running_loop().create_future()
            self._waiting.append(turn)
            try:
                await turn
            except asyncio.CancelledError:
                if turn.done() and not turn.cancelled():
                    self.running -= 1  # called and cancelled at once: pass the turn on
                    self._call_next()
                raise
        else:
            self.running += 1
        try:
            yield
        finally:
            self.running -= 1
            self._call_next()


#: Scheduled jobs and the work of teams.
background = Turns()

#: Name of the task that writes an answer in a chat, while it does.
ANSWER_TASK = "eve-chat-answer"

#: How much longer than on a server the loops wait that only look whether something is there to
#: do. Each look wakes the processor; on a laptop many of them cost battery.
slower = 1.0


def look_again(seconds: float) -> float:
    return seconds * slower
