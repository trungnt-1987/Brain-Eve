# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chatbots after a stop or a network failure (v0.1.34): when a message was really written, and
an answer that did not go out."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from eve.chatbots import runtime as runtime_module
from eve.chatbots.messenger import MessengerApi, parse
from eve.chatbots.models import ChatbotMessage
from eve.chatbots.runtime import Incoming
from eve.chatbots.store import AccountView, moment, preview
from eve.chatbots.telegram import TelegramApi, parse_update
from eve.chatbots.zalo import ZaloChatbots
from eve.core.db import utcnow
from eve.core.errors import EveError
from eve.core.tls import never_sent
from eve.state import AppState
from tests.conftest import login
from tests.test_chatbot_messenger import PSID, body, event
from tests.test_chatbots import (
    FakeSender,
    FakeZalo,
    Script,
    _entry,
    _update,
    brain,
    incoming,
    make_agent,
    make_bot,
    receive,
)

__all__ = ["brain"]


class Shaky(FakeSender):
    """Fails while ``failures`` has something; ``unsent``: nothing left Eve."""

    def __init__(self, *failures: bool) -> None:
        super().__init__()
        self.failures = list(failures)
        self.tries = 0

    async def send(self, *args: Any, **kw: Any) -> str:
        self.tries += 1
        if self.failures:
            raise EveError("no network", unsent=self.failures.pop(0))
        return await super().send(*args, **kw)


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime_module, "RESEND_WAITS_S", (0.0, 0.0, 0.0))
    monkeypatch.setattr(runtime_module, "PART_PAUSE_S", 0.0)


def _bot(state: AppState, answers: list[str], *failures: bool) -> tuple[str, str, Shaky, Script]:
    script = Script(answers)
    state.chat.registry.override("fake", lambda: script)
    bot_id, account_id, _ = make_bot(state)
    sender = Shaky(*failures)
    state.chatbots.runtime.senders["telegram"] = sender
    return bot_id, account_id, sender, script


# -- Eve stops while it reads a backlog (RQA4-01) ---------------------------------------------


@pytest.mark.parametrize("channel", ["zalo_personal", "telegram"])
def test_the_place_moves_only_past_stored_messages(
    brain: AppState, monkeypatch: pytest.MonkeyPatch, channel: str
) -> None:
    store, runtime = brain.chatbots.store, brain.chatbots.runtime
    brain.chat.registry.override("fake", lambda: Script([]))
    account = store.add_account(channel, "Shop", external_id="z1", actor="t")
    make_bot(brain, account_ids=[account.id], audience="all", risk_ack=True)
    store.account_state(account.id, cursor=1, offset=1)
    fake = FakeZalo([_entry(n, f"tin {n}", thread_id=f"u{n}") for n in range(2, 8)])
    bridge = ZaloChatbots(store, runtime, fake)  # type: ignore[arg-type]
    sender = FakeSender()
    runtime.senders[channel] = sender

    async def read() -> None:
        if channel == "telegram":
            updates = [
                {**_update(f"tin {n}", {"id": n, "type": "private"}, message_id=n), "update_id": n}
                for n in range(2, 8)
            ]
            await brain.chatbots.telegram._handle(store.account(account.id), updates)
        else:
            await bridge.read_once(store.account(account.id))

    def kept() -> list[str]:
        with brain.db.session() as session:
            rows = session.query(ChatbotMessage).filter_by(direction="in").all()
            return sorted(store._dec(r.text_enc) for r in rows)

    place = 0 if channel == "telegram" else 1
    stop, real = 3, store.add_message

    def slow(*args: Any, **kw: Any) -> int:
        nonlocal stop
        if args[3] == "in":
            stop -= 1
            if stop < 0:
                time.sleep(0.2)
                raise EveError("stopped")
        return real(*args, **kw)

    monkeypatch.setattr(store, "add_message", slow)

    async def stopped() -> None:
        task = asyncio.create_task(read())
        await asyncio.sleep(0.1)
        runtime.stop()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(stopped())
    assert store.offsets(account.id)[place] == 1  # nothing was passed over
    assert len(kept()) == 3
    # The next start reads them again: every message once, every customer answered once.
    monkeypatch.setattr(store, "add_message", real)
    runtime._taken.clear()

    async def again() -> None:
        await read()
        await asyncio.gather(*runtime._tasks)

    asyncio.run(again())
    assert kept() == [f"tin {n}" for n in range(2, 8)]
    assert store.offsets(account.id)[place] == (8 if channel == "telegram" else 7)
    assert len({s[0] for s in sender.sent}) == len(sender.sent) == 6


