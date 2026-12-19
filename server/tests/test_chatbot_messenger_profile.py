# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Names and pictures of Messenger customers (v0.1.14). Meta is a mock: nothing touches the net."""

from __future__ import annotations

import asyncio
import io

import httpx
import pytest
from PIL import Image

from eve.chatbots.messenger import (
    MessengerApi,
    MessengerError,
    picture_url_ok,
    small_picture,
)
from eve.chatbots.models import ChatbotAvatar
from eve.state import AppState
from tests.test_chatbot_messenger import (
    APP_SECRET,
    PSID,
    TOKEN,
    Meta,
    add_page,
    body,
    brain,  # noqa: F401  (fixture)
    deliver,
    event,
    make_bot,
)
from tests.test_chatbots import Script

PIC = "https://platform-lookaside.fbsbx.com/platform/profilepic/?psid=5550001111&hash=x"
CDN = "https://scontent-sin6-1.xx.fbcdn.net/v/t39/me.jpg"


def png(size: int = 600) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (size, size), (200, 30, 30)).save(out, format="PNG")
    return out.getvalue()


class Profiles(Meta):
    """Meta that answers the profile call and serves the picture through one redirect."""

    def __init__(self, *, name: bool = True) -> None:
        super().__init__()
        self.name = name
        self.profile_fields: list[str] = []
        self.picture_calls: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "graph.facebook.com":
            self.picture_calls.append(request)
            assert "authorization" not in request.headers  # the Page token never goes there
            if request.url.host.startswith("platform-lookaside"):
                return httpx.Response(302, headers={"location": CDN})
            return httpx.Response(200, headers={"content-type": "image/png"}, content=png())
        tail = request.url.path.split("/", 2)[-1]
        if tail == PSID:
            fields = request.url.params.get("fields", "")
            self.profile_fields.append(fields)
            if not self.name:
                return httpx.Response(
                    400, json={"error": {"code": 100, "message": "no permission secret"}}
                )
            return httpx.Response(200, json={"name": "Lan Nguyễn", "profile_pic": PIC})
        return super().__call__(request)


def test_the_picture_address_must_be_meta_https() -> None:
    assert picture_url_ok(PIC)
    assert picture_url_ok(CDN)
    for bad in (
        "http://scontent.fbcdn.net/a.jpg",
        "https://evil.example.com/a.jpg",
        "https://fbcdn.net.evil.com/a.jpg",
        "https://user@scontent.fbcdn.net/a.jpg",
        "https://scontent.fbcdn.net:8443/a.jpg",
        "file:///etc/passwd",
        "",
    ):
        assert not picture_url_ok(bad), bad


def test_a_picture_becomes_a_small_jpeg_and_a_non_image_is_refused() -> None:
    got = small_picture(png(800))
    assert got is not None
    assert got[0] == "image/jpeg"
    assert len(got[1]) < 20_000
    with Image.open(io.BytesIO(got[1])) as image:
        assert max(image.size) <= 192
    assert small_picture(b"<html>not a picture</html>") is None
    assert small_picture(b"") is None


def test_the_profile_falls_back_to_the_fields_a_page_may_read() -> None:
    asked: list[str] = []

    def meta(request: httpx.Request) -> httpx.Response:
        fields = request.url.params.get("fields", "")
        asked.append(fields)
        if fields.startswith("name"):
            return httpx.Response(400, json={"error": {"code": 100, "message": "x"}})
        return httpx.Response(
            200, json={"first_name": "Lan", "last_name": "Nguyễn", "profile_pic": PIC}
        )

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(meta))
    assert asyncio.run(api.profile(PSID)) == ("Lan Nguyễn", PIC)
    assert asked == ["name,profile_pic", "first_name,last_name,profile_pic"]

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 100, "message": "x"}})

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(refused))
    with pytest.raises(MessengerError):
        asyncio.run(api.profile(PSID))


def test_a_picture_from_another_host_is_never_fetched() -> None:
    calls: list[str] = []

    def meta(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://evil.example.com/x.png"})

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(meta))
    with pytest.raises(MessengerError):
        asyncio.run(api.picture(PIC))
    assert calls == [PIC]


def test_the_round_names_the_chat_and_keeps_the_picture(brain: AppState) -> None:  # noqa: F811
    brain.chat.registry.override("fake", lambda: Script(["Dạ."]))
    meta = Profiles(name=False)  # Meta refuses the profile while the message comes in
    account_id, _ = add_page(brain, meta)
    bot_id = make_bot(brain, account_id)
    assert deliver(brain, body(event("Xin chào"))) == 1
    store = brain.chatbots.store
    account = store.account(account_id)
    chat = store.chat(bot_id, account_id, PSID)
    assert chat is not None
    assert not chat.title
    messenger = brain.chatbots.messenger

    assert asyncio.run(messenger.profile_round(account)) == 0  # still refused: nothing kept
    assert store.avatar_of(chat.id) is None

    meta.name = True  # the app went live; the failed try is not held against the chat
    messenger._profiles.clear()
    with store._db.session() as session:
        for row in session.query(ChatbotAvatar).all():
            row.failed_at = None
    assert asyncio.run(messenger.profile_round(account)) == 1
    picture = store.avatar_of(chat.id)
    assert picture is not None
    assert picture[0] == "image/jpeg"
    named = store.chat(bot_id, account_id, PSID)
    assert named is not None
    assert named.title == "Lan Nguyễn"
    assert [r.url.host for r in meta.picture_calls] == [
        "platform-lookaside.fbsbx.com",
        "scontent-sin6-1.xx.fbcdn.net",
    ]
    # The fields were really asked for (they used to be lost on the way).
    assert "name,profile_pic" in meta.profile_fields

    assert asyncio.run(messenger.profile_round(account)) == 0  # nothing left to do


