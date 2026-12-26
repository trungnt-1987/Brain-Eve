# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Several Brains (EVE-092, ADR 0012): the API, the URL routing, isolation and channel rules."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from eve.auth import totp
from eve.brains.manager import BrainManager
from eve.brains.models import BrainRecord
from eve.channels.base import ChannelError
from eve.core.errors import ConfigurationError
from eve.jobs.webhooks import sign_eve
from eve.mcp.external import _PendingAuth
from eve.security.vault import VaultError
from eve.state import AppState
from tests.conftest import login

TOKEN_A = "111111:AAH-telegram-token-brain-a"  # fake
TOKEN_B = "222222:AAH-telegram-token-brain-b"  # fake


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def code(secret: str, step: int = 1) -> str:
    # The login used the current step; each confirm needs a later one.
    return totp.current_code(secret, time.time() + 30 * step)


def err(response: Any) -> str:  # httpx or httpx2, as the TestClient gives it
    return str(response.json()["error"]["code"])


def new_brain(api: TestClient, label: str) -> str:
    response = api.post("/api/brains", json={"label": label})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def brain(state: AppState, brain_id: str) -> AppState:
    return state.core.brains.get(brain_id)


def ok_transport() -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: httpx.Response(200, json={"ok": True, "result": True}))


# ------------------------------------------------------------------------------- the API
def test_manage_brains(api: TestClient, state: AppState) -> None:
    first = api.get("/api/brains").json()
    assert first["max_brains"] == 10
    [main] = first["brains"]
    assert (main["label"], main["is_default"], main["paused"]) == ("Bộ não chính", True, False)
    assert main["id"] == state.brain_id

    work = api.post("/api/brains", json={"label": "  Công   việc "})
    assert work.status_code == 201
    assert (work.json()["label"], work.json()["is_default"]) == ("Công việc", False)
    work_id = work.json()["id"]
    assert err(api.post("/api/brains", json={"label": "CÔNG VIỆC"})) == "conflict"
    assert err(api.post("/api/brains", json={"label": "a\u0007b"})) == "invalid_brain"
    assert api.post("/api/brains", json={"label": ""}).status_code == 422

    renamed = api.patch(f"/api/brains/{work_id}", json={"label": "Công ty"})
    assert renamed.json()["label"] == "Công ty"
    order = api.put("/api/brains/order", json={"ids": [work_id, main["id"]]})
    assert [b["id"] for b in order.json()["brains"]] == [work_id, main["id"]]
    assert err(api.put("/api/brains/order", json={"ids": [work_id]})) == "invalid_brain"

    made = api.post(f"/api/brains/{work_id}/default")
    assert made.json()["is_default"] is True
    flags = {b["id"]: b["is_default"] for b in api.get("/api/brains").json()["brains"]}
    assert flags == {work_id: True, main["id"]: False}
    # Paths without a Brain id now reach the new default.
    api.post(f"/api/b/{work_id}/chat/conversations", json={"title": "ở Công ty"})
    assert [c["title"] for c in api.get("/api/chat/conversations").json()] == ["ở Công ty"]

    paused = api.patch(f"/api/brains/{work_id}", json={"paused": True})
    assert paused.json()["paused"] is True
    assert api.patch(f"/api/brains/{work_id}", json={"paused": False}).json()["paused"] is False

    assert err(api.patch("/api/brains/zzzzzzzz", json={"label": "x"})) == "brain_not_found"
    assert api.patch("/api/brains/NOT-AN-ID", json={"label": "x"}).status_code == 422
    events = [(e.action, e.brain_id, e.target) for e in state.core.audit.recent(50)]
    assert ("brain.create", work_id, work_id) in events
    assert ("brain.rename", work_id, work_id) in events
    assert ("brain.pause", work_id, work_id) in events
    assert all("Công" not in str(e.details or "") for e in state.core.audit.recent(50))


def test_changes_need_a_session_and_csrf(client: TestClient, owner_secret: str) -> None:
    assert client.get("/api/brains").status_code == 401
    login(client, owner_secret)
    assert client.post("/api/brains", json={"label": "x"}).status_code == 403


def test_limit_of_brains(api: TestClient, state: AppState) -> None:
    state.core.registry.max_brains = 2
    new_brain(api, "Hai")
    assert err(api.post("/api/brains", json={"label": "Ba"})) == "brain_limit"


def test_full_disk_refuses_a_new_brain(api: TestClient, state: AppState) -> None:
    state.settings.brain_min_free_mb = 1 << 40  # a petabyte free: never
    assert api.post("/api/brains", json={"label": "Hai"}).status_code == 507


