# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Long polling for Telegram and Zalo Bot when Eve has no public address (owner choice 26/11)."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx
import pytest
from sqlalchemy import event as sa_event

from eve.channels.base import SeenCache
from eve.channels.models import ChannelState
from eve.channels.service import (
    HELP_TEXT,
    LATE_TEXT,
    PAIRED_TEXT,
    POLL_IDLE_SECONDS,
    POLL_MIN_SECONDS,
    PollState,
)
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.test_channels import Recorder, set_secrets


def tg_message(update_id: int, text: str, sender: int = 111) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {"id": sender, "is_bot": False, "username": "trung"},
            "chat": {"id": sender, "type": "private"},
            "text": text,
        },
    }


def zalo_message(message_id: str, text: str, sender: str = "u1") -> dict[str, Any]:
    return {
        "event_name": "message.text.received",
        "message": {
            "from": {"id": sender, "display_name": "Trung", "is_bot": False},
            "chat": {"id": sender, "chat_type": "PRIVATE"},
            "text": text,
            "message_id": message_id,
        },
    }


class Platform:
    """Scripted bot API: answers getUpdates from a queue, records every call."""

    def __init__(self) -> None:
        self.updates: list[httpx.Response] = []
        self.recorder = Recorder(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "getUpdates":
            if self.updates:
                return self.updates.pop(0)
            return httpx.Response(200, json={"ok": True, "result": []})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": "1"}})

    def methods(self) -> list[str]:
        return [r.url.path.rsplit("/", 1)[-1] for r in self.recorder.requests]

    def bodies(self, method: str) -> list[dict[str, Any]]:
        return [
            json.loads(r.content)
            for r in self.recorder.requests
            if r.url.path.endswith("/" + method)
        ]


@pytest.fixture
def platform(state: AppState) -> Platform:
    state.settings.channel_polling = True
    state.settings.public_url = None
    fake = Platform()
    for adapter in state.channels.adapters.values():
        adapter._transport = fake.recorder.transport
    return fake


def audit_actions(state: AppState) -> list[str]:
    with state.core.db.session() as session:
        return [e.action for e in session.query(AuditEvent).all()]


async def settle(state: AppState) -> None:
    """Wait for the messages a poll handed to the background."""
    await asyncio.gather(*list(state.channels._tasks))


def test_polling_without_a_public_address(state: AppState, platform: Platform) -> None:
    assert state.channels.pollable() == ["telegram", "zalo_bot"]
    assert state.channels.get("telegram").polling is True
    assert state.channels.get("zalo_oa").polling is False  # needs a webhook
    state.settings.public_url = None
    state.settings.channel_polling = False
    assert state.channels.pollable() == []
    assert state.channels.get("telegram").polling is False


def test_telegram_polls_even_with_a_public_address(state: AppState, platform: Platform) -> None:
    """v0.1.22 (owner 19/12, as ma_nguon-mau): Telegram never depends on its webhook reaching Eve
    through the public address; Zalo Bot still uses the webhook there."""
    state.settings.public_url = "https://eve.example.com"
    assert state.channels.pollable() == ["telegram"]
    assert state.channels.get("telegram").polling is True
    assert state.channels.get("zalo_bot").polling is False


def test_no_webhook_is_set_for_a_polling_telegram(state: AppState, platform: Platform) -> None:
    state.settings.public_url = "https://eve.example.com"
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    view = asyncio.run(state.channels.register_webhook("telegram", actor="t"))
    assert view.polling is True
    asyncio.run(state.channels.address_changed())
    assert "setWebhook" not in platform.methods()


def test_telegram_pairs_through_polling_with_a_public_address(
    state: AppState, platform: Platform
) -> None:
    state.settings.public_url = "https://eve.example.com"
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    code = state.channels.start_pairing("telegram", actor="t").code
    platform.updates.append(
        httpx.Response(200, json={"ok": True, "result": [tg_message(9, f"/pair {code}")]})
    )

    async def run() -> None:
        assert await state.channels.poll_once("telegram", PollState()) == 0.0
        await settle(state)

    asyncio.run(run())
    assert platform.methods()[:2] == ["deleteWebhook", "getUpdates"]
    assert state.channels.get("telegram").owner_bound is True
    assert PAIRED_TEXT in [b.get("text") for b in platform.bodies("sendMessage")]


def test_switched_off_channel_does_not_call_the_platform(
    state: AppState, platform: Platform
) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    wait = asyncio.run(state.channels.poll_once("telegram", PollState()))
    assert wait == POLL_IDLE_SECONDS
    assert platform.recorder.requests == []


def test_telegram_pairs_and_answers_through_polling(state: AppState, platform: Platform) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    code = state.channels.start_pairing("telegram", actor="t").code
    platform.updates.append(
        httpx.Response(200, json={"ok": True, "result": [tg_message(7, f"/pair {code}")]})
    )
    poll = PollState()

    async def run() -> None:
        assert await state.channels.poll_once("telegram", poll) == 0.0
        await settle(state)
        # Empty and instant: a short pause instead of calling again at once (review L3).
        assert await state.channels.poll_once("telegram", poll) == POLL_MIN_SECONDS

    asyncio.run(run())
    # Webhook removed once, then two polls; the second confirms update 7.
    assert platform.methods()[:2] == ["deleteWebhook", "getUpdates"]
    assert platform.methods().count("deleteWebhook") == 1
    assert platform.bodies("deleteWebhook")[0] == {"drop_pending_updates": True}
    gets = platform.bodies("getUpdates")
    assert "offset" not in gets[0]
    assert gets[1]["offset"] == 8
    assert PAIRED_TEXT in platform.recorder.sent_texts()
    view = state.channels.get("telegram")
    assert view.owner_bound is True
    assert view.received_count == 1
    assert "channel.poll_start" in audit_actions(state)


def test_a_new_token_removes_the_webhook_again(state: AppState, platform: Platform) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    poll = PollState()
    asyncio.run(state.channels.poll_once("telegram", poll))
    set_secrets(state, "telegram", bot_token="456:def")
    asyncio.run(state.channels.poll_once("telegram", poll))
    assert platform.methods().count("deleteWebhook") == 2
    assert "456:def" in str(platform.recorder.requests[-1].url)


def restart(state: AppState) -> PollState:
    """What is left after eve-server starts again: the database, nothing in memory."""
    state.channels.adapters["telegram"].poll_offset = None
    state.channels._seen = SeenCache()
    return PollState()


def test_a_restart_keeps_what_the_owner_sent_meanwhile(state: AppState, platform: Platform) -> None:
    """Only a channel just switched on, or a new token, drops what was sent before (v0.1.34)."""
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    with state.db.session() as session:
        row = session.get(ChannelState, "telegram")
        assert row is not None
        row.owner_ref = "111"
    now = int(time.time())
    first = tg_message(7, "/help")
    first["message"]["date"] = now
    platform.updates.append(httpx.Response(200, json={"ok": True, "result": [first]}))

    async def poll_and_settle(poll: PollState) -> None:
        await state.channels.poll_once("telegram", poll)
        await settle(state)

    asyncio.run(poll_and_settle(PollState()))
    assert len(platform.bodies("sendMessage")) == 1
    # Restart: Telegram is asked to keep the queue, from the first update not handled yet.
    old, new = tg_message(8, "Xóa hết việc cũ"), tg_message(9, "/help")
    old["message"]["date"], new["message"]["date"] = now - 7 * 3600, now - 600
    platform.updates.append(httpx.Response(200, json={"ok": True, "result": [old, new]}))
    asyncio.run(poll_and_settle(restart(state)))
    assert platform.bodies("deleteWebhook") == [
        {"drop_pending_updates": True},
        {"drop_pending_updates": False},
    ]
    assert platform.bodies("getUpdates")[-1]["offset"] == 8
    # The recent one is answered; the one of 7 hours ago only gets a note.
    said = [b["text"] for b in platform.bodies("sendMessage")][1:]
    assert said == [LATE_TEXT.format(count=1), HELP_TEXT]
    # Switched off, seen by the loop, then on again: a fresh start.
    state.channels.set_enabled("telegram", False, actor="t")
    asyncio.run(poll_and_settle(PollState()))
    state.channels.set_enabled("telegram", True, actor="t")
    asyncio.run(poll_and_settle(restart(state)))
    # Another token: a fresh start too.
    set_secrets(state, "telegram", bot_token="456:def")
    asyncio.run(poll_and_settle(restart(state)))
    assert [b["drop_pending_updates"] for b in platform.bodies("deleteWebhook")[2:]] == [True] * 2


def test_a_stop_between_two_orders_keeps_the_second(state: AppState, platform: Platform) -> None:
    """RQA4-01: the place moves past a message only when work on it begins."""
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    orders = [tg_message(n, f"việc {n}") for n in (7, 8, 9)]
    queue = httpx.Response(200, json={"ok": True, "result": orders})
    platform.updates.append(queue)
    done: list[str] = []

    async def work(channel_id: str, message: Any) -> None:
        done.append(message.text)
        if message.text == "việc 8" and done.count("việc 8") == 1:
            await asyncio.sleep(60)  # Eve is stopped while she works on this one

    state.channels._handle = work  # type: ignore[method-assign]

    async def stopped() -> None:
        poll = asyncio.create_task(state.channels.poll_once("telegram", PollState()))
        while len(done) < 2:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        assert len(platform.bodies("getUpdates")) == 1  # Telegram has not forgotten the third
        poll.cancel()
        state.channels.cancel_pending()

    asyncio.run(stopped())
    platform.updates.append(httpx.Response(200, json={"ok": True, "result": orders[2:]}))

    async def again() -> None:
        poll = restart(state)
        await state.channels.poll_once("telegram", poll)
        await settle(state)
        await state.channels.poll_once("telegram", poll)

    asyncio.run(again())
    assert done == ["việc 7", "việc 8", "việc 9"]
    assert [b.get("offset") for b in platform.bodies("getUpdates")] == [None, 9, 10]


def test_a_channel_that_is_off_does_not_ask_the_database(
    state: AppState, platform: Platform
) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    poll = PollState()
    for _ in range(2):  # the first look forgets the old place, which is a write itself
        asyncio.run(state.channels.poll_once("telegram", poll))
    asked: list[str] = []

    def count(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        asked.append(statement)

    sa_event.listen(state.db.engine, "before_cursor_execute", count)
    try:
        for _ in range(5):
            assert asyncio.run(state.channels.poll_once("telegram", poll)) == POLL_IDLE_SECONDS
        assert asked == []
    finally:
        sa_event.remove(state.db.engine, "before_cursor_execute", count)
    # Switched on with the ``eve`` command, another process: the very next look polls.
    with state.db.session() as session:
        state.channels._row(session, "telegram").enabled = True
    asyncio.run(state.channels.poll_once("telegram", poll))
    assert platform.methods() == ["deleteWebhook", "getUpdates"]


def test_message_after_switch_off_is_dropped(state: AppState, platform: Platform) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    poll = PollState()
    asyncio.run(state.channels.poll_once("telegram", poll))

    def answer_then_switch_off(request: httpx.Request) -> httpx.Response:
        state.channels.set_enabled("telegram", False, actor="t")
        return httpx.Response(200, json={"ok": True, "result": [tg_message(9, "hello")]})

    platform.recorder.handler = answer_then_switch_off
    asyncio.run(state.channels.poll_once("telegram", poll))
    assert state.channels.get("telegram").received_count == 0
    assert state.channels._tasks == set()


def test_failures_back_off_and_are_audited_once(state: AppState, platform: Platform) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    platform.recorder.handler = lambda _: httpx.Response(401, json={"ok": False})
    poll = PollState()
    first = asyncio.run(state.channels.poll_once("telegram", poll))
    assert poll.mark is None  # deleteWebhook itself failed
    platform.recorder.handler = Platform()._answer
    asyncio.run(state.channels.poll_once("telegram", poll))
    assert poll.mark is not None
    platform.recorder.handler = lambda _: httpx.Response(401, json={"ok": False})
    second = asyncio.run(state.channels.poll_once("telegram", poll))
    third = asyncio.run(state.channels.poll_once("telegram", poll))
    assert 0 < first <= second < third <= 60
    # A short outage keeps the started session (no drop of pending messages) ...
    assert poll.mark is not None
    asyncio.run(state.channels.poll_once("telegram", poll))
    # ... a longer one removes the webhook again on recovery, but keeps what was sent meanwhile.
    assert poll.mark is None
    assert audit_actions(state).count("channel.poll") == 2  # once per failure streak
    platform.recorder.handler = Platform()._answer
    assert asyncio.run(state.channels.poll_once("telegram", poll)) == POLL_MIN_SECONDS
    assert poll.failures == 0
    hooks = platform.bodies("deleteWebhook")
    assert hooks[0] == {"drop_pending_updates": True}
    assert hooks[-1] == {"drop_pending_updates": False}  # independent review 26/11
    # The token never shows in what the audit kept.
    with state.core.db.session() as session:
        assert all("123:abc" not in str(e.details) for e in session.query(AuditEvent).all())


def test_zalo_bot_polling_shapes_and_repeats(state: AppState, platform: Platform) -> None:
    set_secrets(state, "zalo_bot", bot_token="z:tok")
    state.channels.set_enabled("zalo_bot", True, actor="t")
    one = zalo_message("m1", "xin chào")
    platform.updates += [
        httpx.Response(408, json={"ok": False, "error_code": 408}),  # the wait ended empty
        httpx.Response(200, json={"ok": False, "error_code": 408}),
        httpx.Response(200, json={"ok": True, "result": one}),  # a single update
        httpx.Response(200, json={"ok": True, "result": [one, zalo_message("m2", "nữa")]}),
        httpx.Response(200, json={"ok": True, "result": None}),
    ]
    poll = PollState()

    async def run() -> None:
        for _ in range(5):
            assert await state.channels.poll_once("zalo_bot", poll) in (0.0, POLL_MIN_SECONDS)
        await settle(state)

    asyncio.run(run())
    assert platform.methods()[0] == "deleteWebhook"
    assert platform.bodies("getUpdates")[0] == {"timeout": 25}
    # m1 came twice and counts once; strangers get no reply (not paired).
    assert state.channels.get("zalo_bot").received_count == 2
    assert "sendMessage" not in platform.methods()


def test_zalo_bot_group_and_bot_messages_are_ignored(state: AppState, platform: Platform) -> None:
    adapter = state.channels.adapter("zalo_bot")
    group = zalo_message("g1", "hi")
    group["message"]["chat"] = {"id": "grp", "chat_type": "GROUP"}
    bot = zalo_message("b1", "hi")
    bot["message"]["from"]["is_bot"] = True
    assert adapter._parse_update(group) == []  # type: ignore[attr-defined]
    assert adapter._parse_update(bot) == []  # type: ignore[attr-defined]


def test_webhook_route_is_closed_while_polling(
    state: AppState, platform: Platform, client: Any
) -> None:
    """Review L1: an old webhook secret must not inject messages once the channel polls."""
    set_secrets(state, "telegram", bot_token="123:abc", webhook_secret="s3cret-value")
    path = state.channels.set_enabled("telegram", True, actor="t").webhook_path
    response = client.post(
        path,
        content=json.dumps(tg_message(3, "hi")).encode(),
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret-value"},
    )
    assert response.status_code == 401
    # Telegram keeps polling with a public address too (v0.1.22): the route stays closed.
    state.settings.public_url = "https://eve.example.com"
    response = client.post(
        path,
        content=json.dumps(tg_message(4, "hi")).encode(),
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret-value"},
    )
    assert response.status_code == 401
    # Polling switched off by the server: the webhook is the way in again.
    state.settings.channel_polling = False
    response = client.post(
        path,
        content=json.dumps(tg_message(5, "hi")).encode(),
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret-value"},
    )
    assert response.status_code == 200


def test_zalo_skips_messages_sent_before_polling_started(
    state: AppState, platform: Platform
) -> None:
    """Review L2: Zalo cannot drop its queue, so older messages are skipped by date."""
    set_secrets(state, "zalo_bot", bot_token="z:tok")
    state.channels.set_enabled("zalo_bot", True, actor="t")
    old = zalo_message("old", "sent while off")
    old["message"]["date"] = 1_000
    new = zalo_message("new", "after")
    new["message"]["date"] = 9_999_999_999_999
    platform.updates.append(httpx.Response(200, json={"ok": True, "result": [old, new]}))
    asyncio.run(state.channels.poll_once("zalo_bot", PollState()))
    assert state.channels.get("zalo_bot").received_count == 1


def test_outage_keeps_the_telegram_offset_and_zalo_start(
    state: AppState, platform: Platform
) -> None:
    """After an outage the same token resumes: nothing the owner sent meanwhile is skipped."""
    telegram = state.channels.adapter("telegram")
    zalo = state.channels.adapter("zalo_bot")
    set_secrets(state, "telegram", bot_token="123:abc")
    set_secrets(state, "zalo_bot", bot_token="z:tok")
    asyncio.run(telegram.start_polling())
    telegram.poll_offset = 42
    asyncio.run(telegram.start_polling(fresh=False))
    assert telegram.poll_offset == 42
    asyncio.run(zalo.start_polling())
    since = zalo._since_ms  # type: ignore[attr-defined]
    asyncio.run(zalo.start_polling(fresh=False))
    assert zalo._since_ms == since  # type: ignore[attr-defined]


def test_malformed_telegram_update_does_not_lose_the_batch(
    state: AppState, platform: Platform
) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    broken = tg_message(5, "x")
    broken["message"]["chat"] = "not-a-dict"
    platform.updates.append(
        httpx.Response(200, json={"ok": True, "result": [tg_message(4, "hi"), broken]})
    )

    async def run() -> None:
        assert await state.channels.poll_once("telegram", PollState()) == 0.0
        await settle(state)

    asyncio.run(run())
    assert state.channels.get("telegram").received_count == 1


def test_zalo_dates_in_seconds_are_not_taken_as_old(state: AppState, platform: Platform) -> None:
    set_secrets(state, "zalo_bot", bot_token="z:tok")
    state.channels.set_enabled("zalo_bot", True, actor="t")
    seconds = zalo_message("s1", "now")
    seconds["message"]["date"] = 9_999_999_999  # year 2286 in seconds, after the start
    platform.updates.append(httpx.Response(200, json={"ok": True, "result": [seconds]}))
    asyncio.run(state.channels.poll_once("zalo_bot", PollState()))
    assert state.channels.get("zalo_bot").received_count == 1
