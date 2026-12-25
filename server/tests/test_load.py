# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Background work takes turns on a personal computer (ADR 0029)."""

from __future__ import annotations

import asyncio
import contextlib

import pytest

from eve.core.load import Turns


async def _work(turns: Turns, seen: list[str], name: str, go: asyncio.Event) -> None:
    async with turns.turn():
        seen.append(name)
        await go.wait()


async def _settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


def test_no_limit_never_waits() -> None:
    async def go_through() -> None:
        turns, go = Turns(), asyncio.Event()
        seen: list[str] = []
        tasks = [asyncio.create_task(_work(turns, seen, str(i), go)) for i in range(5)]
        await _settle()
        assert len(seen) == 5
        go.set()
        await asyncio.gather(*tasks)
        assert turns.running == 0

    asyncio.run(go_through())


def test_first_come_first_served_and_a_new_limit_applies_at_once() -> None:
    async def go_through() -> None:
        turns, go = Turns(1), asyncio.Event()
        seen: list[str] = []
        tasks = [asyncio.create_task(_work(turns, seen, str(i), go)) for i in range(4)]
        await _settle()
        assert seen == ["0"]
        turns.change(3)
        await _settle()
        assert seen == ["0", "1", "2"]
        go.set()
        await asyncio.gather(*tasks)
        assert seen == ["0", "1", "2", "3"]
        assert turns.running == 0

    asyncio.run(go_through())


@pytest.mark.parametrize("called", [False, True])
def test_a_cancelled_one_gives_its_turn_back(called: bool) -> None:
    async def go_through() -> None:
        turns, go = Turns(1), asyncio.Event()
        seen: list[str] = []
        first = asyncio.create_task(_work(turns, seen, "first", go))
        await _settle()
        second = asyncio.create_task(_work(turns, seen, "second", go))
        third = asyncio.create_task(_work(turns, seen, "third", go))
        await _settle()
        if called:
            turns.change(2)  # its turn is given, but it has not run yet
        second.cancel()
        go.set()
        with contextlib.suppress(asyncio.CancelledError):
            await second
        await asyncio.gather(first, third)
        assert seen == ["first", "third"]
        assert turns.running == 0

    asyncio.run(go_through())