def test_a_message_that_cannot_be_stored_does_not_hold_the_others(
    brain: AppState, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = brain.chatbots.store
    monkeypatch.setattr(runtime_module, "STORE_RETRY_WAITS_S", (0.0, 0.0))
    account = store.add_account("zalo_personal", "Shop", external_id="z1", actor="t")
    store.account_state(account.id, cursor=1)
    # Half of an emoji: it cannot be written as UTF-8.
    fake = FakeZalo([_entry(2, "một"), _entry(3, "\ud83d"), _entry(4, "ba", from_self=True)])
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]
    asyncio.run(bridge.read_once(store.account(account.id)))
    assert [m.text for m in store.history("", account.id, "u1")] == ["một", "ba"]
    assert store.offsets(account.id)[1] == 4
    assert sum("left out" in r.message for r in caplog.records) == 1
    # A database that takes nothing at all is another matter: nothing is left out.
    fake.entries.append(_entry(5, "năm"))

    def full(*args: Any, **kw: Any) -> int:
        raise OperationalError("INSERT", {}, Exception("database or disk is full"))

    monkeypatch.setattr(store, "add_message", full)
    with pytest.raises(EveError):
        asyncio.run(bridge.read_once(store.account(account.id)))
    assert store.offsets(account.id)[1] == 4


# -- the time a message was written (QA4-01) --------------------------------------------------


def test_the_time_of_the_platform_is_read() -> None:
    at = datetime(2026, 12, 20, 1, 2, 3, tzinfo=UTC)
    account = AccountView("a", "telegram", "S", "shop_bot", "999", "b", "", None, utcnow())
    chat = {"id": 5, "type": "private"}
    update = _update("Còn hàng không?", chat, date=int(at.timestamp()))
    item, _ = parse_update(update, account, "b", "shop_bot")
    assert item is not None
    assert item.at == at
    raw = {**event("Chào"), "timestamp": int(at.timestamp() * 1000)}
    assert parse(body(raw))[0].at == at
    for odd in (None, True, "1", float("nan"), 1e30, -1e30):
        assert moment(odd) is None


def test_messages_that_waited_keep_their_time_and_order(brain: AppState) -> None:
    store = brain.chatbots.store
    bot_id, account_id, sender, script = _bot(brain, ["Dạ còn ạ"])
    store.update(bot_id, {"quiet_wait_s": 1}, actor="t")
    now = utcnow()
    store.seen(bot_id, account_id, "555", "private", "Lan")

    async def go() -> None:
        # Eve was off for the night; the platform hands them over in another order.
        for hours, text in ((7, "tin hai"), (6, "tin ba"), (8, "tin một")):
            await brain.chatbots.runtime.receive(
                incoming(bot_id, account_id, text, msg_id=text, at=now - timedelta(hours=hours))
            )
        await asyncio.gather(*brain.chatbots.runtime._tasks)

    asyncio.run(go())
    history = store.history(bot_id, account_id, "555")
    assert [m.text for m in history] == ["tin một", "tin hai", "tin ba", "Dạ còn ạ"]
    assert abs(history[0].at - (now - timedelta(hours=8))) < timedelta(seconds=1)
    assert script.requests[0].messages[-1].content == "tin một\ntin hai\ntin ba"
    assert len(sender.sent) == 1
    chat = store.chat(bot_id, account_id, "555")
    assert chat is not None
    # Paging goes by the same order: the newest row id here is the oldest message.
    rows = brain.chatbots.inbox.messages(chat.id, limit=2)
    assert [r["text"] for r in rows] == ["tin ba", "Dạ còn ạ"]
    older = brain.chatbots.inbox.messages(chat.id, before=rows[0]["id"])
    assert [r["text"] for r in older] == ["tin một", "tin hai"]
    assert brain.chatbots.inbox.message(chat.id, older[0]["id"])["text"] == "tin một"
    # The clock of the platform a little behind Eve's: an answer never sorts before its question.
    receive(
        brain, incoming(bot_id, account_id, "cảm ơn", msg_id="x", at=now - timedelta(minutes=1))
    )
    assert [m.text for m in store.history(bot_id, account_id, "555")][-2:] == ["cảm ơn", "?"]


def test_a_message_older_than_a_day_waits_for_the_owner(brain: AppState) -> None:
    bot_id, account_id, sender, script = _bot(brain, ["Dạ còn ạ"])
    old = utcnow() - timedelta(days=3)
    receive(brain, incoming(bot_id, account_id, "Shop còn hàng không?", at=old))
    assert (sender.sent, script.requests) == ([], [])
    listing = brain.chatbots.inbox.conversations()
    chat = listing["items"][0]
    assert (chat["who"], chat["waiting"]) == ("you", True)
    row = brain.chatbots.inbox.messages(chat["id"])[0]
    assert row["skip_reason"] == "too_old"
    assert abs(row["at"] - old) < timedelta(seconds=1)
    # Something new from the same person is answered, with the old question in view.
    receive(brain, incoming(bot_id, account_id, "Alo?", msg_id="11"))
    assert [text for _, text, _ in sender.sent] == ["Dạ còn ạ"]
    assert "Shop còn hàng không?" in [m.content for m in script.requests[0].messages]


