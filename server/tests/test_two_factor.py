# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Two-factor sign-in is optional (v0.0.3 Đợt 5, 5B; ADR 0020): password-only accounts,
turning it on and off, recovery codes and the welcome flag. No reminder to turn it on."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from eve.auth import totp
from eve.auth.models import User
from eve.auth.setup_code import OwnerSetup
from eve.core.db import utcnow
from eve.jobs.inbox import InboxKind
from eve.state import AppState
from tests.conftest import PASSWORD


@pytest.fixture
def plain_owner(state: AppState) -> None:
    """An owner made the default way since 5B: no two-factor sign-in."""
    enrollment = state.auth.create_owner("trung", PASSWORD, two_factor=False)
    assert enrollment.totp_secret is None
    assert enrollment.recovery_codes == ()


def _login(client: TestClient, code: str = "") -> Any:
    return client.post(
        "/api/auth/login", json={"username": "trung", "password": PASSWORD, "totp": code}
    )


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.get("/api/auth/session").json()["csrf_token"]}


def _user(state: AppState) -> User:
    with state.core.db.session() as session:
        user = session.scalars(select(User)).one()
        session.expunge(user)
    return user


def _turn_on(client: TestClient) -> tuple[str, list[str]]:
    start = client.post("/api/auth/2fa/start", json={"password": PASSWORD}, headers=_csrf(client))
    assert start.status_code == 200, start.text
    secret = start.json()["secret"]
    assert start.json()["qr"].startswith("data:image/svg+xml;base64,")
    assert start.json()["uri"].startswith("otpauth://totp/Eve:trung")
    done = client.post(
        "/api/auth/2fa/enable", json={"totp": totp.current_code(secret)}, headers=_csrf(client)
    )
    assert done.status_code == 200, done.text
    return secret, done.json()["recovery_codes"]


def _bell(state: AppState) -> list[str]:
    items = state.core.brains.default().jobs.inbox.items(limit=50)
    return [i.title for i in items if i.kind == InboxKind.SYSTEM]


def test_password_only_sign_in_and_flags(
    client: TestClient, state: AppState, plain_owner: None
) -> None:
    signed = _login(client)
    assert signed.status_code == 200, signed.text
    body = signed.json()
    assert body["two_factor"] is False
    assert body["recovery_left"] == 0
    assert body["welcome"] is True
    after = client.post("/api/auth/welcome/done", headers=_csrf(client)).json()
    assert after["welcome"] is False
    # Nothing nags about two-factor: no reminder field, no "later" route (the owner decides).
    assert "two_factor_reminder" not in after
    assert client.post("/api/auth/2fa/later", headers=_csrf(client)).status_code in (404, 405)
    # A wrong password still fails the same way as before.
    wrong = client.post(
        "/api/auth/login", json={"username": "trung", "password": "nope nope nope", "totp": ""}
    )
    assert wrong.status_code == 401


def test_step_up_uses_the_password_without_two_factor(
    client: TestClient, state: AppState, plain_owner: None
) -> None:
    assert _login(client).status_code == 200
    wrong = client.put(
        "/api/auth/pin", json={"pin": "582914", "totp": "not the password"}, headers=_csrf(client)
    )
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "wrong_secret"
    ok = client.put(
        "/api/auth/pin", json={"pin": "582914", "totp": PASSWORD}, headers=_csrf(client)
    )
    assert ok.status_code == 204, ok.text
    # The PIN also confirms from now on (same rule as confirm_with_secret).
    state.auth.confirm_totp(_user(state).id, "582914")


