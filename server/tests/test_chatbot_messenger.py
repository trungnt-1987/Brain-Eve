# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Messenger as a chatbot channel (v0.1.0). Meta is a mock: nothing here touches the network."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.channels.base import SeenCache
from eve.chatbots.messenger import (
    EVE_TAG,
    MessengerApi,
    MessengerError,
    app_secret_name,
    parse,
    plain,
    signature,
    token_secret,
)
from eve.chatbots.store import UNKNOWN, InvalidChatbotError
from eve.core.errors import ConflictError, NotFoundError
from eve.meta.graph import Graph
from eve.state import AppState
from tests.conftest import login
from tests.test_chatbots import Script, make_agent

PAGE = "1234567890"
PSID = "5550001111"
TOKEN = "EAAB" + "t" * 60
APP_SECRET = "fakefakefakefakefakefakefakefake"


class Meta:
    """A scripted graph.facebook.com that remembers what it was asked."""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.fail: dict[str, tuple[int, int]] = {}  # path tail -> (http status, error code)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        assert request.url.host == "graph.facebook.com"
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert TOKEN not in str(request.url)
        assert "appsecret_proof" in request.url.params
        tail = request.url.path.split("/", 2)[-1]
        if tail in self.fail:
            status, code = self.fail[tail]
            return httpx.Response(status, json={"error": {"code": code, "message": "secret text"}})
        if tail == "me":
            return httpx.Response(200, json={"id": PAGE, "name": "Shop Page"})
        if tail.endswith("subscribed_apps"):
            return httpx.Response(200, json={"success": True})
        if tail == "me/messages":
            return httpx.Response(200, json={"recipient_id": PSID, "message_id": "m.out1"})
        return httpx.Response(200, json={"name": "Lan"})

    def sends(self) -> list[dict[str, Any]]:
        out = []
        for r in self.calls:
            if r.url.path.endswith("/me/messages") and r.method == "POST":
                body = json.loads(r.content)
                if "message" in body:
                    out.append(body)
        return out


def event(text: str = "Xin chào", mid: str = "m.in1", **extra: Any) -> dict[str, Any]:
    return {
        "sender": {"id": PSID},
        "recipient": {"id": PAGE},
        "message": {"mid": mid, "text": text, **extra},
    }


def echo(mid: str, text: str, **extra: Any) -> dict[str, Any]:
    """The Page speaking to the customer (Meta posts it back as an echo)."""
    message = {"mid": mid, "text": text, "is_echo": True, **extra}
    return {"sender": {"id": PAGE}, "recipient": {"id": PSID}, "message": message}


def body(*events: dict[str, Any], page: str = PAGE) -> bytes:
    return json.dumps(
        {"object": "page", "entry": [{"id": page, "time": 1, "messaging": list(events)}]}
    ).encode()


# -- parsing ----------------------------------------------------------------------------------


def test_a_message_a_postback_and_attachments_become_events() -> None:
    sticker = event(
        "", mid="m.s", attachments=[{"type": "image", "payload": {"sticker_id": 369239263222822}}]
    )
    got = parse(
        body(
            event("Giá bao nhiêu?"),
            {
                "sender": {"id": PSID},
                "recipient": {"id": PAGE},
                "postback": {"mid": "m.p", "title": "Xem giá", "payload": "PRICE"},
            },
            event(
                "", mid="m.img", attachments=[{"type": "image", "payload": {"url": "https://x"}}]
            ),
            event("", mid="m.aud", attachments=[{"type": "audio", "payload": {}}]),
            event("", mid="m.q", quick_reply={"payload": "YES"}),
            sticker,
            event("", mid="m.s2", attachments=[{"type": "image", "payload": {"sticker_id": 1}}]),
        )
    )
    assert [(e.text, e.kind) for e in got] == [
        ("Giá bao nhiêu?", "text"),
        ("Xem giá", "text"),
        ("", "photo"),
        ("", "voice"),
        ("YES", "text"),
        ("👍", "sticker"),
        ("", "sticker"),
    ]
    assert all(e.page_id == PAGE and e.psid == PSID and not e.echo for e in got)