def test_the_owner_wrote_while_eve_was_off(brain: AppState) -> None:
    """Zalo: read again after the night, the owner's own answer stands where it was written and
    does not make the bot yield now."""
    store = brain.chatbots.store
    script = Script(["Dạ có ạ"])
    brain.chat.registry.override("fake", lambda: script)
    account = store.add_account("zalo_personal", "Zalo", external_id="z1", actor="t")
    bot = store.create(
        {"name": "Nhi", "agent_slug": make_agent(brain), "account_ids": [account.id],
         "quiet_wait_s": 1, "audience": "all", "risk_ack": True},
        actor="t",
    )  # fmt: skip
    store.set_enabled(bot.id, True, actor="t")
    store.account_state(account.id, cursor=1)
    now = utcnow()

    def at(hours: float) -> str:
        return (now - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")

    fake = FakeZalo(
        [
            _entry(2, "Có giao tận nhà không?", at=at(9)),
            _entry(3, "Có em nhé", from_self=True, sender_id="me", at=at(8.9)),
            _entry(4, "Mấy giờ mở cửa ạ?", at=at(8.8)),
        ]
    )
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]
    brain.chatbots.runtime.senders["zalo_personal"] = bridge

    async def go() -> None:
        await bridge.read_once(store.account(account.id))
        while brain.chatbots.runtime._tasks:
            await asyncio.gather(*brain.chatbots.runtime._tasks)

    asyncio.run(go())
    history = store.history(bot.id, account.id, "u1")
    assert [m.direction for m in history] == ["in", "owner", "in", "out"]
    assert fake.sent == ["Dạ có ạ"]
    assert script.requests[0].messages[-1].content == "Mấy giờ mở cửa ạ?"


def test_a_file_and_a_place_are_told_in_words() -> None:
    def sent(kind: str, payload: dict[str, Any]) -> tuple[str, str]:
        got = parse(body(event("", attachments=[{"type": kind, "payload": payload}])))[0]
        return got.kind, got.text

    url = "https://cdn.fbsbx.com/v/t59/12_n.pdf/H%E1%BB%A3p%20%C4%91%E1%BB%93ng.pdf?_nc=1"
    assert sent("file", {"url": url}) == ("file", "Hợp đồng.pdf")
    link = "https://www.google.com/maps?q=10.77689,106.70081"
    place = {"coordinates": {"lat": 10.776889, "long": 106.700806}}
    assert sent("location", place) == ("location", link)
    assert sent("location", {"coordinates": "x"}) == ("location", "")
    assert preview(link, "location") == "[Vị trí]"
    account = AccountView("a", "telegram", "S", "shop_bot", "999", "b", "", None, utcnow())
    chat = {"id": 5, "type": "private"}
    for extra, want in (
        ({"document": {"file_id": "f", "file_name": "bao\ngia.xlsx"}}, ("file", "baogia.xlsx")),
        ({"location": {"latitude": 10.776889, "longitude": 106.700806}}, ("location", link)),
    ):
        update = _update("", chat, **extra)
        update["message"].pop("text")
        item, _ = parse_update(update, account, "b", "shop_bot")
        assert item is not None
        assert (item.kind, item.text) == want


# -- an answer that did not go out (QA4-06) ---------------------------------------------------


def _rows(state: AppState) -> list[tuple[str, str, bool]]:
    with state.db.session() as session:
        rows = session.query(ChatbotMessage).order_by(ChatbotMessage.id).all()
        return [(r.direction, state.chatbots.store._dec(r.text_enc), bool(r.error)) for r in rows]


@pytest.mark.usefixtures("quick")
def test_an_answer_that_never_left_is_sent_a_moment_later(brain: AppState) -> None:
    answer = "Phần một\n[TACH_TIN]\nPhần hai"
    bot_id, account_id, sender, _ = _bot(brain, [answer], True, True)
    receive(brain, incoming(bot_id, account_id, "Alo"))
    assert [text for _, text, _ in sender.sent] == ["Phần một", "Phần hai"]
    assert _rows(brain) == [
        ("in", "Alo", False), ("out", "Phần một", False), ("out", "Phần hai", False)
    ]  # fmt: skip
    chat = brain.chatbots.store.chat(bot_id, account_id, "555")
    assert chat is not None
    assert (chat.waiting, chat.last_direction, chat.message_count) == (False, "out", 3)
    assert brain.chatbots.store.sent_by_bot(account_id, "m1")  # its echo is not the owner


