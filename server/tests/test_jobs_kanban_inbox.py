# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Kanban board and inbox services, plus the live inbox stream."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from typing import cast

import pytest

from eve.core.errors import ConflictError, NotFoundError
from eve.jobs.inbox import InboxHub, InboxKind, InvalidInboxItemError, Level
from eve.jobs.kanban import Column, InvalidCardError, Priority
from eve.jobs.routes import inbox_events
from eve.state import AppState

# -- kanban ----------------------------------------------------------------------------------


def test_create_orders_cards_and_cleans_input(state: AppState) -> None:
    kanban = state.jobs.kanban
    a = kanban.create("  Cài   FortiGate ", labels=["mạng", "mạng", " vpn "])
    b = kanban.create("Sao lưu NAS", priority=Priority.HIGH)
    assert (a.title, a.labels, a.position, b.position) == ("Cài FortiGate", ["mạng", "vpn"], 0, 1)
    board = kanban.board()
    assert list(board) == ["backlog", "todo", "doing", "done"]
    assert [c.id for c in board["backlog"]] == [a.id, b.id]
    with pytest.raises(InvalidCardError):
        kanban.create("   ")
    with pytest.raises(InvalidCardError):
        kanban.create("x", labels=[f"l{i}" for i in range(11)])


def test_move_renumbers_and_tracks_completion(state: AppState) -> None:
    kanban = state.jobs.kanban
    a, b, c = (kanban.create(t, column=Column.TODO) for t in "abc")
    moved = kanban.move(c.id, c.version, Column.TODO, 0)
    assert [x.id for x in kanban.board()["todo"]] == [c.id, a.id, b.id]
    done = kanban.move(a.id, a.version, Column.DONE, 99)
    assert done.column == "done"
    assert done.completed_at is not None
    assert done.position == 0
    back = kanban.move(a.id, done.version, Column.DOING, 0)
    assert back.completed_at is None
    assert moved.version == c.version + 1


def test_stale_version_conflicts(state: AppState) -> None:
    kanban = state.jobs.kanban
    card = kanban.create("x")
    kanban.update(card.id, card.version, title="y")
    with pytest.raises(ConflictError):
        kanban.update(card.id, card.version, title="z")
    with pytest.raises(ConflictError):
        kanban.delete(card.id, card.version)
    fresh = kanban.get(card.id)
    kanban.delete(card.id, fresh.version)
    with pytest.raises(NotFoundError):
        kanban.get(card.id)


def test_update_due_and_labels(state: AppState) -> None:
    from datetime import UTC, datetime

    kanban = state.jobs.kanban
    card = kanban.create("x")
    due = datetime(2026, 12, 1, tzinfo=UTC)
    v2 = kanban.update(card.id, card.version, due_at=due, labels=["a"], description="d")
    assert (v2.due_at, v2.labels, v2.description) == (due, ["a"], "d")
    v3 = kanban.update(card.id, v2.version, clear_due=True, priority=Priority.LOW)
    assert v3.due_at is None
    assert v3.priority == "low"


# -- inbox -----------------------------------------------------------------------------------


def test_inbox_flags_counts_and_paging(state: AppState) -> None:
    inbox = state.jobs.inbox
    # Five different kinds of notice: the same kind a fourth time in 6 hours would be
    # filtered as a repeat (2E, N10).
    ids = [inbox.add(InboxKind.SYSTEM, f"item {name}").id for name in "abcde"]
    assert inbox.unread_count() == 5
    inbox.mark(ids[0], read=True)
    inbox.mark(ids[1], archived=True)
    assert inbox.unread_count() == 3
    assert [i.id for i in inbox.items(limit=2)] == [ids[4], ids[3]]
    assert [i.id for i in inbox.items(before_id=ids[3])] == [ids[2], ids[0]]
    assert len(inbox.items(include_archived=True)) == 5
    assert [i.id for i in inbox.items(unread_only=True)] == [ids[4], ids[3], ids[2]]
    assert inbox.mark_all_read() == 3
    assert inbox.unread_count() == 0
    inbox.delete(ids[0])
    with pytest.raises(NotFoundError):
        inbox.get(ids[0])


def test_inbox_clips_and_validates(state: AppState) -> None:
    inbox = state.jobs.inbox
    item = inbox.add(InboxKind.WEBHOOK, "t" * 400, "a\x00b", level=Level.WARNING, untrusted=True)
    assert len(item.title) == 300
    assert item.body == "ab"
    assert item.untrusted
    with pytest.raises(InvalidInboxItemError):
        inbox.add(InboxKind.SYSTEM, " ")


