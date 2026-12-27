# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Messaging channels: adapters, owner pairing, webhook security and the chat round trip."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve import __main__ as cli
from eve.channels.base import (
    ChannelError,
    ChannelSendError,
    SeenCache,
    ascii_int,
    split_text,
    text_units,
)
from eve.channels.service import (
    HELP_TEXT,
    MAX_PENDING,
    NEW_CONVERSATION_TEXT,
    PAIR_FAILED_TEXT,
    PAIRED_TEXT,
    UNSUPPORTED_TEXT,
    ChannelService,
)
from eve.channels.whatsapp import WhatsAppAdapter, whatsapp_signature
from eve.channels.zalo_bot import ZaloBotAdapter
from eve.channels.zalo_oa import ZaloOaAdapter, zalo_oa_signature
from eve.core.config import Settings, get_settings
from eve.core.errors import NotFoundError
from eve.core.log import configure_logging
from eve.mcp.types import Mode
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    """httpx MockTransport that records requests and answers with a scripted handler."""

    def __init__(self, handler: Handler | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.handler = handler or (lambda _: httpx.Response(200, json={"ok": True}))
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)

    def sent_texts(self) -> list[str]:
        texts = []
        for request in self.requests:
            body = json.loads(request.content)
            message = body.get("message")
            texts.append(message["text"] if isinstance(message, dict) else body.get("text"))
        return texts


@pytest.fixture
def recorder(state: AppState) -> Recorder:
    rec = Recorder()
    for adapter in state.channels.adapters.values():
        adapter._transport = rec.transport
    return rec


def audit_count(state: AppState) -> int:
    with state.core.db.session() as session:
        return session.query(AuditEvent).count()


def set_secrets(state: AppState, channel: str, **values: str) -> None:
    for key, value in values.items():
        state.secrets.set(f"channel.{channel}.{key}", value)


def tg_update(update_id: int, text: str | None, sender: int = 111, **extra: Any) -> bytes:
    message: dict[str, Any] = {
        "message_id": update_id,
        "from": {"id": sender, "is_bot": False, "first_name": "Trung", "username": "trung"},
        "chat": {"id": sender, "type": "private"},
        **extra,
    }
    if text is not None:
        message["text"] = text
    return json.dumps({"update_id": update_id, "message": message}).encode()


@pytest.fixture
def telegram(state: AppState, recorder: Recorder) -> str:
    """Enabled Telegram channel; returns the webhook path."""
    set_secrets(state, "telegram", bot_token="123:abc", webhook_secret="s3cret-value")
    return state.channels.set_enabled("telegram", True, actor="test").webhook_path


@pytest.fixture
def fake(state: AppState) -> FakeProvider:
    provider = FakeProvider(["Chào ", "anh"])
    state.chat.registry.override(state.settings.models_default, lambda: provider)
    return provider


def post_tg(client: TestClient, path: str, body: bytes, secret: str = "s3cret-value") -> int:  # noqa: S107
    response = client.post(
        path,
        content=body,
        headers={"X-Telegram-Bot-Api-Secret-Token": secret, "Content-Type": "application/json"},
    )
    return response.status_code


def pair(state: AppState, client: TestClient, path: str, update_id: int = 1) -> None:
    code = state.channels.start_pairing("telegram", actor="test").code
    assert post_tg(client, path, tg_update(update_id, f"/pair {code.lower()}")) == 200


# -- helpers ---------------------------------------------------------------------------------


def test_split_text() -> None:
    assert split_text("   ", 10) == []
    assert split_text("abc", 10) == ["abc"]
    chunks = split_text("line one\nline two\nline three", 12)
    assert chunks == ["line one", "line two", "line three"]
    assert all(len(c) <= 5 for c in split_text("x" * 23, 5))
    assert "".join(split_text("x" * 23, 5)) == "x" * 23


def test_seen_cache_expires_and_bounds() -> None:
    cache = SeenCache(ttl=10, size=2)
    assert cache.add("a", now=0)
    assert not cache.add("a", now=1)
    assert cache.add("a", now=20)
    assert cache.add("b", now=21)
    assert cache.add("c", now=22)  # evicts the oldest
    assert cache.add("a", now=23)


def test_httpx_logging_is_quiet(settings: Settings) -> None:
    configure_logging(settings)
    assert logging.getLogger("httpx").level == logging.WARNING


def test_public_url_validation() -> None:
    assert Settings(public_url="https://eve.example.com/").public_url == "https://eve.example.com"
    assert Settings(public_url=" ").public_url is None
    for bad in ("http://eve.example.com", "https://a@b.com", "https://eve.example.com/x"):
        with pytest.raises(ValueError, match="EVE_PUBLIC_URL"):
            Settings(public_url=bad)


# -- Telegram --------------------------------------------------------------------------------


