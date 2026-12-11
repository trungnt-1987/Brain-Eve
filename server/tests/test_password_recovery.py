# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Forgot password: a recovery code sets a new password on the sign-in page (v0.4.0, B10)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from eve.auth import totp
from eve.auth.models import AuthSession, User
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import PASSWORD

NEW = "mây trắng bay qua đồi chè 7"
URL = "/api/auth/password/recover"


@pytest.fixture
def owner(state: AppState) -> tuple[str, list[str]]:
    enrolled = state.auth.create_owner("trung", PASSWORD)
    assert enrolled.totp_secret
    return enrolled.totp_secret, list(enrolled.recovery_codes)


def recover(client: TestClient, code: str, password: str = NEW, user: str = "trung") -> int:
    return client.post(
        URL, json={"username": user, "recovery_code": code, "new_password": password}
    ).status_code


def signin(client: TestClient, password: str, code: str) -> int:
    return client.post(
        "/api/auth/login", json={"username": "trung", "password": password, "totp": code}
    ).status_code


def audit(state: AppState, action: str) -> list[tuple[str, str | None]]:
    with state.core.db.session() as session:
        rows = session.query(AuditEvent).filter(AuditEvent.action == action).all()
        return [(r.outcome, (r.details or {}).get("reason")) for r in rows]


def test_a_recovery_code_sets_a_new_password_and_ends_every_session(
    client: TestClient, state: AppState, owner: tuple[str, list[str]]
) -> None:
    secret, codes = owner
    assert signin(client, PASSWORD, totp.current_code(secret)) == 200  # a session to end
    other = TestClient(client.app, base_url="http://localhost", headers=dict(client.headers))
    assert recover(other, codes[0]) == 204
    with state.core.db.session() as session:
        assert session.query(AuthSession).filter(AuthSession.revoked_at.is_(None)).count() == 0
    assert client.get("/api/auth/session").status_code == 401
    # The old password is gone; the new one still needs a code of the second step.
    assert signin(other, PASSWORD, codes[1]) == 401
    assert signin(other, NEW, "") != 200  # the code of the second step is still asked for
    assert signin(other, NEW, codes[1]) == 200
    assert audit(state, "auth.password_recovery") == [("success", None)]


def test_a_code_works_once(client: TestClient, owner: tuple[str, list[str]]) -> None:
    _, codes = owner
    assert recover(client, codes[0]) == 204
    assert recover(client, codes[0], "một mật khẩu khác chưa dùng 81") == 400
    assert recover(client, codes[1], "một mật khẩu khác chưa dùng 81") == 204


def test_the_answer_is_the_same_whatever_was_wrong(
    client: TestClient, state: AppState, owner: tuple[str, list[str]]
) -> None:
    _, codes = owner
    answers = []
    for user, code in (
        ("trung", "ZZZZ-ZZZZ-ZZ"),  # wrong code
        ("nobody", codes[0]),  # no such account
        ("TRUNG ", codes[0]),  # not the account's name
    ):
        response = client.post(
            URL, json={"username": user, "recovery_code": code, "new_password": NEW}
        )
        answers.append((response.status_code, response.json()["error"]["code"]))
        assert codes[0] not in response.text
    assert set(answers) == {(400, "recovery_invalid")}
    # An account that signs in without two-factor gets the same answer.
    state.auth.remove_totp("trung")
    assert recover(client, codes[0]) == 400
    assert audit(state, "auth.password_recovery")


def test_a_weak_password_does_not_use_up_the_code(
    client: TestClient, owner: tuple[str, list[str]]
) -> None:
    _, codes = owner
    assert recover(client, codes[0], "Password123!") == 422
    assert recover(client, codes[0], "short") == 422
    assert recover(client, codes[0]) == 204


def test_guessing_is_limited_and_a_right_code_is_not_enough_while_locked(
    client: TestClient, state: AppState, owner: tuple[str, list[str]]
) -> None:
    _, codes = owner
    statuses = [recover(client, f"AAAA-BBBB-{n:02d}") for n in range(30)]
    assert 400 in statuses
    assert any(s in (403, 429) for s in statuses)  # locked or rate limited before 30 tries
    assert recover(client, codes[0]) in (403, 429)
    with state.core.db.session() as session:
        assert session.query(User).one().password_hash  # untouched
    assert signin(client, NEW, codes[0]) != 200


def test_no_session_or_csrf_is_needed_and_the_body_is_checked(client: TestClient) -> None:
    assert client.post(URL, json={}).status_code == 422
    empty = {"username": "a", "recovery_code": "", "new_password": "x"}
    assert client.post(URL, json=empty).status_code == 422


def test_the_name_is_matched_like_a_sign_in(
    client: TestClient, owner: tuple[str, list[str]]
) -> None:
    _, codes = owner
    assert recover(client, codes[0], user="  Trung ") == 204
