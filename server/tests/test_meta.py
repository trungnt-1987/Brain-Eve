# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Facebook Pages connected once for everything (v0.1.3). No network: Meta is a mock."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.chatbots.messenger import app_secret_name, parse, signature, split_for, token_secret
from eve.chatbots.runtime import Incoming, take_private
from eve.core.errors import ConflictError, NotFoundError
from eve.mcp.types import ConfirmDecision, ConfirmRequest, Level, Mode, ToolContext, ToolError
from eve.meta.graph import Graph, MetaError, object_id
from eve.meta.pages import EXTRA_SCOPES, SECRET, MetaConnectionError, MetaPage
from eve.meta.tools import PageTools
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import PASSWORD, login
from tests.test_chatbots import Script, make_agent

PUBLIC = "https://eve.example.com"
APP_ID = "1122334455"
APP_SECRET = "fakeappsecretfakeappsecretfake12"
OTHER_SECRET = "otherappsecretotherappsecret1234"
USER_SHORT = "user-short-" + "s" * 30
USER_LONG = "user-long-" + "l" * 30
PAGE = "555000111"
PAGE_TWO = "555000222"
IG = "17841400000000001"
TOKENS = {PAGE: "page-one-" + "p" * 30, PAGE_TWO: "page-two-" + "q" * 30}
SESSION = "session-one"
PERSON = "7770001"
POST = f"{PAGE}_9001"
CTX = ToolContext(actor="trung", user_id=1, conversation_id="m1")


