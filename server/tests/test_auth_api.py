# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from eve.auth import service as auth_service
from eve.auth import totp
from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError
from eve.state import AppState
from tests.conftest import PASSWORD, login


class Clock:
    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start

    def time(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(totp, "time", SimpleNamespace(time=fake.time))
    return fake


def _bad_login(client: TestClient, secret: str, **override: str) -> int:
    body = {"username": "trung", "password": PASSWORD, "totp": totp.current_code(secret)}
    body.update(override)
    return int(client.post("/api/auth/login", json=body).status_code)


def test_login_session_logout(client: TestClient, owner_secret: str, clock: Clock) -> None:
    assert client.get("/api/auth/session").status_code == 401
    csrf = login(client, owner_secret)
    cookie = client.cookies.get("eve_session")
    assert cookie
    response = client.get("/api/auth/session")
    assert response.json() == {
        "username": "trung",
        "role": "owner",
        "csrf_token": csrf,
        "locked": False,
        "pin_set": False,
        "pin_unlock": False,
        "lock_minutes": 15,
        "quick_unlock_days": 7,
        "display_name": "",
        "avatar_url": None,
        "two_factor": True,
        "recovery_left": 10,
        "welcome": True,
        "generated_password": False,
        "desktop": False,
        "no_secret": False,
        "first_run": False,
    }
    assert client.post("/api/auth/logout").status_code == 403  # no CSRF token
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    client.cookies.set("eve_session", cookie)
    assert client.get("/api/auth/session").status_code == 401  # revoked server side


def test_cookie_flags(client: TestClient, owner_secret: str, clock: Clock) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": "TRUNG", "password": PASSWORD, "totp": totp.current_code(owner_secret)},
    )
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header
    assert "samesite=strict" in header
    assert "path=/" in header


