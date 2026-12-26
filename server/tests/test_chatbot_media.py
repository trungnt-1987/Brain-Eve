# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Pictures and files in the Hộp thư (v0.1.25): shown in the conversation, sent by the owner."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.chatbots import inbox_routes
from eve.chatbots.inbox import media_of
from eve.chatbots.models import ChatbotChat
from eve.chatbots.zalo import ZaloChatbots
from eve.core.errors import EveError
from eve.state import AppState
from tests.conftest import login
from tests.test_chatbots import FakeSender, _entry, make_agent

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
HTML = b"<html><script>alert(1)</script></html>"


class FakeAdapter:
    """The sidecar side: keeps what was sent, answers a media request from ``blobs``."""

    available = True

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []
        self.files: list[dict[str, Any]] = []
        self.blobs: dict[str, dict[str, Any]] = {}
        self.fail: EveError | None = None

    def on_feed(self, listener: Any) -> None:
        self.listener = listener

    async def account_messages(
        self, account_id: str, thread_id: str | None, since: int | None, limit: int, **_: Any
    ) -> dict[str, Any]:
        rows = [e for e in self.entries if e["seq"] > (since or 0)][:limit]
        return {"messages": rows, "cursor": rows[-1]["seq"] if rows else since or 0}

    async def account_send_file(
        self,
        account_id: str,
        thread_id: str,
        kind: str,
        name: str,
        data: bytes,
        caption: str,
        *,
        owner: bool = False,
    ) -> None:
        if self.fail is not None:
            raise self.fail
        self.files.append(
            {
                "thread": thread_id,
                "kind": kind,
                "name": name,
                "data": data,
                "caption": caption,
                "owner": owner,
            }
        )

    async def account_media(self, account_id: str, thread_id: str, msg_id: str) -> dict[str, Any]:
        return self.blobs[msg_id]


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


def zalo_chat(brain: AppState) -> tuple[str, str, int, FakeAdapter, ZaloChatbots]:
    store = brain.chatbots.store
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    bot = store.create(
        {"name": "Nhi", "agent_slug": make_agent(brain), "account_ids": [account.id]}, actor="t"
    )
    adapter = FakeAdapter()
    bridge = ZaloChatbots(store, brain.chatbots.runtime, adapter)  # type: ignore[arg-type]
    brain.chatbots.zalo = bridge
    store.seen(bot.id, account.id, "u1", "private", "Lan", customer=True)
    with brain.db.session() as session:
        row = session.query(ChatbotChat).filter_by(chat_id="u1").one().id
    return bot.id, account.id, row, adapter, bridge


def add(brain: AppState, ids: tuple[str, str], direction: str, text: str, **kw: Any) -> int:
    return brain.chatbots.store.add_message(ids[0], ids[1], "u1", direction, text, **kw)


def test_media_of_shapes() -> None:
    photo = media_of("image", "[photo] https://f.zdn.vn/a.jpg", "m1", "zalo_personal", 3, 9)
    assert photo == {
        "kind": "image", "src": "/api/chatbot-inbox/3/media/9", "name": "", "caption": ""
    }  # fmt: skip
    words = media_of("image", "Giá đây ạ", "m1", "zalo_personal", 3, 9)
    assert words is not None
    assert words["caption"] == "Giá đây ạ"
    pdf = media_of("file", "bao-gia.pdf", "m1", "zalo_personal", 3, 9)
    assert pdf is not None
    assert pdf["kind"] == "file"
    assert pdf["name"] == "bao-gia.pdf"
    bare = media_of("file", "[file] https://f.zdn.vn/x", "m1", "zalo_personal", 3, 9)
    assert bare is not None
    assert bare["name"] == ""
    # An owner echo saved before v0.1.25 as text still shows its picture.
    old = media_of("text", "[photo] https://f.zdn.vn/a.jpg", "m1", "zalo_personal", 3, 9)
    assert old is not None
    assert old["kind"] == "image"
    assert media_of("text", "xin chào", "m1", "zalo_personal", 3, 9) is None
    assert media_of("image", "[photo] https://x", "", "zalo_personal", 3, 9) is None
    assert media_of("image", "[photo] https://x", "m1", "telegram", 3, 9) is None
    assert media_of("voice", "[voice] https://x", "m1", "zalo_personal", 3, 9) is None


