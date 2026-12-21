# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""EVE-105: write-only secrets API (round 6, D1), channel token check, Zalo personal risk (D3)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.channels.base import ChannelError
from eve.channels.service import ChannelService
from eve.core import secrets_registry
from eve.state import AppState
from tests.conftest import PASSWORD, login

TOKEN = "123456789:AAH-telegram-token-abcd"  # fake


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def code(secret: str, step: int = 1) -> str:
    """The owner's password: these actions take the password or PIN since M12 (owner 03/12)."""
    return PASSWORD


def err(response: Any) -> str:
    return str(response.json()["error"]["code"])


def rows(api: TestClient, **params: str) -> dict[str, dict[str, Any]]:
    return {r["name"]: r for r in api.get("/api/secrets", params=params).json()}


def test_registry_rules() -> None:
    with pytest.raises(ValueError, match="already registered"):
        secrets_registry.register("channel.telegram.bot_token", "x", "channel_telegram")
    with pytest.raises(ValueError, match="invalid secret name"):
        secrets_registry.register("Bad Name", "x", "g")
    with pytest.raises(ValueError, match="invalid secret group"):
        secrets_registry.register("ok.name.unused", "x", "Bad-Group")
    assert secrets_registry.hint("a" * 15) is None
    assert secrets_registry.hint("a" * 12 + "wxyz") == "wxyz"


def test_list_shows_registered_names_only_and_no_values(api: TestClient, state: AppState) -> None:
    state.secrets.set("channel.telegram.webhook_secret", "generated-by-eve-xyz")
    state.secrets.set("internal.key", "do-not-list-me")
    state.secrets.set("channel.zalo_oa.oa_secret_key", "short")
    listing = rows(api)
    assert "channel.telegram.webhook_secret" not in listing
    assert "internal.key" not in listing
    assert listing["channel.telegram.bot_token"] == {
        "name": "channel.telegram.bot_token",
        "label": "Bot token",
        "group": "channel_telegram",
        "set": False,
        "hint": None,
        "updated_at": None,
    }
    short = listing["channel.zalo_oa.oa_secret_key"]
    assert short["set"] is True
    assert short["hint"] is None
    assert "short" not in api.get("/api/secrets").text
    assert set(rows(api, group="channel_zalo_oa")) == {
        f"channel.zalo_oa.{k}"
        for k in ("app_id", "app_secret", "oa_secret_key", "access_token", "refresh_token")
    }


def test_set_needs_a_code_and_never_returns_the_value(
    api: TestClient, state: AppState, owner_secret: str
) -> None:
    url = "/api/secrets/channel.telegram.bot_token"
    missing = api.put(url, json={"value": TOKEN})
    assert (missing.status_code, err(missing)) == (400, "secret_required")
    wrong = api.put(url, json={"value": TOKEN, "code": "000000"})
    assert (wrong.status_code, err(wrong)) == (400, "wrong_secret")
    # The missing code did not count; the wrong one did, but one miss does not lock.
    assert api.get("/api/auth/session").status_code == 200
    ok = api.put(url, json={"value": f"  {TOKEN}\n", "code": code(owner_secret)})
    assert ok.status_code == 200, ok.text
    assert ok.json()["set"] is True
    assert ok.json()["hint"] == "abcd"
    assert TOKEN not in ok.text
    assert state.secrets.get("channel.telegram.bot_token") == TOKEN
    events = [(e.action, e.target) for e in state.audit.recent(10)]
    assert ("secret.set", "channel.telegram.bot_token") in events
    assert all(TOKEN not in str(e.details) for e in state.audit.recent(10))


def test_a_bot_token_without_its_bot_id_has_its_own_error(
    api: TestClient, state: AppState, owner_secret: str
) -> None:
    """v0.1.24: the web shows the format help for this code, not "ASCII only"."""
    url = "/api/secrets/channel.telegram.bot_token"
    lost = api.put(url, json={"value": "AAAAexampletokenwithoutbotidprefix00", "code": code("")})
    assert (lost.status_code, err(lost)) == (400, "secret_format")
    assert "dấu hai chấm" in lost.text
    spaced = api.put(url, json={"value": "a b", "code": code("")})
    assert err(spaced) == "invalid_secret"


def test_set_takes_the_password_or_the_pin(api: TestClient, state: AppState) -> None:
    """M12 (owner 03/12): the password or the PIN confirms, not a TOTP code."""
    from eve.auth import passwords
    from eve.auth.models import User

    url = "/api/secrets/channel.zalo_bot.bot_token"
    assert api.put(url, json={"value": "zalo-bot-token-0001", "code": PASSWORD}).status_code == 200
    # The same password works again: unlike a TOTP code it is not used up.
    assert api.put(url, json={"value": "zalo-bot-token-0002", "code": PASSWORD}).status_code == 200
    no_pin = api.put(url, json={"value": "zalo-bot-token-0003", "code": "482916"})
    assert (no_pin.status_code, err(no_pin)) == (400, "wrong_secret")
    with state.core.db.session() as session:
        session.query(User).one().pin_hash = passwords.hash_password("482916")
    assert api.put(url, json={"value": "zalo-bot-token-0003", "code": "482916"}).status_code == 200
    assert state.secrets.get("channel.zalo_bot.bot_token") == "zalo-bot-token-0003"