def test_telegram_parse_filters(state: AppState) -> None:
    adapter = state.channels.adapter("telegram")
    assert adapter.parse(b"[]") == []
    assert adapter.parse(json.dumps({"update_id": 1, "edited_message": {}}).encode()) == []
    group = tg_update(2, "hi", chat={"id": -5, "type": "group"})
    assert adapter.parse(group) == []
    (msg,) = adapter.parse(tg_update(3, "hi"))
    assert (msg.sender_id, msg.chat_id, msg.message_id, msg.text) == ("111", "111", "3", "hi")
    assert msg.sender_name == "trung"
    (photo,) = adapter.parse(tg_update(4, None))
    assert photo.text is None


def test_telegram_verify(state: AppState) -> None:
    adapter = state.channels.adapter("telegram")
    assert not adapter.verify(b"{}", {}, 0)  # no secret configured
    set_secrets(state, "telegram", webhook_secret="abc")
    assert adapter.verify(b"{}", {"x-telegram-bot-api-secret-token": "abc"}, 0)
    assert not adapter.verify(b"{}", {"x-telegram-bot-api-secret-token": "abd"}, 0)


def test_telegram_register_webhook(state: AppState, recorder: Recorder) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    adapter = state.channels.adapter("telegram")
    asyncio.run(adapter.register_webhook("https://eve.example.com/webhooks/ch/telegram/x"))
    request = recorder.requests[0]
    assert request.url.path == "/bot123:abc/setWebhook"
    body = json.loads(request.content)
    assert body["allowed_updates"] == ["message"]
    assert state.secrets.get("channel.telegram.webhook_secret") == body["secret_token"]


def test_telegram_send_errors(state: AppState, recorder: Recorder) -> None:
    adapter = state.channels.adapter("telegram")
    with pytest.raises(ChannelError, match=r"channel\.telegram\.bot_token is not set"):
        asyncio.run(adapter.send("1", "hi"))
    set_secrets(state, "telegram", bot_token="123:abc")
    recorder.handler = lambda _: httpx.Response(200, json={"ok": False})
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.send("1", "hi"))
    recorder.handler = lambda _: httpx.Response(401, json={"ok": False})
    with pytest.raises(ChannelSendError, match="HTTP 401") as info:
        asyncio.run(adapter.send("1", "hi"))
    assert "123:abc" not in str(info.value)

    def boom(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("https://api.telegram.org/bot123:abc/sendMessage")

    recorder.handler = boom
    with pytest.raises(ChannelSendError, match="cannot reach") as info:
        asyncio.run(adapter.send("1", "hi"))
    assert "123:abc" not in str(info.value)
    recorder.handler = lambda _: httpx.Response(200, text="not json")
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.send("1", "hi"))


# -- Zalo Bot --------------------------------------------------------------------------------


def zalo_bot_event(text: str | None, event: str = "message.text.received") -> bytes:
    message: dict[str, Any] = {
        "from": {"id": "u1", "display_name": "Trung", "is_bot": False},
        "chat": {"id": "c1", "chat_type": "PRIVATE"},
        "message_id": "m1",
        "date": 1,
    }
    if text is not None:
        message["text"] = text
    return json.dumps({"ok": True, "result": {"event_name": event, "message": message}}).encode()


def test_zalo_bot_adapter(state: AppState, recorder: Recorder) -> None:
    adapter = state.channels.adapter("zalo_bot")
    assert isinstance(adapter, ZaloBotAdapter)
    (msg,) = adapter.parse(zalo_bot_event("xin chào"))
    assert (msg.sender_id, msg.chat_id, msg.text, msg.sender_name) == (
        "u1",
        "c1",
        "xin chào",
        "Trung",
    )
    (sticker,) = adapter.parse(zalo_bot_event(None, "message.sticker.received"))
    assert sticker.text is None
    assert adapter.parse(b"[]") == []
    assert adapter.parse(json.dumps({"result": []}).encode()) == []
    assert adapter.parse(json.dumps({"event_name": "other"}).encode()) == []
    assert not adapter.verify(b"", {"x-bot-api-secret-token": "x"}, 0)
    set_secrets(state, "zalo_bot", bot_token="zb-token", webhook_secret="wh")
    assert adapter.verify(b"", {"x-bot-api-secret-token": "wh"}, 0)
    asyncio.run(adapter.send("c1", "hi"))
    asyncio.run(adapter.register_webhook("https://eve.example.com/w"))
    assert [r.url.path for r in recorder.requests] == [
        "/botzb-token/sendMessage",
        "/botzb-token/setWebhook",
    ]
    assert recorder.requests[0].url.host == "bot-api.zaloplatforms.com"
    assert state.secrets.get("channel.zalo_bot.webhook_secret") != "wh"
    recorder.handler = lambda _: httpx.Response(200, json={"ok": False})
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.send("c1", "hi"))
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.register_webhook("https://eve.example.com/w"))


