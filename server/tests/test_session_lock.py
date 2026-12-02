# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Server-side session lock, PIN unlock and auto-lock time (M9 PR2)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from eve.auth import service as auth_service
from eve.auth import totp
from eve.core.db import utcnow
from eve.core.errors import AuthenticationError
from eve.state import AppState
from tests.conftest import PASSWORD, login

PIN = "482916"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def time(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(totp, "time", SimpleNamespace(time=fake.time))
    return fake


def _h(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def _set_pin(client: TestClient, csrf: str, secret: str, clock: Clock, pin: str = PIN) -> int:
    clock.now += 30  # a fresh TOTP step; the one used to sign in is spent
    body = {"pin": pin, "totp": totp.current_code(secret)}
    return int(client.put("/api/auth/pin", json=body, headers=_h(csrf)).status_code)


def _lock_off(client: TestClient, csrf: str, secret: str, clock: Clock) -> int:
    """Switch auto-lock off with a fresh TOTP code (M12)."""
    clock.now += 30
    body = {"lock_minutes": 0, "totp": totp.current_code(secret)}
    return int(client.put("/api/auth/preferences", json=body, headers=_h(csrf)).status_code)


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch) -> Callable[[timedelta], None]:
    start = utcnow()

    def move(delta: timedelta) -> None:
        moved: datetime = start + delta
        monkeypatch.setattr(auth_service, "utcnow", lambda: moved)

    return move


@pytest.mark.parametrize(
    "pin",
    ["12345", "1234567", "abcdef", "000000", "123456", "654321", "890123", "121212", "123123"],
)
def test_weak_pins_rejected(pin: str) -> None:
    with pytest.raises(auth_service.WeakPinError):
        auth_service.check_pin(pin)


def test_good_pin_accepted() -> None:
    auth_service.check_pin(PIN)


def test_set_pin_needs_fresh_totp(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    csrf = login(client, owner_secret)
    reused = {"pin": PIN, "totp": totp.current_code(owner_secret)}
    response = client.put("/api/auth/pin", json=reused, headers=_h(csrf))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "wrong_code"
    assert client.put("/api/auth/pin", json={"pin": PIN, "totp": "000000"}).status_code == 403
    weak = client.put("/api/auth/pin", json={"pin": "111111", "totp": "000000"}, headers=_h(csrf))
    assert weak.json()["error"]["code"] == "weak_pin"
    assert _set_pin(client, csrf, owner_secret, clock) == 204
    body = client.get("/api/auth/session").json()
    assert body["pin_set"] is True
    assert body["pin_unlock"] is True
    actions = [e.action for e in state.audit.recent()]
    assert "auth.pin_set" in actions


def test_lock_and_unlock_with_pin(client: TestClient, owner_secret: str, clock: Clock) -> None:
    csrf = login(client, owner_secret)
    assert _set_pin(client, csrf, owner_secret, clock) == 204
    assert client.post("/api/auth/lock").status_code == 403  # CSRF still needed
    assert client.post("/api/auth/lock", headers=_h(csrf)).status_code == 204
    assert client.get("/api/inbox").status_code == 423
    assert client.post("/api/auth/activity", headers=_h(csrf)).status_code == 423
    wrong = client.post("/api/auth/unlock", json={"pin": "999999"}, headers=_h(csrf))
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "wrong_pin"
    assert wrong.json()["error"]["details"]["remaining"] == 4
    ok = client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf))
    assert ok.status_code == 200
    assert ok.json()["locked"] is False
    assert client.get("/api/inbox").status_code == 200


def test_five_wrong_pins_end_the_session(
    client: TestClient, owner_secret: str, clock: Clock
) -> None:
    csrf = login(client, owner_secret)
    _set_pin(client, csrf, owner_secret, clock)
    client.post("/api/auth/lock", headers=_h(csrf))
    codes = [
        client.post("/api/auth/unlock", json={"pin": "999999"}, headers=_h(csrf)).json()["error"][
            "code"
        ]
        for _ in range(5)
    ]
    assert codes == ["wrong_pin"] * 4 + ["unauthenticated"]
    assert client.get("/api/auth/session").status_code == 401
    # the right PIN does not help once the session is gone
    assert client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf)).status_code == 401


