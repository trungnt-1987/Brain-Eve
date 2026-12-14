# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo OA and Messenger connect with a sign-in button (v0.1.0, as in ma_nguon-mau)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
from collections.abc import Coroutine
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.channels.oauth import GRANT_TTL, OAuthError, pkce_pair
from eve.core.errors import NotFoundError
from eve.meta.graph import Graph, MetaError
from eve.state import AppState
from tests.conftest import PASSWORD, login

PUBLIC = "https://eve.example.com"
APP_ID = "1234567890"
APP_SECRET = "s" * 32
OA_KEY = "oakey" * 5
SESSION = "session-one"
ACCESS = "zalo-access-" + "a" * 30
REFRESH = "zalo-refresh-" + "r" * 30
USER_SHORT = "fb-short-" + "u" * 30
USER_LONG = "fb-long-" + "l" * 30
PAGE_TOKEN = "page-token-" + "p" * 30


class Platform:
    """Zalo and Graph answers, recording every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.fail_subscribe = False
        self.handshake: object = None
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if url.startswith("https://oauth.zaloapp.com/v4/oa/access_token"):
            return httpx.Response(
                200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": "90000"}
            )
        if url.startswith("https://openapi.zalo.me/v2.0/oa/getoa"):
            return httpx.Response(200, json={"error": 0, "data": {"name": "OA Thử", "oa_id": "9"}})
        path = request.url.path
        if path.endswith(f"/{APP_ID}") and request.method == "GET":
            return httpx.Response(200, json={"id": APP_ID, "name": "Eve app"})
        if path.endswith("/oauth/access_token"):
            params = request.url.params
            if params.get("grant_type") == "fb_exchange_token":
                assert params["fb_exchange_token"] == USER_SHORT
                return httpx.Response(200, json={"access_token": USER_LONG})
            assert params["redirect_uri"] == PUBLIC + "/api/channels/oauth-callback/messenger"
            return httpx.Response(200, json={"access_token": USER_SHORT})
        if path.endswith("/me/accounts"):
            assert request.headers["authorization"] == f"Bearer {USER_LONG}"
            return httpx.Response(
                200,
                json={"data": [{"id": "555", "name": "Trang Eve", "access_token": PAGE_TOKEN}]},
            )
        if path.endswith(f"/{APP_ID}/subscriptions"):
            if self.fail_subscribe:
                return httpx.Response(
                    400, json={"error": {"message": "Callback verification failed", "code": 2200}}
                )
            self.handshake = self.on_subscribe(request)
            return httpx.Response(200, json={"success": True})
        if path.endswith("/555/subscribed_apps"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404, json={"error": {"message": "unknown"}})

    on_subscribe = staticmethod(lambda request: None)


@pytest.fixture
def platform(state: AppState) -> Platform:
    found = Platform()
    state.channels.oauth._transport = found.transport
    state.meta.pages.graph = Graph("v23.0", found.transport)
    state.channels.public_url = lambda: PUBLIC  # type: ignore[method-assign]
    return found


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def test_pkce_pair_is_s256() -> None:
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert challenge == digest.decode()


def test_zalo_oa_sign_in_stores_the_tokens(state: AppState, platform: Platform) -> None:
    oauth = state.channels.oauth
    url = run(
        oauth.start(
            "zalo_oa",
            SESSION,
            app_id=APP_ID,
            app_secret=APP_SECRET,
            oa_secret_key=OA_KEY,
            actor="trung",
        )
    )
    query = parse_qs(urlsplit(url).query)
    assert url.startswith("https://oauth.zaloapp.com/v4/oa/permission?")
    assert query["redirect_uri"] == [PUBLIC + "/api/channels/oauth-callback/zalo_oa"]
    assert query["app_id"] == [APP_ID]
    state_param = query["state"][0]
    assert oauth.waiting_for(state_param)
    assert oauth.status("zalo_oa", SESSION)["status"] == "waiting"
    run(oauth.callback("zalo_oa", state_param, "the-code"))
    exchange = platform.requests[0]
    assert exchange.headers["secret_key"] == APP_SECRET
    form = parse_qs(exchange.content.decode())
    assert form["code"] == ["the-code"]
    assert form["grant_type"] == ["authorization_code"]
    verifier = form["code_verifier"][0]
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert query["code_challenge"] == [digest.decode()]
    shown = oauth.status("zalo_oa", SESSION)
    assert shown == {"status": "ready", "name": "OA Thử", "pages": [], "error": ""}
    # Another session cannot finish it.
    with pytest.raises(NotFoundError):
        run(oauth.finish("zalo_oa", "someone-else", page_id=None, actor="x"))
    view = run(oauth.finish("zalo_oa", SESSION, page_id=None, actor="trung"))
    assert view.enabled
    assert not view.missing_secrets
    assert state.secrets.get("channel.zalo_oa.access_token") == ACCESS
    assert state.secrets.get("channel.zalo_oa.refresh_token") == REFRESH
    assert state.secrets.get("channel.zalo_oa.oa_secret_key") == OA_KEY
    assert not oauth.waiting_for(state_param)  # single use
    # Connecting again needs no typing: the stored app id and secret are used.
    again = run(oauth.start("zalo_oa", SESSION, app_id="", app_secret=None, actor="trung"))
    assert parse_qs(urlsplit(again).query)["app_id"] == [APP_ID]


def test_messenger_sign_in_subscribes_the_page(state: AppState, platform: Platform) -> None:
    oauth = state.channels.oauth
    seen: dict[str, str] = {}

    def on_subscribe(request: httpx.Request) -> None:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        seen.update(form)
        # Meta checks the webhook while it subscribes: the shared address answers already.
        path = urlsplit(form["callback_url"]).path.split("/")
        answer = state.meta.handshake(
            path[-1],
            {
                "hub.mode": "subscribe",
                "hub.verify_token": form["verify_token"],
                "hub.challenge": "abc123",
            },
        )
        seen["answer"] = answer or ""

    platform.on_subscribe = on_subscribe
    url = run(
        oauth.start("messenger", SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="trung")
    )
    assert url.startswith("https://www.facebook.com/")
    query = parse_qs(urlsplit(url).query)
    assert "pages_messaging" in query["scope"][0]
    run(oauth.callback("messenger", query["state"][0], "fb-code"))
    shown = oauth.status("messenger", SESSION)
    assert shown["status"] == "ready"
    assert shown["pages"] == [{"id": "555", "name": "Trang Eve"}]
    assert PAGE_TOKEN not in str(shown)
    with pytest.raises(OAuthError, match="Pages listed"):
        run(oauth.finish("messenger", SESSION, page_id="999", actor="trung"))
    view = run(oauth.finish("messenger", SESSION, page_id="555", actor="trung"))
    assert view.enabled
    assert seen["answer"] == "abc123"
    # One app has one webhook: the channel shares it with the Chatbots (v0.1.3).
    assert seen["callback_url"] == state.meta.pages.webhook_url()
    assert seen["verify_token"] == state.meta.pages.verify_token()
    assert state.meta.pages.page("555").token == PAGE_TOKEN
    assert state.secrets.get("channel.messenger.page_token") == PAGE_TOKEN
    assert state.secrets.get("channel.messenger.page_id") == "555"
    assert state.secrets.get("channel.messenger.app_id") == APP_ID
    subscribed = [r for r in platform.requests if r.url.path.endswith("/555/subscribed_apps")]
    assert subscribed
    assert subscribed[0].headers["authorization"] == f"Bearer {PAGE_TOKEN}"
    # The app token never travels in an address.
    assert all(
        APP_SECRET not in str(r.url) or "oauth/access_token" in str(r.url)
        for r in platform.requests
    )


def test_a_refused_subscription_switches_messenger_off_again(
    state: AppState, platform: Platform
) -> None:
    platform.fail_subscribe = True
    oauth = state.channels.oauth
    url = run(
        oauth.start("messenger", SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="trung")
    )
    run(oauth.callback("messenger", parse_qs(urlsplit(url).query)["state"][0], "fb-code"))
    with pytest.raises(MetaError, match="Callback verification failed"):
        run(oauth.finish("messenger", SESSION, page_id="555", actor="trung"))
    assert not state.channels.get("messenger").enabled


def test_the_rules_of_a_sign_in(state: AppState, platform: Platform) -> None:
    oauth = state.channels.oauth
    with pytest.raises(OAuthError, match="digits"):
        run(oauth.start("zalo_oa", SESSION, app_id="abc", app_secret=APP_SECRET, actor="t"))
    with pytest.raises(OAuthError, match="App secret"):
        run(oauth.start("zalo_oa", SESSION, app_id=APP_ID, app_secret="short", actor="t"))
    with pytest.raises(NotFoundError):
        run(oauth.start("telegram", SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t"))
    state.channels.public_url = lambda: "http://eve.lan"  # type: ignore[method-assign]
    with pytest.raises(OAuthError, match="public HTTPS"):
        run(oauth.start("zalo_oa", SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t"))
    state.channels.public_url = lambda: PUBLIC  # type: ignore[method-assign]
    url = run(oauth.start("zalo_oa", SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t"))
    state_param = parse_qs(urlsplit(url).query)["state"][0]
    with pytest.raises(OAuthError, match="expired"):
        run(oauth.callback("zalo_oa", "made-up", "code"))
    with pytest.raises(OAuthError, match="expired"):
        run(oauth.callback("messenger", state_param, "code"))  # wrong channel
    with pytest.raises(OAuthError, match="not finished"):
        run(oauth.finish("zalo_oa", SESSION, page_id=None, actor="t"))
    # Cancelled on the platform.
    run(oauth.callback("zalo_oa", state_param, "", "access_denied"))
    assert oauth.status("zalo_oa", SESSION)["error"] == "cancelled"
    # Expired.
    url = run(oauth.start("zalo_oa", SESSION, app_id=APP_ID, app_secret=APP_SECRET, actor="t"))
    state_param = parse_qs(urlsplit(url).query)["state"][0]
    oauth._grants[state_param].created -= GRANT_TTL + 1
    assert not oauth.waiting_for(state_param)
    assert oauth.status("zalo_oa", SESSION)["status"] == "none"


def test_api_needs_the_password_and_the_callback_finds_the_sign_in(
    client: TestClient,
    owner_secret: str,
    state: AppState,
    platform: Platform,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    body = {"app_id": APP_ID, "app_secret": APP_SECRET, "oa_secret_key": OA_KEY}
    refused = client.post("/api/channels/zalo_oa/oauth/start", json=body, headers=headers)
    assert refused.status_code == 400  # no password or PIN
    started = client.post(
        "/api/channels/zalo_oa/oauth/start", json={**body, "code": PASSWORD}, headers=headers
    )
    assert started.status_code == 200, started.text
    url = started.json()["authorization_url"]
    state_param = parse_qs(urlsplit(url).query)["state"][0]
    shown = client.get("/api/channels/zalo_oa/oauth").json()
    assert shown["status"] == "waiting"
    assert shown["redirect_url"] == PUBLIC + "/api/channels/oauth-callback/zalo_oa"
    # The platform sends the browser back without Eve's cookie.
    back = TestClient(client.app, base_url="http://localhost")
    answer = back.get(
        "/api/channels/oauth-callback/zalo_oa",
        params={"code": "the-code", "state": state_param},
        follow_redirects=False,
    )
    assert answer.status_code == 303
    assert answer.headers["location"] == "/channels?oauth=zalo_oa&result=done"
    assert answer.headers["cache-control"] == "no-store"
    expired = back.get(
        "/api/channels/oauth-callback/zalo_oa",
        params={"code": "x", "state": "unknown"},
        follow_redirects=False,
    )
    assert expired.headers["location"].endswith("result=expired")
    for stranger in ("evil.example", "zalo_oa%2F..%2Fx", "ZALO_OA", "messenger2"):
        refused_channel = back.get(
            f"/api/channels/oauth-callback/{stranger}",
            params={"code": "x", "state": "unknown"},
            follow_redirects=False,
        )
        assert refused_channel.status_code in (404, 422)
        assert "location" not in refused_channel.headers
    assert client.get("/api/channels/zalo_oa/oauth").json()["name"] == "OA Thử"
    done = client.post("/api/channels/zalo_oa/oauth/finish", json={}, headers=headers)
    assert done.status_code == 200, done.text
    assert done.json()["enabled"] is True
    for secret in (ACCESS, REFRESH, APP_SECRET, OA_KEY):
        assert secret not in caplog.text
        assert secret not in done.text
    assert client.delete("/api/channels/zalo_oa/oauth", headers=headers).status_code == 204