def test_failures_are_indistinguishable(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    responses = [
        client.post("/api/auth/login", json=body)
        for body in (
            {"username": "nobody", "password": PASSWORD, "totp": "000000"},
            {"username": "trung", "password": "wrong-password!", "totp": "000000"},
            {"username": "trung", "password": PASSWORD, "totp": "000000"},
        )
    ]
    assert {r.status_code for r in responses} == {401}
    assert len({r.json()["error"]["message"] for r in responses}) == 1
    reasons = [
        e.details["reason"] for e in state.audit.recent() if e.details and "reason" in e.details
    ]
    assert set(reasons) == {"unknown_user", "bad_password", "bad_totp"}


def test_totp_replay_rejected(client: TestClient, owner_secret: str, clock: Clock) -> None:
    login(client, owner_secret)
    assert _bad_login(client, owner_secret) == 401
    clock.now += 30
    assert _bad_login(client, owner_secret) == 200


def test_lockout_and_unlock(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    for _ in range(state.settings.login_max_failures):
        assert _bad_login(client, owner_secret, password="wrong-password!") == 401
    response = client.post(
        "/api/auth/login",
        json={"username": "trung", "password": PASSWORD, "totp": totp.current_code(owner_secret)},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_locked"
    assert int(response.headers["retry-after"]) > 0
    state.auth.unlock("trung")
    assert _bad_login(client, owner_secret) == 200


def test_idle_lock_and_absolute_expiry(
    client: TestClient, owner_secret: str, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    login(client, owner_secret)
    start = utcnow()
    monkeypatch.setattr(auth_service, "utcnow", lambda: start + timedelta(minutes=10))
    assert client.get("/api/inbox").status_code == 200  # touches last_seen
    monkeypatch.setattr(auth_service, "utcnow", lambda: start + timedelta(minutes=24))
    assert client.get("/api/inbox").status_code == 200
    monkeypatch.setattr(auth_service, "utcnow", lambda: start + timedelta(minutes=40))
    response = client.get("/api/inbox")
    assert response.status_code == 423  # idle > 15 min: locked, not ended
    assert response.json()["error"]["code"] == "session_locked"
    assert client.get("/api/auth/session").json()["locked"] is True
    monkeypatch.setattr(auth_service, "utcnow", lambda: start + timedelta(days=7, minutes=1))
    assert client.get("/api/auth/session").status_code == 401  # quick-unlock window over


def test_purge_expired(
    client: TestClient, owner_secret: str, clock: Clock, state: AppState
) -> None:
    csrf = login(client, owner_secret)
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert state.auth.purge_expired() == 1


def test_login_rate_limit(client: TestClient, state: AppState) -> None:
    state.login_limiter.limit = 2
    body = {"username": "x", "password": "y", "totp": "000000"}
    assert client.post("/api/auth/login", json=body).status_code == 401
    assert client.post("/api/auth/login", json=body).status_code == 401
    response = client.post("/api/auth/login", json=body)
    assert response.status_code == 429
    assert "retry-after" in response.headers


def test_owner_management(state: AppState, owner_secret: str, clock: Clock) -> None:
    assert state.auth.has_owner()
    with pytest.raises(ConflictError):
        state.auth.create_owner("someone", "a different long password")
    with pytest.raises(NotFoundError):
        state.auth.unlock("ghost")
    enrollment = state.auth.reset_totp("trung")
    assert enrollment.totp_secret != owner_secret
    state.auth.reset_password("trung", "a brand new passphrase")
    result = state.auth.login(
        "trung", "a brand new passphrase", totp.current_code(enrollment.totp_secret or "")
    )
    assert state.auth.validate(result.token).username == "trung"
    assert state.auth.reencrypt_totp() == 1


@pytest.mark.parametrize("username", ["ab", "has space", "x" * 65])
def test_invalid_username(state: AppState, username: str) -> None:
    with pytest.raises(auth_service.InvalidUsernameError):
        state.auth.create_owner(username, "a long enough password")


def test_cookie_follows_the_page_scheme(
    client: TestClient, owner_secret: str, clock: Clock
) -> None:
    """v0.1.0: no EVE_COOKIE_SECURE and not prod, so the cookie is Secure exactly when the
    browser says the page is on HTTPS. A Secure cookie on plain http would never come back."""
    body = {"username": "trung", "password": PASSWORD, "totp": totp.current_code(owner_secret)}
    plain = client.post("/api/auth/login", json=body)
    assert plain.status_code == 200
    assert plain.headers["set-cookie"].startswith("eve_session=")
    assert "secure" not in plain.headers["set-cookie"].lower().split(";")[1:]
    client.cookies.clear()
    clock.now += 60  # a fresh code: the first one was used
    body["totp"] = totp.current_code(owner_secret, clock.now)
    # The page is https://localhost (no port: 443, the same as its Host): same-origin, accepted.
    secure = client.post("/api/auth/login", json=body, headers={"Origin": "https://localhost"})
    assert secure.status_code == 200, secure.text
    header = secure.headers["set-cookie"]
    assert header.startswith("__Host-eve_session=")
    assert "secure" in header.lower()
    # Over TestClient's plain http the browser would not send it back; the page's own scheme
    # decides, and a request that carries either name is a session.
    client.cookies.clear()
    client.cookies.set("__Host-eve_session", header.split("=", 1)[1].split(";")[0])
    assert client.get("/api/auth/session").status_code == 200


def test_explicit_cookie_setting_wins_over_the_page_scheme(
    app_and_state: tuple[object, AppState], owner_secret: str, clock: Clock
) -> None:
    from eve.auth.routes import cookie_secure_for, session_token

    _, state = app_and_state

    req = SimpleNamespace(
        headers={"origin": "https://localhost"},
        cookies={"eve_session": "plain", "__Host-eve_session": "secure"},
        url=SimpleNamespace(scheme="http"),
    )

    off = state.settings.model_copy(update={"cookie_secure": False})
    on = state.settings.model_copy(update={"cookie_secure": True})
    assert cookie_secure_for(req, off) is False  # type: ignore[arg-type]
    assert cookie_secure_for(req, on) is True  # type: ignore[arg-type]
    assert session_token(req, off) == "plain"  # type: ignore[arg-type]
    assert session_token(req, on) == "secure"  # type: ignore[arg-type]
    assert cookie_secure_for(req, state.settings) is True  # type: ignore[arg-type]
    assert session_token(req, state.settings) == "secure"  # type: ignore[arg-type]