def test_turn_on_then_sign_in_with_code_or_recovery(
    client: TestClient, state: AppState, plain_owner: None
) -> None:
    assert _login(client).status_code == 200
    bad = client.post("/api/auth/2fa/start", json={"password": "wrong!"}, headers=_csrf(client))
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "wrong_password"
    start = client.post("/api/auth/2fa/start", json={"password": PASSWORD}, headers=_csrf(client))
    wrong = client.post("/api/auth/2fa/enable", json={"totp": "000000"}, headers=_csrf(client))
    if totp.current_code(start.json()["secret"]) != "000000":
        assert wrong.status_code == 400
        assert wrong.json()["error"]["code"] == "wrong_code"
    secret, codes = _turn_on(client)
    assert len(codes) == 10
    assert len(set(codes)) == 10
    assert all(len(c) == 14 and c.count("-") == 2 for c in codes)
    session = client.get("/api/auth/session").json()
    assert session["two_factor"] is True
    assert session["recovery_left"] == 10
    assert "Xác thực 2 lớp vừa được bật" in _bell(state)
    # Codes are stored hashed only.
    assert codes[0].replace("-", "") not in (_user(state).totp_recovery or "")
    again = client.post("/api/auth/2fa/start", json={"password": PASSWORD}, headers=_csrf(client))
    assert again.status_code == 409

    client.cookies.clear()
    asked = _login(client)
    assert asked.status_code == 400
    assert asked.json()["error"]["code"] == "totp_required"
    assert _user(state).failed_logins == 0  # asking for the code is not a failure
    # The code that turned two-factor on cannot be used again.
    assert _login(client, totp.current_code(secret)).status_code == 401
    by_recovery = _login(client, codes[3].lower().replace("-", " "))
    assert by_recovery.status_code == 200, by_recovery.text
    assert by_recovery.json()["recovery_left"] == 9
    assert "Có người đăng nhập bằng mã khôi phục" in _bell(state)
    client.cookies.clear()
    assert _login(client, codes[3]).status_code == 401  # each code works once


def test_pending_secret_expires(client: TestClient, state: AppState, plain_owner: None) -> None:
    assert _login(client).status_code == 200
    start = client.post("/api/auth/2fa/start", json={"password": PASSWORD}, headers=_csrf(client))
    secret = start.json()["secret"]
    with state.core.db.session() as session:
        session.execute(update(User).values(totp_pending_at=utcnow() - timedelta(minutes=16)))
    late = client.post(
        "/api/auth/2fa/enable", json={"totp": totp.current_code(secret)}, headers=_csrf(client)
    )
    assert late.status_code == 400
    assert late.json()["error"]["code"] == "two_factor_expired"
    assert _user(state).totp_secret_enc is None


def test_turn_off_needs_password_and_code(
    client: TestClient, state: AppState, plain_owner: None
) -> None:
    assert _login(client).status_code == 200
    _secret, codes = _turn_on(client)
    no_pw = client.post(
        "/api/auth/2fa/disable",
        json={"password": "wrong password", "totp": codes[0]},
        headers=_csrf(client),
    )
    assert no_pw.json()["error"]["code"] == "wrong_password"
    no_code = client.post(
        "/api/auth/2fa/disable",
        json={"password": PASSWORD, "totp": "AAAA-BBBB-CCCC"},
        headers=_csrf(client),
    )
    assert no_code.json()["error"]["code"] == "wrong_code"
    off = client.post(
        "/api/auth/2fa/disable",
        json={"password": PASSWORD, "totp": codes[0]},
        headers=_csrf(client),
    )
    assert off.status_code == 200, off.text
    assert off.json()["two_factor"] is False
    user = _user(state)
    assert user.totp_secret_enc is None
    # The recovery codes stay: they reset a forgotten password with or without two-factor.
    assert user.totp_recovery is not None
    assert off.json()["recovery_left"] == 9  # one was used to turn it off
    # The owner chose this: it is in the security log, not a bell notice.
    assert "Xác thực 2 lớp vừa bị tắt" not in _bell(state)
    client.cookies.clear()
    assert _login(client).status_code == 200


