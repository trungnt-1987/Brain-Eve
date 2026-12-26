# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cài đặt > Tài khoản và bảo mật (M9 PR9, round 12 S3 to S5) and Giới thiệu (S7)."""

from __future__ import annotations

import csv
import io
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import eve
from eve.auth import devices, passwords, totp
from eve.auth.models import AuthSession, User
from eve.auth.service import session_ref
from eve.core.db import utcnow
from eve.core.errors import AuthenticationError
from eve.security import audit_view
from eve.security.models import AuditEvent
from eve.state import AppState
from eve.system import about
from tests.conftest import ORIGIN, PASSWORD, current_code, login

NEW_PASSWORD = "mây trắng bay qua đồi chè 7"
CHROME_WIN = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like "
    "Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)


def _code(secret: str, steps: int = 1) -> str:
    return current_code(secret, time.time() + 30 * steps)


def _again(state: AppState, secret: str) -> str:
    """A code that has not been used yet: forget the last used step (codes are 30 s apart
    and the window is one step each side, so a test cannot wait for new ones)."""
    with state.core.db.session() as session:
        session.query(User).update({User.totp_last_step: None})
    return current_code(secret)


def _audit(state: AppState, action: str) -> list[AuditEvent]:
    with state.core.db.session() as session:
        rows = session.query(AuditEvent).filter(AuditEvent.action == action).all()
        for row in rows:
            session.expunge(row)
        return rows


def _second_client(client: TestClient, state: AppState, secret: str, user_agent: str) -> TestClient:
    other = TestClient(
        client.app,
        base_url="http://localhost",
        headers={"Origin": ORIGIN, "User-Agent": user_agent},
    )
    response = other.post(
        "/api/auth/login",
        json={"username": "trung", "password": PASSWORD, "totp": _again(state, secret)},
    )
    assert response.status_code == 200, response.text
    return other


# ---- password policy --------------------------------------------------------------------


@pytest.mark.parametrize(
    "password",
    [
        "Password123!",
        "matkhau@2026",
        "qwerty 123456",
        "123456789012",
        "1q2w3e4r5t6y",
        "Anhyeuem2026!",
        "eveone2026!!",
        "PasswordWelcome1",
        # look-alike digits and symbols, tones, a word over and over (review of PR9, L2)
        "Passw0rd2026!",
        "P@ssword2026",
        "Qw3rty123456",
        "Adm1n1strator!",
        "mậtkhẩu2026!",
        "adminadminadmin1",
        "passwordpasswordpassword",
    ],
)
def test_common_passwords_are_refused(password: str) -> None:
    with pytest.raises(passwords.WeakPasswordError) as caught:
        passwords.check_policy(password, "trung")
    assert caught.value.details["reason"] == "common"


@pytest.mark.parametrize(
    "password",
    [
        PASSWORD,
        NEW_PASSWORD,
        "Tr0ng-Ha-Noi-9x",
        "202611281234",
        "my dog likes rain",
        "Tr0ub4dor&3xyz!",
        "ngựa vằn ăn cỏ trên đồi",
    ],
)
def test_ordinary_passwords_pass(password: str) -> None:
    passwords.check_policy(password, "trung")


def test_policy_reasons() -> None:
    for password, reason in [
        ("short", "length"),
        ("abababababab", "repetitive"),
        ("trung-loves-rain-9", "username"),
    ]:
        with pytest.raises(passwords.WeakPasswordError) as caught:
            passwords.check_policy(password, "trung")
        assert caught.value.details["reason"] == reason


def test_device_names() -> None:
    assert devices.describe(CHROME_WIN) == devices.Device("Chrome", "Windows", "desktop")
    assert devices.describe(SAFARI_IPHONE) == devices.Device("Safari", "iOS", "phone")
    edge = CHROME_WIN + " Edg/131.0.0.0"
    assert devices.describe(edge).browser == "Edge"
    tablet = "Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 Chrome/131 Safari/537.36"
    assert devices.describe(tablet) == devices.Device("Chrome", "Android", "tablet")
    assert devices.describe(None) == devices.Device(None, None, "unknown")
    assert devices.describe("curl/8.5").kind == "unknown"


