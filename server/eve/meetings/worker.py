# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The one background worker of all meetings (v0.1.30).

Converting sound keeps a processor busy, so the server does one meeting at a time whatever the
number of Brains. The same loop removes sound and meetings whose time is over. It also serves
paused Brains: pausing stops what Eve does by itself, not a recording the owner just made, and
never the removal of personal data.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from eve.core.errors import EveError
from eve.meetings.audio import Converter, StoppedError

if TYPE_CHECKING:
    from eve.meetings.service import MeetingService

logger = logging.getLogger("eve.meetings")

SWEEP_SECONDS = 6 * 3600
#: Looks for work at least this often, in case a wake-up got lost.
IDLE_SECONDS = 60


class MeetingWorker:
    """Runs from server start to server stop."""

    def __init__(
        self, services: Callable[[], Iterable[MeetingService]], program: str = "ffmpeg"
    ) -> None:
        self._services = services
        self._converter = Converter(program)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._event: asyncio.Event | None = None

    def wake(self) -> None:
        """A meeting is waiting (any thread)."""
        loop, event = self._loop, self._event
        if loop is not None and event is not None:
            with contextlib.suppress(RuntimeError):  # the server is stopping
                loop.call_soon_threadsafe(event.set)

    def stop(self) -> None:
        """End a running conversion; the meeting is taken up again at the next start."""
        self._converter.stop()

    def work(self) -> None:
        """Process every waiting meeting."""
        for service in self._services():
            try:
                while service.process_next(self._converter):
                    pass
            except StoppedError:
                return
            except Exception:
                logger.exception("processing a meeting failed")

    def sweep(self) -> None:
        """Remove what is over in every Brain."""
        for service in self._services():
            try:
                changed = service.sweep()
                if changed:
                    logger.info("meetings swept", extra={"count": changed})
            except (EveError, OSError):
                logger.exception("sweeping meetings failed")

    async def loop(self) -> None:
        """Background task of the server."""
        self._loop = asyncio.get_running_loop()
        self._event = asyncio.Event()
        swept = 0.0
        while True:
            self._event.clear()
            try:
                if not swept or time.monotonic() - swept >= SWEEP_SECONDS:
                    swept = time.monotonic()
                    await asyncio.to_thread(self.sweep)
                await asyncio.to_thread(self.work)
            except Exception:  # pragma: no cover - logged, tried again next round
                logger.exception("the meeting worker failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._event.wait(), IDLE_SECONDS)