def test_recovery_codes_are_made_with_two_factor_off_and_reset_the_password(
    client: TestClient, state: AppState, plain_owner: None
) -> None:
    assert _login(client).status_code == 200
    assert _user(state).totp_recovery is None
    made = client.post(
        "/api/auth/2fa/recovery", json={"password": PASSWORD}, headers=_csrf(client)
    )
    assert made.status_code == 200, made.text
    codes = made.json()["recovery_codes"]
    assert len(codes) == 10
    assert made.json()["two_factor"] is False
    assert made.json()["recovery_left"] == 10
    client.cookies.clear()
    new = "mây trắng bay qua đồi chè 7"
    reset = client.post(
        "/api/auth/password/recover",
        json={"username": "trung", "recovery_code": codes[0], "new_password": new},
    )
    assert reset.status_code == 204, reset.text
    # Two-factor is off, so the new password alone signs in.
    signed = client.post(
        "/api/auth/login", json={"username": "trung", "password": new, "totp": ""}
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["recovery_left"] == 9


def test_renew_recovery_codes(client: TestClient, state: AppState, plain_owner: None) -> None:
    assert _login(client).status_code == 200
    _secret, old = _turn_on(client)
    renewed = client.post(
        "/api/auth/2fa/recovery", json={"password": PASSWORD}, headers=_csrf(client)
    )
    assert renewed.status_code == 200
    new = renewed.json()["recovery_codes"]
    assert len(new) == 10
    assert not set(new) & set(old)
    client.cookies.clear()
    assert _login(client, old[0]).status_code == 401
    assert _login(client, new[0]).status_code == 200


def test_password_change_without_two_factor_clears_generated_flag(
    client: TestClient, state: AppState
) -> None:
    state.auth.create_owner("trung", PASSWORD, two_factor=False, generated=True)
    assert _login(client).json()["generated_password"] is True
    changed = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "another long passphrase 9"},
        headers=_csrf(client),
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["generated_password"] is False


def test_setup_page_without_two_factor(client: TestClient, state: AppState) -> None:
    code, _ = OwnerSetup(state.settings.data_dir).issue()
    done = client.post(
        "/api/auth/setup/finish",
        json={"code": code, "username": "Chu.May", "password": PASSWORD},
    )
    assert done.status_code == 200, done.text
    assert done.json() == {"recovery_codes": []}
    signed = client.post(
        "/api/auth/login", json={"username": "chu.may", "password": PASSWORD, "totp": ""}
    )
    assert signed.status_code == 200
    assert signed.json()["two_factor"] is False


def test_setup_page_with_two_factor_returns_codes(client: TestClient, state: AppState) -> None:
    code, _ = OwnerSetup(state.settings.data_dir).issue()
    begin = client.post("/api/auth/setup/begin", json={"code": code, "username": "chu.may"})
    secret = begin.json()["secret"]
    done = client.post(
        "/api/auth/setup/finish",
        json={
            "code": code,
            "username": "chu.may",
            "password": PASSWORD,
            "secret": secret,
            "totp": totp.current_code(secret),
        },
    )
    assert done.status_code == 200, done.text
    assert len(done.json()["recovery_codes"]) == 10


def test_unreadable_secret_still_asks_for_a_code(
    client: TestClient, state: AppState, plain_owner: None
) -> None:
    """Fail closed (as ma_nguon-mau): a secret that no longer decrypts never falls back to the
    password alone; a recovery code still gets in."""
    assert _login(client).status_code == 200
    _secret, codes = _turn_on(client)
    with state.core.db.session() as session:
        session.execute(update(User).values(totp_secret_enc="not-a-token"))
    client.cookies.clear()
    assert _login(client).json()["error"]["code"] == "totp_required"
    assert _login(client, "123456").status_code == 401
    assert _login(client, codes[1]).status_code == 200


def test_recovery_code_helpers() -> None:
    codes = totp.new_recovery_codes(3)
    stored = totp.store_recovery(codes)
    assert totp.use_recovery(stored, "nope") is None
    left = totp.use_recovery(stored, codes[1].lower())
    assert left is not None
    assert len(totp.recovery_rows(left)) == 2
    assert totp.use_recovery(left, codes[1]) is None
    assert totp.recovery_rows("{bad json") == []
    assert totp.normalize_recovery("abcd efgh jkmn") == "ABCDEFGHJKMN"
    assert totp.normalize_recovery("ABCD-EFGH-JKM0") is None  # 0 is not in the alphabet


def test_step_up_keeps_spaces_of_the_password(state: AppState) -> None:
    """Review 5B L1: with two-factor off the step-up value is the password, not trimmed."""
    from types import SimpleNamespace

    from eve.auth.confirm import confirm_with_totp

    spaced = " trailing space password "
    state.auth.create_owner("trung", spaced, two_factor=False)
    request = SimpleNamespace(scope={"client": ("127.0.0.1", 1), "headers": []})
    confirm_with_totp(state, request, _user(state).id, spaced)  # type: ignore[arg-type]
    assert _user(state).failed_logins == 0