@pytest.mark.parametrize(
    ("value", "status"),
    [
        ("", 400),
        ("   ", 400),
        ("a\nb", 400),
        ("a\rb", 400),
        ("a\x00b", 400),
        ("a b", 400),
        ("x/../../y z", 400),
        ("tokén", 400),
        ("a\u2028b", 400),
        ("a\x85b", 400),
        ("x" * 4097, 422),
    ],
)
def test_bad_values_are_refused_before_the_code(
    api: TestClient, state: AppState, owner_secret: str, value: str, status: int
) -> None:
    response = api.put(
        "/api/secrets/channel.telegram.bot_token", json={"value": value, "code": "000000"}
    )
    assert response.status_code == status
    # No code was spent or counted on a bad value.
    assert api.get("/api/auth/session").status_code == 200
    assert "channel.telegram.bot_token" not in state.secrets.names()


@pytest.mark.parametrize(
    "name", ["channel.telegram.webhook_secret", "internal.key", "../etc", "models.unknown.key"]
)
def test_unregistered_names_cannot_be_written(
    api: TestClient, state: AppState, owner_secret: str, name: str
) -> None:
    state.secrets.set("internal.key", "keep-me")
    put = api.put(f"/api/secrets/{name}", json={"value": "attacker", "code": code(owner_secret)})
    assert put.status_code == 404
    gone = api.request("DELETE", f"/api/secrets/{name}", json={"code": code(owner_secret, 2)})
    assert gone.status_code == 404
    assert state.secrets.get("internal.key") == "keep-me"


def test_new_bot_token_forgets_the_old_webhook_secret(
    api: TestClient, state: AppState, owner_secret: str
) -> None:
    state.secrets.set("channel.telegram.bot_token", TOKEN)
    state.secrets.set("channel.telegram.webhook_secret", "old-bot-webhook-secret")
    assert state.channels.get("telegram").webhook_set is True
    response = api.put(
        "/api/secrets/channel.telegram.bot_token",
        json={"value": "987654321:new-bot-token-zzzz-0001", "code": code(owner_secret)},
    )
    assert response.status_code == 200
    assert "channel.telegram.webhook_secret" not in state.secrets.names()
    assert state.channels.get("telegram").webhook_set is False


def test_delete_needs_a_code(api: TestClient, state: AppState, owner_secret: str) -> None:
    state.secrets.set("channel.telegram.bot_token", TOKEN)
    state.secrets.set("channel.telegram.webhook_secret", "old-bot-webhook-secret")
    url = "/api/secrets/channel.telegram.bot_token"
    missing = api.request("DELETE", url, json={})
    assert (missing.status_code, err(missing)) == (400, "secret_required")
    ok = api.request("DELETE", url, json={"code": code(owner_secret)})
    assert ok.status_code == 200
    assert ok.json()["set"] is False
    assert not {"channel.telegram.bot_token", "channel.telegram.webhook_secret"} & set(
        state.secrets.names()
    )
    view = api.get("/api/channels/telegram").json()
    assert view["missing_secrets"] == ["channel.telegram.bot_token"]


def test_requires_session_and_csrf(client: TestClient, owner_secret: str) -> None:
    assert client.get("/api/secrets").status_code == 401
    login(client, owner_secret)  # signed in, but no CSRF header
    response = client.put("/api/secrets/channel.telegram.bot_token", json={"value": TOKEN})
    assert response.status_code == 403


def test_channel_view_lists_its_secrets(api: TestClient) -> None:
    views = {v["id"]: v for v in api.get("/api/channels").json()}
    assert views["telegram"]["secrets"] == ["channel.telegram.bot_token"]
    assert views["telegram"]["can_check"] is True
    assert views["telegram"]["webhook_set"] is False
    assert views["zalo_oa"]["can_check"] is False
    assert views["zalo_oa"]["webhook_set"] is None
    assert views["zalo_personal"]["needs_risk_ack"] is True
    assert views["telegram"]["needs_risk_ack"] is False