@pytest.mark.usefixtures("quick")
def test_an_answer_that_may_have_arrived_is_not_sent_twice(brain: AppState) -> None:
    bot_id, account_id, sender, _ = _bot(brain, ["Dạ"], False)
    receive(brain, incoming(bot_id, account_id, "Alo"))
    assert (sender.tries, _rows(brain)[-1]) == (1, ("out", "Dạ", True))


@pytest.mark.usefixtures("quick")
def test_an_answer_out_of_date_is_not_sent_later(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot_id, account_id, sender, _ = _bot(brain, ["Một", "Hai", "Ba"], True)
    store = brain.chatbots.store
    monkeypatch.setattr(runtime_module, "RESEND_WAITS_S", (0.3,))

    async def go(item: Incoming, then: Any) -> None:
        runtime = brain.chatbots.runtime
        await runtime.receive(item)
        await then()
        while runtime._tasks:
            await asyncio.gather(*runtime._tasks)

    async def customer() -> None:
        await brain.chatbots.runtime.receive(incoming(bot_id, account_id, "Thôi", msg_id="b"))

    asyncio.run(go(incoming(bot_id, account_id, "Alo", msg_id="a"), customer))
    assert [text for _, text, _ in sender.sent] == ["Hai"]

    async def owner() -> None:
        chat = store.chat(bot_id, account_id, "555")
        assert chat is not None
        store.set_mode(chat.id, "human")

    sender.failures = [True]
    asyncio.run(go(incoming(bot_id, account_id, "Giá?", msg_id="c"), owner))
    assert (sender.tries, _rows(brain)[-1]) == (3, ("out", "Ba", True))


@pytest.mark.usefixtures("quick")
def test_the_owner_sends_a_failed_answer_again(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    bot_id, account_id, sender, script = _bot(
        brain, ["Phần một\n[TACH_TIN]\nPhần hai", "Câu mới"], False, False
    )
    receive(brain, incoming(bot_id, account_id, "Alo"))
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    chat = brain.chatbots.store.chat(bot_id, account_id, "555")
    assert chat is not None
    failed = client.get(f"/api/chatbot-inbox/{chat.id}/messages").json()[-1]
    assert failed["error"] == "no network"
    url = f"/api/chatbot-inbox/{chat.id}/messages/{failed['id']}/resend"
    answer = client.post(url)
    assert answer.status_code == 409
    assert answer.json()["error"]["details"]["reason"] == "send_failed"
    assert client.post(url).status_code == 204
    assert [text for _, text, _ in sender.sent] == ["Phần một", "Phần hai"]
    assert client.post(url).status_code == 404  # once
    assert client.post(url.replace(f"/{failed['id']}/", "/999/")).status_code == 404
    # "Nhờ A.I. trả lời": what failed to go out answered nobody, and the Model does not see it.
    sender.failures = [False]
    receive(brain, incoming(bot_id, account_id, "Còn không?", msg_id="11"))
    script.answers = ["Dạ còn"]
    script.requests.clear()
    got = client.post(f"/api/chatbot-inbox/{chat.id}/ai-reply", json={"send": True})
    assert got.status_code == 200, got.text
    assert sender.sent[-1][1] == "Dạ còn"
    said = [m.content for m in script.requests[0].messages]
    assert said[-1] == "Còn không?"
    assert "Câu mới" not in said
    got = client.post(f"/api/chatbot-inbox/{chat.id}/ai-reply", json={"send": True})
    assert got.json()["error"]["details"]["reason"] == "already_answered"


def test_only_a_failed_connection_counts_as_never_sent() -> None:
    def api(error: Exception) -> tuple[Any, Any]:
        def answer(request: httpx.Request) -> httpx.Response:
            raise error

        transport = httpx.MockTransport(answer)
        return (
            TelegramApi("1:x", transport).call("sendMessage", {}),
            MessengerApi("t", "s", "v25.0", transport=transport).send_text(PSID, "Dạ"),
        )

    for error, unsent in (
        (httpx.ConnectError("no route"), True),
        (httpx.ConnectTimeout("slow"), True),
        (httpx.ReadTimeout("slow"), False),
        (httpx.RemoteProtocolError("closed"), False),
    ):
        assert never_sent(error) is unsent
        for call in api(error):
            with pytest.raises(EveError) as raised:
                asyncio.run(call)
            assert raised.value.details["unsent"] is unsent