class Meta:
    """graph.facebook.com and its upload hosts, recording every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.forms: list[dict[str, str]] = []
        self.refuse: dict[str, tuple[int, int]] = {}  # end of the path -> (HTTP status, code)
        self.refuse_field = ""
        self.hooks: dict[str, dict[str, Any]] = {}
        self.scopes = ["pages_messaging", "pages_manage_metadata"]
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in (
            "graph.facebook.com",
            "graph-video.facebook.com",
            "rupload.facebook.com",
        )
        self.requests.append(request)
        path = request.url.path
        form: dict[str, str] = {}
        kind = request.headers.get("content-type", "")
        if kind.startswith("application/x-www-form-urlencoded"):
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.forms.append(form)
        for tail, (status, code) in self.refuse.items():
            if path.endswith(tail):
                return httpx.Response(
                    status, json={"error": {"code": code, "message": "refused by the test"}}
                )
        if path.endswith("/oauth/access_token"):
            return self.token(dict(request.url.params))
        if path.endswith(f"/{APP_ID}"):
            return httpx.Response(200, json={"id": APP_ID, "name": "Eve app"})
        if path.endswith("/me/accounts"):
            assert request.headers["authorization"] == f"Bearer {USER_LONG}"
            return httpx.Response(200, json={"data": self.accounts()})
        if path.endswith("/subscriptions"):
            if request.method == "GET":
                return httpx.Response(200, json={"data": list(self.hooks.values())})
            return self.subscribe(form)
        if path.endswith("/subscribed_apps"):
            if request.method == "GET":
                fields = ["messages", "messaging_postbacks", "message_echoes", "feed"]
                return httpx.Response(
                    200, json={"data": [{"id": APP_ID, "subscribed_fields": fields}]}
                )
            if self.refuse_field and self.refuse_field in form.get("subscribed_fields", ""):
                return httpx.Response(400, json={"error": {"code": 100, "message": "no"}})
            return httpx.Response(200, json={"success": True})
        if path.endswith("/debug_token"):
            return httpx.Response(
                200,
                json={"data": {"is_valid": True, "type": "PAGE", "app_id": APP_ID,
                               "scopes": self.scopes, "expires_at": 0}},
            )  # fmt: skip
        if request.url.host == "rupload.facebook.com" or request.method == "DELETE":
            return httpx.Response(200, json={"success": True})
        if path.endswith("/video_reels"):
            return httpx.Response(200, json={"video_id": "4242", "success": True})
        if path.endswith("/me/messages"):
            return httpx.Response(200, json={"recipient_id": PERSON, "message_id": "m.out"})
        return httpx.Response(200, json={"id": f"{PAGE}_777", "message": "Bài cũ", "name": "Lan"})

    @staticmethod
    def token(params: dict[str, str]) -> httpx.Response:
        assert params["client_secret"] == APP_SECRET
        if params.get("grant_type") == "fb_exchange_token":
            assert params["fb_exchange_token"] == USER_SHORT
            return httpx.Response(200, json={"access_token": USER_LONG})
        assert params["redirect_uri"] == PUBLIC + "/api/meta/oauth-callback"
        return httpx.Response(200, json={"access_token": USER_SHORT})

    @staticmethod
    def accounts() -> list[dict[str, Any]]:
        return [
            {
                "id": PAGE,
                "name": "Trang Một",
                "access_token": TOKENS[PAGE],
                "instagram_business_account": {"id": IG, "username": "trang.mot"},
            },
            {"id": PAGE_TWO, "name": "Trang Hai", "access_token": TOKENS[PAGE_TWO]},
        ]

    def subscribe(self, form: dict[str, str]) -> httpx.Response:
        self.hooks[form["object"]] = {
            "object": form["object"],
            "callback_url": form["callback_url"],
            "active": True,
            "fields": [{"name": f} for f in form["fields"].split(",")],
        }
        return httpx.Response(200, json={"success": True})

    def sent(self, tail: str, method: str = "POST") -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path.endswith(tail) and r.method == method]


async def _nap(_: float) -> None:
    return None


@pytest.fixture
def meta(state: AppState, owner_secret: str) -> Meta:
    state.init_vault()
    found = Meta()
    state.meta.pages.graph = Graph("v23.0", found.transport, sleep=_nap)
    state.chatbots.messenger.transport = found.transport
    state.channels.public_url = lambda: PUBLIC  # type: ignore[method-assign]
    return found


def sign_in(state: AppState, *, basic: bool = False, pick: list[str] | None = None) -> None:
    async def go() -> None:
        pages = state.meta.pages
        url = await pages.start(
            SESSION, app_id=APP_ID, app_secret=APP_SECRET, basic=basic, actor="trung"
        )
        await pages.callback(parse_qs(urlsplit(url).query)["state"][0], "the-code")
        assert pages.status(SESSION)["status"] == "ready"
        connected = await pages.finish(SESSION, pick or [PAGE, PAGE_TWO], actor="trung")
        await state.meta.connected(connected)

    asyncio.run(go())


def hook_body(*entries: dict[str, Any], kind: str = "page") -> bytes:
    return json.dumps({"object": kind, "entry": list(entries)}).encode()


def message(page: str = PAGE, text: str = "Xin chào", mid: str = "m.1") -> dict[str, Any]:
    event = {
        "sender": {"id": PERSON},
        "recipient": {"id": page},
        "message": {"mid": mid, "text": text},
    }
    return {"id": page, "messaging": [event]}


def comment(text: str = "Giá sao?", *, page: str = PAGE, **over: Any) -> dict[str, Any]:
    value = {
        "item": "comment",
        "verb": "add",
        "comment_id": "9001_1",
        "post_id": POST,
        "parent_id": POST,
        "message": text,
        "from": {"id": PERSON, "name": "Chị Lan"},
    }
    return {"id": page, "changes": [{"field": "feed", "value": value | over}]}


def signed(body: bytes, secret: str = APP_SECRET) -> dict[str, str]:
    return {"X-Hub-Signature-256": signature(secret, body)}


def make_bot(state: AppState, account_id: str) -> str:
    bot = state.chatbots.store.create(
        {"name": "Nhi", "agent_slug": make_agent(state), "account_ids": [account_id],
         "quiet_wait_s": 0},
        actor="trung",
    )  # fmt: skip
    state.chatbots.store.set_enabled(bot.id, True, actor="trung")
    return bot.id


def use_for_chatbot(state: AppState, page: str = PAGE) -> str:
    view = asyncio.run(state.meta.use_for_chatbot(page, "", actor="trung"))
    return str(view.id)


def deliver(state: AppState, body: bytes, secret: str = APP_SECRET) -> bool:
    async def go() -> bool:
        headers = {k.lower(): v for k, v in signed(body, secret).items()}
        done = await state.meta.deliver(body, headers)
        for _ in range(50):
            tasks = [t for t in state.chatbots.runtime._tasks if not t.done()]
            if not tasks:
                break
            await asyncio.gather(*tasks, return_exceptions=True)
        return done

    return asyncio.run(go())


# -- the Graph client ------------------------------------------------------------


def test_a_token_never_travels_in_an_address_and_errors_hide_it() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        leak = "EAAB" + "x" * 60
        return httpx.Response(400, json={"error": {"code": 190, "message": f"bad {leak}"}})

    graph = Graph("v23.0", httpx.MockTransport(handler))
    with pytest.raises(MetaError) as err:
        asyncio.run(graph.call("GET", "me", token="secret-token", app_secret=APP_SECRET))
    assert err.value.token_gone
    assert "EAAB" not in err.value.message
    assert "secret-token" not in str(seen[0].url)
    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert "appsecret_proof" in seen[0].url.params


def test_only_a_refused_call_is_repeated_never_an_upload() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(400, json={"error": {"code": 613, "message": "slow down"}})

    graph = Graph("v23.0", httpx.MockTransport(handler), sleep=_nap)
    with pytest.raises(MetaError):
        asyncio.run(graph.call("POST", "1/feed", data={"message": "a"}))
    assert len(calls) == 3
    calls.clear()
    with pytest.raises(MetaError):
        asyncio.run(graph.call("POST", "1/photos", files={"source": ("a.jpg", b"x", "image/jpeg")}))
    assert len(calls) == 1


@pytest.mark.parametrize("bad", ["", "me", "1/feed", "1?x=1", "../1", "1_2_3", "١٢٣", "1\n"])
def test_only_digits_become_part_of_an_address(bad: str) -> None:
    with pytest.raises(MetaError):
        object_id(bad)


# -- signing in ------------------------------------------------------------


def test_signing_in_stores_the_pages_and_registers_one_webhook(
    state: AppState, meta: Meta, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="eve")
    sign_in(state)
    pages = {p.id: p for p in state.meta.pages.pages()}
    assert set(pages) == {PAGE, PAGE_TWO}
    assert pages[PAGE].token == TOKENS[PAGE]
    assert (pages[PAGE].instagram_id, pages[PAGE].instagram_name) == (IG, "trang.mot")
    assert (pages[PAGE].comments, pages[PAGE].private_reply) == ("inbox", False)
    hook = meta.hooks["page"]
    assert hook["callback_url"] == state.meta.pages.webhook_url()
    assert hook["callback_url"].startswith(f"{PUBLIC}/webhooks/b/{state.brain_id}/meta/")
    assert "instagram" in meta.hooks
    # Nobody uses the Pages yet, so Meta is not asked for their messages.
    assert meta.sent("/subscribed_apps") == []
    shown = json.dumps(state.meta.view()) + json.dumps(state.meta.pages.status(SESSION))
    for secret in (APP_SECRET, USER_LONG, USER_SHORT, *TOKENS.values()):
        assert secret not in shown
        assert secret not in caplog.text
        assert secret not in repr(pages)


def test_the_rules_of_a_sign_in(state: AppState, meta: Meta) -> None:
    pages = state.meta.pages

    async def start(**over: Any) -> str:
        given: dict[str, Any] = {"app_id": APP_ID, "app_secret": APP_SECRET, "actor": "t"}
        return await pages.start(over.pop("session", SESSION), **(given | over))

    for wrong in ({"app_id": "abc"}, {"app_secret": "short"}, {"app_secret": "has space " * 3}):
        with pytest.raises(MetaConnectionError):
            asyncio.run(start(**wrong))
    full = parse_qs(urlsplit(asyncio.run(start())).query)
    assert set(EXTRA_SCOPES) <= set(full["scope"][0].split(","))
    basic = parse_qs(urlsplit(asyncio.run(start(basic=True))).query)
    assert not set(EXTRA_SCOPES) & set(basic["scope"][0].split(","))
    # A second start of the session ends the first one.
    assert not pages.waiting_for(full["state"][0])
    param = basic["state"][0]
    with pytest.raises(MetaConnectionError):
        asyncio.run(pages.callback("unknown", "code"))
    asyncio.run(pages.callback(param, "code"))
    with pytest.raises(MetaConnectionError):  # one use
        asyncio.run(pages.callback(param, "code"))
    assert pages.status("another session")["status"] == "none"
    with pytest.raises(MetaConnectionError):
        asyncio.run(pages.finish("another session", [PAGE], actor="t"))
    with pytest.raises(MetaConnectionError, match="tick at least one"):
        asyncio.run(pages.finish(SESSION, ["999999"], actor="t"))
    assert pages.pages() == ()


def test_a_cancelled_sign_in_and_an_old_one_store_nothing(
    state: AppState, meta: Meta, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = state.meta.pages

    async def begin() -> str:
        url = await pages.start(SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t")
        return parse_qs(urlsplit(url).query)["state"][0]

    asyncio.run(pages.callback(asyncio.run(begin()), "", "access_denied"))
    assert pages.status(SESSION) == {"status": "failed", "pages": [], "error": "cancelled"}
    param = asyncio.run(begin())
    monkeypatch.setattr("eve.meta.pages.GRANT_TTL", -1.0)
    assert not pages.waiting_for(param)
    assert pages.status(SESSION)["status"] == "none"


def test_signing_in_needs_a_public_https_address(state: AppState, meta: Meta) -> None:
    state.channels.public_url = lambda: "http://eve.example.com"  # type: ignore[method-assign]
    with pytest.raises(MetaConnectionError, match="public HTTPS"):
        asyncio.run(
            state.meta.pages.start(SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t")
        )


def test_signing_in_again_keeps_what_the_owner_chose(state: AppState, meta: Meta) -> None:
    sign_in(state)
    state.meta.pages.set_options(PAGE, comments="reply", private_reply=True, actor="t")
    use_for_chatbot(state)
    before = len(meta.sent(f"/{PAGE}/subscribed_apps"))
    sign_in(state)
    page = state.meta.pages.page(PAGE)
    assert (page.comments, page.private_reply) == ("reply", True)
    assert len(meta.sent(f"/{PAGE}/subscribed_apps")) > before  # the Page in use listens again


# -- Pages from before v0.1.3 ----------------------------------------------------------------------


def test_older_pages_are_copied_and_their_old_secrets_stay(state: AppState, meta: Meta) -> None:
    view = state.chatbots.store.add_account("messenger", "Shop", external_id=PAGE, actor="t")
    state.secrets.set(token_secret(view.id), "old-token", actor="t")
    state.secrets.set(app_secret_name(view.id), APP_SECRET, actor="t")
    for key, value in {"page_id": PAGE_TWO, "page_token": "own-token", "app_secret": APP_SECRET,
                       "app_id": APP_ID, "verify_token": "v" * 20}.items():  # fmt: skip
        state.secrets.set(f"channel.messenger.{key}", value, actor="t")
    assert state.meta.import_existing() == 2
    assert state.meta.import_existing() == 0  # again at every start
    assert state.meta.pages.page(PAGE).token == "old-token"
    assert state.meta.pages.page(PAGE_TWO).app_id == APP_ID
    assert meta.requests == []  # nothing is changed at Meta
    assert state.secrets.get(token_secret(view.id)) == "old-token"
    # A new sign-in also renews the copies the version before would read.
    sign_in(state)
    assert state.secrets.get(token_secret(view.id)) == TOKENS[PAGE]
    # What the old owner channel kept is only read now, never rewritten (v0.1.14).
    assert state.secrets.get("channel.messenger.page_token") == "own-token"


def test_an_older_channel_learns_its_page(state: AppState, meta: Meta) -> None:
    for key, value in {"page_token": "own-token", "app_secret": APP_SECRET,
                       "verify_token": "v" * 20}.items():  # fmt: skip
        state.secrets.set(f"channel.messenger.{key}", value, actor="t")
    me = httpx.MockTransport(lambda _: httpx.Response(200, json={"id": PAGE, "name": "Eve"}))
    state.meta.pages.graph = Graph("v23.0", me)
    asyncio.run(state.meta.settle())
    assert state.secrets.get("channel.messenger.page_id") == PAGE
    assert state.meta.pages.find(PAGE) is not None


# -- who a Page works for ------------------------------------------------------------


def test_a_page_serves_one_chatbot_and_nothing_else(state: AppState, meta: Meta) -> None:
    sign_in(state)
    use_for_chatbot(state)
    with pytest.raises(ConflictError):
        use_for_chatbot(state)  # one Chatbot account per Page
    # The old channel's stored Page does not block a Page for customers (v0.1.14).
    for key, value in {"page_id": PAGE_TWO, "page_token": "own-token", "app_secret": APP_SECRET,
                       "app_id": APP_ID, "verify_token": "v" * 20}.items():  # fmt: skip
        state.secrets.set(f"channel.messenger.{key}", value, actor="t")
    use_for_chatbot(state, PAGE_TWO)
    uses = {p["id"]: p["use"] for p in state.meta.view()["pages"]}
    assert uses == {PAGE: "chatbot", PAGE_TWO: "chatbot"}
    assert not hasattr(state.meta, "use_for_owner")
    for page in (PAGE, PAGE_TWO):
        with pytest.raises(ConflictError, match="in use"):
            asyncio.run(state.meta.disconnect(page, actor="t"))


def test_a_free_page_is_forgotten_everywhere(state: AppState, meta: Meta) -> None:
    sign_in(state, pick=[PAGE])
    for key, value in {"page_id": PAGE, "page_token": "own-token", "app_secret": APP_SECRET,
                       "app_id": APP_ID, "verify_token": "v" * 20}.items():  # fmt: skip
        state.secrets.set(f"channel.messenger.{key}", value, actor="t")
    asyncio.run(state.meta.disconnect(PAGE, actor="t"))
    assert meta.sent(f"/{PAGE}/subscribed_apps", "DELETE")
    assert state.meta.pages.pages() == ()
    assert APP_SECRET not in state.secrets.get(SECRET)
    with pytest.raises(NotFoundError):
        state.secrets.get("channel.messenger.page_token")
    assert state.meta.import_existing() == 0  # it does not come back at the next start


# -- the shared webhook ------------------------------------------------------------


def test_events_go_to_the_chatbot_the_page_works_for(state: AppState, meta: Meta) -> None:
    sign_in(state)
    account = use_for_chatbot(state, PAGE)
    # A Page nobody added as a Chatbot account is dropped: there is no owner channel (v0.1.14).
    body = hook_body(message(PAGE, "khách hỏi", "m.a"), message(PAGE_TWO, "chủ hỏi", "m.b"))
    assert deliver(state, body)
    chats = state.chatbots.store.history("", account, PERSON, limit=10)
    assert [m.text for m in chats] == ["khách hỏi"]


def test_a_signature_speaks_only_for_pages_of_its_own_app(state: AppState, meta: Meta) -> None:
    sign_in(state)
    account = use_for_chatbot(state, PAGE)
    state.meta.pages.adopt("888000888", "Khác", "tok", OTHER_SECRET)
    body = hook_body(message(PAGE, "giả mạo"))
    assert deliver(state, body, OTHER_SECRET)  # a known app, but not the app of this Page
    assert state.chatbots.store.history("", account, PERSON, limit=10) == []
    assert not deliver(state, body, "x" * 32)


def test_the_public_webhook_checks_path_then_signature(
    state: AppState, meta: Meta, client: TestClient
) -> None:
    sign_in(state)
    pages = state.meta.pages
    url = urlsplit(pages.webhook_url() or "").path
    body = hook_body(message())
    assert client.post(url, content=body).status_code == 401
    assert client.post(url, content=body, headers=signed(body, "x" * 32)).status_code == 401
    assert client.post(url[:-3] + "zzz", content=body, headers=signed(body)).status_code == 401
    assert client.post(url, content=body, headers=signed(body)).status_code == 200
    assert client.post(url, content=b"junk", headers=signed(b"junk")).status_code == 200
    query = {"hub.mode": "subscribe", "hub.verify_token": pages.verify_token(),
             "hub.challenge": "1158201444"}  # fmt: skip
    assert client.get(url, params=query).text == "1158201444"
    for wrong in ({"hub.verify_token": "no"}, {"hub.mode": "x"}, {"hub.challenge": "<b>"}):
        assert client.get(url, params=query | wrong).status_code == 401


def test_a_paused_brain_asks_again_only_for_its_own_pages(
    state: AppState, meta: Meta, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(state)
    use_for_chatbot(state, PAGE)
    url = urlsplit(state.meta.pages.webhook_url() or "").path
    monkeypatch.setattr(type(state), "paused", property(lambda self: True))
    used, free = hook_body(message(PAGE)), hook_body(message(PAGE_TWO))
    assert client.post(url, content=used, headers=signed(used)).status_code == 503
    assert client.post(url, content=free, headers=signed(free)).status_code == 200


# -- comments and Instagram ------------------------------------------------------------


def test_only_new_comments_of_other_people_are_events() -> None:
    first, reply = parse(
        hook_body(comment(), comment("Còn màu đỏ?", comment_id="9001_2", parent_id="9001_1"))
    )
    assert (first.chat_id, first.name, first.post_id) == ("cmt:9001_1", "Chị Lan", POST)
    assert reply.chat_id == "cmt:9001_1"  # one thread, one chat
    own: dict[str, Any] = {"from": {"id": PAGE, "name": "Trang"}}
    ignored = [
        comment(verb="edited"),
        comment(verb="remove"),
        comment(item="reaction"),
        comment(**own),
        comment(comment_id="../me"),
        {"id": PAGE, "changes": [{"field": "feed", "value": "x"}, None]},
    ]
    assert parse(hook_body(*ignored)) == []


def test_instagram_people_and_comments_have_their_own_chats() -> None:
    said = {"field": "comments", "value": {
        "id": "1800", "text": "Đẹp quá", "from": {"id": PERSON, "username": "lan"},
        "media": {"id": "1700"}}}  # fmt: skip
    echo = {"sender": {"id": IG}, "recipient": {"id": PERSON},
            "message": {"mid": "m.e", "text": "Dạ", "is_echo": True}}  # fmt: skip
    events = parse(
        hook_body(message(IG) | {"changes": [said]}, {"id": IG, "messaging": [echo]},
                  kind="instagram")
    )  # fmt: skip
    assert sorted(e.chat_id for e in events) == [f"ig:{PERSON}", "igc:1800"]


def test_a_long_instagram_message_is_cut_by_bytes() -> None:
    pieces = split_for(f"ig:{PERSON}", "đặng " * 600)
    assert all(len(p.encode()) <= 1000 for p in pieces)
    assert len(split_for("cmt:1", "đặng " * 600)) == 1


def test_a_comment_only_shows_in_the_inbox_until_the_owner_says_so(
    state: AppState, meta: Meta
) -> None:
    sign_in(state)
    account = use_for_chatbot(state)
    bot = make_bot(state, account)
    state.chat.registry.override("fake", lambda: Script(["Dạ 100k ạ."]))
    assert deliver(state, hook_body(comment()))
    chat = state.chatbots.store.chat(bot, account, "cmt:9001_1")
    assert chat is not None
    assert (chat.chat_type, chat.waiting) == ("comment", True)
    assert meta.sent("/9001_1/comments") == []
    state.meta.pages.set_options(PAGE, comments="off", actor="t")
    deliver(state, hook_body(comment(comment_id="9001_5")))
    assert state.chatbots.store.chat(bot, account, "cmt:9001_5") is None


def test_an_allowed_bot_answers_a_comment_once_in_public(state: AppState, meta: Meta) -> None:
    sign_in(state)
    account = use_for_chatbot(state)
    make_bot(state, account)
    state.meta.pages.set_options(PAGE, comments="reply", actor="t")
    answer = "Dạ 100k ạ.\n\nChị nhắn tin cho Trang nhé.\n[NHAN_RIENG: Mã của chị là X]"
    state.chat.registry.override("fake", lambda: Script([answer]))
    body = hook_body(comment())
    deliver(state, body)
    deliver(state, body)  # Meta sends some events twice
    sent = meta.sent("/9001_1/comments")
    assert len(sent) == 1
    text = json.loads(sent[0].content)["message"]
    assert "100k" in text
    assert "NHAN_RIENG" not in text
    assert "Mã của chị" not in text
    assert meta.sent("/me/messages") == []  # the owner did not allow private messages


def test_an_allowed_private_message_goes_to_the_commenter(state: AppState, meta: Meta) -> None:
    sign_in(state)
    account = use_for_chatbot(state)
    bot = make_bot(state, account)
    state.meta.pages.set_options(PAGE, comments="reply", private_reply=True, actor="t")
    answer = "Dạ em nhắn riêng ạ.\n[NHAN_RIENG: Bảng giá đây ạ]"
    state.chat.registry.override("fake", lambda: Script([answer]))
    deliver(state, hook_body(comment()))
    private = [json.loads(r.content) for r in meta.sent("/me/messages")]
    assert [p["recipient"] for p in private] == [{"comment_id": "9001_1"}]
    assert private[0]["message"]["text"] == "Bảng giá đây ạ"
    kept = state.chatbots.store.history(bot, account, PERSON, limit=5)
    assert [m.text for m in kept] == ["Bảng giá đây ạ"]


def test_private_markers_never_stay_in_a_public_answer() -> None:
    assert take_private("Chào ạ\n[NHAN_RIENG: riêng [1] đây]\nHẹn gặp") == (
        "Chào ạ\n\nHẹn gặp",
        "riêng [1] đây",
    )
    assert take_private("Chào\n[ nhan_rieng : bỏ dở")[0] == "Chào"
    assert take_private("Chào") == ("Chào", "")


def test_a_person_blocked_in_private_is_not_answered_in_public(state: AppState, meta: Meta) -> None:
    sign_in(state)
    account = use_for_chatbot(state)
    store = state.chatbots.store
    bot_id = make_bot(state, account)
    store.update(bot_id, {"blocked": [PERSON]}, actor="t")
    bot = store.bot(bot_id)
    item = Incoming(bot_id, account, "messenger", "cmt:1", "comment", PERSON, "Lan", "Alo")
    chat = store.seen(bot_id, account, "cmt:1", "comment")
    assert state.chatbots.runtime.silent_reason(bot, chat, item) == "blocked"


# -- the check and the repair ------------------------------------------------------------


def test_the_check_names_what_is_missing_and_repair_fixes_the_webhook(
    state: AppState, meta: Meta
) -> None:
    sign_in(state)
    use_for_chatbot(state)
    meta.hooks["page"]["callback_url"] = "https://elsewhere.example/hook"
    rows = {r["id"]: r for r in asyncio.run(state.meta.pages.check(PAGE, in_use=True))}
    assert rows["token"]["ok"] is True
    assert rows["messages"]["ok"] is True
    assert rows["posts"]["ok"] is None
    assert "pages_manage_posts" in rows["posts"]["detail"]
    assert (rows["webhook"]["ok"], rows["webhook"]["repair"]) == (False, True)
    assert rows["subscription"]["ok"] is True
    asyncio.run(state.meta.pages.repair(PAGE, in_use=True, actor="t"))
    rows = {r["id"]: r for r in asyncio.run(state.meta.pages.check(PAGE, in_use=True))}
    assert rows["webhook"]["ok"] is True
    assert TOKENS[PAGE] not in json.dumps(rows)


def test_a_field_meta_refuses_does_not_take_the_messages_away(state: AppState, meta: Meta) -> None:
    sign_in(state)
    meta.refuse_field = "feed"
    meta.forms.clear()
    asyncio.run(state.meta.pages.subscribe_page(state.meta.pages.page(PAGE)))
    asked = [f["subscribed_fields"] for f in meta.forms if "subscribed_fields" in f]
    assert asked[-2:] == [
        "messages,messaging_postbacks,message_echoes",
        "messages,messaging_postbacks,message_echoes,feed",
    ]


# -- the tools ------------------------------------------------------------


def run_tool(state: AppState, name: str, args: dict[str, Any]) -> dict[str, Any]:
    tool = next(t for t in state.tooling.hub.tools(Mode.FULL) if t.name == f"fb__{name}")
    result = asyncio.run(tool.handler(args, CTX))
    text = result if isinstance(result, str) else getattr(result, "text", "")
    found: dict[str, Any] = json.loads(text)
    return found


def names(state: AppState, mode: Mode) -> set[str]:
    return {t.name for t in state.tooling.hub.tools(mode) if t.name.startswith("fb__")}


def test_tools_exist_only_while_a_page_is_connected(state: AppState, meta: Meta) -> None:
    assert names(state, Mode.FULL) == set()
    sign_in(state)
    reads = {"fb__pages_list", "fb__posts", "fb__comments", "fb__scheduled", "fb__insights",
             "fb__instagram_posts"}  # fmt: skip
    assert names(state, Mode.READONLY) == reads
    assert len(names(state, Mode.FULL)) == 13
    for tool in state.tooling.hub.tools(Mode.FULL):
        if tool.name.startswith("fb__"):
            assert tool.public == (tool.level is Level.FULL) == (tool.name not in reads)


def test_a_post_now_or_at_a_time(state: AppState, meta: Meta) -> None:
    sign_in(state)
    meta.forms.clear()
    run_tool(state, "post", {"page": "trang một", "message": "Chào", "link": "https://a.vn"})
    assert meta.forms[-1] == {"message": "Chào", "link": "https://a.vn"}
    assert meta.requests[-1].url.path.endswith(f"/{PAGE}/feed")
    assert meta.requests[-1].headers["authorization"] == f"Bearer {TOKENS[PAGE]}"
    answer = run_tool(
        state, "post", {"page": PAGE_TWO, "message": "Sau", "schedule_at": "2099-01-02T09:00"}
    )
    assert answer["scheduled_for"] == "2099-01-02 09:00"
    assert meta.forms[-1]["published"] == "false"
    assert meta.forms[-1]["unpublished_content_type"] == "SCHEDULED"


@pytest.mark.parametrize(
    ("name", "args", "why"),
    [
        ("post", {"message": "x"}, "say which Page"),
        ("post", {"page": PAGE}, "required"),
        ("post", {"page": PAGE, "message": "x", "schedule_at": "mai"}, "must look like"),
        ("post", {"page": PAGE, "message": "x", "schedule_at": "2020-01-01T00:00"}, "10 minutes"),
        ("post", {"page": PAGE, "link": "javascript:alert(1)"}, "web address"),
        ("comments", {"post_id": "1/../me"}, "not a Meta id"),
        ("photo", {"page": PAGE, "photo": "../../etc/passwd.jpg"}, "segment"),
        ("photo", {"page": PAGE, "photo": "notes/a.md"}, "not accepted"),
        ("photo", {"page": PAGE, "photo": "http://a.vn/x.jpg"}, "https"),
        ("photo", {"page": PAGE, "photo": "file:///etc/x.jpg"}, "https"),
        ("album", {"page": PAGE, "photos": ["https://a.vn/1.jpg"]}, "2 to 10"),
        ("insights", {"page": PAGE, "since": "2026-01-01", "until": "2026-12-01"}, "90 days"),
        ("insights", {"page": PAGE, "metrics": ["a&b"]}, "metrics"),
    ],
)
def test_a_wrong_call_stops_before_meta(
    state: AppState, meta: Meta, name: str, args: dict[str, Any], why: str
) -> None:
    sign_in(state)
    before = len(meta.requests)
    with pytest.raises(Exception, match=why):
        run_tool(state, name, args)
    assert len(meta.requests) == before


def test_a_picture_comes_from_the_brain_without_its_name(state: AppState, meta: Meta) -> None:
    sign_in(state)
    (state.brain.root / "anh").mkdir(exist_ok=True)
    (state.brain.root / "anh" / "ten rieng.jpg").write_bytes(b"\xff\xd8picture")
    run_tool(state, "photo", {"page": PAGE, "photo": "anh/ten rieng.jpg", "message": "Mới"})
    sent = meta.sent(f"/{PAGE}/photos")[-1].content
    assert b"\xff\xd8picture" in sent
    assert b"ten rieng" not in sent


def test_an_album_is_one_post(state: AppState, meta: Meta) -> None:
    sign_in(state)
    links = ["https://a.vn/1.jpg", "https://a.vn/2.jpg"]
    run_tool(state, "album", {"page": PAGE, "photos": links, "message": "Bộ ảnh"})
    assert len(meta.sent(f"/{PAGE}/photos")) == 2
    form = meta.forms[-1]
    assert {"attached_media[0]", "attached_media[1]", "message"} == set(form)


def test_a_reel_is_uploaded_then_published(state: AppState, meta: Meta) -> None:
    sign_in(state)
    (state.brain.root / "v.mp4").write_bytes(b"video-bytes")
    answer = run_tool(state, "video", {"page": PAGE, "video": "v.mp4", "reel": True})
    assert answer["video_id"] == "4242"
    upload = next(r for r in meta.requests if r.url.host == "rupload.facebook.com")
    assert upload.content == b"video-bytes"
    assert upload.headers["file_size"] == "11"
    assert meta.forms[-1]["upload_phase"] == "finish"


def test_a_deleted_post_is_read_first(state: AppState, meta: Meta) -> None:
    sign_in(state)
    answer = run_tool(state, "delete", {"post_id": POST})
    assert answer["deleted_text"] == "Bài cũ"
    assert [r.method for r in meta.requests[-2:]] == ["GET", "DELETE"]
    meta.refuse[f"/{POST}"] = (400, 100)
    meta.requests.clear()
    with pytest.raises(ToolError):
        run_tool(state, "delete", {"post_id": POST})
    assert meta.sent(f"/{POST}", "DELETE") == []


def test_a_retired_metric_does_not_hide_the_others(state: AppState, meta: Meta) -> None:
    sign_in(state)
    page = state.meta.pages.page(PAGE)

    def handler(request: httpx.Request) -> httpx.Response:
        metric = request.url.params["metric"]
        if "old" in metric:
            return httpx.Response(400, json={"error": {"code": 100, "message": "no such"}})
        return httpx.Response(200, json={"data": [{"name": metric, "values": [{"value": 5}]}]})

    state.meta.pages.graph = Graph("v23.0", httpx.MockTransport(handler))
    tools = PageTools(state.meta.pages, None, lambda: UTC)  # type: ignore[arg-type,return-value]
    rows, refused, error = asyncio.run(tools._numbers(page, PAGE, ["new", "old"], {}))
    assert [r["metric"] for r in rows] == ["new"]
    assert (refused, error) == (["old"], None)


def test_after_reading_comments_only_the_owner_lets_a_post_out(state: AppState, meta: Meta) -> None:
    sign_in(state)
    asked: list[ConfirmRequest] = []

    async def robot(request: ConfirmRequest) -> ConfirmDecision:
        asked.append(request)
        return ConfirmDecision(True)  # a loop, not the owner

    async def go() -> None:
        hub = state.tooling.hub
        await hub.call(ToolCall("1", "fb__comments", {"post_id": POST}), CTX, Mode.FULL, robot)
        call = ToolCall("2", "fb__post", {"page": PAGE, "message": "theo bình luận"})
        outcome = await hub.call(call, CTX, Mode.FULL, robot)
        assert outcome.status == "denied"

    asyncio.run(go())
    assert meta.sent(f"/{PAGE}/feed") == []


# -- the routes ------------------------------------------------------------


def test_the_api_is_for_the_owner_and_asks_for_the_password(
    state: AppState, meta: Meta, client: TestClient, owner_secret: str
) -> None:
    assert client.get("/api/meta").status_code == 401
    csrf = {"X-CSRF-Token": login(client, owner_secret)}
    body = {"app_id": APP_ID, "app_secret": APP_SECRET}
    assert client.post("/api/meta/signin", json=body).status_code == 403
    refused = client.post("/api/meta/signin", json=body | {"code": "wrong"}, headers=csrf)
    assert refused.status_code == 400
    started = client.post("/api/meta/signin", json=body | {"code": PASSWORD}, headers=csrf)
    url = started.json()["authorization_url"]
    assert url.startswith("https://www.facebook.com/")
    param = parse_qs(urlsplit(url).query)["state"][0]
    back = client.get(
        "/api/meta/oauth-callback", params={"state": param, "code": "c"}, follow_redirects=False
    )
    assert back.status_code == 303
    assert back.headers["location"] == f"/b/{state.brain_id}/connections?meta=done"
    shown = client.get("/api/meta/signin").json()
    assert [p["id"] for p in shown["pages"]] == [PAGE, PAGE_TWO]
    view = client.post("/api/meta/signin/finish", json={"page_ids": [PAGE]}, headers=csrf)
    assert [p["id"] for p in view.json()["pages"]] == [PAGE]
    assert TOKENS[PAGE] not in view.text
    assert APP_SECRET not in view.text
    for path in ("options", "use", "check", "repair", "disconnect"):
        wrong = client.post(f"/api/meta/pages/{path}", json={"page_id": "../me"}, headers=csrf)
        assert wrong.status_code == 422


def test_an_unknown_state_at_the_callback_stores_nothing(
    state: AppState, meta: Meta, client: TestClient
) -> None:
    back = client.get(
        "/api/meta/oauth-callback", params={"state": "x", "code": "c"}, follow_redirects=False
    )
    assert back.headers["location"] == f"/b/{state.brain_id}/connections?meta=expired"
    assert meta.requests == []


def test_the_privacy_page_is_public_and_says_nothing_about_the_install(
    state: AppState, meta: Meta, client: TestClient
) -> None:
    sign_in(state)
    page = client.get("/privacy/meta")
    assert page.status_code == 200
    assert "script" not in page.text
    assert "Trang Một" not in page.text
    assert "trung" not in page.text.lower()


def test_a_stored_page_survives_unknown_fields(state: AppState, meta: Meta) -> None:
    sign_in(state)
    raw = json.loads(state.secrets.get(SECRET))
    raw["pages"][0]["from_a_newer_eve"] = 1
    raw["pages"].append({"id": "not digits"})
    state.secrets.set(SECRET, json.dumps(raw), actor="t")
    state.meta.pages._cache = None
    found = state.meta.pages.pages()
    assert [type(p) for p in found] == [MetaPage, MetaPage]
    assert datetime.fromisoformat(found[0].connected_at).tzinfo is UTC
