# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""2E table N2 and N4: learning from what the owner does with a push, chat answers on the
phone (presence, one buzz per chat per 10 minutes)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core import notify
from eve.core.notify_policy import CHAT_GAP, LEARN_IGNORE_AFTER, NotifyPolicy
from eve.jobs.module import answer_line
from eve.jobs.presence import FRESH, Presence
from eve.jobs.push import PushMessage
from eve.state import AppState
from tests.conftest import login
from tests.test_chat import WS_URL, fake, ws_headers  # noqa: F401  (fixture)
from tests.test_notify_2e import Clock, _policy

CONV = "a" * 32


def test_a_kind_ignored_five_times_is_muted_by_eve_and_undoable() -> None:
    policy, _, clock = _policy()
    ids = [policy.record_push("job", f"Bản tin {i}") for i in range(5)]
    assert all(len(i) == 32 for i in ids)
    assert policy.engage(ids[0], "close") is not None
    assert policy.engage("0" * 32, "open") is None
    assert policy.engage(ids[1], "swipe") is None
    # Too early: pushes nobody touched count only after a day.
    assert policy.learn() == []
    clock.advance(LEARN_IGNORE_AFTER + 1)
    [found] = policy.learn()
    assert found["key"] == "job|bản tin #"
    [change] = policy.apply_learning()
    assert change["set_by"] == "eve"
    assert policy.decide("job", "important", "Bản tin 9").why == "muted"
    # Learned once: the same pushes never count again, and undo brings the kind back.
    assert policy.apply_learning() == []
    assert policy.undo(change["id"]) is not None
    assert policy.decide("job", "important", "Bản tin 10").verdict == "loud"


def test_an_opened_kind_and_urgent_pushes_are_never_muted() -> None:
    policy, _, clock = _policy()
    for i in range(5):
        nid = policy.record_push("job", f"Báo cáo {i}")
        if i == 4:
            assert policy.engage(nid, "open") is not None
            # A tap is never overwritten by a later swipe.
            assert policy.engage(nid, "close")["ev"] == "open"  # type: ignore[index]
        policy.record_push("incident", f"Sự cố {i}", priority="urgent")
    clock.advance(LEARN_IGNORE_AFTER + 1)
    assert policy.learn() == []
    assert sum(day["opened"] for day in policy.stats()) == 1


def test_a_chat_read_elsewhere_is_not_ignored() -> None:
    policy, _, clock = _policy()
    for _ in range(5):
        policy.record_push("answer", "Câu trả lời chat", kind="answer", conversation=CONV)
    clock.advance(LEARN_IGNORE_AFTER + 1)
    assert policy.learn(seen=lambda row: row["conv"] == CONV) == []
    assert len(policy.learn()) == 1


def test_one_buzz_per_chat_every_ten_minutes() -> None:
    policy, _, clock = _policy()
    assert not policy.chat_throttled(CONV)
    policy.record_push("answer", "Câu trả lời chat", kind="answer", conversation=CONV)
    assert policy.chat_throttled(CONV)
    assert not policy.chat_throttled("b" * 32)
    clock.advance(CHAT_GAP + 1)
    assert not policy.chat_throttled(CONV)


def test_would_ring_follows_the_mode_and_rules_without_recording() -> None:
    policy, _, _ = _policy()
    assert policy.would_ring("answer", "important", "Câu trả lời chat")
    policy.set_mode("answer", "urgent")
    assert not policy.would_ring("answer", "important", "Câu trả lời chat")
    assert policy.stats()[-1]["loud"] == 0


def test_presence_counts_a_fresh_active_page_only() -> None:
    clock = Clock(datetime(2026, 12, 6, 2, 0, tzinfo=UTC))
    presence = Presence(clock)
    assert not presence.report("", CONV, True)
    assert presence.report("tab1", CONV, True)
    assert presence.watching(CONV)
    assert not presence.watching("b" * 32)
    assert presence.seen_after(CONV, clock.now - 1)
    presence.report("tab1", CONV, False)
    assert not presence.watching(CONV)
    presence.report("tab2", CONV, True)
    clock.advance(FRESH + 1)
    assert not presence.watching(CONV)


def test_answer_line_skips_headings_and_lead_ins() -> None:
    text = "# Kết quả\nĐây là danh sách:\n- **Xong** việc [A](http://x) với `mã`\n"
    assert answer_line(text) == "Xong việc A với mã"
    assert answer_line("```\ncode\n```") == ""


def _run(state: AppState, work: Callable[[], Any]) -> tuple[list[PushMessage], Any]:
    pushed: list[PushMessage] = []

    async def send_all(message: PushMessage) -> int:
        pushed.append(message)
        return 1

    state.jobs.push.send_all = send_all  # type: ignore[method-assign,assignment]
    result: dict[str, Any] = {}

    async def scenario() -> None:
        await state.jobs.start()
        try:
            result["value"] = await asyncio.to_thread(work)
            await state.jobs.drain()
        finally:
            state.jobs.shutdown()

    asyncio.run(scenario())
    return pushed, result.get("value")