# -- Zalo OA ---------------------------------------------------------------------------------


def oa_event(text: str | None, *, stamp: int | None = None, app_id: str = "app1") -> bytes:
    event = "user_send_text" if text is not None else "user_send_image"
    message: dict[str, Any] = {"msg_id": "z1"}
    if text is not None:
        message["text"] = text
    return json.dumps(
        {
            "app_id": app_id,
            "event_name": event,
            "sender": {"id": "zu1"},
            "recipient": {"id": "oa1"},
            "message": message,
            "timestamp": str(stamp if stamp is not None else int(time.time() * 1000)),
        }
    ).encode()


def oa_headers(body: bytes, key: str = "oa-key") -> dict[str, str]:
    stamp = json.loads(body)["timestamp"]
    return {"x-zevent-signature": zalo_oa_signature("app1", body, stamp, key)}


def test_zalo_oa_verify(state: AppState) -> None:
    adapter = state.channels.adapter("zalo_oa")
    body = oa_event("hi")
    now = time.time()
    assert not adapter.verify(body, oa_headers(body), now)  # nothing configured
    set_secrets(state, "zalo_oa", app_id="app1", oa_secret_key="oa-key")
    assert adapter.verify(body, oa_headers(body), now)
    assert not adapter.verify(body, oa_headers(body, "other"), now)
    assert not adapter.verify(b"not json", {}, now)
    old = oa_event("hi", stamp=int((now - 3600) * 1000))
    assert not adapter.verify(old, oa_headers(old), now)
    foreign = oa_event("hi", app_id="app2")
    stamp = json.loads(foreign)["timestamp"]
    foreign_sig = {"x-zevent-signature": zalo_oa_signature("app1", foreign, stamp, "oa-key")}
    assert not adapter.verify(foreign, foreign_sig, now)


def test_zalo_oa_parse(state: AppState) -> None:
    adapter = state.channels.adapter("zalo_oa")
    (msg,) = adapter.parse(oa_event("hi"))
    assert (msg.sender_id, msg.chat_id, msg.message_id, msg.text) == ("zu1", "zu1", "z1", "hi")
    (image,) = adapter.parse(oa_event(None))
    assert image.text is None
    assert adapter.parse(json.dumps({"event_name": "follow"}).encode()) == []
    assert adapter.parse(b"[]") == []


def test_zalo_oa_send_refreshes_token(state: AppState, recorder: Recorder) -> None:
    set_secrets(
        state,
        "zalo_oa",
        app_id="app1",
        app_secret="app-secret",
        oa_secret_key="k",
        access_token="old-access",
        refresh_token="old-refresh",
    )
    adapter = state.channels.adapter("zalo_oa")
    assert isinstance(adapter, ZaloOaAdapter)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth.zaloapp.com":
            assert request.headers["secret_key"] == "app-secret"
            assert b"refresh_token=old-refresh" in request.content
            return httpx.Response(
                200, json={"access_token": "new-access", "refresh_token": "new-refresh"}
            )
        if request.headers["access_token"] == "old-access":
            return httpx.Response(200, json={"error": -216, "message": "expired"})
        return httpx.Response(200, json={"error": 0, "message": "Success"})

    recorder.handler = handler
    asyncio.run(adapter.send("zu1", "hi"))
    assert state.secrets.get("channel.zalo_oa.access_token") == "new-access"
    assert state.secrets.get("channel.zalo_oa.refresh_token") == "new-refresh"
    assert len(recorder.requests) == 3
    # A refresh that lost the race returns the token another task already stored.
    assert asyncio.run(adapter.refresh_tokens(stale="old-access")) == "new-access"

    recorder.handler = lambda _: httpx.Response(200, json={"error": -201, "message": "bad"})
    with pytest.raises(ChannelSendError, match=r"\-201"):
        asyncio.run(adapter.send("zu1", "hi"))
    recorder.handler = lambda _: httpx.Response(200, json={"error": -14014})
    with pytest.raises(ChannelError, match="connect the OA again"):
        asyncio.run(adapter.refresh_tokens())


# -- Messenger is not an owner channel (v0.1.14) -----------------------------------------------


def test_messenger_is_not_an_owner_channel_any_more(state: AppState) -> None:
    assert "messenger" not in state.channels.adapters
    assert "messenger" not in [v.id for v in state.channels.all()]
    with pytest.raises(NotFoundError):
        state.channels.get("messenger")


# -- WhatsApp (M12 D2-19) --------------------------------------------------------------------


def wa_event(*messages: Any, number: str = "1234567890") -> bytes:
    now = str(int(time.time()))
    stamped = [{"timestamp": now, **m} if isinstance(m, dict) else m for m in messages]
    value = {"metadata": {"phone_number_id": number}, "messages": stamped}
    return json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"field": "messages", "value": value}]}],
        }
    ).encode()


