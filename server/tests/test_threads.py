# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Replies under Threads posts (v0.1.3). No network: Threads is a mock."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.chatbots.messenger import signature
from eve.core.errors import NotFoundError
from eve.meta.graph import Graph
from eve.meta.pages import MetaConnectionError
from eve.meta.threads import DAY, SECRET, parse
from eve.state import AppState
from tests.conftest import PASSWORD, login
from tests.test_chatbots import Script, make_agent

PUBLIC = "https://eve.example.com"
APP_ID = "9988776655"
APP_SECRET = "threadssecretthreadssecret123456"
SHORT = "th-short-" + "s" * 30
LONG = "th-long-" + "l" * 30
FRESH = "th-fresh-" + "f" * 30
ME = "31400001"
POST = "18000000000000001"
SESSION = "session-one"


class Threads:
    """graph.threads.net, recording every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.forms: list[dict[str, str]] = []
        self.refuse = 0
        self.username = "chu.trang"
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "graph.threads.net"
        self.requests.append(request)
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.forms.append(form)
        if self.refuse:
            error = {"code": self.refuse, "message": "refused by the test"}
            return httpx.Response(400, json={"error": error})
        path, params = request.url.path, request.url.params
        if path == "/oauth/access_token":
            assert form["client_secret"] == APP_SECRET
            assert form["code"] == "the-code"
            assert form["redirect_uri"] == PUBLIC + "/api/meta/threads/oauth-callback"
            return httpx.Response(200, json={"access_token": SHORT, "user_id": int(ME)})
        if path == "/access_token":
            assert params["access_token"] == SHORT
            return httpx.Response(200, json={"access_token": LONG, "expires_in": 5_184_000})
        if path == "/refresh_access_token":
            assert params["access_token"] == LONG
            return httpx.Response(200, json={"access_token": FRESH, "expires_in": 5_184_000})
        if path == "/v1.0/me":
            return httpx.Response(200, json={"id": ME, "username": self.username})
        if path.endswith("/threads"):
            return httpx.Response(200, json={"id": "777"})
        if path.endswith("/threads_publish"):
            return httpx.Response(200, json={"id": "888"})
        return httpx.Response(200, json={"id": POST, "text": "Bài hôm nay"})

    def sent(self, tail: str) -> list[dict[str, str]]:
        rows = zip(self.requests, self.forms, strict=True)
        return [form for request, form in rows if request.url.path.endswith(tail)]


async def _nap(_: float) -> None:
    return None


@pytest.fixture
def net(state: AppState, owner_secret: str) -> Threads:
    state.init_vault()
    found = Threads()
    state.meta.pages.graph = Graph("v23.0", found.transport, sleep=_nap)
    state.channels.public_url = lambda: PUBLIC  # type: ignore[method-assign]
    return found


def sign_in(state: AppState) -> str:
    """Connect the account; its id in the Chatbots."""

    async def go() -> None:
        threads = state.threads
        url = await threads.start(SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t")
        assert url.startswith("https://threads.net/oauth/authorize?")
        # Threads ends the address it sends the browser back to with "#_".
        await threads.callback(parse_qs(urlsplit(url).query)["state"][0], "the-code#_")
        assert threads.status(SESSION) == {
            "status": "ready",
            "username": "chu.trang",
            "error": "",
        }
        await threads.finish(SESSION, actor="t")

    asyncio.run(go())
    view = state.chatbots.store.find_account("threads", ME)
    assert view is not None
    return view.id


def make_bot(state: AppState, account_id: str) -> str:
    bot = state.chatbots.store.create(
        {"name": "Nhi", "agent_slug": make_agent(state), "account_ids": [account_id],
         "quiet_wait_s": 0},
        actor="trung",
    )  # fmt: skip
    state.chatbots.store.set_enabled(bot.id, True, actor="trung")
    return bot.id


def event(text: str = "Còn hàng không?", **over: Any) -> bytes:
    value = {
        "id": "501",
        "username": "khach.1",
        "text": text,
        "root_post": {"id": POST, "owner_id": ME, "username": "chu.trang"},
        "replied_to": {"id": POST},
    }
    values = {"field": "replies", "value": value | over}
    return json.dumps({"app_id": APP_ID, "topic": "moderate", "target_id": ME,
                       "values": values}).encode()  # fmt: skip


def deliver(state: AppState, body: bytes, secret: str = APP_SECRET) -> bool:
    async def go() -> bool:
        done = await state.threads.deliver(body, {"x-hub-signature-256": signature(secret, body)})
        for _ in range(50):
            tasks = [t for t in state.chatbots.runtime._tasks if not t.done()]
            if not tasks:
                break
            await asyncio.gather(*tasks, return_exceptions=True)
        return done

    return asyncio.run(go())


def test_signing_in_adds_the_channel_and_shows_no_secret(state: AppState, net: Threads) -> None:
    account = sign_in(state)
    assert state.chatbots.store.account(account).label == "@chu.trang"
    view = state.threads.view()
    assert view["webhook_url"].startswith(f"{PUBLIC}/webhooks/b/{state.brain_id}/threads/")
    assert view["accounts"][0]["comments"] == "inbox"
    shown = json.dumps(view) + repr(state.threads.accounts())
    for secret in (APP_SECRET, LONG, SHORT):
        assert secret not in shown
    # Signing in again keeps the choice and adds no second channel.
    state.threads.set_comments(ME, "reply", actor="t")
    assert sign_in(state) == account
    assert state.threads.account(ME).comments == "reply"


def test_a_sign_in_belongs_to_its_session_and_is_used_once(state: AppState, net: Threads) -> None:
    threads = state.threads
    url = asyncio.run(threads.start(SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t"))
    param = parse_qs(urlsplit(url).query)["state"][0]
    with pytest.raises(MetaConnectionError):
        asyncio.run(threads.callback("unknown", "the-code"))
    asyncio.run(threads.callback(param, "the-code"))
    with pytest.raises(MetaConnectionError):
        asyncio.run(threads.callback(param, "the-code"))
    assert threads.status("another")["status"] == "none"
    with pytest.raises(MetaConnectionError):
        asyncio.run(threads.finish("another", actor="t"))
    threads.taken = lambda account_id: True
    with pytest.raises(MetaConnectionError, match="another Brain"):
        asyncio.run(threads.finish(SESSION, actor="t"))
    assert threads.accounts() == ()
    with pytest.raises(MetaConnectionError):
        asyncio.run(threads.start(SESSION, app_id="abc", app_secret=APP_SECRET, actor="t"))


def test_only_well_formed_replies_are_read() -> None:
    nested = event(id="502", replied_to={"id": "501"})
    assert [(r.id, r.thread) for r in parse(event()) + parse(nested)] == [
        ("501", "501"),
        ("502", "501"),
    ]
    entry = json.loads(event())
    other = {"entry": [{"id": ME, "changes": [entry["values"]]}]}
    assert parse(json.dumps(other).encode())[0].account_id == ME
    broken: list[dict[str, Any]] = [
        {"id": "../me"},
        {"username": "a b"},
        {"replied_to": {"id": "x/y"}},
    ]
    for bad in broken:
        assert parse(event(**bad)) == []
    for junk in (b"[]", b"{}", b'{"values": [1, null]}', b'{"entry": {"changes": "x"}}'):
        assert parse(junk) == []


def test_a_reply_only_shows_in_the_inbox_until_the_owner_says_so(
    state: AppState, net: Threads
) -> None:
    account = sign_in(state)
    bot = make_bot(state, account)
    state.chat.registry.override("fake", lambda: Script(["Dạ còn ạ."]))
    assert deliver(state, event())
    chat = state.chatbots.store.chat(bot, account, "cmt:501")
    assert chat is not None
    assert chat.chat_type == "comment"
    assert net.sent("/threads") == []
    state.threads.set_comments(ME, "off", actor="t")
    deliver(state, event(id="601"))
    assert state.chatbots.store.chat(bot, account, "cmt:601") is None


def test_an_allowed_bot_answers_once_and_never_itself(state: AppState, net: Threads) -> None:
    account = sign_in(state)
    make_bot(state, account)
    state.threads.set_comments(ME, "reply", actor="t")
    state.chat.registry.override("fake", lambda: Script(["Dạ **còn** ạ."]))
    deliver(state, event())
    deliver(state, event())  # sent twice
    made = net.sent(f"/{ME}/threads")
    assert [(m["text"], m["reply_to_id"]) for m in made] == [("Dạ còn ạ.", "501")]
    assert [p["creation_id"] for p in net.sent("/threads_publish")] == ["777"]
    deliver(state, event(id="888", username="chu.trang"))  # the account's own words
    deliver(state, event(id="888", username="ten.moi"))  # the same after a new name
    deliver(state, event("Dạ còn ạ.", id="999", username="ten.moi"))  # before its id is known
    assert len(net.sent(f"/{ME}/threads")) == 1


def test_a_new_name_is_learned_by_a_check(state: AppState, net: Threads) -> None:
    sign_in(state)
    net.username = "ten.moi"
    asyncio.run(state.threads.check(ME))
    assert state.threads.account(ME).username == "ten.moi"


def test_a_long_answer_is_cut_for_threads(state: AppState, net: Threads) -> None:
    account = state.chatbots.store.account(sign_in(state))
    asyncio.run(state.threads.send(account, "cmt:501", "comment", "chữ " * 300))
    made = net.sent(f"/{ME}/threads")
    assert len(made) > 1
    assert all(len(m["text"]) <= 500 for m in made)


def test_the_webhook_needs_path_and_signature(
    state: AppState, net: Threads, client: TestClient
) -> None:
    sign_in(state)
    url = urlsplit(state.threads.webhook_url() or "").path
    body = event()
    good = {"X-Hub-Signature-256": signature(APP_SECRET, body)}
    assert client.post(url, content=body).status_code == 401
    wrong = {"X-Hub-Signature-256": signature("x" * 32, body)}
    assert client.post(url, content=body, headers=wrong).status_code == 401
    assert client.post(url[:-3] + "zzz", content=body, headers=good).status_code == 401
    assert client.post(url, content=body, headers=good).status_code == 200
    query = {"hub.mode": "subscribe", "hub.verify_token": state.meta.pages.verify_token(),
             "hub.challenge": "42"}  # fmt: skip
    assert client.get(url, params=query).text == "42"
    assert client.get(url, params=query | {"hub.verify_token": "no"}).status_code == 401


def test_a_signature_speaks_only_for_its_own_account(state: AppState, net: Threads) -> None:
    sign_in(state)
    body = event()
    signed = {"x-hub-signature-256": signature(APP_SECRET, body)}
    assert state.threads.signed_for(body, signed) == frozenset({ME})
    assert state.threads.concerns(body, signed)
    other = json.dumps(json.loads(body) | {"target_id": "999"}).encode()
    signed = {"x-hub-signature-256": signature(APP_SECRET, other)}
    assert not state.threads.concerns(other, signed)


def test_a_token_is_renewed_after_weeks_and_kept_when_threads_refuses(
    state: AppState, net: Threads
) -> None:
    account = sign_in(state)
    threads = state.threads
    asyncio.run(threads.renew_due())
    assert threads.account(ME).token == LONG  # too young
    later = threads.account(ME).token_at + 21 * DAY
    threads._now = lambda: later
    net.refuse = 190
    asyncio.run(threads.renew_due())
    assert threads.account(ME).token == LONG
    assert "refused by the test" in state.chatbots.store.account(account).last_error
    net.refuse = 0
    asyncio.run(threads.renew_due())
    renewed = threads.account(ME)
    assert (renewed.token, renewed.token_at) == (FRESH, later)


def test_the_check_names_what_is_missing(state: AppState, net: Threads) -> None:
    sign_in(state)
    rows = {r["id"]: r["ok"] for r in asyncio.run(state.threads.check(ME))}
    assert rows == {"token": True, "renewal": True, "received": None, "bot": None}
    deliver(state, event())
    net.refuse = 190
    rows = {r["id"]: r["ok"] for r in asyncio.run(state.threads.check(ME))}
    assert (rows["token"], rows["received"]) == (False, True)


def test_removing_the_channel_forgets_the_token(state: AppState, net: Threads) -> None:
    account = sign_in(state)
    asyncio.run(state.chatbots.remove_account(account, actor="t"))
    assert state.threads.accounts() == ()
    with pytest.raises(NotFoundError):
        state.secrets.get(SECRET)
    sign_in(state)
    asyncio.run(state.threads.disconnect(ME, actor="t"))
    assert state.chatbots.store.find_account("threads", ME) is None
    assert state.threads.accounts() == ()


def test_the_routes_are_for_the_owner(
    state: AppState, net: Threads, client: TestClient, owner_secret: str
) -> None:
    assert client.get("/api/meta/threads").status_code == 401
    csrf = {"X-CSRF-Token": login(client, owner_secret)}
    body = {"app_id": APP_ID, "app_secret": APP_SECRET}
    path = "/api/meta/threads/signin"
    assert client.post(path, json=body, headers=csrf).status_code in (400, 403)
    started = client.post(path, json=body | {"code": PASSWORD}, headers=csrf)
    param = parse_qs(urlsplit(started.json()["authorization_url"]).query)["state"][0]
    back = client.get(
        "/api/meta/threads/oauth-callback",
        params={"state": param, "code": "the-code"},
        follow_redirects=False,
    )
    assert back.headers["location"] == f"/b/{state.brain_id}/connections?threads=done"
    shown = client.post(f"{path}/finish", headers=csrf)
    assert shown.json()["accounts"][0]["username"] == "chu.trang"
    assert LONG not in shown.text
    assert APP_SECRET not in shown.text
    wrong = client.post("/api/meta/threads/disconnect", json={"account_id": ME}, headers=csrf)
    assert wrong.status_code in (400, 403)
    assert state.threads.find(ME) is not None


def test_the_addresses_threads_asks_for_change_nothing(
    state: AppState, net: Threads, client: TestClient
) -> None:
    sign_in(state)
    assert client.post("/webhooks/threads-app/uninstall", data={"x": "1"}).status_code == 200
    answer = client.post("/webhooks/threads-app/delete", data={"signed_request": "x"}).json()
    assert answer["url"] == PUBLIC + "/privacy/meta"
    assert answer["confirmation_code"]
    assert state.threads.find(ME) is not None