def test_messages_carry_media(brain: AppState) -> None:
    bot, account, row, _adapter, _bridge = zalo_chat(brain)
    a = add(
        brain, (bot, account), "in", "[photo] https://f.zdn.vn/a.jpg", kind="image", msg_id="m1"
    )
    b = add(brain, (bot, account), "in", "xin chào", msg_id="m2")
    c = add(brain, (bot, account), "owner", "hop-dong.pdf", kind="file", msg_id="m3")
    got = {m["id"]: m for m in brain.chatbots.inbox.messages(row)}
    assert got[a]["media"]["kind"] == "image"
    assert got[a]["media"]["caption"] == ""
    assert got[a]["media"]["src"] == f"/api/chatbot-inbox/{row}/media/{a}"
    assert got[b]["media"] is None
    assert got[c]["media"]["kind"] == "file"
    assert got[c]["media"]["name"] == "hop-dong.pdf"


def test_media_route(brain: AppState, client: TestClient, owner_secret: str) -> None:
    bot, account, row, adapter, _bridge = zalo_chat(brain)
    ids = (bot, account)
    photo = add(brain, ids, "in", "[photo] https://f.zdn.vn/a.jpg", kind="image", msg_id="m1")
    sheet = add(brain, ids, "in", "bang-gia.xlsx", kind="file", msg_id="m2")
    fake = add(brain, ids, "in", "[photo] https://f.zdn.vn/b.jpg", kind="image", msg_id="m3")
    plain = add(brain, ids, "in", "xin chào", msg_id="m4")
    adapter.blobs = {
        "m1": {"data": PNG, "name": None, "ext": "png"},
        "m2": {"data": b"PK\x03\x04sheet", "name": "bang-gia.xlsx", "ext": "xlsx"},
        "m3": {"data": HTML, "name": None, "ext": "jpg"},
    }
    url = f"/api/chatbot-inbox/{row}/media/"
    assert client.get(url + str(photo)).status_code == 401
    login(client, owner_secret)
    ok = client.get(url + str(photo))
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/png"
    assert ok.content == PNG
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in ok.headers["content-security-policy"]
    assert "private" in ok.headers["cache-control"]
    # Asked as a download, a picture comes as a file.
    dl = client.get(url + f"{photo}?download=1")
    assert dl.headers["content-type"] == "application/octet-stream"
    assert dl.headers["content-disposition"].startswith("attachment;")
    # A file is never shown in the page.
    xls = client.get(url + str(sheet))
    assert xls.headers["content-type"] == "application/octet-stream"
    assert "bang-gia.xlsx" in xls.headers["content-disposition"]
    # Bytes that are not a picture are never served as one, whatever the message says.
    spoof = client.get(url + str(fake))
    assert spoof.headers["content-type"] == "application/octet-stream"
    assert spoof.headers["content-disposition"].startswith("attachment;")
    # A text message, another chat's message and an unknown one have nothing to show.
    assert client.get(url + str(plain)).status_code == 404
    assert client.get(url + "99999").status_code == 404
    assert client.get(f"/api/chatbot-inbox/9999/media/{photo}").status_code == 404
    brain.chatbots.zalo = None
    assert client.get(url + str(photo)).status_code == 404