def test_the_same_unread_notice_is_kept_once(state: AppState) -> None:
    """M12 D2-35: the same notice again does not add a row or ring while the first is unread."""
    inbox = state.jobs.inbox
    rung: list[int] = []
    inbox.listeners.append(lambda view: rung.append(view.id))
    first = inbox.add(InboxKind.SYSTEM, "Sao lưu lỗi", "đĩa đầy", source_ref="backup:1")
    again = inbox.add(InboxKind.SYSTEM, "Sao lưu lỗi", "đĩa đầy", source_ref="backup:1")
    assert again.id == first.id
    assert rung == [first.id]
    assert inbox.unread_count() == 1
    # Other text, another source, or no source at all: a new notice.
    other = inbox.add(InboxKind.SYSTEM, "Sao lưu lỗi", "mất mạng", source_ref="backup:1")
    elsewhere = inbox.add(InboxKind.SYSTEM, "Sao lưu lỗi", "đĩa đầy", source_ref="backup:2")
    free_a = inbox.add(InboxKind.SYSTEM, "Không nguồn")
    free_b = inbox.add(InboxKind.SYSTEM, "Không nguồn")
    assert len({first.id, other.id, elsewhere.id, free_a.id, free_b.id}) == 5
    # Once the first is read, the same notice is new again.
    inbox.mark(first.id, read=True)
    later = inbox.add(InboxKind.SYSTEM, "Sao lưu lỗi", "đĩa đầy", source_ref="backup:1")
    assert later.id != first.id
    assert rung[-1] == later.id


def test_a_model_error_is_said_for_the_owner() -> None:
    """QA3-010: the notice of a failed run does not carry the English sentence of a model card."""
    from eve.jobs.inbox import error_text

    assert error_text("the provider returned HTTP 503") == "Model trả về lỗi HTTP 503."
    assert error_text("the API key was rejected") == "Khoá API bị từ chối."
    assert error_text("gemini: the provider is overloaded; try again later") == (
        "gemini: Model đang quá tải. Thử lại sau."
    )
    assert error_text("đĩa đầy") == "đĩa đầy"
    assert error_text(None) == ""


def test_listener_errors_do_not_break_add(state: AppState) -> None:
    def boom(_: object) -> None:
        raise RuntimeError("listener down")

    state.jobs.inbox.listeners.insert(0, boom)
    assert state.jobs.inbox.add(InboxKind.SYSTEM, "still saved").id


def test_stream_sends_ready_items_and_pings(state: AppState) -> None:
    hub = state.jobs.hub

    async def scenario() -> list[str]:
        # The stream stays open long enough for the new item, and the test stops reading once
        # it has the item and a ping after it: a slow insert on a busy runner used to land
        # after a 0.4 s stream had already closed (eve-dev CI run 137, Python 3.13).
        out: list[str] = []
        stream = cast(
            AsyncGenerator[str, None], inbox_events(hub, 3, ping_seconds=0.05, max_seconds=30)
        )
        out.append(await anext(stream))
        assert hub.subscriber_count == 1
        await asyncio.to_thread(state.jobs.inbox.add, InboxKind.SYSTEM, "mới")
        async for chunk in stream:
            out.append(chunk)
            if chunk == ": ping\n\n" and any(c.startswith("event: item") for c in out):
                break
        await stream.aclose()
        return out

    chunks = asyncio.run(asyncio.wait_for(scenario(), timeout=20))
    assert chunks[0].startswith("event: ready")
    assert '"unread": 3' in chunks[0]
    item = next(c for c in chunks if c.startswith("event: item"))
    assert json.loads(item.split("data: ", 1)[1])["title"] == "mới"
    assert chunks[-1] == ": ping\n\n"
    assert hub.subscriber_count == 0


def test_stream_says_bye_when_its_time_is_up() -> None:
    hub = InboxHub()

    async def scenario() -> list[str]:
        return [c async for c in inbox_events(hub, 0, ping_seconds=0.01, max_seconds=0.1)]

    chunks = asyncio.run(scenario())
    assert chunks[0].startswith("event: ready")
    assert chunks[-1].startswith("event: bye")
    assert hub.subscriber_count == 0


def test_hub_drops_events_for_full_queues() -> None:
    hub = InboxHub(queue_size=1)

    async def scenario() -> int:
        async with hub.subscribe() as queue:
            from datetime import UTC, datetime

            from eve.jobs.inbox import InboxView

            view = InboxView(
                1, "system", "info", "t", "", None, False, False, False, datetime.now(UTC)
            )
            hub.publish(view)
            hub.publish(view)
            await asyncio.sleep(0.01)
            return queue.qsize()

    assert asyncio.run(scenario()) == 1


def test_open_streams_end_when_the_server_stops() -> None:
    async def listen() -> list[str]:
        hub = InboxHub()
        asyncio.get_running_loop().call_later(0.05, hub.end)
        return [c async for c in inbox_events(hub, 0, ping_seconds=30, max_seconds=60)]

    began = time.monotonic()
    said = asyncio.run(listen())
    assert time.monotonic() - began < 5
    assert [c.split("\n")[0] for c in said] == ["event: ready", "event: bye"]