def test_receipts_the_pages_own_id_and_other_objects_are_ignored() -> None:
    receipt = {"sender": {"id": PSID}, "recipient": {"id": PAGE}, "delivery": {"mids": ["x"]}}
    own = {"sender": {"id": PAGE}, "recipient": {"id": PSID}, "message": {"mid": "m", "text": "hi"}}
    assert parse(body(receipt, own)) == []
    assert parse(json.dumps({"object": "instagram", "entry": []}).encode()) == []
    assert parse(b"[]") == []
    with pytest.raises(ValueError, match="Expecting"):
        parse(b"not json")


def test_an_echo_names_the_customer_and_says_who_wrote() -> None:
    mine = {
        "sender": {"id": PAGE},
        "recipient": {"id": PSID},
        "message": {"mid": "m.e1", "text": "Dạ", "is_echo": True, "metadata": EVE_TAG},
    }
    staff = {
        "sender": {"id": PAGE},
        "recipient": {"id": PSID},
        "message": {"mid": "m.e2", "text": "Em chào chị", "is_echo": True},
    }
    one, two = parse(body(mine, staff))
    assert (one.echo, one.tagged, one.psid) == (True, True, PSID)
    assert (two.echo, two.tagged, two.text) == (True, False, "Em chào chị")


def test_plain_text_has_no_markdown() -> None:
    assert plain("**Giá** là `100k`\n- một\n- hai\n# Tiêu đề\n[web](https://a.vn)") == (
        "Giá là 100k\n• một\n• hai\nTiêu đề\nweb (https://a.vn)"
    )


# -- the Graph client -------------------------------------------------------------------------


def test_meta_errors_are_explained_without_the_token_and_busy_ones_are_retried() -> None:
    meta = Meta()
    sleeps: list[float] = []

    async def nap(seconds: float) -> None:
        sleeps.append(seconds)

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(meta), sleep=nap)
    meta.fail["me/messages"] = (400, 613)
    with pytest.raises(MessengerError) as busy:
        asyncio.run(api.send_text(PSID, "hi"))
    assert sleeps == [2.0, 4.0]
    assert "limiting" in busy.value.message
    meta.fail["me/messages"] = (400, 2018278)
    with pytest.raises(MessengerError) as late:
        asyncio.run(api.send_text(PSID, "hi"))
    assert "24 hours" in late.value.message
    assert TOKEN not in late.value.message
    assert "secret text" not in late.value.message


def test_a_subscription_keeps_the_fields_meta_accepts() -> None:
    meta = Meta()
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("subscribed_apps"):
            fields = json.loads(request.content)["subscribed_fields"]
            asked.append(fields)
            if "message_echoes" in fields:
                return httpx.Response(400, json={"error": {"code": 100}})
        return meta(request)

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(handler))
    assert asyncio.run(api.subscribe(PAGE)) == ["messages", "messaging_postbacks", "feed"]
    assert asked[-2:] == [
        "messages,messaging_postbacks,message_echoes",
        "messages,messaging_postbacks,feed",
    ]


# -- the account and the webhook --------------------------------------------------------------


@pytest.fixture
def brain(state: AppState, owner_secret: str) -> AppState:
    state.init_vault()
    return state


def add_page(brain: AppState, meta: Meta | None = None) -> tuple[str, Meta]:
    meta = meta or Meta()
    brain.chatbots.messenger.transport = httpx.MockTransport(meta)
    brain.meta.pages.graph = Graph("v23.0", httpx.MockTransport(meta))
    view = asyncio.run(brain.chatbots.add_messenger(TOKEN, APP_SECRET, "", actor="trung"))
    return view.id, meta