def _answered(
    state: AppState,
    seconds: float,
    conv: str = CONV,
    untrusted: bool = False,
    answer: str = "## Tóm tắt\nĐã lập kế hoạch cho 5 việc.",
) -> Any:
    return state.jobs.chat_answered(
        conv,
        title="Kế hoạch tuần",
        answer=answer,
        seconds=seconds,
        untrusted=untrusted,
        path=f"/chat?c={conv}",
    )


def test_a_long_answer_goes_to_the_bell_and_the_phone(state: AppState) -> None:
    pushed, how = _run(state, lambda: _answered(state, 200))
    assert how == "bell"
    [item] = state.jobs.inbox.items(view="all")
    assert item.title == "Eve đã trả lời xong sau 3 phút"
    assert (item.group, item.source_ref) == ("answer", f"chat:{CONV}")
    [message] = pushed
    assert message.conversation == CONV
    assert len(message.nid or "") == 32
    assert message.url.endswith(f"/chat?c={CONV}")
    # The chat buzzed a moment ago: the next long answer stays on the bell only.
    pushed, _ = _run(state, lambda: _answered(state, 200, answer="Xong phần 2."))
    assert pushed == []
    assert len(state.jobs.inbox.items(view="all")) == 2


def test_a_short_answer_buzzes_only_when_every_answer_is_on(state: AppState) -> None:
    pushed, how = _run(state, lambda: _answered(state, 5))
    assert (pushed, how) == ([], None)
    state.jobs.prefs = lambda: notify.merge(
        notify.NotifyPrefs(), notify.NotifyChange(turn_done="all")
    )
    pushed, how = _run(state, lambda: _answered(state, 5))
    assert how == "push"
    [message] = pushed
    assert (message.title, message.body) == ("Kế hoạch tuần", "Eve đã trả lời xong.")
    assert message.tag == f"chat-{CONV}"
    assert state.jobs.inbox.items(view="all") == []
    # Ten minutes per chat; another chat may buzz; a chat on screen never does.
    other = "b" * 32
    pushed, _ = _run(state, lambda: [_answered(state, 5), _answered(state, 5, other)])
    assert [m.conversation for m in pushed] == [other]
    state.core.presence.report("tab", "c" * 32, True)
    pushed, how = _run(state, lambda: _answered(state, 500, "c" * 32))
    assert (pushed, how) == ([], None)
    # Text from outside Eve never reaches the lock screen.
    pushed, _ = _run(state, lambda: _answered(state, 5, "d" * 32, untrusted=True))
    assert pushed[0].title == "Eve"


def test_presence_and_engage_routes(client: TestClient, owner_secret: str, state: AppState) -> None:
    nid = state.core.notify_policy.record_push("job", "Bản tin")
    # The service worker has the cookie but no CSRF token; signed out, it is refused.
    assert client.post("/api/push/engage", json={"nid": nid, "ev": "open"}).status_code == 401
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    res = client.post(
        "/api/push/presence", json={"tab": "t-1", "conversation": CONV, "active": True}
    )
    assert res.status_code == 204
    assert state.core.presence.watching(CONV)
    bad = client.post("/api/push/presence", json={"tab": "t 1", "active": True})
    assert bad.status_code == 422
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/push/engage", json={"nid": nid, "ev": "open"}).status_code == 204
    assert state.core.notify_policy.stats()[-1]["opened"] == 1
    assert client.post("/api/push/engage", json={"nid": "x", "ev": "open"}).status_code == 422


def test_eve_says_on_the_bell_what_it_muted(state: AppState) -> None:
    policy: NotifyPolicy = state.core.notify_policy
    for i in range(5):
        policy.record_push("job", f"Tin thị trường {i}")
    clock = Clock(datetime.now(UTC))
    clock.advance(LEARN_IGNORE_AFTER + 60)
    policy._clock = clock
    [change] = state.core.learn_from_pushes()
    [item] = state.jobs.inbox.items(view="all")
    assert item.title == "Eve đã tắt báo loại tin bạn hay bỏ qua"
    assert item.source_ref == "settings:notify"
    assert change["to"] == "mute"


@pytest.mark.usefixtures("fake")
def test_a_finished_chat_turn_reports_its_answer(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """The chat socket hands each complete answer to the phone notice (N4), off the socket's
    own task so the next message is taken at once."""
    calls: list[dict[str, Any]] = []

    def answered(conversation_id: str, **kwargs: Any) -> None:
        calls.append({"conversation_id": conversation_id, **kwargs})

    state.jobs.chat_answered = answered  # type: ignore[method-assign]
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "send", "text": "Xin chào Eve", "provider": "fake"})
        while (event := ws.receive_json())["type"] not in {"done", "error"}:
            pass
        assert event["type"] == "done"
    for _ in range(50):
        if calls:
            break
        time.sleep(0.02)
    [call] = calls
    assert call["conversation_id"] == event["conversation_id"]
    assert call["path"] == f"/chat?c={event['conversation_id']}"
    assert call["answer"]
    assert call["untrusted"] is False
