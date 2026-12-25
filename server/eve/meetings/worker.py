# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The background workers of all meetings (v0.1.30).

Converting sound keeps a processor busy, so the server does one meeting at a time whatever the
number of Brains. The same loop removes sound and meetings whose time is over. It also serves
paused Brains: pausing stops what Eve does by itself, not a recording the owner just made, and
never the removal of personal data.

Hearing the sound is a second loop: it only waits for the listening service, so a meeting that
was just recorded is saved at once even while a long one is being heard. It sends one stretch at
a time and takes the meetings in the order they were held. Reading the words for the draft and
sending the minutes are loops of their own for the same reason.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Iterable
from datetime import timedelta
from typing import TYPE_CHECKING

from eve.meetings.audio import Converter, StoppedError
from eve.meetings.transcript import Ear

if TYPE_CHECKING:
    from eve.meetings.service import MeetingService

logger = logging.getLogger("eve.meetings")

SWEEP_SECONDS = 6 * 3600
#: Looks for work at least this often, in case a wake-up got lost.
IDLE_SECONDS = 60


class MeetingWorker:
    """Runs from server start to server stop."""

    def __init__(
        self,
        services: Callable[[], Iterable[MeetingService]],
        program: str = "ffmpeg",
        ear: Ear | None = None,
    ) -> None:
        self._services = services
        self._converter = Converter(program)
        self.ear = ear
        self._loop: asyncio.AbstractEventLoop | None = None
        self._events: list[asyncio.Event] = []
        self._words: asyncio.Event | None = None

    def wake(self) -> None:
        """A meeting is waiting (any thread)."""
        loop = self._loop
        if loop is not None:
            with contextlib.suppress(RuntimeError):  # the server is stopping
                for event in self._events:
                    loop.call_soon_threadsafe(event.set)

    def stop(self) -> None:
        """End a running conversion; the meeting is taken up again at the next start."""
        self._converter.stop()
        # Now, not in the thread that converts: the server may be gone before that one is.
        for service in self._services():
            service.give_back()

    def arriving(self, *within: timedelta) -> bool:
        """Whether a meeting of any Brain is being recorded or uploaded right now."""
        return any(service.arriving(*within) for service in self._services())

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
            except Exception:  # one Brain never holds up the others
                logger.exception("sweeping meetings failed")

    async def listen(self) -> bool:
        """One request for every Brain that has something to hear. False when none had."""
        if self.ear is None:
            return False
        busy = False
        for service in list(self._services()):
            try:
                busy = await service.transcripts.step(self.ear) or busy
            except Exception:
                logger.exception("hearing a meeting failed")
        return busy

    async def loop(self) -> None:
        """Background task of the server."""
        self._loop = asyncio.get_running_loop()
        async with asyncio.TaskGroup() as group:
            group.create_task(self._convert_loop())
            group.create_task(self._listen_loop())
            group.create_task(self._read_loop())
            group.create_task(self._send_loop())

    async def _listen_loop(self) -> None:
        event = asyncio.Event()
        self._events.append(event)
        while True:
            event.clear()
            while await self.listen():
                if self._words is not None:
                    self._words.set()  # a meeting may have all its words now
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(event.wait(), IDLE_SECONDS)

    async def read(self) -> bool:
        """One request about the words for every Brain that has some. False when none had."""
        busy = False
        for service in list(self._services()):
            try:
                busy = await service.reviews.step() or busy
            except Exception:
                logger.exception("reading a meeting failed")
        return busy

    async def _read_loop(self) -> None:
        event = self._words = asyncio.Event()
        self._events.append(event)
        while True:
            event.clear()
            while await self.read():
                pass
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(event.wait(), IDLE_SECONDS)

    async def send(self) -> bool:
        """One message of every Brain that has some to send. False when none had."""
        busy = False
        for service in list(self._services()):
            try:
                busy = await service.post.step() or busy
            except Exception:
                logger.exception("sending minutes failed")
        return busy

    async def _send_loop(self) -> None:
        event = asyncio.Event()
        self._events.append(event)
        while True:
            event.clear()
            while await self.send():
                pass
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(event.wait(), IDLE_SECONDS)

    async def _convert_loop(self) -> None:
        event = asyncio.Event()
        self._events.append(event)
        swept = 0.0
        while True:
            event.clear()
            try:
                if not swept or time.monotonic() - swept >= SWEEP_SECONDS:
                    swept = time.monotonic()
                    await asyncio.to_thread(self.sweep)
                await asyncio.to_thread(self.work)
            except Exception:  # pragma: no cover - logged, tried again next round
                logger.exception("the meeting worker failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(event.wait(), IDLE_SECONDS)