def test_adding_a_page_keeps_both_secrets_and_listens_to_it(brain: AppState) -> None:
    account_id, meta = add_page(brain)
    account = brain.chatbots.store.account(account_id)
    assert (account.channel, account.external_id, account.label) == ("messenger", PAGE, "Shop Page")
    assert account.last_error == ""
    assert brain.secrets.get(token_secret(account_id)) == TOKEN
    assert brain.secrets.get(app_secret_name(account_id)) == APP_SECRET
    assert any(r.url.path.endswith(f"/{PAGE}/subscribed_apps") for r in meta.calls)
    with pytest.raises(ConflictError):
        asyncio.run(brain.chatbots.add_messenger(TOKEN, APP_SECRET, "", actor="trung"))


def test_a_wrong_token_or_secret_is_refused_before_anything_is_kept(brain: AppState) -> None:
    meta = Meta()
    meta.fail["me"] = (400, 190)
    brain.chatbots.messenger.transport = httpx.MockTransport(meta)
    with pytest.raises(MessengerError) as err:
        asyncio.run(brain.chatbots.add_messenger(TOKEN, APP_SECRET, "", actor="trung"))
    assert TOKEN not in err.value.message
    assert brain.chatbots.store.accounts() == []
    with pytest.raises(InvalidChatbotError):
        asyncio.run(brain.chatbots.add_messenger(TOKEN, "short", "", actor="trung"))
    with pytest.raises(InvalidChatbotError):
        asyncio.run(brain.chatbots.add_messenger("has space", APP_SECRET, "", actor="trung"))


def test_removing_a_page_unsubscribes_it_and_forgets_its_secrets(brain: AppState) -> None:
    account_id, meta = add_page(brain)
    asyncio.run(brain.chatbots.remove_account(account_id, actor="trung"))
    assert any(r.method == "DELETE" and r.url.path.endswith("subscribed_apps") for r in meta.calls)
    for name in (token_secret(account_id), app_secret_name(account_id)):
        with pytest.raises(NotFoundError):
            brain.secrets.get(name)