def test_attachment_route(brain: AppState, client: TestClient, owner_secret: str) -> None:
    bot, _account, row, adapter, _bridge = zalo_chat(brain)
    store = brain.chatbots.store
    store.set_enabled(bot, True, actor="t")
    url = f"/api/chatbot-inbox/{row}/attachment"
    assert client.post(url + "?name=a.png", content=PNG).status_code == 401
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"}
    ok = client.post(url + "?name=anh.png&caption=Giá%20đây", content=PNG, headers=headers)
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"taken_over": True}  # a bot chat: Tiếp quản, like a typed reply
    sent = adapter.files[-1]
    assert sent["name"] == "anh.png"
    assert sent["data"] == PNG
    assert sent["caption"] == "Giá đây"
    assert sent["owner"] is True
    assert sent["kind"] == "user"
    assert sent["thread"] == "u1"
    assert store.chat_by_row(row).mode == "human"
    # Folders in the name are dropped; a plain file needs no picture bytes.
    doc = client.post(url + "?name=..%2F..%2Fbao-gia.pdf", content=b"%PDF-1.4", headers=headers)
    assert doc.status_code == 200
    assert adapter.files[-1]["name"] == "bao-gia.pdf"
    # Refused before anything is sent.
    sent_before = len(adapter.files)
    for query, body, code in [
        ("?name=khongduoi", PNG, "bad_file"),
        ("?name=.png", PNG, "bad_file"),
        ("?name=anh.png", HTML, "bad_file"),  # not the picture its name says
        ("?name=anh.jpg", b"", "bad_file"),
    ]:
        refused = client.post(url + query, content=body, headers=headers)
        assert refused.status_code == 400, query
        assert refused.json()["error"]["code"] == code
    assert len(adapter.files) == sent_before
    assert (
        client.post(url + "?name=" + "a" * 130 + ".png", content=PNG, headers=headers).status_code
        == 400
    )
    # JPEG goes too.
    assert client.post(url + "?name=a.jpeg", content=JPEG, headers=headers).status_code == 200


