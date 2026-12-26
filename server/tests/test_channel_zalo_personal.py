# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo personal channel: sidecar signatures both ways, session/QR state, safeguards."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve import __main__ as cli
from eve.channels.base import ChannelError, ChannelSendError
from eve.channels.service import PAIRED_TEXT, ChannelService
from eve.channels.zalo_personal import ZaloPersonalAdapter, sign_eve
from eve.core.config import Settings, get_settings
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider

SECRET = "s" * 64
QR = "data:image/png;base64," + "iVBORw0KGgo" * 3


class Sidecar:
    """Fake sidecar control API that checks Eve's signature."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.answer: dict[str, Any] = {"status": "sent"}
        self.status: dict[str, Any] = {"state": "logged_out", "login_running": True}
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        stamp = int(request.headers["x-eve-timestamp"])
        expected = sign_eve(SECRET, stamp, request.content)
        assert request.headers["x-eve-signature"] == expected
        assert request.url.host == "zalo-personal"
        body = json.loads(request.content)
        assert len(body.pop("nonce")) == 16
        assert body.pop("op") == request.url.path  # signed body bound to its endpoint
        self.calls.append((request.url.path, body))
        if request.url.path == "/status":
            return httpx.Response(200, json=self.status)
        return httpx.Response(200, json=self.answer)

    def commands(self) -> list[str]:
        return [path for path, _ in self.calls if path != "/status"]


@pytest.fixture
def enabled(state: AppState) -> tuple[AppState, Sidecar]:
    """Rebuild the channel service with Zalo personal switched on."""
    settings = state.settings.model_copy(
        update={"zalo_personal_enabled": True, "zalo_personal_accept_risk": True}
    )
    sidecar = Sidecar()
    state.channels = ChannelService(
        state.db,
        state.secrets,
        state.audit,
        state.chat,
        settings,
        transport=sidecar.transport,
        accounts=state.core.db,
    )
    state.secrets.set("channel.zalo_personal.sidecar_secret", SECRET)
    return state, sidecar


def event(client: TestClient, path: str, payload: dict[str, Any], **kw: Any) -> int:
    body = json.dumps(payload).encode()
    stamp = kw.get("stamp", int(time.time()))
    headers = {
        "X-Eve-Timestamp": str(stamp),
        "X-Eve-Signature": kw.get("signature", sign_eve(kw.get("secret", SECRET), stamp, body)),
        "Content-Type": "application/json",
    }
    return client.post(path, content=body, headers=headers).status_code


def message(msg_id: str, text: str | None, sender: str = "u1") -> dict[str, Any]:
    return {
        "type": "message",
        "msg_id": msg_id,
        "sender_id": sender,
        "sender_name": "Trung",
        "thread_id": sender,
        "text": text,
    }


def test_on_by_default_and_the_server_flag_still_switches_it_off(state: AppState) -> None:
    # v0.1.0, owner 10/12/2026: no setup, as in ma_nguon-mau; the risk box stays.
    adapter = state.channels.adapter("zalo_personal")
    assert adapter.available
    assert adapter.needs_risk_ack
    off = state.settings.model_copy(update={"zalo_personal_enabled": False})
    assert not ZaloPersonalAdapter(state.secrets, off).available
    with pytest.raises(ValueError, match="zalo_personal_url"):
        Settings(zalo_personal_url="http://user@evil/x")


def test_verify_signature_window_and_replay(enabled: tuple[AppState, Sidecar]) -> None:
    state, _ = enabled
    adapter = state.channels.adapter("zalo_personal")
    body = b'{"type":"status","state":"qr"}'
    now = time.time()
    stamp = int(now)
    good = {"x-eve-timestamp": str(stamp), "x-eve-signature": sign_eve(SECRET, stamp, body)}
    assert adapter.verify(body, good, now)
    assert not adapter.verify(body, good, now), "replay"
    old = stamp - 600
    stale = {"x-eve-timestamp": str(old), "x-eve-signature": sign_eve(SECRET, old, body)}
    assert not adapter.verify(body, stale, now)
    assert not adapter.verify(body, {"x-eve-timestamp": "x", "x-eve-signature": "v1=0"}, now)
    state.secrets.delete("channel.zalo_personal.sidecar_secret")
    assert not adapter.verify(body, good, now)


def test_status_events_and_qr(enabled: tuple[AppState, Sidecar], client: TestClient) -> None:
    state, sidecar = enabled
    path = state.channels.set_enabled("zalo_personal", True, actor="t").webhook_path
    assert asyncio.run(state.channels.session("zalo_personal"))["state"] == "unknown"
    assert event(client, path, {"type": "status", "state": "qr", "qr": QR}) == 200
    session = asyncio.run(state.channels.session("zalo_personal"))
    assert session["state"] == "qr"
    assert session["qr"] == QR
    bad = {"type": "status", "state": "qr", "qr": "javascript:alert(1)", "reason": "<b>"}
    assert event(client, path, bad) == 200
    session = asyncio.run(state.channels.session("zalo_personal"))
    assert session["qr"] is None
    assert session["reason"] is None
    assert event(client, path, {"type": "status", "state": "hacked"}) == 200
    assert asyncio.run(state.channels.session("zalo_personal"))["state"] == "unknown"
    assert event(client, path, {"type": "status", "state": "logged_in"}, secret="x" * 64) == 401
    assert event(client, path, {"type": "other"}) == 200
    assert event(client, path, [1]) == 200  # type: ignore[arg-type]
    asyncio.run(state.channels.login("zalo_personal", actor="t"))
    asyncio.run(state.channels.logout("zalo_personal", actor="t"))
    assert sidecar.commands() == ["/login", "/logout"]


def test_session_refresh_asks_sidecar(enabled: tuple[AppState, Sidecar]) -> None:
    state, sidecar = enabled
    # A login in progress: keep "unknown" so the UI keeps polling for the QR.
    assert asyncio.run(state.channels.session("zalo_personal"))["state"] == "unknown"
    # After an Eve restart the sidecar is still logged in: Eve learns it from /status.
    sidecar.status = {"state": "logged_in", "login_running": False}
    assert asyncio.run(state.channels.session("zalo_personal"))["state"] == "logged_in"
    calls = len(sidecar.calls)
    assert asyncio.run(state.channels.session("zalo_personal"))["state"] == "logged_in"
    assert len(sidecar.calls) == calls, "known state: no extra sidecar call"


def test_login_needs_enabled_channel_and_rejects_echoed_commands(
    enabled: tuple[AppState, Sidecar], client: TestClient
) -> None:
    state, sidecar = enabled
    with pytest.raises(ChannelError, match="turn the channel on"):
        asyncio.run(state.channels.login("zalo_personal", actor="t"))
    assert sidecar.commands() == []
    path = state.channels.set_enabled("zalo_personal", True, actor="t").webhook_path
    # A command body (has "op") replayed to Eve's webhook is never treated as an event.
    echoed = {"type": "status", "state": "logged_in", "op": "/send"}
    assert event(client, path, echoed) == 200
    assert asyncio.run(state.channels.session("zalo_personal"))["state"] == "unknown"
    # Forged non-ASCII digits in the timestamp: uniform 401, never a 500.
    adapter = state.channels.adapter("zalo_personal")
    assert not adapter.verify(b"{}", {"x-eve-timestamp": "\u00b2", "x-eve-signature": "v1=0"}, 0)


def test_owner_round_trip_through_sidecar(
    enabled: tuple[AppState, Sidecar], client: TestClient
) -> None:
    state, sidecar = enabled
    provider = FakeProvider(["Dạ ", "anh"])
    state.chat.registry.override(state.settings.models_default, lambda: provider)
    state.auth.create_owner("trung", "correct horse battery staple")
    path = state.channels.set_enabled("zalo_personal", True, actor="t").webhook_path
    code = state.channels.start_pairing("zalo_personal", actor="t").code
    assert event(client, path, message("m1", f"/pair {code}")) == 200
    assert sidecar.calls[-1] == ("/send", {"thread_id": "u1", "text": PAIRED_TEXT})
    assert event(client, path, message("m2", "chào Eve")) == 200
    assert sidecar.calls[-1] == ("/send", {"thread_id": "u1", "text": "Dạ anh"})
    sent = len(sidecar.calls)
    assert event(client, path, message("m3", "tôi là người lạ", sender="u2")) == 200
    assert len(sidecar.calls) == sent
    sidecar.answer = {"error": "not_allowed"}
    adapter = state.channels.adapter("zalo_personal")
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.send("u1", "x"))


def test_session_api_and_cli(
    enabled: tuple[AppState, Sidecar], client: TestClient, owner_secret: str
) -> None:
    state, sidecar = enabled
    state.channels.set_enabled("zalo_personal", True, actor="t")
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    response = client.post("/api/channels/zalo_personal/login", headers=headers)
    assert response.status_code == 200, response.text
    assert client.get("/api/channels/zalo_personal/session").json()["state"] == "unknown"
    assert client.post("/api/channels/zalo_personal/logout", headers=headers).status_code == 200
    assert client.get("/api/channels/telegram/session").status_code == 400
    assert sidecar.commands() == ["/login", "/logout"]


def test_cli_login_and_enable_warning(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("EVE_ZALO_PERSONAL_ENABLED", "true")
    monkeypatch.setenv("EVE_ZALO_PERSONAL_ACCEPT_RISK", "true")
    get_settings.cache_clear()
    assert cli.main(["keys", "init"]) == 0
    assert cli.main(["db", "upgrade"]) == 0
    monkeypatch.setattr("getpass.getpass", lambda _: SECRET)
    assert cli.main(["secret", "set", "channel.zalo_personal.sidecar_secret"]) == 0
    assert cli.main(["channel", "enable", "zalo_personal"]) == 0
    assert "WARNING" in capsys.readouterr().out
    sidecar = Sidecar()
    original = ZaloPersonalAdapter.client

    def patched(self: ZaloPersonalAdapter, read_timeout: float = 20.0) -> httpx.AsyncClient:
        self._transport = sidecar.transport
        return original(self, read_timeout)

    monkeypatch.setattr(ZaloPersonalAdapter, "client", patched)
    assert cli.main(["channel", "login", "zalo_personal"]) == 0
    assert "scan the QR" in capsys.readouterr().out
    assert cli.main(["channel", "logout", "zalo_personal"]) == 0
    assert sidecar.commands() == ["/login", "/logout"]
    get_settings.cache_clear()


def test_account_avatar_tells_no_picture_from_not_ready() -> None:
    """v0.1.6: a chat Zalo has no picture for gives None; a sidecar that is not logged in yet (or
    not reachable) is an error, so the chat is not written off as picture-less."""
    from eve.channels.zalo_personal import ZaloAccountError

    adapter = object.__new__(ZaloPersonalAdapter)
    answers: list[Any] = []

    async def command(path: str, payload: dict[str, Any], timeout: float = 0) -> dict[str, Any]:
        item = answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[no-any-return]

    adapter._command = command  # type: ignore[method-assign]
    acc = "a" * 12
    answers.append(ZaloAccountError("not_found", 404))
    assert asyncio.run(adapter.account_avatar(acc, "42", "private")) is None
    answers.append(ZaloAccountError("not_logged_in", 409))
    with pytest.raises(ZaloAccountError):
        asyncio.run(adapter.account_avatar(acc, "42", "private"))
    answers.append(ChannelSendError("Zalo cá nhân: cannot reach the sidecar"))
    with pytest.raises(ChannelSendError):
        asyncio.run(adapter.account_avatar(acc, "42", "private"))
    answers.append({"content_type": "image/jpeg", "data": "SlBFRw=="})
    assert asyncio.run(adapter.account_avatar(acc, "42", "private")) == {
        "content_type": "image/jpeg",
        "data": b"JPEG",
    }


def test_account_messages_asks_for_the_oldest_and_hears_of_more() -> None:
    adapter = object.__new__(ZaloPersonalAdapter)
    asked: list[dict[str, Any]] = []
    answers = [{"messages": [], "cursor": 7, "has_more": True}, {"messages": [], "cursor": 9}]

    async def command(path: str, payload: dict[str, Any], timeout: float = 0) -> dict[str, Any]:
        asked.append(payload)
        return answers.pop(0)

    adapter._command = command  # type: ignore[method-assign]
    acc = "a" * 12
    got = asyncio.run(adapter.account_messages(acc, None, 5, 100, oldest_first=True))
    assert (got["cursor"], got["has_more"]) == (7, True)
    # A sidecar from before v0.1.34 does not say whether there is more.
    got = asyncio.run(adapter.account_messages(acc, None, 5, 100))
    assert (got["cursor"], got["has_more"]) == (9, None)
    assert asked == [
        {"id": acc, "limit": 100, "since": 5, "oldest_first": True},
        {"id": acc, "limit": 100, "since": 5},
    ]