# ------------------------------------------------------------------------------- routing
def test_unknown_or_core_paths_with_an_id_are_404(api: TestClient, state: AppState) -> None:
    for path in (
        "/api/b/zzzzzzzz/chat/conversations",  # no such Brain
        "/api/b/ABC/chat/conversations",  # not an id
        f"/api/b/{state.brain_id}/auth/me",  # server-wide group: one URL only
        f"/api/b/{state.brain_id}/brains",
    ):
        response = api.get(path)
        assert response.status_code == 404, path
        assert err(response) == "brain_not_found"
    with pytest.raises(WebSocketDisconnect), api.websocket_connect("/ws/b/zzzzzzzz/chat"):
        pass


def test_a_stranger_cannot_tell_which_brains_exist(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """SEC1-02 (v0.1.34): the same 401 for every id, with no cookie or with a made-up one."""
    paths = [
        f"/api/b/{brain_id}/{tail}"
        for brain_id in (state.brain_id, "zzzzzzzz", "ABC")
        for tail in ("chat/conversations", "auth/me", "no-such-page")
    ]
    for cookie in (None, "made-up"):
        client.cookies.clear()
        if cookie:
            client.cookies.set("eve_session", cookie)
        answers = {(r.status_code, r.content) for r in map(client.get, paths)}
        answers |= {(r.status_code, r.content) for r in map(client.post, paths)}
        assert len(answers) == 1, answers
        [(status, _)] = answers
        assert status == 401
        assert err(client.get(paths[0])) == "unauthenticated"
    # Webhooks carry their own secret, never a session: they go to their Brain as before.
    hook = client.post(f"/webhooks/b/{state.brain_id}/in/none", json={})
    assert err(hook) != "brain_not_found"
    assert err(client.post("/webhooks/b/zzzzzzzz/in/none", json={})) == "brain_not_found"

    client.cookies.clear()
    login(client, owner_secret)
    assert client.get(paths[0]).status_code == 200
    assert err(client.get("/api/b/zzzzzzzz/chat/conversations")) == "brain_not_found"


def test_each_brain_keeps_its_own_data(api: TestClient, state: AppState) -> None:
    other = new_brain(api, "Công việc")
    b = brain(state, other)
    api.post("/api/chat/conversations", json={"title": "A chat"})
    api.post(f"/api/b/{other}/chat/conversations", json={"title": "B chat"})

    def titles(path: str) -> list[str]:
        return [c["title"] for c in api.get(path).json()]

    assert titles("/api/chat/conversations") == ["A chat"]
    assert titles(f"/api/b/{state.brain_id}/chat/conversations") == ["A chat"]
    assert titles(f"/api/b/{other}/chat/conversations") == ["B chat"]

    note = api.put(f"/api/b/{other}/brain/notes/ke-hoach.md", json={"body": "chỉ ở B"})
    assert note.status_code == 200, note.text
    assert api.get("/api/brain/notes/ke-hoach.md").status_code == 404
    assert api.get(f"/api/b/{other}/brain/notes/ke-hoach.md").json()["body"].strip() == "chỉ ở B"
    assert (b.paths.vault_dir / "ke-hoach.md").exists()
    assert not (state.paths.vault_dir / "ke-hoach.md").exists()

    # Brain secrets stay in their Brain; server-wide ones (provider.) are shared.
    b.secrets.set("channel.telegram.bot_token", TOKEN_B)
    assert "channel.telegram.bot_token" not in state.secrets.names()
    b.secrets.set("models.anthropic.api_key", "sk-shared")
    assert state.secrets.get("models.anthropic.api_key") == "sk-shared"
    assert state.core.secrets.get("models.anthropic.api_key") == "sk-shared"
    # Each Brain has its own key: A cannot read what B encrypted.
    assert b.paths.key_file != state.paths.key_file
    with pytest.raises(VaultError):
        state.vault.decrypt(b.vault.encrypt("x"))
    with pytest.raises(VaultError):
        state.core.vault.decrypt(b.vault.encrypt("x"))

    # The audit trail is one, tagged; a Brain's view never shows another Brain's events.
    a_view = {e.brain_id for e in state.audit.recent(100)}
    b_view = {e.brain_id for e in b.audit.recent(100)}
    assert other not in a_view
    assert state.brain_id not in b_view


def test_a_brain_without_its_key_is_not_opened(api: TestClient, state: AppState) -> None:
    other = new_brain(api, "Hai")
    paths = brain(state, other).paths
    paths.key_file.unlink()
    manager = BrainManager(state.core, AppState.build)
    with pytest.raises(ConfigurationError, match="restore it from the key backup"):
        manager.prepare(paths)
    assert not paths.key_file.exists()  # never replaced by a fresh, wrong key


def test_paused_brain_runs_no_background_work(api: TestClient, state: AppState) -> None:
    other = new_brain(api, "Hai")
    b = brain(state, other)
    assert b._tasks  # started with the app
    api.patch(f"/api/brains/{other}", json={"paused": True})
    assert not b._tasks
    api.patch(f"/api/brains/{other}", json={"paused": False})
    assert b._tasks


# ------------------------------------------------------------------------------- channels
def _telegram(state: AppState, token: str) -> None:
    state.channels.adapters["telegram"]._transport = ok_transport()
    state.secrets.set("channel.telegram.bot_token", token)
    state.secrets.set("channel.telegram.webhook_secret", "s3cret-value")


TG_HEADERS = {"X-Telegram-Bot-Api-Secret-Token": "s3cret-value", "Content-Type": "application/json"}


def _update(update_id: int) -> bytes:
    message = {
        "message_id": update_id,
        "from": {"id": 7, "is_bot": False, "first_name": "T"},
        "chat": {"id": 7, "type": "private"},
        "text": "/help",
    }
    return json.dumps({"update_id": update_id, "message": message}).encode()


def test_one_bot_serves_one_brain(api: TestClient, state: AppState, owner_secret: str) -> None:
    other = new_brain(api, "Hai")
    b = brain(state, other)
    _telegram(state, TOKEN_A)
    state.channels.set_enabled("telegram", True, actor="test")
    _telegram(b, TOKEN_A)
    with pytest.raises(ChannelError, match='Bộ não "Bộ não chính" đang dùng bot Telegram này'):
        b.channels.set_enabled("telegram", True, actor="test")
    b.secrets.set("channel.telegram.bot_token", TOKEN_B)
    assert b.channels.set_enabled("telegram", True, actor="test").enabled
    # Changing B's token to A's while both are on is refused too, before it is stored.
    put = api.put(
        f"/api/b/{other}/secrets/channel.telegram.bot_token",
        json={"value": TOKEN_A, "code": code(owner_secret)},
    )
    assert put.status_code == 400
    assert TOKEN_A not in put.text
    assert b.secrets.get("channel.telegram.bot_token") == TOKEN_B
    batch = api.put(
        f"/api/b/{other}/secrets",
        json={"values": {"channel.telegram.bot_token": TOKEN_A}, "code": code(owner_secret, 2)},
    )
    assert batch.status_code == 400
    # Once A switches off, B may take the bot.
    state.channels.set_enabled("telegram", False, actor="test")
    b.channels.check_secret("channel.telegram.bot_token", TOKEN_A)


def test_owner_channel_and_customer_chatbot_never_share_a_bot(
    api: TestClient, state: AppState
) -> None:
    """v0.1.1: one Telegram bot is either the owner's channel or a customer Chatbot."""
    from eve.core.errors import ConflictError

    other = new_brain(api, "Hai")
    b = brain(state, other)
    b.chatbots.store.add_account(
        "telegram", "Shop", external_id="shop_bot", external_uid="111111", actor="test"
    )
    # The owner's channel in another Brain may not take the customer bot, on or off.
    with pytest.raises(ChannelError, match='"Shop" ở "Hai"') as caught:
        state.channels.check_secret("channel.telegram.bot_token", TOKEN_A)
    assert TOKEN_A not in str(caught.value)
    _telegram(state, TOKEN_A)  # stored behind the check, as an old install may have it
    with pytest.raises(ChannelError, match="đang dùng cho Chatbot"):
        state.channels.set_enabled("telegram", True, actor="test")
    state.channels.check_secret("channel.telegram.bot_token", TOKEN_B)
    # And a customer bot may not take the owner's bot of another Brain.
    with pytest.raises(ConflictError, match='"Bộ não chính"'):
        asyncio.run(b.chatbots.add_telegram(TOKEN_A, "", actor="test"))


def test_zalo_personal_in_one_brain_only(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = new_brain(api, "Hai")
    b = brain(state, other)
    for s in (state, b):
        adapter = s.channels.adapters["zalo_personal"]
        monkeypatch.setattr(adapter, "available", True)
        s.secrets.set("channel.zalo_personal.sidecar_secret", "sidecar-secret-value-0001")
    state.channels.set_enabled("zalo_personal", True, actor="test", accept_risk=True)
    with pytest.raises(ChannelError, match='đang bật ở Bộ não "Bộ não chính"'):
        b.channels.set_enabled("zalo_personal", True, actor="test", accept_risk=True)


def test_webhooks_reach_the_brain_in_their_url(api: TestClient, state: AppState) -> None:
    other = new_brain(api, "Hai")
    b = brain(state, other)
    _telegram(b, TOKEN_B)
    view = b.channels.set_enabled("telegram", True, actor="test")
    assert view.webhook_path.startswith(f"/webhooks/b/{other}/ch/telegram/")
    assert state.channels.get("telegram").webhook_path.startswith("/webhooks/b/")
    update, headers = _update(1), TG_HEADERS
    token = view.webhook_path.rsplit("/", 1)[1]
    # B's token on the URL without an id reaches the default Brain, which does not know it.
    wrong = api.post(f"/webhooks/ch/telegram/{token}", content=update, headers=headers)
    assert wrong.status_code == 401
    assert api.post(view.webhook_path, content=update, headers=headers).status_code == 200
    assert b.channels.get("telegram").received_count == 1
    hooks = b.jobs.webhooks.create("ci", actor="test")
    assert hooks.endpoint.path == f"/webhooks/b/{other}/in/{hooks.endpoint.id}"


def test_old_webhook_urls_stay_with_the_split_brain(api: TestClient, state: AppState) -> None:
    # The Brain made by the split of eve.db keeps the URLs registered before it, even after
    # another Brain becomes the default (ADR 0012 section 4).
    with state.core.db.session() as session:
        session.get(BrainRecord, state.brain_id).legacy_webhooks = True  # type: ignore[union-attr]
    other = new_brain(api, "Hai")
    api.post(f"/api/brains/{other}/default")
    assert state.core.brains.default().brain_id == other
    _telegram(state, TOKEN_A)
    view = state.channels.set_enabled("telegram", True, actor="test")
    old_path = view.webhook_path.replace(f"/b/{state.brain_id}", "")
    assert old_path.startswith("/webhooks/ch/telegram/")
    response = api.post(old_path, content=_update(1), headers=TG_HEADERS)
    assert response.status_code == 200
    assert state.channels.get("telegram").received_count == 1


def test_a_paused_brain_asks_webhooks_to_wait(api: TestClient, state: AppState) -> None:
    # ADR 0012 section 3: genuine deliveries get 503 and are taken when the Brain runs again;
    # a wrong token or signature still gets the usual 401, so 503 tells nothing to strangers.
    other = new_brain(api, "Hai")
    b = brain(state, other)
    _telegram(b, TOKEN_B)
    path = b.channels.set_enabled("telegram", True, actor="test").webhook_path
    hooks = b.jobs.webhooks.create("ci", actor="test")
    body = b'{"alert": "disk"}'

    def signed() -> dict[str, str]:
        stamp = int(time.time())
        return {
            "X-Eve-Timestamp": str(stamp),
            "X-Eve-Signature": sign_eve(hooks.secret, stamp, body),
        }

    api.patch(f"/api/brains/{other}", json={"paused": True})
    held = api.post(path, content=_update(5), headers=TG_HEADERS)
    assert held.status_code == 503
    assert held.headers["Retry-After"] == "300"
    assert err(held) == "brain_paused"
    assert api.post(path + "x", content=_update(5), headers=TG_HEADERS).status_code == 401
    assert api.post(hooks.endpoint.path, content=body, headers=signed()).status_code == 503
    bad = {**signed(), "X-Eve-Signature": "0" * 64}
    assert api.post(hooks.endpoint.path, content=body, headers=bad).status_code == 401
    assert b.channels.get("telegram").received_count == 0
    # The same delivery is taken after Resume (not dropped as a repeat).
    api.patch(f"/api/brains/{other}", json={"paused": False})
    assert api.post(path, content=_update(5), headers=TG_HEADERS).status_code == 200
    assert b.channels.get("telegram").received_count == 1
    assert api.post(hooks.endpoint.path, content=body, headers=signed()).status_code == 202


def test_mcp_sign_in_returns_to_the_brain_that_started_it(api: TestClient, state: AppState) -> None:
    # EVE_MCP_OAUTH_REDIRECT_URL has no Brain id: the callback finds the Brain by its state.
    other = new_brain(api, "Hai")
    b = brain(state, other)

    async def scenario() -> tuple[int, str, object]:
        future: asyncio.Future[tuple[str, str | None]] = asyncio.get_running_loop().create_future()
        b.tooling.servers._pending["st-b"] = _PendingAuth("gh", future, float("inf"))
        try:
            response = await asyncio.to_thread(
                api.get, "/api/mcp/oauth/callback", params={"code": "c-b", "state": "st-b"}
            )
            return response.status_code, response.text, await asyncio.wait_for(future, 5)
        finally:
            b.tooling.servers._pending.pop("st-b", None)

    status, text, delivered = asyncio.run(scenario())
    assert status == 200, text
    assert "&#x27;gh&#x27; is connected" in text
    assert delivered == ("c-b", None)
    assert not state.tooling.servers.waiting_for("st-b")
    unknown = api.get("/api/mcp/oauth/callback", params={"code": "c", "state": "nope"})
    assert unknown.status_code == 400


def test_brains_are_stopped_on_shutdown(state: AppState) -> None:
    asyncio.run(state.core.brains.shutdown())
    assert all(not s._tasks for s in state.core.brains.all())