def test_attachment_limits_and_failures(
    brain: AppState, client: TestClient, owner_secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot, _account, row, adapter, _bridge = zalo_chat(brain)
    store = brain.chatbots.store
    store.set_enabled(bot, True, actor="t")
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"}
    url = f"/api/chatbot-inbox/{row}/attachment?name=a.pdf"
    monkeypatch.setattr(inbox_routes, "FILE_MAX_BYTES", 100)
    big = client.post(url, content=b"x" * 101, headers=headers)
    assert big.status_code == 413
    assert big.json()["error"]["code"] == "payload_too_large"
    assert adapter.files == []
    monkeypatch.setattr(inbox_routes, "FILE_MAX_BYTES", 25 * 1024 * 1024)
    # Zalo refuses: the chat goes back to the bot and the page is told why.
    adapter.fail = EveError("Zalo cá nhân: not allowed")
    refused = client.post(url, content=b"%PDF", headers=headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "send_failed"
    assert store.chat_by_row(row).mode == "ai"


def test_channel_without_files(brain: AppState, client: TestClient, owner_secret: str) -> None:
    from tests.test_chatbots import incoming, make_bot, receive

    bot_id, account_id, _sender = make_bot(brain)
    receive(brain, incoming(bot_id, account_id, "Alo"))
    with brain.db.session() as session:
        row = session.query(ChatbotChat).filter_by(chat_id="555").one().id
    assert isinstance(brain.chatbots.runtime.senders["telegram"], FakeSender)
    csrf = login(client, owner_secret)
    r = client.post(
        f"/api/chatbot-inbox/{row}/attachment?name=a.pdf",
        content=b"%PDF",
        headers={"X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 409
    assert r.json()["error"]["details"]["reason"] == "no_file_channel"


def test_owner_picture_echo_is_stored_as_a_picture(brain: AppState) -> None:
    _bot, account, row, adapter, bridge = zalo_chat(brain)
    store = brain.chatbots.store
    adapter.entries = [_entry(1, "tin cũ")]
    acc = store.account(account)
    asyncio.run(bridge.read_once(acc))  # a new account starts at the end
    adapter.entries.append(
        _entry(
            2,
            "[photo] https://f.zdn.vn/z.jpg",
            kind="photo",
            from_self=True,
            sender_id="me1",
            msg_id="e1",
        )
    )

    async def pump() -> None:
        await bridge.read_once(store.account(account))
        await asyncio.gather(*brain.chatbots.runtime._tasks)

    asyncio.run(pump())
    shown = [m for m in brain.chatbots.inbox.messages(row) if m["direction"] == "owner"]
    assert len(shown) == 1
    assert shown[0]["kind"] == "image"
    assert shown[0]["media"]["kind"] == "image"


def test_owner_reply_in_a_group_quotes_only_a_text_message(brain: AppState) -> None:
    """The last thing a customer wrote was a link: the reply must still go (v0.1.25)."""
    from tests.test_chatbots import incoming, make_bot, receive

    bot_id, account_id, sender = make_bot(brain)
    group = {"chat_type": "group", "chat_id": "-100"}
    receive(brain, incoming(bot_id, account_id, "Đi xe điện được không?", msg_id="7", **group))
    receive(
        brain, incoming(bot_id, account_id, "https://fb.com/x", msg_id="8", kind="link", **group)
    )
    with brain.db.session() as session:
        row = session.query(ChatbotChat).filter_by(chat_id="-100").one().id
    asyncio.run(brain.chatbots.runtime.owner_reply(row, "Thử một lần cho biết"))
    assert sender.sent[-1] == ("-100", "Thử một lần cho biết", "7")  # the text, not the link
    # Nothing but a link in the chat: nothing to quote, the reply goes out plain.
    other = {"chat_type": "group", "chat_id": "-200"}
    receive(
        brain, incoming(bot_id, account_id, "https://fb.com/y", msg_id="9", kind="link", **other)
    )
    with brain.db.session() as session:
        row2 = session.query(ChatbotChat).filter_by(chat_id="-200").one().id
    asyncio.run(brain.chatbots.runtime.owner_reply(row2, "Dạ"))
    chat_sent, text_sent, quoted_sent = sender.sent[-1]
    assert (chat_sent, text_sent) == ("-200", "Dạ")
    assert quoted_sent is None


def test_hidden_characters_never_reach_a_file_name(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    """A direction mark would turn "cv<RLO>fdp.exe" into "cvexe.pdf" on screen."""
    bot, account, row, adapter, _bridge = zalo_chat(brain)
    ids = (bot, account)
    brain.chatbots.store.set_enabled(bot, True, actor="t")
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"}
    sent = client.post(
        f"/api/chatbot-inbox/{row}/attachment?name=cv%E2%80%AEfdp.exe%E2%80%8B",
        content=b"MZ",
        headers=headers,
    )
    assert sent.status_code == 200
    assert adapter.files[-1]["name"] == "cvfdp.exe"
    shown = media_of("file", "a\u202etxt.exe", "m", "zalo_personal", 1, 2)
    assert shown is not None
    assert shown["name"] == "atxt.exe"
    # The name of a stranger's file keeps no mark either, and a stray extension is cleaned.
    mid = add(brain, ids, "in", "evil\u202etxt.html", kind="file", msg_id="m9")
    adapter.blobs = {"m9": {"data": b"x", "name": None, "ext": "svg\r\nX: y"}}
    got = client.get(f"/api/chatbot-inbox/{row}/media/{mid}")
    assert "\u202e" not in got.headers["content-disposition"]
    assert "%E2%80%AE" not in got.headers["content-disposition"]
    # A long description in place of a name falls back to the name the channel gave.
    long_id = add(brain, ids, "in", "x" * 300, kind="file", msg_id="m10")
    adapter.blobs["m10"] = {"data": b"x", "name": "zz.pdf", "ext": "pdf"}
    named = client.get(f"/api/chatbot-inbox/{row}/media/{long_id}")
    assert 'filename="zz.pdf"' in named.headers["content-disposition"]


def test_sending_a_file_drops_the_waiting_draft(brain: AppState) -> None:
    bot, _account, row, _adapter, _bridge = zalo_chat(brain)
    store = brain.chatbots.store
    store.set_enabled(bot, True, actor="t")
    store.set_mode(row, "draft")
    store.save_draft(row, "bản nháp cũ")
    asyncio.run(brain.chatbots.runtime.owner_send_file(row, "a.pdf", b"%PDF", ""))
    assert store.draft(row) is None