def test_check_asks_the_platform_for_the_bot(api: TestClient, state: AppState) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if "bad" in request.url.path:
            return httpx.Response(401, json={"ok": False, "description": TOKEN})
        return httpx.Response(200, json={"ok": True, "result": {"username": "eve_one_bot"}})

    transport = httpx.MockTransport(handler)
    for adapter in state.channels.adapters.values():
        adapter._transport = transport
    missing = api.post("/api/channels/telegram/check")
    assert missing.status_code == 400
    assert "bot_token" in missing.text
    state.secrets.set("channel.telegram.bot_token", TOKEN)
    ok = api.post("/api/channels/telegram/check")
    assert ok.json() == {"channel": "telegram", "account": "@eve_one_bot"}
    assert seen == [f"/bot{TOKEN}/getMe"]
    state.secrets.set("channel.telegram.bot_token", "bad-token")
    refused = api.post("/api/channels/telegram/check")
    assert refused.status_code >= 400
    assert "bad-token" not in refused.text
    assert TOKEN not in refused.text
    assert api.post("/api/channels/zalo_oa/check").status_code == 400


@pytest.fixture
def zalo_on(state: AppState) -> AppState:
    """Sidecar deployed (EVE_ZALO_PERSONAL_ENABLED) but no risk accepted in the config."""
    settings = state.settings.model_copy(update={"zalo_personal_enabled": True})
    state.channels = ChannelService(state.db, state.secrets, state.audit, state.chat, settings)
    state.secrets.set("channel.zalo_personal.sidecar_secret", "s" * 64)
    return state


def test_zalo_personal_needs_the_risk_tick(api: TestClient, zalo_on: AppState) -> None:
    url = "/api/channels/zalo_personal/enabled"
    refused = api.put(url, json={"enabled": True})
    assert (refused.status_code, err(refused)) == (400, "risk_not_accepted")
    assert zalo_on.channels.get("zalo_personal").enabled is False
    ok = api.put(url, json={"enabled": True, "accept_risk": True})
    assert ok.status_code == 200
    assert ok.json()["enabled"] is True
    event = next(e for e in zalo_on.audit.recent(10) if e.action == "channel.enable")
    assert event.details == {"accept_risk": "request"}
    # Switching off never needs the tick.
    assert api.put(url, json={"enabled": False}).json()["enabled"] is False


def test_config_can_accept_the_risk_once(state: AppState) -> None:
    settings = state.settings.model_copy(
        update={"zalo_personal_enabled": True, "zalo_personal_accept_risk": True}
    )
    service = ChannelService(state.db, state.secrets, state.audit, state.chat, settings)
    state.secrets.set("channel.zalo_personal.sidecar_secret", "s" * 64)
    assert service.get("zalo_personal").needs_risk_ack is False
    assert service.set_enabled("zalo_personal", True, actor="t").enabled is True
    event = next(e for e in state.audit.recent(5) if e.action == "channel.enable")
    assert event.details == {"accept_risk": "config"}


def test_pairing_needs_only_the_session(api: TestClient, state: AppState) -> None:
    """Owner decision 26/11: no TOTP for a pairing code; session + CSRF still guard it."""
    assert api.post("/api/channels/nope/pairing").status_code == 404
    state.channels.adapter("telegram")._transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"ok": True, "result": {"username": "b"}})
    )
    state.secrets.set("channel.telegram.bot_token", TOKEN)  # v0.1.24: the bot must answer
    ok = api.post("/api/channels/telegram/pairing")
    assert ok.status_code == 201
    assert len(ok.json()["code"]) == 8
    assert state.channels.get("telegram").pairing_active is True
    assert any(e.action == "channel.pair_start" for e in state.audit.recent(5))


def test_check_is_rate_limited(api: TestClient, state: AppState) -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"ok": True, "result": {"username": "b"}})
    )
    state.channels.adapter("telegram")._transport = transport
    state.secrets.set("channel.telegram.bot_token", TOKEN)
    answers = [api.post("/api/channels/telegram/check").status_code for _ in range(7)]
    assert answers == [200] * 6 + [429]


def test_webhook_secret_is_not_stored_if_the_token_changed_meanwhile(state: AppState) -> None:
    adapter = state.channels.adapter("telegram")
    state.secrets.set("channel.telegram.bot_token", TOKEN)

    def handler(_: httpx.Request) -> httpx.Response:
        state.secrets.set("channel.telegram.bot_token", "987:other-bot-token")
        return httpx.Response(200, json={"ok": True})

    adapter._transport = httpx.MockTransport(handler)
    with pytest.raises(ChannelError, match="token changed"):
        asyncio.run(adapter.register_webhook("https://eve.example.com/webhooks/ch/telegram/x"))
    assert "channel.telegram.webhook_secret" not in state.secrets.names()