def test_the_owner_sees_the_callback_url_and_the_verify_token(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    assert client.get("/api/chatbots-accounts/messenger/webhook").status_code == 401
    login(client, owner_secret)
    info = client.get("/api/chatbots-accounts/messenger/webhook").json()
    assert info["verify_token"] == brain.chatbots.messenger.verify_token()
    assert info["events"] == ["messages", "messaging_postbacks", "message_echoes", "feed"]
    assert info["url"] is None or info["url"].endswith(
        f"/chatbot/messenger/{brain.chatbots.messenger.hook_token()}"
    )


def test_the_handshake_needs_both_the_path_and_the_verify_token(
    brain: AppState, client: TestClient
) -> None:
    hook = brain.chatbots.messenger.hook_token()
    good = {"hub.mode": "subscribe", "hub.verify_token": brain.chatbots.messenger.verify_token(),
            "hub.challenge": "1158201444"}  # fmt: skip
    ok = client.get(f"/webhooks/chatbot/messenger/{hook}", params=good)
    assert (ok.status_code, ok.text) == (200, "1158201444")
    assert (
        client.get(
            f"/webhooks/chatbot/messenger/{hook}", params={**good, "hub.verify_token": "x"}
        ).status_code
        == 401
    )
    assert client.get("/webhooks/chatbot/messenger/wrong", params=good).status_code == 401
    assert (
        client.get(
            f"/webhooks/chatbot/messenger/{hook}", params={**good, "hub.mode": "x"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            f"/webhooks/chatbot/messenger/{hook}", params={**good, "hub.challenge": "<b>"}
        ).status_code
        == 401
    )


def test_a_post_must_be_signed_by_the_app_secret_of_a_page(
    brain: AppState, client: TestClient
) -> None:
    add_page(brain)
    hook = brain.chatbots.messenger.hook_token()
    url = f"/webhooks/chatbot/messenger/{hook}"
    data = body(event())
    signed = {"X-Hub-Signature-256": signature(APP_SECRET, data)}
    assert client.post(url, content=data).status_code == 401
    assert (
        client.post(
            url, content=data, headers={"X-Hub-Signature-256": signature("x" * 32, data)}
        ).status_code
        == 401
    )
    assert (
        client.post("/webhooks/chatbot/messenger/wrong", content=data, headers=signed).status_code
        == 401
    )
    assert client.post(url, content=data + b" ", headers=signed).status_code == 401  # body changed
    assert client.post(url, content=data, headers=signed).status_code == 200
    # Signed junk is acknowledged and dropped, never an error page.
    junk = b"not json"
    assert (
        client.post(
            url, content=junk, headers={"X-Hub-Signature-256": signature(APP_SECRET, junk)}
        ).status_code
        == 200
    )


def test_a_signature_speaks_only_for_its_own_page(brain: AppState) -> None:
    """Security review v0.1.3, M3: the secret of one Page must not open another."""
    add_page(brain)
    other = brain.chatbots.store.add_account(
        "messenger", "Other", external_id="777000", actor="trung"
    )
    brain.secrets.set(app_secret_name(other.id), "y" * 32, actor="trung")
    messenger = brain.chatbots.messenger
    data = body(event())
    for secret, page in ((APP_SECRET, PAGE), ("y" * 32, "777000")):
        signed = {"x-hub-signature-256": signature(secret, data)}
        assert messenger.authentic(messenger.hook_token(), data, signed) == frozenset({page})


def test_no_page_added_means_nothing_can_be_signed(brain: AppState, client: TestClient) -> None:
    hook = brain.chatbots.messenger.hook_token()
    data = body(event())
    response = client.post(
        f"/webhooks/chatbot/messenger/{hook}",
        content=data,
        headers={"X-Hub-Signature-256": signature("", data)},
    )
    assert response.status_code == 401


# -- a customer writes ------------------------------------------------------------------------


def make_bot(brain: AppState, account_id: str) -> str:
    agent = make_agent(brain)
    bot = brain.chatbots.store.create(
        {"name": "Nhi", "agent_slug": agent, "account_ids": [account_id], "quiet_wait_s": 0},
        actor="trung",
    )
    brain.chatbots.store.set_enabled(bot.id, True, actor="trung")
    return bot.id


def deliver(brain: AppState, data: bytes) -> int:
    async def go() -> int:
        sent = await brain.chatbots.messenger.handle(data)
        for _ in range(50):
            tasks = [t for t in brain.chatbots.runtime._tasks if not t.done()]
            if not tasks:
                break
            await asyncio.gather(*tasks, return_exceptions=True)
        return sent

    return asyncio.run(go())


def test_a_customer_message_is_answered_in_plain_text_through_the_graph(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["**Dạ** shop mở cửa 8h ạ."]))
    account_id, meta = add_page(brain)
    make_bot(brain, account_id)
    assert deliver(brain, body(event("Mấy giờ mở cửa?"))) == 1
    sent = meta.sends()
    assert len(sent) == 1
    assert sent[0]["recipient"] == {"id": PSID}
    assert sent[0]["messaging_type"] == "RESPONSE"
    assert sent[0]["message"] == {"text": "Dạ shop mở cửa 8h ạ.", "metadata": EVE_TAG}
    posts = [json.loads(r.content) for r in meta.calls if r.method == "POST"]
    assert "mark_seen" in [p.get("sender_action") for p in posts]


def test_the_same_message_twice_is_answered_once(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Dạ.", "Dạ lần hai."]))
    account_id, meta = add_page(brain)
    make_bot(brain, account_id)
    assert deliver(brain, body(event(mid="m.same"))) == 1
    assert deliver(brain, body(event(mid="m.same"))) == 0
    assert len(meta.sends()) == 1


def test_a_webhook_sent_again_after_a_restart_is_answered_once(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Dạ.", "Dạ lần hai."]))
    account_id, meta = add_page(brain)
    make_bot(brain, account_id)
    assert deliver(brain, body(event(mid="m.same"))) == 1
    brain.chatbots.messenger._seen = SeenCache()
    brain.chatbots.runtime._taken.clear()
    deliver(brain, body(event(mid="m.same")))
    assert len(meta.sends()) == 1


def test_a_page_that_was_not_added_is_dropped(brain: AppState) -> None:
    account_id, meta = add_page(brain)
    make_bot(brain, account_id)
    assert deliver(brain, body(event(), page="999888777")) == 0
    assert meta.sends() == []


def test_a_message_without_words_or_kind_is_not_answered(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["?"]))
    account_id, meta = add_page(brain)
    make_bot(brain, account_id)
    assert deliver(brain, body(event(""))) == 0
    assert meta.sends() == []


def test_an_answer_without_a_word_from_meta_is_settled_by_its_echo(brain: AppState) -> None:
    """R3A-02: it said "Không gửi được", and "Gửi lại" sent it to the customer a second time."""
    account_id, meta = add_page(brain)
    bot_id = make_bot(brain, account_id)

    def lost(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/me/messages") and b'"text"' in request.content:
            raise httpx.ReadTimeout("slow")
        return meta(request)

    brain.chatbots.messenger.transport = httpx.MockTransport(lost)
    deliver(brain, body(event("Còn không?")))
    chat = brain.chatbots.store.chat(bot_id, account_id, PSID)
    assert chat is not None
    said = brain.chatbots.inbox.messages(chat.id)[-1]
    assert said["error"] == UNKNOWN
    # The echo of a later answer in the same words is not its echo (R4-03).
    brain.chatbots.store.add_message(bot_id, account_id, PSID, "out", said["text"], msg_id="m.out8")
    deliver(brain, body(echo("m.out8", said["text"], metadata=EVE_TAG)))
    assert brain.chatbots.inbox.messages(chat.id)[-2]["error"] == UNKNOWN
    deliver(brain, body(echo("m.out9", said["text"], metadata=EVE_TAG)))
    assert [m["error"] for m in brain.chatbots.inbox.messages(chat.id)] == ["", "", ""]


def test_staff_answering_by_hand_makes_the_bot_yield(brain: AppState) -> None:
    account_id, _ = add_page(brain)
    bot_id = make_bot(brain, account_id)
    wrote: list[tuple[Any, ...]] = []

    async def record(*args: Any, **kw: Any) -> None:
        wrote.append((args, kw))

    brain.chatbots.runtime.owner_wrote = record  # type: ignore[method-assign]
    own = echo("m.e1", "Dạ", metadata=EVE_TAG)
    staff = echo("m.e2", "Em chào chị")
    assert deliver(brain, body(own, staff)) == 0
    assert len(wrote) == 1
    args, kw = wrote[0]
    assert args[:5] == (bot_id, account_id, PSID, "Em chào chị", "private")
    assert kw["msg_id"] == "m.e2"


def test_long_answers_are_cut_into_messages_under_the_limit(brain: AppState) -> None:
    account_id, meta = add_page(brain)
    account = brain.chatbots.store.account(account_id)
    text = " ".join(["chào"] * 900)
    asyncio.run(brain.chatbots.messenger.send(account, PSID, "private", text))
    sent = [m["message"]["text"] for m in meta.sends()]
    assert len(sent) == 3
    assert all(len(s) <= 1900 for s in sent)
    assert " ".join(sent) == text


def test_a_paused_brain_asks_meta_to_try_again(
    brain: AppState, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_page(brain)
    monkeypatch.setattr(type(brain), "paused", property(lambda self: True))
    hook = brain.chatbots.messenger.hook_token()
    data = body(event())
    response = client.post(
        f"/webhooks/chatbot/messenger/{hook}",
        content=data,
        headers={"X-Hub-Signature-256": signature(APP_SECRET, data)},
    )
    assert response.status_code == 503