def test_account_wide_pin_limit_switches_pin_off(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    # Two devices signed in, both locked: wrong PINs add up across them.
    sessions = []
    for _ in range(2):
        clock.now += 30
        # A second browser: signing in again in the same one ends its session.
        client.cookies.clear()
        csrf = login(client, owner_secret)
        sessions.append((client.cookies.get("eve_session") or "", csrf))
    _set_pin(client, sessions[-1][1], owner_secret, clock)
    for cookie, csrf in sessions:
        client.cookies.clear()
        client.cookies.set("eve_session", cookie)
        client.post("/api/auth/lock", headers=_h(csrf))
        for _ in range(state.settings.pin_max_failures):
            client.post("/api/auth/unlock", json={"pin": "999999"}, headers=_h(csrf))
    assert "auth.pin_disabled" in [e.action for e in state.audit.recent()]
    client.cookies.clear()
    clock.now += 30
    login(client, owner_secret)
    assert client.get("/api/auth/session").json()["pin_set"] is False


def test_unlock_with_password_and_totp(client: TestClient, owner_secret: str, clock: Clock) -> None:
    csrf = login(client, owner_secret)
    client.post("/api/auth/lock", headers=_h(csrf))
    no_pin = client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf))
    assert no_pin.json()["error"]["code"] == "pin_unavailable"
    replay = {"password": PASSWORD, "totp": totp.current_code(owner_secret)}
    assert client.post("/api/auth/unlock", json=replay, headers=_h(csrf)).status_code == 401
    bad = {"password": "wrong-password!", "totp": "000000"}
    assert client.post("/api/auth/unlock", json=bad, headers=_h(csrf)).status_code == 401
    clock.now += 30
    good = {"password": PASSWORD, "totp": totp.current_code(owner_secret)}
    response = client.post("/api/auth/unlock", json=good, headers=_h(csrf))
    assert response.status_code == 200
    assert response.json()["locked"] is False
    fresh = response.json()["csrf_token"]
    assert fresh != csrf  # a full sign-in issues a new CSRF token and cookie
    assert client.post("/api/auth/unlock", json={}, headers=_h(fresh)).status_code == 400


def test_background_requests_do_not_keep_session_awake(
    client: TestClient, owner_secret: str, clock: Clock, at: Callable[[timedelta], None]
) -> None:
    login(client, owner_secret)
    background = {"X-Eve-Background": "1"}
    for minute in (5, 10, 14):
        at(timedelta(minutes=minute))
        assert client.get("/api/inbox/unread-count", headers=background).status_code == 200
    at(timedelta(minutes=16))
    assert client.get("/api/inbox/unread-count", headers=background).status_code == 423


def test_activity_keeps_session_open(
    client: TestClient, owner_secret: str, clock: Clock, at: Callable[[timedelta], None]
) -> None:
    csrf = login(client, owner_secret)
    for minute in (10, 20, 30):
        at(timedelta(minutes=minute))
        assert client.post("/api/auth/activity", headers=_h(csrf)).status_code == 204
    at(timedelta(minutes=40))
    assert client.get("/api/auth/session").json()["locked"] is False


def test_lock_minutes_preference(
    client: TestClient, owner_secret: str, clock: Clock, at: Callable[[timedelta], None]
) -> None:
    csrf = login(client, owner_secret)
    for bad in (4, 61):
        body = {"lock_minutes": bad}
        assert client.put("/api/auth/preferences", json=body, headers=_h(csrf)).status_code == 422
    response = client.put("/api/auth/preferences", json={"lock_minutes": 5}, headers=_h(csrf))
    assert response.json()["lock_minutes"] == 5
    at(timedelta(minutes=6))
    assert client.get("/api/auth/session").json()["locked"] is True