def test_batch_sets_several_with_one_code(
    api: TestClient, state: AppState, owner_secret: str
) -> None:
    names = ("channel.zalo_oa.access_token", "channel.zalo_oa.app_secret")
    missing = api.put("/api/secrets", json={"values": dict.fromkeys(names, "v-1234567890abcdef")})
    assert err(missing) == "secret_required"
    done = api.put(
        "/api/secrets",
        json={"values": dict.fromkeys(names, "v-1234567890abcdef"), "code": code(owner_secret)},
    )
    assert done.status_code == 200, done.text
    assert [(r["name"], r["set"], r["hint"]) for r in done.json()] == [
        (n, True, "cdef") for n in names
    ]
    assert "v-1234567890abcdef" not in done.text
    assert all(state.secrets.get(n) == "v-1234567890abcdef" for n in names)


def test_batch_with_one_bad_entry_writes_nothing(
    api: TestClient, state: AppState, owner_secret: str
) -> None:
    for values in (
        {"channel.zalo_oa.access_token": "good-value", "internal.key": "x"},
        {"channel.zalo_oa.access_token": "good-value", "channel.zalo_oa.app_secret": "a b"},
    ):
        bad = api.put("/api/secrets", json={"values": values, "code": code(owner_secret)})
        assert bad.status_code in {400, 404}
        assert "channel.zalo_oa.access_token" not in state.secrets.names()
    assert api.put("/api/secrets", json={"values": {}}).status_code == 422


def test_batch_new_bot_token_forgets_the_old_webhook_secret(
    api: TestClient, state: AppState, owner_secret: str
) -> None:
    state.secrets.set("channel.telegram.webhook_secret", "old-hook-secret-123")
    done = api.put(
        "/api/secrets",
        json={"values": {"channel.telegram.bot_token": TOKEN}, "code": code(owner_secret)},
    )
    assert done.status_code == 200, done.text
    assert "channel.telegram.webhook_secret" not in state.secrets.names()


def test_send_test_goes_to_the_paired_owner_only(api: TestClient, state: AppState) -> None:
    from eve.channels.models import ChannelState

    sent: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = request.read().decode()
        sent.append((request.url.path, payload))
        return httpx.Response(200, json={"ok": True, "result": {}})

    for adapter in state.channels.adapters.values():
        adapter._transport = httpx.MockTransport(handler)
    url = "/api/channels/telegram/test"
    state.secrets.set("channel.telegram.bot_token", TOKEN)
    off = api.post(url)
    assert off.status_code == 400
    assert "switch the channel on" in off.text
    assert api.put("/api/channels/telegram/enabled", json={"enabled": True}).status_code == 200
    unpaired = api.post(url)
    assert unpaired.status_code == 400
    assert "pair your account" in unpaired.text
    with state.db.session() as session:
        session.get(ChannelState, "telegram").owner_ref = "424242"  # type: ignore[union-attr]
    assert api.post(url).status_code == 204
    assert len(sent) == 1
    assert sent[0][0] == f"/bot{TOKEN}/sendMessage"
    assert "424242" in sent[0][1]
    assert api.post("/api/channels/nope/test").status_code == 404


def test_batch_is_one_transaction(
    api: TestClient, state: AppState, owner_secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review F1: a storage error half way leaves the old values and the webhook secret."""
    state.secrets.set("channel.telegram.bot_token", "old-token-1234567890")
    state.secrets.set("channel.telegram.webhook_secret", "old-hook-secret-123")
    real = state.secrets._vault.encrypt
    seen: list[str] = []

    def failing(value: str) -> str:
        seen.append(value)
        if len(seen) == 2:
            raise RuntimeError("vault down")
        return real(value)

    monkeypatch.setattr(state.secrets._vault, "encrypt", failing)
    values = {
        "channel.telegram.bot_token": "123456789:new-token-1234567890",
        "channel.zalo_bot.bot_token": "z",
    }
    with pytest.raises(RuntimeError):
        api.put("/api/secrets", json={"values": values, "code": code(owner_secret)})
    monkeypatch.undo()
    assert state.secrets.get("channel.telegram.bot_token") == "old-token-1234567890"
    assert state.secrets.get("channel.telegram.webhook_secret") == "old-hook-secret-123"


def test_batch_wrong_code_too_many_and_no_csrf(
    client: TestClient, api: TestClient, state: AppState, owner_secret: str
) -> None:
    one = {"channel.telegram.bot_token": TOKEN}
    wrong = api.put("/api/secrets", json={"values": one, "code": "000000"})
    assert err(wrong) == "wrong_secret"
    good = code(owner_secret)
    assert api.put("/api/secrets", json={"values": one, "code": good}).status_code == 200
    nine = {f"channel.x{i}.token": "v" for i in range(9)}
    assert api.put("/api/secrets", json={"values": nine}).status_code == 422
    del client.headers["X-CSRF-Token"]
    assert client.put("/api/secrets", json={"values": one}).status_code == 403
    assert client.post("/api/channels/telegram/test").status_code == 403