def test_whatsapp_adapter(state: AppState, recorder: Recorder) -> None:
    adapter = state.channels.adapter("whatsapp")
    assert isinstance(adapter, WhatsAppAdapter)
    set_secrets(
        state,
        "whatsapp",
        phone_number_id="1234567890",
        access_token="wa-token",
        app_secret="wa-secret",
        verify_token="vt",
    )
    body = wa_event(
        {"from": "84901", "id": "wamid.1", "type": "text", "text": {"body": "xin chào"}},
        {"from": "84901", "id": "wamid.2", "type": "image", "image": {"id": "x"}},
        {"id": "wamid.3", "type": "text", "text": {"body": "no sender"}},
        "junk",
    )
    first, second = adapter.parse(body)
    assert (first.sender_id, first.chat_id, first.message_id, first.text) == (
        "84901",
        "84901",
        "wamid.1",
        "xin chào",
    )
    assert second.text is None
    # Group messages, messages with no id and messages older than the replay window are dropped.
    old = str(int(time.time()) - 25 * 3600)
    dropped = wa_event(
        {"from": "84901", "id": "g", "group_id": "G1", "type": "text", "text": {"body": "x"}},
        {"from": "84901", "type": "text", "text": {"body": "no id"}},
        {"from": "84901", "id": "o", "timestamp": old, "type": "text", "text": {"body": "x"}},
        {"from": "84901", "id": "t", "timestamp": "soon", "type": "text", "text": {"body": "x"}},
    )
    assert adapter.parse(dropped) == []
    # Bodies whose lists are something else are ignored, not a server error.
    for odd in ({"entry": 1}, {"entry": [{"changes": 2}]}):
        raw = json.dumps({"object": "whatsapp_business_account", **odd}).encode()
        assert adapter.parse(raw) == []
    bad_messages = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {"metadata": {"phone_number_id": "1234567890"}, "messages": 3},
                    }
                ]
            }
        ],
    }
    assert adapter.parse(json.dumps(bad_messages).encode()) == []
    # Another number of the same Meta app, status updates and other objects are skipped.
    assert adapter.parse(wa_event({"from": "1", "id": "a", "type": "text"}, number="999")) == []
    statuses = {
        "object": "whatsapp_business_account",
        "entry": [{"changes": [{"field": "messages", "value": {"statuses": [{"id": "s"}]}}]}],
    }
    assert adapter.parse(json.dumps(statuses).encode()) == []
    assert adapter.parse(json.dumps({"object": "page"}).encode()) == []
    assert (
        adapter.parse(json.dumps({"object": "whatsapp_business_account", "entry": [1]}).encode())
        == []
    )
    assert adapter.verify(body, {"x-hub-signature-256": whatsapp_signature("wa-secret", body)}, 0)
    # Fail closed: with the phone number ID removed, nothing is read.
    state.secrets.delete("channel.whatsapp.phone_number_id")
    assert adapter.parse(body) == []
    set_secrets(state, "whatsapp", phone_number_id="1234567890")
    assert not adapter.verify(body, {"x-hub-signature-256": whatsapp_signature("x", body)}, 0)
    assert not adapter.verify(body, {}, 0)
    ok = {"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "777"}
    assert adapter.handshake(ok) == "777"
    assert adapter.handshake({**ok, "hub.verify_token": "no"}) is None
    assert adapter.handshake({**ok, "hub.challenge": "<b>"}) is None
    asyncio.run(adapter.send("84901", "chào anh"))
    request = recorder.requests[-1]
    assert request.url.path == "/v23.0/1234567890/messages"
    assert request.headers["authorization"] == "Bearer wa-token"
    assert "wa-token" not in str(request.url)
    sent = json.loads(request.content)
    assert (sent["messaging_product"], sent["to"], sent["text"]["body"]) == (
        "whatsapp",
        "84901",
        "chào anh",
    )


def test_whatsapp_check_and_bad_number(state: AppState, recorder: Recorder) -> None:
    adapter = state.channels.adapter("whatsapp")
    set_secrets(state, "whatsapp", phone_number_id="1234567890", access_token="t")
    recorder.handler = lambda _: httpx.Response(
        200, json={"display_phone_number": "+84 90 000 0000", "verified_name": "Eve"}
    )
    assert asyncio.run(adapter.check()) == "Eve (+84 90 000 0000)"
    assert recorder.requests[-1].url.params["fields"] == "display_phone_number,verified_name"
    recorder.handler = lambda _: httpx.Response(200, json={})
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.check())
    recorder.handler = lambda _: httpx.Response(401, json={"error": {"code": 190}})
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.send("1", "x"))
    # The phone number itself instead of its id, or something that could change the path.
    for wrong in ("+84 90 000 0000", "123/../me", "12"):
        set_secrets(state, "whatsapp", phone_number_id=wrong)
        with pytest.raises(ChannelError):
            asyncio.run(adapter.send("1", "x"))