def test_server_cap_on_lock_minutes(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    state.settings.session_idle_minutes = 30
    csrf = login(client, owner_secret)
    response = client.put("/api/auth/preferences", json={"lock_minutes": 60}, headers=_h(csrf))
    assert response.json()["lock_minutes"] == 30


def test_quick_unlock_off_disables_pin(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    csrf = login(client, owner_secret)
    _set_pin(client, csrf, owner_secret, clock)
    state.settings.session_quick_unlock_days = 0
    client.post("/api/auth/lock", headers=_h(csrf))
    body = client.get("/api/auth/session").json()
    assert body["pin_set"] is True
    assert body["pin_unlock"] is False
    response = client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf))
    assert response.json()["error"]["code"] == "pin_unavailable"


def test_remove_pin(client: TestClient, owner_secret: str, clock: Clock) -> None:
    csrf = login(client, owner_secret)
    _set_pin(client, csrf, owner_secret, clock)
    body = {"totp": totp.current_code(owner_secret)}  # step already used by _set_pin
    assert client.post("/api/auth/pin/remove", json=body, headers=_h(csrf)).status_code == 400
    clock.now += 30
    body = {"totp": totp.current_code(owner_secret)}
    assert client.post("/api/auth/pin/remove", json=body, headers=_h(csrf)).status_code == 204
    assert client.get("/api/auth/session").json()["pin_set"] is False


def test_logout_while_locked(client: TestClient, owner_secret: str, clock: Clock) -> None:
    csrf = login(client, owner_secret)
    client.post("/api/auth/lock", headers=_h(csrf))
    assert client.post("/api/auth/logout", headers=_h(csrf)).status_code == 204
    assert client.get("/api/auth/session").status_code == 401


def test_locked_session_survives_login_purge(
    client: TestClient, owner_secret: str, clock: Clock, at: Callable[[timedelta], None]
) -> None:
    csrf = login(client, owner_secret)
    cookie = client.cookies.get("eve_session")
    client.post("/api/auth/lock", headers=_h(csrf))
    at(timedelta(hours=2))
    clock.now += 30
    client.cookies.clear()
    login(client, owner_secret)  # another device signs in; the old one stays locked
    client.cookies.clear()
    client.cookies.set("eve_session", cookie or "")
    assert client.get("/api/auth/session").json()["locked"] is True


def test_inbox_stream_stops_when_session_locks() -> None:
    from eve.jobs.inbox import InboxHub
    from eve.jobs.routes import inbox_events

    async def scenario() -> list[str]:
        stream = inbox_events(InboxHub(), 0, ping_seconds=0.01, max_seconds=5, alive=lambda: False)
        return [chunk async for chunk in stream]

    events = asyncio.run(scenario())
    assert events[0].startswith("event: ready")
    assert events[-1].startswith("event: bye")
    assert len(events) == 2


def test_unlock_issues_a_new_session_and_cookie(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    csrf = login(client, owner_secret)
    _set_pin(client, csrf, owner_secret, clock)
    old_cookie = client.cookies.get("eve_session") or ""
    client.post("/api/auth/lock", headers=_h(csrf))
    response = client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf))
    assert response.status_code == 200
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header
    assert "max-age=" in header
    new_cookie = client.cookies.get("eve_session")
    assert new_cookie
    assert new_cookie != old_cookie
    assert response.json()["csrf_token"] != csrf
    # The value copied while locked no longer works.
    with pytest.raises(AuthenticationError):
        state.auth.validate(old_cookie)
    assert state.auth.validate(new_cookie).username == "trung"


def test_cookie_lives_as_long_as_the_session(
    client: TestClient, owner_secret: str, clock: Clock
) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": "trung", "password": PASSWORD, "totp": totp.current_code(owner_secret)},
    )
    max_age = int(response.headers["set-cookie"].lower().split("max-age=")[1].split(";")[0])
    assert 7 * 86400 - 60 <= max_age <= 7 * 86400