def test_an_empty_profile_is_filled_in_from_the_pages_conversation() -> None:
    """An app without Advanced Access to the user profile gets ``{}`` for customers outside its
    team; the conversation the Page has with them still names the customer."""
    asked: list[str] = []

    def meta(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[-1])
        if request.url.path.endswith("/conversations"):
            assert request.url.params.get("user_id") == PSID
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "participants": {
                                "data": [
                                    {"id": "1111", "name": "Trang"},
                                    {"id": PSID, "name": "Lan  Nguyễn"},
                                ]
                            }
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"id": PSID})

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(meta))
    assert asyncio.run(api.profile(PSID)) == ("Lan Nguyễn", "")
    # Both field lists, the picture edge, then the conversation for the name.
    assert asked == [PSID, PSID, "picture", "conversations"]


def test_the_picture_edge_gives_the_picture_when_the_fields_do_not() -> None:
    def meta(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/picture"):
            assert request.url.params.get("redirect") == "false"
            return httpx.Response(200, json={"data": {"is_silhouette": False, "url": PIC}})
        return httpx.Response(200, json={"first_name": "Lan", "last_name": "Nguyễn"})

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(meta))
    assert asyncio.run(api.profile_full(PSID)) == ("Lan Nguyễn", PIC, "")


def test_a_silhouette_is_no_picture_and_the_reason_is_returned() -> None:
    def meta(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/picture"):
            return httpx.Response(200, json={"data": {"is_silhouette": True, "url": CDN}})
        return httpx.Response(200, json={"name": "Lan Nguyễn"})

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(meta))
    name, picture, why = asyncio.run(api.profile_full(PSID))
    assert (name, picture) == ("Lan Nguyễn", "")
    assert "silhouette" in why


def test_a_refusal_shows_meta_subcode_and_message() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": 100,
                    "error_subcode": 2018218,
                    "message": "(#100) No profile available for this user.",
                }
            },
        )

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(refused))
    with pytest.raises(MessengerError, match=r"Meta code 100/2018218: .*No profile available"):
        asyncio.run(api.profile(PSID))


def test_the_bot_log_says_once_why_no_picture_was_kept(brain: AppState) -> None:  # noqa: F811
    brain.chat.registry.override("fake", lambda: Script(["Dạ."]))
    meta = Profiles(name=False)
    account_id, _ = add_page(brain, meta)
    bot_id = make_bot(brain, account_id)
    assert deliver(brain, body(event("Xin chào"))) == 1
    store = brain.chatbots.store
    account = store.account(account_id)
    messenger = brain.chatbots.messenger
    asyncio.run(messenger.profile_round(account))
    asyncio.run(messenger.profile_round(account))
    told = [e for e in store.events(bot_id) if e.reason.startswith("Chưa lấy được ảnh khách")]
    assert len(told) == 1  # an hour apart at most
    assert "Meta code 100" in told[0].reason


def test_a_refusal_names_the_meta_code() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 2018218, "message": "x"}})

    api = MessengerApi(TOKEN, APP_SECRET, "v23.0", httpx.MockTransport(refused))
    with pytest.raises(MessengerError, match="Meta code 2018218"):
        asyncio.run(api.profile(PSID))


class BrokenPictures(Profiles):
    """Meta gives the picture address, but the picture host answers 403 (v0.1.22)."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "graph.facebook.com":
            self.picture_calls.append(request)
            return httpx.Response(403, content=b"denied")
        return super().__call__(request)


def test_the_bot_log_says_why_a_picture_download_failed(brain: AppState) -> None:  # noqa: F811
    """Before v0.1.22 a download that failed after Meta gave the address left no line in
    Chatbot > Nhật ký, so the owner could not see why the pictures stayed empty."""
    brain.chat.registry.override("fake", lambda: Script(["Dạ."]))
    meta = BrokenPictures()
    account_id, _ = add_page(brain, meta)
    bot_id = make_bot(brain, account_id)
    assert deliver(brain, body(event("Xin chào"))) == 1
    store = brain.chatbots.store
    asyncio.run(brain.chatbots.messenger.profile_round(store.account(account_id)))
    told = [e for e in store.events(bot_id) if e.reason.startswith("Chưa lấy được ảnh khách")]
    assert len(told) == 1
    assert "picture is not available" in told[0].reason