def test_whatsapp_handshake_route(state: AppState, client: TestClient) -> None:
    set_secrets(
        state,
        "whatsapp",
        phone_number_id="1234567890",
        access_token="t",
        app_secret="a",
        verify_token="vt",
    )
    path = state.channels.set_enabled("whatsapp", True, actor="t").webhook_path
    ok = {"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "55"}
    response = client.get(path, params=ok)
    assert (response.status_code, response.text) == (200, "55")
    assert client.get(path, params={**ok, "hub.verify_token": "x"}).status_code == 401


# -- service and webhook route ---------------------------------------------------------------


def test_channel_list_and_enable_rules(state: AppState) -> None:
    views = {v.id: v for v in state.channels.all()}
    assert list(views) == [
        "telegram",
        "zalo_personal",
        "zalo_oa",
        "zalo_bot",
        "whatsapp",
    ]
    assert views["telegram"].missing_secrets == ["channel.telegram.bot_token"]
    # On without setup since v0.1.0 (as in ma_nguon-mau); the owner still ticks the risk box.
    assert views["zalo_personal"].available
    assert views["zalo_personal"].needs_risk_ack
    assert views["telegram"].webhook_url is None
    with pytest.raises(ChannelError, match=r"channel\.telegram\.bot_token"):
        state.channels.set_enabled("telegram", True, actor="t")
    # EVE_ZALO_PERSONAL_ENABLED=false still switches it off for the whole server.
    off = state.settings.model_copy(update={"zalo_personal_enabled": False})
    state.channels = ChannelService(
        state.db, state.secrets, state.audit, state.chat, off, accounts=state.core.db
    )
    zalo = state.channels.get("zalo_personal")
    assert not zalo.available
    assert "EVE_ZALO_PERSONAL_ENABLED=false" in zalo.unavailable_reason
    with pytest.raises(ChannelError, match="switched off"):
        state.channels.set_enabled("zalo_personal", True, actor="t", accept_risk=True)
    with pytest.raises(ChannelError, match="switched off"):
        state.channels.start_pairing("zalo_personal", actor="t")
    with pytest.raises(ChannelError, match="switched off"):
        asyncio.run(state.channels.register_webhook("zalo_personal", actor="t"))
    with pytest.raises(ChannelError, match="switched off"):
        asyncio.run(state.channels.login("zalo_personal", actor="t"))
    with pytest.raises(ChannelError, match="no login session"):
        asyncio.run(state.channels.session("telegram"))
    with pytest.raises(ChannelError, match="no login session"):
        asyncio.run(state.channels.login("telegram", actor="t"))
    with pytest.raises(ChannelError, match="no login session"):
        asyncio.run(state.channels.logout("telegram", actor="t"))
    assert state.channels.set_enabled("telegram", False, actor="t").enabled is False


def test_register_webhook_needs_public_url(state: AppState, recorder: Recorder) -> None:
    set_secrets(state, "telegram", bot_token="123:abc")
    with pytest.raises(ChannelError, match="EVE_PUBLIC_URL"):
        asyncio.run(state.channels.register_webhook("telegram", actor="t"))
    state.settings.public_url = "https://eve.example.com"
    view = asyncio.run(state.channels.register_webhook("telegram", actor="t"))
    assert view.webhook_url is not None
    assert view.webhook_url.startswith(
        f"https://eve.example.com/webhooks/b/{state.brain_id}/ch/telegram/"
    )
    assert json.loads(recorder.requests[0].content)["url"] == view.webhook_url
    with pytest.raises(ChannelError, match="console"):
        asyncio.run(state.channels.register_webhook("whatsapp", actor="t"))
    recorder.handler = lambda _: httpx.Response(500, json={})
    with pytest.raises(ChannelSendError):
        asyncio.run(state.channels.register_webhook("telegram", actor="t"))


def test_webhook_rejects_bad_requests(state: AppState, client: TestClient, telegram: str) -> None:
    body = tg_update(1, "hi")
    assert post_tg(client, telegram, body, secret="wrong") == 401
    assert post_tg(client, telegram.replace("/telegram/", "/telegram/x"), body) == 401
    assert post_tg(client, "/webhooks/ch/nope/abc", body) == 401
    assert post_tg(client, telegram.replace("telegram", "zalo_personal", 1), body) == 401
    assert state.channels.get("telegram").rejected_count >= 2
    state.channels.set_enabled("telegram", False, actor="t")
    assert post_tg(client, telegram, body) == 401
    state.channels.set_enabled("telegram", True, actor="t")
    big = b"{" + b" " * (state.settings.channel_max_body_bytes + 1) + b"}"
    assert post_tg(client, telegram, big) == 413
    # Origin is not required: platforms are servers, not browsers.
    response = client.post(
        telegram,
        content=b"not json",
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret-value", "Origin": ""},
    )
    assert response.status_code == 200


def test_stranger_is_ignored_and_pairing(
    state: AppState, client: TestClient, telegram: str, recorder: Recorder, fake: FakeProvider
) -> None:
    state.auth.create_owner("trung", "correct horse battery staple")
    assert post_tg(client, telegram, tg_update(1, "hello")) == 200
    assert recorder.requests == []  # nobody bound: no answer
    assert fake.requests == []
    code = state.channels.start_pairing("telegram", actor="t").code
    assert state.channels.get("telegram").pairing_active
    assert post_tg(client, telegram, tg_update(2, "/pair WRONGCODE")) == 200
    assert PAIR_FAILED_TEXT not in recorder.sent_texts()  # silent: pairing is not revealed
    assert recorder.requests == []
    assert post_tg(client, telegram, tg_update(3, f"ghép {code}", sender=222)) == 200
    assert recorder.sent_texts()[-1] == PAIRED_TEXT
    view = state.channels.get("telegram")
    assert view.owner_bound
    assert view.owner_label == "trung"
    assert not view.pairing_active
    # The first account (111) is still a stranger and gets nothing, even with a pair command.
    sent = len(recorder.requests)
    assert post_tg(client, telegram, tg_update(4, f"/pair {code}")) == 200
    assert post_tg(client, telegram, tg_update(5, "hello")) == 200
    assert len(recorder.requests) == sent


def test_pairing_attempts_are_counted_per_sender(
    state: AppState, client: TestClient, telegram: str, recorder: Recorder
) -> None:
    code = state.channels.start_pairing("telegram", actor="t").code
    for i in range(6):
        post_tg(client, telegram, tg_update(10 + i, "/pair AAAAAAAA"))
    # A stranger cannot use up the owner's code ...
    assert state.channels.get("telegram").pairing_active
    assert recorder.requests == []
    # ... and is locked out after 5 wrong codes, even with the right one.
    post_tg(client, telegram, tg_update(20, f"/pair {code}"))
    assert not state.channels.get("telegram").owner_bound
    post_tg(client, telegram, tg_update(21, f"/pair {code}", sender=222))
    assert state.channels.get("telegram").owner_bound


def conversation_of(state: AppState) -> str | None:
    """The chat the channel writes to now."""
    with state.db.session() as session:
        return state.channels._row(session, "telegram").conversation_id


def test_owner_round_trip(
    state: AppState, client: TestClient, telegram: str, recorder: Recorder, fake: FakeProvider
) -> None:
    state.auth.create_owner("trung", "correct horse battery staple")
    pair(state, client, telegram)
    assert post_tg(client, telegram, tg_update(2, "Eve ơi")) == 200
    assert recorder.sent_texts()[-1] == "Chào anh"
    request = recorder.requests[-1]
    assert json.loads(request.content)["chat_id"] == "111"
    conversation = conversation_of(state)
    assert conversation is not None
    offered = {t.name for t in fake.requests[0].tools}
    # A repository is read only in a chat that has one attached (v0.1.0).
    assert offered == {
        t.name for t in state.tooling.hub.specs(Mode.READONLY) if t.name != "eve_repo_read"
    }
    # A retried delivery (same update_id) is answered only once.
    assert post_tg(client, telegram, tg_update(2, "Eve ơi")) == 200
    assert len(fake.requests) == 1
    # Same conversation continues.
    assert post_tg(client, telegram, tg_update(3, "tiếp")) == 200
    assert conversation_of(state) == conversation
    # Commands.
    post_tg(client, telegram, tg_update(4, "/help"))
    assert recorder.sent_texts()[-1] == HELP_TEXT
    post_tg(client, telegram, tg_update(5, "/new"))
    assert recorder.sent_texts()[-1] == NEW_CONVERSATION_TEXT
    assert conversation_of(state) is None
    post_tg(client, telegram, tg_update(6, None))
    assert recorder.sent_texts()[-1] == UNSUPPORTED_TEXT
    # Conversation deleted in the web UI: the next message starts a new one.
    post_tg(client, telegram, tg_update(7, "lại"))
    conv = conversation_of(state)
    owner = int(state.core.db.engine.connect().exec_driver_sql("SELECT id FROM users").scalar_one())
    assert conv is not None
    state.chat.delete(owner, conv, actor="t")
    post_tg(client, telegram, tg_update(8, "lần nữa"))
    assert recorder.sent_texts()[-1] == "Chào anh"
    assert conversation_of(state) not in {None, conv}


def test_owner_rate_limit_and_errors(
    state: AppState, client: TestClient, telegram: str, recorder: Recorder, fake: FakeProvider
) -> None:
    state.auth.create_owner("trung", "correct horse battery staple")
    pair(state, client, telegram)
    state.channels._owner_limiter.limit = 1
    post_tg(client, telegram, tg_update(2, "một"))
    post_tg(client, telegram, tg_update(3, "hai"))
    assert "tạm dừng" in recorder.sent_texts()[-1]
    state.channels._owner_limiter.limit = 100
    fake.fail = True
    post_tg(client, telegram, tg_update(4, "ba"))
    assert recorder.sent_texts()[-1].startswith("Eve gặp lỗi")
    # Sending fails: the failure is audited, nothing raises.
    recorder.handler = lambda _: httpx.Response(500, json={})
    fake.fail = False
    assert post_tg(client, telegram, tg_update(5, "bốn")) == 200
    actions = [e.action for e in state.audit.recent(50)]
    assert "channel.send" in actions


def test_reply_timeout_and_no_owner(state: AppState, telegram: str, fake: FakeProvider) -> None:
    answer = asyncio.run(state.channels.ask("telegram", "hi", None))
    assert answer == "Eve chưa có tài khoản chủ."
    state.auth.create_owner("trung", "correct horse battery staple")
    fake.delay = 0.3
    state.channels._settings = state.settings.model_copy(
        update={"channel_reply_timeout_seconds": 0.05}
    )
    assert "quá lâu" in asyncio.run(state.channels.ask("telegram", "hi", None))
    state.chat.registry.override(
        state.settings.models_default, lambda: (_ for _ in ()).throw(ChannelError("x"))
    )
    assert "Eve" in asyncio.run(state.channels.ask("telegram", "hi", None))


def test_the_old_messenger_address_reads_only_what_a_known_app_signed(
    state: AppState, client: TestClient
) -> None:
    body = json.dumps({"object": "page", "entry": [{"id": "1", "messaging": []}]}).encode()
    assert client.post("/webhooks/ch/messenger/whatever", content=body).status_code == 401
    bad = {"x-hub-signature-256": "sha256=" + "0" * 64}
    assert client.post("/webhooks/ch/messenger/x", content=body, headers=bad).status_code == 401


def test_webhook_rate_limit(state: AppState, client: TestClient, telegram: str) -> None:
    state.channels.webhook_limiter.limit = 1
    assert post_tg(client, telegram, tg_update(1, "a")) == 200
    assert post_tg(client, telegram, tg_update(2, "b")) == 429


def test_owner_api(
    state: AppState, client: TestClient, owner_secret: str, recorder: Recorder
) -> None:
    assert client.get("/api/channels").status_code == 401
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    channels = client.get("/api/channels").json()
    assert channels[0]["id"] == "telegram"
    assert client.get("/api/channels/nope").status_code == 404
    response = client.put("/api/channels/telegram/enabled", json={"enabled": True}, headers=headers)
    assert response.status_code == 400
    set_secrets(state, "telegram", bot_token="123:abc")
    response = client.put("/api/channels/telegram/enabled", json={"enabled": True}, headers=headers)
    assert response.json()["enabled"] is True
    assert "123:abc" not in response.text
    recorder.handler = lambda _: httpx.Response(200, json={"ok": True, "result": {"username": "b"}})
    code = client.post("/api/channels/telegram/pairing", headers=headers).json()
    assert len(code["code"]) == 8
    assert client.get("/api/channels/telegram").json()["pairing_active"] is True
    old_path = client.get("/api/channels/telegram").json()["webhook_path"]
    new_path = client.post("/api/channels/telegram/rotate-path", headers=headers).json()
    assert new_path["webhook_path"] != old_path
    assert client.delete("/api/channels/telegram/owner", headers=headers).status_code == 200
    state.settings.public_url = "https://eve.example.com"
    response = client.post("/api/channels/telegram/webhook", headers=headers)
    assert response.status_code == 200, response.text
    assert client.post("/api/channels/telegram/pairing").status_code == 403  # no CSRF


def test_pairing_needs_a_connected_bot(
    state: AppState, client: TestClient, owner_secret: str, recorder: Recorder
) -> None:
    """v0.1.24: no pairing code while the bot does not answer the platform."""
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    url = "/api/channels/telegram/pairing"
    response = client.post(url, headers=headers)  # no token yet
    assert response.status_code == 400
    assert "chưa nhập mã bot" in response.text
    set_secrets(state, "telegram", bot_token="123:abc")
    recorder.handler = lambda _: httpx.Response(404, json={"ok": False})  # unknown bot id
    response = client.post(url, headers=headers)
    assert response.status_code == 400
    assert "từ chối mã bot" in response.text
    assert "refused" not in response.text  # no English platform text for the owner
    recorder.handler = lambda _: httpx.Response(502, json={"ok": False})  # Telegram down
    busy = client.post(url, headers=headers)
    assert "quá tải" in busy.text
    assert "mã bot" not in busy.text
    assert "123:abc" not in response.text
    assert client.get("/api/channels/telegram").json()["pairing_active"] is False
    recorder.handler = lambda _: httpx.Response(200, json={"ok": True, "result": {"username": "b"}})
    assert client.post(url, headers=headers).status_code == 201
    # The web checks the shape before asking for the password.
    from eve.channels.telegram import BOT_CODE_FORMAT

    formats = client.get("/api/channels/telegram").json()["formats"]
    assert formats == {"channel.telegram.bot_token": BOT_CODE_FORMAT}


def test_only_telegram_checks_the_bot_before_pairing() -> None:
    """v0.1.24 QA-06: WhatsApp and Zalo Bot give a pairing code as before."""
    from eve.channels.service import CHANNELS

    checked = sorted(cls.id for cls in CHANNELS if cls.pair_needs_check)
    assert checked == ["telegram"]


def test_telegram_token_shape() -> None:
    from eve.channels.telegram import token_format_ok

    good = "123456789:AAH3cLbmPqXzVn1oK8rTqYwEx0aBcDeFgHi"
    assert token_format_ok(good)
    assert not token_format_ok("AAH3cLbmPqXzVn1oK8rTqYwEx0aBcDeFgHi")  # bot id lost (v0.1.24)
    assert not token_format_ok("123456789:short")  # shorter than any real token
    assert not token_format_ok("123456789:" + "a b" * 15)
    assert not token_format_ok(good + "\n")


def test_cli_channel_commands(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("EVE_ZALO_PERSONAL_ENABLED", "false")  # switched off on the server
    get_settings.cache_clear()
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    assert cli.main(["channel", "list"]) == 0
    out = capsys.readouterr().out
    assert "missing: channel.telegram.bot_token" in out
    assert "zalo_personal" in out
    assert "off (config)" in out
    monkeypatch.setattr("getpass.getpass", lambda _: "123:abc")
    assert cli.main(["secret", "set", "channel.telegram.bot_token"]) == 0
    assert cli.main(["channel", "enable", "telegram"]) == 0
    assert cli.main(["channel", "pair", "telegram"]) == 0
    assert "/pair " in capsys.readouterr().out
    assert cli.main(["channel", "url", "telegram"]) == 0
    assert "/ch/telegram/" in capsys.readouterr().out
    assert cli.main(["channel", "rotate-path", "telegram"]) == 0
    assert cli.main(["channel", "unpair", "telegram"]) == 0
    # Telegram polls (EVE_CHANNEL_POLLING defaults to on, v0.1.22): nothing to register.
    assert cli.main(["channel", "webhook", "telegram"]) == 0
    assert "no webhook needed" in capsys.readouterr().out
    assert cli.main(["channel", "disable", "telegram"]) == 0
    assert cli.main(["channel", "list"]) == 0
    with pytest.raises(SystemExit):
        cli.main(["channel", "enable"])
    get_settings.cache_clear()


def test_split_text_counts_utf16_units() -> None:
    text = ("✅ ok 😀 " * 400).strip()
    chunks = split_text(text, 100)
    assert all(text_units(c) <= 100 for c in chunks)
    assert "".join(chunks).replace(" ", "") == text.replace(" ", "")
    assert split_text("😀" * 3, 2) == ["😀", "😀", "😀"]
    assert ascii_int("²") is None
    assert ascii_int("1" * 40) is None
    assert ascii_int("1700000000") == 1700000000


def test_unknown_channel_ids_do_not_fill_audit(
    state: AppState, client: TestClient, telegram: str
) -> None:
    before = audit_count(state)
    for i in range(30):
        response = client.post(f"/webhooks/ch/rand{i}/x", content=b"{}", headers={"Origin": ""})
        assert response.status_code == 401
    assert audit_count(state) == before


def test_malformed_timestamp_gets_uniform_401(state: AppState, client: TestClient) -> None:
    set_secrets(
        state,
        "zalo_oa",
        app_id="1",
        oa_secret_key="k",
        app_secret="a",
        access_token="t",
        refresh_token="r",
    )
    state.channels.set_enabled("zalo_oa", True, actor="t")
    path = state.channels.get("zalo_oa").webhook_path
    response = client.post(
        path,
        content=rb'{"app_id": "1", "timestamp": "\u00b2"}',
        headers={"X-ZEvent-Signature": "mac=x", "Origin": ""},
    )
    assert response.status_code == 401


def test_channel_tool_mode_never_above_global(state: AppState) -> None:
    channels = state.channels
    channels._settings = channels._settings.model_copy(
        update={"channel_tool_mode": "safe", "tools_default_mode": "readonly"}
    )
    assert channels._tool_mode() is Mode.READONLY
    channels._settings = channels._settings.model_copy(update={"tools_default_mode": "off"})
    assert channels._tool_mode() is Mode.OFF


def test_queue_per_channel_is_bounded(state: AppState) -> None:
    assert all(state.channels.reserve("telegram") for _ in range(MAX_PENDING))
    assert not state.channels.reserve("telegram")