# ---- change password (S3) ----------------------------------------------------------------


def test_change_password_signs_other_devices_out(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    other = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    old_cookie = client.cookies.get("eve_session")
    response = client.post(
        "/api/auth/password",
        json={
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "totp": _again(state, owner_secret),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sessions_ended"] == 1
    assert body["csrf_token"] != csrf
    assert client.cookies.get("eve_session") != old_cookie
    # This device keeps working with the new CSRF token; the other one is signed out.
    assert client.get("/api/auth/session").status_code == 200
    assert other.get("/api/auth/session").status_code == 401
    # The old password no longer signs in, the new one does.
    fresh = TestClient(client.app, base_url="http://localhost", headers={"Origin": ORIGIN})
    bad = fresh.post(
        "/api/auth/login",
        json={"username": "trung", "password": PASSWORD, "totp": _again(state, owner_secret)},
    )
    assert bad.status_code == 401
    good = fresh.post(
        "/api/auth/login",
        json={"username": "trung", "password": NEW_PASSWORD, "totp": _again(state, owner_secret)},
    )
    assert good.status_code == 200, good.text
    events = _audit(state, "account.password")
    assert [(e.outcome, (e.details or {}).get("sessions_ended")) for e in events] == [
        ("success", 1)
    ]
    assert NEW_PASSWORD not in str(events[0].details)


def test_wrong_password_or_code_gets_one_answer_and_counts(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    for current, code in [("not the password!!", _code(owner_secret)), (PASSWORD, "000000")]:
        response = client.post(
            "/api/auth/password",
            json={"current_password": current, "new_password": NEW_PASSWORD, "totp": code},
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "wrong_password"
    # Still signed in (400, not 401), and both failures are on the account and in the log.
    assert client.get("/api/auth/session").status_code == 200
    failures = [e for e in _audit(state, "account.password") if e.outcome == "failure"]
    assert len(failures) == 2
    with state.core.db.session() as session:
        user = session.query(User).one()
        assert user.failed_logins == 2


def test_weak_password_does_not_use_up_the_code(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    code = _code(owner_secret)
    for new, reason in [("Password123!", "common"), (PASSWORD, "same"), ("short", "length")]:
        response = client.post(
            "/api/auth/password",
            json={"current_password": PASSWORD, "new_password": new, "totp": code},
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 400
        error = response.json()["error"]
        assert (error["code"], error["details"]["reason"]) == ("weak_password", reason)
    response = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD, "totp": code},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text


def test_change_password_needs_csrf(client: TestClient, owner_secret: str) -> None:
    login(client, owner_secret)
    response = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD, "totp": "123456"},
    )
    assert response.status_code == 403


def test_a_code_is_not_reused(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    code = _code(owner_secret)
    first = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD, "totp": code},
        headers={"X-CSRF-Token": csrf},
    )
    assert first.status_code == 200
    again = client.post(
        "/api/auth/password",
        json={
            "current_password": NEW_PASSWORD,
            "new_password": "một mật khẩu khác hẳn 42",
            "totp": code,
        },
        headers={"X-CSRF-Token": first.json()["csrf_token"]},
    )
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "wrong_password"


# ---- devices (S4) ------------------------------------------------------------------------


def test_device_list_and_sign_out(client: TestClient, state: AppState, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    phone = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    listed = client.get("/api/auth/sessions")
    assert listed.status_code == 200
    assert listed.headers["cache-control"] == "no-store"
    assert listed.json()["limit"] == 5
    rows = listed.json()["sessions"]
    assert [r["current"] for r in rows] == [True, False]
    assert rows[1]["device"] == {"browser": "Safari", "os": "iOS", "kind": "phone"}
    assert len(rows[0]["ref"]) == 24
    # Refs are not the stored session ids.
    with state.core.db.session() as session:
        ids = {s.id for s in session.query(AuthSession).all()}
    assert not ({r["ref"] for r in rows} & ids)
    assert not any(r["ref"] in i for r in rows for i in ids)

    def end(ref: str, code: str, csrf_token: str | None = csrf) -> Any:
        headers = {"X-CSRF-Token": csrf_token} if csrf_token else {}
        return client.post(f"/api/auth/sessions/{ref}/end", json={"totp": code}, headers=headers)

    here = end(rows[0]["ref"], "123456")
    assert here.status_code == 409
    assert here.json()["error"]["code"] == "current_session"
    assert end("0" * 24, "123456").status_code == 404
    assert end("xyz", "123456").status_code == 422
    short = end(rows[1]["ref"], "12345")  # any length is accepted now (password when 2FA off)
    assert short.status_code == 400
    assert short.json()["error"]["code"] == "wrong_code"
    # The phone signed in after this device, so it needs a code.
    assert rows[1]["needs_code"] is True
    assert rows[0]["needs_code"] is False
    with state.core.db.session() as session:
        before = session.query(User).one().failed_logins
    missing = client.post(
        f"/api/auth/sessions/{rows[1]['ref']}/end", json={}, headers={"X-CSRF-Token": csrf}
    )
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "totp_required"
    with state.core.db.session() as session:
        assert session.query(User).one().failed_logins == before  # asking is not a failure
    # The try is in the security log: an older session going after a newer one is the clearest
    # sign of a stolen session (review L1).
    [refused] = _audit(state, "account.session_end")
    assert (refused.outcome, refused.target, refused.details) == (
        "denied",
        rows[1]["ref"],
        {"browser": "Safari", "os": "iOS", "reason": "code_needed"},
    )
    assert audit_view.important(refused.action, refused.outcome)
    assert end(rows[1]["ref"], _again(state, owner_secret), None).status_code == 403  # no CSRF

    # A wrong code ends nothing and counts like a wrong sign-in (review of PR9, M1).
    wrong = end(rows[1]["ref"], "000000" if _code(owner_secret, 0) != "000000" else "111111")
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "wrong_code"
    assert phone.get("/api/auth/session").status_code == 200
    with state.core.db.session() as session:
        assert session.query(User).one().failed_logins == 2  # with the short code above

    code = _again(state, owner_secret)
    ended = end(rows[1]["ref"], code)
    assert ended.status_code == 204
    assert phone.get("/api/auth/session").status_code == 401
    assert len(client.get("/api/auth/sessions").json()["sessions"]) == 1
    event = _audit(state, "account.session_end")[-1]
    assert (event.outcome, event.target, event.details) == (
        "success",
        rows[1]["ref"],
        {"browser": "Safari", "os": "iOS", "with_code": True},
    )
    # The same code cannot sign anything else out.
    third = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    listed = client.get("/api/auth/sessions").json()["sessions"]
    ref = next(r["ref"] for r in listed if not r["current"])
    with state.core.db.session() as session:
        session.query(User).update({User.totp_last_step: totp.verify(owner_secret, code, None)})
    assert end(ref, code).status_code == 400
    assert third.get("/api/auth/session").status_code == 200


def test_sign_out_every_other_device(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    others = [_second_client(client, state, owner_secret, SAFARI_IPHONE) for _ in (1, 2)]
    refused = client.post(
        "/api/auth/sessions/end-others", json={"totp": "000000"}, headers={"X-CSRF-Token": csrf}
    )
    if _code(owner_secret, 0) != "000000":
        assert refused.status_code == 400
        assert all(o.get("api/auth/session").status_code == 200 for o in others)
    response = client.post(
        "/api/auth/sessions/end-others",
        json={"totp": _again(state, owner_secret)},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.json() == {"ended": 2}
    assert all(o.get("api/auth/session").status_code == 401 for o in others)
    assert client.get("/api/auth/session").status_code == 200
    assert _audit(state, "account.sessions_end_others")[0].details == {
        "count": 2,
        "with_code": True,
    }


def test_the_newest_device_signs_older_ones_out_without_a_code(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """Trung 28/11 (A10): a code is asked only for a device that signed in after this one.
    Someone holding an older (stolen) session cannot sign out a newer sign-in without it."""
    login(client, owner_secret)
    middle = _second_client(client, state, owner_secret, CHROME_WIN)
    newest = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    now = utcnow()
    with state.core.db.session() as session:
        rows = session.query(AuthSession).order_by(AuthSession.created_at).all()
        for age, row in zip((3, 2, 1), rows, strict=True):
            row.authenticated_at = now - timedelta(hours=age)

    def csrf_of(who: TestClient) -> str:
        return str(who.get("/api/auth/session").json()["csrf_token"])

    # The oldest device (client) cannot end the newer ones without a code.
    listed = client.get("/api/auth/sessions").json()["sessions"]
    assert [r["needs_code"] for r in listed if not r["current"]] == [True, True]
    refused = client.post(
        "/api/auth/sessions/end-others", json={}, headers={"X-CSRF-Token": csrf_of(client)}
    )
    assert refused.json()["error"]["code"] == "totp_required"
    assert middle.get("/api/auth/session").status_code == 200
    [tried] = _audit(state, "account.sessions_end_others")
    assert (tried.outcome, tried.details) == ("denied", {"reason": "code_needed"})

    # The newest one ends the middle one without a code; a code it sends anyway is ignored.
    listed = newest.get("/api/auth/sessions").json()["sessions"]
    assert all(r["needs_code"] is False for r in listed)
    ref = next(r["ref"] for r in listed if r["device"]["browser"] == "Chrome")
    ended = newest.post(
        f"/api/auth/sessions/{ref}/end", json={}, headers={"X-CSRF-Token": csrf_of(newest)}
    )
    assert ended.status_code == 204
    assert middle.get("/api/auth/session").status_code == 401
    assert _audit(state, "account.session_end")[-1].details == {
        "browser": "Chrome",
        "os": "Windows",
        "with_code": False,
    }
    # ...and every other (older) device, still without a code.
    gone = newest.post(
        "/api/auth/sessions/end-others",
        json={"totp": "000000"},
        headers={"X-CSRF-Token": csrf_of(newest)},
    )
    assert gone.json() == {"ended": 1}
    assert client.get("/api/auth/session").status_code == 401
    assert newest.get("/api/auth/session").status_code == 200
    with state.core.db.session() as session:
        assert session.query(User).one().failed_logins == 0


def test_a_sixth_device_signs_out_the_oldest(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """At most five devices at once (Trung 28/11): one more sign-in ends the session that
    was signed in longest ago, locked or not, and says so in the security log."""
    login(client, owner_secret)
    others = [_second_client(client, state, owner_secret, CHROME_WIN) for _ in range(4)]
    now = utcnow()
    with state.core.db.session() as session:
        rows = session.query(AuthSession).order_by(AuthSession.created_at).all()
        # Sign-in times 5, 4, 3, 2 and 1 days ago; the oldest is also locked.
        for age, row in zip(range(5, 0, -1), rows, strict=True):
            row.created_at = row.authenticated_at = now - timedelta(days=age)
        rows[0].locked_at = now
        first_ref = session_ref(rows[0].id)
    assert len(others[0].get("/api/auth/sessions").json()["sessions"]) == 5

    sixth = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    assert client.get("/api/auth/session").status_code == 401
    assert all(o.get("/api/auth/session").status_code == 200 for o in others)
    listed = sixth.get("/api/auth/sessions").json()
    assert (listed["limit"], len(listed["sessions"])) == (5, 5)
    [event] = _audit(state, "account.session_limit")
    assert (event.actor, event.target) == ("trung", first_ref)
    # The device that went is named by its own address and sign-in time (review note 5).
    assert event.details == {
        "browser": None,
        "os": None,
        "device_ip": "testclient",
        "signed_in": (now - timedelta(days=5)).isoformat(),
        "limit": 5,
    }
    assert audit_view.category("account.session_limit") == "account"

    # The next one ends the Chrome signed in 4 days ago, not the phone that just came in.
    _second_client(client, state, owner_secret, SAFARI_IPHONE)
    assert others[0].get("/api/auth/session").status_code == 401
    assert sixth.get("/api/auth/session").status_code == 200
    last = _audit(state, "account.session_limit")[-1].details
    assert last is not None
    assert (last["browser"], last["os"], last["limit"]) == ("Chrome", "Windows", 5)


def test_signing_in_again_in_the_same_browser_frees_its_place(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """The new cookie overwrites the old one, so the old session ends with the sign-in instead
    of keeping one of the five places (review L3)."""
    login(client, owner_secret)
    phone = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    # Same browser, same cookie: for example the sign-in page left open in a second tab.
    assert (
        phone.post(
            "/api/auth/login",
            json={"username": "trung", "password": PASSWORD, "totp": _again(state, owner_secret)},
        ).status_code
        == 200
    )
    with state.core.db.session() as session:
        live = session.query(AuthSession).filter(AuthSession.revoked_at.is_(None)).count()
    assert live == 2
    assert client.get("/api/auth/session").status_code == 200
    assert phone.get("/api/auth/session").status_code == 200
    # A cookie that is not a session of this user changes nothing.
    stranger = TestClient(
        client.app, base_url="http://localhost", headers={"Origin": ORIGIN}, cookies={}
    )
    stranger.cookies.set(next(iter(client.cookies.keys())), "not-a-session")
    assert (
        stranger.post(
            "/api/auth/login",
            json={"username": "trung", "password": PASSWORD, "totp": _again(state, owner_secret)},
        ).status_code
        == 200
    )
    assert client.get("/api/auth/session").status_code == 200


def test_a_clock_step_back_keeps_the_sign_in_order(
    client: TestClient, state: AppState, owner_secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new sign-in is stamped after every live one even if the server clock went back, so a
    stolen older session still needs a code to end it (review L2)."""
    login(client, owner_secret)
    real = utcnow
    monkeypatch.setattr("eve.auth.service.utcnow", lambda: real() - timedelta(minutes=5))
    phone = _second_client(client, state, owner_secret, SAFARI_IPHONE)
    monkeypatch.undo()
    with state.core.db.session() as session:
        rows = session.query(AuthSession).order_by(AuthSession.authenticated_at).all()
        # The phone's clock time is 5 minutes earlier, yet it is stamped as the newer sign-in.
        assert rows[0].created_at > rows[1].created_at
        assert "iPhone" in (rows[1].user_agent or "")
    listed = client.get("/api/auth/sessions").json()["sessions"]
    assert [r["needs_code"] for r in listed if not r["current"]] == [True]
    assert phone.get("/api/auth/session").status_code == 200


def test_a_revoked_session_is_not_brought_back(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """A sign-out that lands while the device unlocks wins (review of PR9, L1)."""
    login(client, owner_secret)
    with state.core.db.session() as session:
        row = session.query(AuthSession).one()
        session.query(AuthSession).update({AuthSession.revoked_at: utcnow()})
        with pytest.raises(AuthenticationError):
            state.auth._reissue(session, row, utcnow(), None, full=False)


def test_idle_sessions_show_as_locked(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    _second_client(client, state, owner_secret, SAFARI_IPHONE)
    with state.core.db.session() as session:
        for row in session.query(AuthSession).all():
            if row.user_agent and "iPhone" in row.user_agent:
                row.last_seen_at = utcnow() - timedelta(hours=2)
    rows = client.get("/api/auth/sessions").json()["sessions"]
    assert [r["locked"] for r in rows] == [False, True]


def test_account_routes_need_a_session(client: TestClient) -> None:
    assert client.get("/api/auth/sessions").status_code == 401
    assert client.get("/api/auth/security-log").status_code == 401
    assert client.get("/api/auth/security-log.csv").status_code == 401
    assert client.get("/api/system/about").status_code == 401
    assert client.get("/api/system/version").status_code == 401


# ---- security log (S5) ---------------------------------------------------------------------


def test_categories() -> None:
    assert audit_view.category("auth.login") == "login"
    assert audit_view.category("auth.lock") == "login"
    assert audit_view.category("auth.lock_minutes") == "account"
    assert audit_view.category("auth.pin_set") == "account"
    assert audit_view.category("account.password") == "account"
    assert audit_view.category("account.notify") == "settings"
    assert audit_view.category("mcp.server_add") == "settings"
    assert audit_view.category("brain.note.write") == "data"
    assert audit_view.category("something.new") == "data"


def test_security_log_filters_and_pages(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    login(client, owner_secret)
    audit = state.core.audit
    audit.record("brain.note.write", "success", actor="trung", target="a.md")
    audit.record("mcp.server_add", "success", actor="trung")
    audit.record("auth.pin_set", "success", actor="trung")
    audit.record("auth.login", "failure", target="trung", details={"reason": "bad_password"})
    audit.record("auth.lock_minutes", "success", actor="trung")
    with state.core.db.session() as session:
        session.add(
            AuditEvent(action="auth.login", outcome="success", ts=utcnow() - timedelta(days=91))
        )

    def get(**params: str | int) -> Any:
        response = client.get("/api/auth/security-log", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    everything = get()
    actions = [e["action"] for e in everything["entries"]]
    assert actions[:5] == [
        "auth.lock_minutes",
        "auth.login",
        "auth.pin_set",
        "mcp.server_add",
        "brain.note.write",
    ]
    # The 91-day-old login is outside the window.
    assert sum(1 for a in actions if a == "auth.login") == 2  # this test's login + the failure
    logins = get(category="login")["entries"]
    assert {e["action"] for e in logins} == {"auth.login"}
    account = {e["action"] for e in get(category="account")["entries"]}
    assert account == {"auth.pin_set", "auth.lock_minutes", "user.create"}
    assert {e["action"] for e in get(category="settings")["entries"]} == {"mcp.server_add"}
    assert {e["action"] for e in get(category="data")["entries"]} == {
        "brain.note.write",
        "brain.create",
    }
    denied = get(outcome="denied")["entries"]
    assert [(e["action"], e["ok"]) for e in denied] == [("auth.login", False)]

    first = get(limit=2)
    assert len(first["entries"]) == 2
    second = get(limit=2, before=first["next_before"])
    assert second["entries"][0]["id"] < first["entries"][1]["id"]
    assert client.get("/api/auth/security-log", params={"days": 91}).status_code == 422
    assert client.get("/api/auth/security-log", params={"category": "x"}).status_code == 422
    assert client.get("/api/auth/security-log", params={"before": 10**20}).status_code == 422


@pytest.mark.parametrize(
    ("action", "outcome", "shown"),
    [
        ("auth.login", "success", True),
        ("auth.login", "failure", True),
        ("auth.unlock", "wrong_pin", True),
        ("auth.unlock", "success", False),
        ("auth.lock", "success", False),
        ("auth.logout", "success", False),
        ("auth.lock_minutes", "success", False),
        ("account.password", "success", True),
        ("account.session_limit", "success", True),
        ("account.notify", "success", False),
        ("brain.note.write", "success", True),
        ("brain.note.delete", "success", True),
        ("memory.deleted", "success", True),
        ("mcp.server_delete", "success", True),
        ("project.trash", "success", True),
        ("brain.purge", "success", True),
        ("brain.rename", "success", False),
        ("chat.move", "success", False),
        ("tool.call", "success", False),
        ("tool.configure", "success", True),
        ("channel.pair", "success", True),
        ("channel.receive", "denied", True),
        ("webhook.receive", "success", False),
        ("learning.extract", "success", False),
        ("learning.settings", "success", False),
        ("chat.provider_error", "error", False),
        ("memory.refused", "refused", False),
        ("job.run", "failure", False),
        ("audit.export", "success", True),
        ("brain.export_download", "success", True),
        ("something_delete.x", "success", False),
    ],
)
def test_only_important_events(
    client: TestClient, state: AppState, owner_secret: str, action: str, outcome: str, shown: bool
) -> None:
    """Trung 28/11: by default the page keeps to sign-ins, refusals, account changes, data
    deleted or edited, data leaving Eve and new ways in. The SQL filter agrees with Python."""
    assert audit_view.important(action, outcome) is shown
    login(client, owner_secret)
    state.core.audit.record(action, outcome, actor="trung", target="probe")
    entries = client.get(
        "/api/auth/security-log", params={"important": "true", "limit": 200}
    ).json()["entries"]
    assert any(e["target"] == "probe" for e in entries) is shown
    everything = client.get("/api/auth/security-log", params={"limit": 200}).json()["entries"]
    assert any(e["target"] == "probe" for e in everything)
    csv_text = client.get("/api/auth/security-log.csv", params={"important": "true"}).text
    assert ("probe" in csv_text) is shown


def test_a_sign_in_from_a_new_kind_of_device_is_marked(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """ "Đăng nhập trên thiết bị lạ" (Trung 28/11): browser, system and kind not seen in the
    sign-ins of the last 90 days. The very first sign-in has nothing to compare with."""
    login(client, owner_secret)
    _second_client(client, state, owner_secret, SAFARI_IPHONE)
    _second_client(client, state, owner_secret, SAFARI_IPHONE)
    _second_client(client, state, owner_secret, CHROME_WIN)
    logins = [e.details for e in _audit(state, "auth.login") if e.outcome == "success"]
    assert [d["new_device"] for d in logins] == [False, True, False, True]  # type: ignore[index]
    assert logins[1] == {
        "browser": "Safari",
        "os": "iOS",
        "kind": "phone",
        "new_device": True,
        "by": "totp",
    }
    # A device last seen more than 90 days ago is new again.
    with state.core.db.session() as session:
        for row in session.query(AuditEvent).filter(AuditEvent.action == "auth.login"):
            if row.details and row.details.get("browser") == "Chrome":
                row.ts = utcnow() - timedelta(days=91)
    _second_client(client, state, owner_secret, CHROME_WIN)
    last = [e.details for e in _audit(state, "auth.login") if e.outcome == "success"][-1]
    assert last == {
        "browser": "Chrome",
        "os": "Windows",
        "kind": "desktop",
        "new_device": True,
        "by": "totp",
    }


def test_unknown_sign_in_names_are_masked(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """A password typed into the name box must not show in the log (review of PR9, L3)."""
    login(client, owner_secret)
    client.post(
        "/api/auth/login",
        json={"username": "Secret-Pass-2026", "password": "x", "totp": "123456"},
    )
    entries = client.get("/api/auth/security-log", params={"outcome": "denied"}).json()["entries"]
    targets = [e["target"] for e in entries]
    assert "s…(16)" in targets
    assert not any("ecret" in (t or "") for t in targets)
    text = client.get("/api/auth/security-log.csv").content.decode("utf-8")
    assert "ecret" not in text


def test_security_log_csv(client: TestClient, state: AppState, owner_secret: str) -> None:
    login(client, owner_secret)
    state.core.audit.record("brain.note.write", "success", actor="trung", target="=HYPERLINK(1)")
    response = client.get("/api/auth/security-log.csv", params={"category": "data"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith('attachment; filename="eve-nhat-ky')
    text = response.content.decode("utf-8")
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    assert rows[0] == list(audit_view.CSV_HEADER)
    assert rows[1][2] == "brain.note.write"
    assert rows[1][5] == "'=HYPERLINK(1)"  # a spreadsheet must not run it
    export = _audit(state, "audit.export")
    assert (export[0].details or {})["rows"] == len(rows) - 1


# ---- about (S7) ----------------------------------------------------------------------------


def test_about(client: TestClient, state: AppState, owner_secret: str) -> None:
    login(client, owner_secret)
    response = client.get("/api/system/about")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["version"] == eve.__version__
    assert body["core_revision"].startswith("c")
    assert body["brains"]
    assert body["brains"][0]["revision"]
    names = {p["name"].lower() for p in body["packages"]}
    assert {"fastapi", "sqlalchemy", "argon2-cffi"} <= names
    assert "pytest" not in names  # dev tools are not runtime dependencies


def test_version_for_any_session(client: TestClient, owner_secret: str) -> None:
    """Cài đặt > Giới thiệu (v0.1.16): the version and release date, no server details."""
    login(client, owner_secret)
    response = client.get("/api/system/version")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body == {"version": eve.__version__, "released_at": None}


def test_build_stamp(tmp_path: Path) -> None:
    assert about.build_stamp(tmp_path) == about.Build(None, None)
    (tmp_path / "BUILD_COMMIT").write_text("15780e1\n")
    (tmp_path / "BUILD_DATE").write_text("2026-11-28T08:00:00Z\n")
    stamp = about.build_stamp(tmp_path)
    assert stamp.commit == "15780e1"
    assert stamp.built_at is not None
    assert stamp.built_at.year == 2026
    (tmp_path / "BUILD_COMMIT").write_text("<script>")
    (tmp_path / "BUILD_DATE").write_text("yesterday")
    assert about.build_stamp(tmp_path) == about.Build(None, None)