def test_pin_window_counts_from_the_last_full_sign_in(
    client: TestClient,
    owner_secret: str,
    clock: Clock,
    state: AppState,
    at: Callable[[timedelta], None],
) -> None:
    state.settings.session_absolute_hours = 72
    state.settings.session_quick_unlock_days = 1
    csrf = login(client, owner_secret)
    _set_pin(client, csrf, owner_secret, clock)
    client.post("/api/auth/lock", headers=_h(csrf))
    at(timedelta(hours=25))
    body = client.get("/api/auth/session").json()
    assert body["pin_unlock"] is False
    response = client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf))
    assert response.json()["error"]["code"] == "pin_unavailable"


def test_pin_success_keeps_the_account_counter(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    csrf = login(client, owner_secret)
    _set_pin(client, csrf, owner_secret, clock)
    client.post("/api/auth/lock", headers=_h(csrf))
    client.post("/api/auth/unlock", json={"pin": "999999"}, headers=_h(csrf))
    csrf = client.post("/api/auth/unlock", json={"pin": PIN}, headers=_h(csrf)).json()["csrf_token"]
    from eve.auth.models import User

    with state.core.db.session() as session:
        user = session.query(User).one()
        assert user.pin_failed == 2  # one wrong, one right: both counted, only sign-in clears


def test_lock_off_keeps_session_open(
    client: TestClient, owner_secret: str, clock: Clock, at: Callable[[timedelta], None]
) -> None:
    """M12: 0 switches auto-lock off; the session stays open however long it is idle."""
    csrf = login(client, owner_secret)
    for bad in (1, 4):
        body = {"lock_minutes": bad}
        assert client.put("/api/auth/preferences", json=body, headers=_h(csrf)).status_code == 422
    assert _lock_off(client, csrf, owner_secret, clock) == 200
    at(timedelta(hours=5))
    body = client.get("/api/auth/session").json()
    assert body["locked"] is False
    assert body["lock_minutes"] == 0
    # Locking by hand still works.
    assert client.post("/api/auth/lock", headers=_h(csrf)).status_code == 204
    assert client.get("/api/auth/session").json()["locked"] is True


def test_lock_off_refused_when_server_requires_a_lock(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    state.settings.session_allow_no_lock = False
    csrf = login(client, owner_secret)
    response = client.put("/api/auth/preferences", json={"lock_minutes": 0}, headers=_h(csrf))
    assert response.status_code == 400
    assert client.get("/api/auth/session").json()["lock_minutes"] > 0


def test_lock_off_server_change_falls_back_to_default(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    """A server that stops allowing "off" later locks with its default time again."""
    csrf = login(client, owner_secret)
    assert _lock_off(client, csrf, owner_secret, clock) == 200
    state.settings.session_allow_no_lock = False
    assert client.get("/api/auth/session").json()["lock_minutes"] == 15


def test_lock_off_needs_a_fresh_totp_code(
    client: TestClient, owner_secret: str, clock: Clock
) -> None:
    """M12 review: switching auto-lock off is as sensitive as removing the PIN."""
    csrf = login(client, owner_secret)
    assert client.get("/api/auth/session").json()["allow_no_lock"] is True
    missing = client.put("/api/auth/preferences", json={"lock_minutes": 0}, headers=_h(csrf))
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "totp_required"
    clock.now += 30
    wrong = {"lock_minutes": 0, "totp": "000000"}
    response = client.put("/api/auth/preferences", json=wrong, headers=_h(csrf))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "wrong_code"
    assert client.get("/api/auth/session").json()["lock_minutes"] > 0
    assert _lock_off(client, csrf, owner_secret, clock) == 200
    assert client.get("/api/auth/session").json()["lock_minutes"] == 0
    # Switching back on, or picking a time, needs no code.
    response = client.put("/api/auth/preferences", json={"lock_minutes": 10}, headers=_h(csrf))
    assert response.status_code == 200


def test_session_tells_the_client_when_off_is_forbidden(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    state.settings.session_allow_no_lock = False
    login(client, owner_secret)
    assert client.get("/api/auth/session").json()["allow_no_lock"] is False
