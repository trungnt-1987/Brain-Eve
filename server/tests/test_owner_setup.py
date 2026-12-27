# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""First owner account with a one-time setup code (v0.0.3 Đợt 1, D2)."""

from __future__ import annotations

import os
import stat
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from eve.auth import totp
from eve.auth.setup_code import OwnerSetup, WrongSetupCodeError, normalize
from eve.state import AppState
from tests.conftest import PASSWORD, current_code, login


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 5, 3, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def one_totp_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold the TOTP clock on one 30 s step. With the real clock, a step boundary between the
    code typed in "Thiết lập lần đầu" and the replayed one made the second a fresh, valid code
    (CI flake on eve-dev 99060d4, 05/12)."""
    now = time.time()
    monkeypatch.setattr(totp, "time", SimpleNamespace(time=lambda: now))


def _setup(state: AppState) -> OwnerSetup:
    return OwnerSetup(state.settings.data_dir)


def _finish(client: TestClient, code: str, secret: str, **override: str) -> int:
    body = {
        "code": code,
        "username": "Chu.May",
        "password": PASSWORD,
        "secret": secret,
        "totp": current_code(secret),
    }
    body.update(override)
    return int(client.post("/api/auth/setup/finish", json=body).status_code)


# ---- the code itself ----------------------------------------------------------------------


def test_code_shape_storage_and_expiry(tmp_path: os.PathLike[str]) -> None:
    clock = Clock()
    setup = OwnerSetup(tmp_path, clock)  # type: ignore[arg-type]
    code, expires = setup.issue()
    assert len(normalize(code)) == 20
    assert code.count("-") == 3
    assert not set(normalize(code)) & set("01OIL")
    assert expires == clock.now + timedelta(hours=24)
    raw = setup.path.read_text()
    assert normalize(code) not in raw  # only the digest is stored
    if os.name == "posix":  # Windows: the folder says who may open it
        assert stat.S_IMODE(setup.path.stat().st_mode) == 0o600
    setup.check(code.lower().replace("-", " "))  # typed loosely: still fine
    clock.now += timedelta(hours=24)
    assert not setup.status().pending
    with pytest.raises(WrongSetupCodeError):
        setup.check(code)
    assert not setup.path.exists()


def test_wrong_tries_never_end_the_code(tmp_path: os.PathLike[str]) -> None:
    """SEC1-002: until v0.1.27 the fifth wrong try cancelled the code, so anyone who reached
    the web port could stop the owner from setting Eve up. Now the code stays."""
    setup = OwnerSetup(tmp_path)  # type: ignore[arg-type]
    code, _ = setup.issue()
    first = setup.fingerprint()
    for _ in range(12):
        with pytest.raises(WrongSetupCodeError):
            setup.check("AAAAA-AAAAA-AAAAA-AAAAA")
    assert setup.status().pending
    setup.check(code)
    assert setup.fingerprint() == first
    setup.issue()
    assert setup.fingerprint() not in (first, "none")
    setup.clear()
    assert setup.fingerprint() == "none"


def test_new_code_replaces_the_old(tmp_path: os.PathLike[str]) -> None:
    setup = OwnerSetup(tmp_path)  # type: ignore[arg-type]
    first, _ = setup.issue()
    second, _ = setup.issue()
    with pytest.raises(WrongSetupCodeError):
        setup.check(first)
    setup.check(second)


def test_broken_file_means_no_code(tmp_path: os.PathLike[str]) -> None:
    setup = OwnerSetup(tmp_path)  # type: ignore[arg-type]
    setup.path.write_text("{not json")
    assert not setup.status().pending
    with pytest.raises(WrongSetupCodeError):
        setup.check("AAAAA-AAAAA-AAAAA-AAAAA")


# ---- the web flow ---------------------------------------------------------------------------


def test_status_without_and_with_code(client: TestClient, state: AppState) -> None:
    assert client.get("/api/auth/setup").json() == {
        "has_owner": False,
        "code_pending": False,
        "expires_at": None,
        "clouds": [],
    }
    _setup(state).issue()
    body = client.get("/api/auth/setup").json()
    assert body["has_owner"] is False
    assert body["code_pending"] is True
    assert body["expires_at"]


def test_status_lists_only_clouds_with_an_app(
    client: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The restore page offers a cloud only when .env has its client ID."""
    google_only = state.settings.model_copy(
        update={"cloud_google_client_id": "gid.apps.googleusercontent.com"}
    )
    monkeypatch.setattr(state, "settings", google_only)
    assert client.get("/api/auth/setup").json()["clouds"] == ["google"]
    both = google_only.model_copy(
        update={"cloud_microsoft_client_id": "00000000-0000-0000-0000-000000000000"}
    )
    monkeypatch.setattr(state, "settings", both)
    assert client.get("/api/auth/setup").json()["clouds"] == ["google", "microsoft"]


@pytest.mark.usefixtures("one_totp_step")
def test_full_setup_then_sign_in(client: TestClient, state: AppState) -> None:
    code, _ = _setup(state).issue()
    begun = client.post("/api/auth/setup/begin", json={"code": code, "username": "Chu.May"})
    assert begun.status_code == 200, begun.text
    out = begun.json()
    assert out["uri"].startswith("otpauth://totp/Eve:chu.may?")
    assert out["qr"].startswith("data:image/svg+xml;base64,")
    secret = out["secret"]
    assert _finish(client, code, secret) == 200
    assert state.auth.has_owner()
    assert not _setup(state).path.exists()  # the code is used up
    assert client.get("/api/auth/setup").json()["has_owner"] is True
    # The code typed in the last step cannot be replayed to sign in.
    replay = client.post(
        "/api/auth/login",
        json={"username": "chu.may", "password": PASSWORD, "totp": current_code(secret)},
    )
    assert replay.status_code == 401
    records = [r for r in state.audit.recent(20) if r.action == "user.create"]
    assert records
    assert (records[0].actor or "").startswith("setup:")


def test_finish_checks_everything(client: TestClient, state: AppState) -> None:
    code, _ = _setup(state).issue()
    secret = totp.new_secret()
    assert _finish(client, code, secret, totp="000000") in (400, 422)
    assert _finish(client, code, secret, username="x") == 400  # too short
    assert _finish(client, code, secret, password="short") == 400
    assert _finish(client, "BBBBB-BBBBB-BBBBB-BBBBB", secret) == 400
    assert not state.auth.has_owner()
    assert _finish(client, code, secret) == 200


def test_no_setup_once_an_owner_exists(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    code, _ = _setup(state).issue()  # e.g. a code left over from before
    begun = client.post("/api/auth/setup/begin", json={"code": code, "username": "khac"})
    assert begun.status_code == 409
    assert _finish(client, code, totp.new_secret(), username="khac") == 409
    assert client.get("/api/auth/setup").json() == {
        "has_owner": True,
        "code_pending": False,
        "expires_at": None,
        "clouds": [],
    }
    login(client, owner_secret)  # the real owner is untouched


def test_without_a_code_nothing_opens(client: TestClient, state: AppState) -> None:
    r = client.post(
        "/api/auth/setup/begin", json={"code": "AAAAA-AAAAA-AAAAA-AAAAA", "username": "ai"}
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "wrong_setup_code"
    assert not state.auth.has_owner()


def test_setup_is_rate_limited(client: TestClient, state: AppState) -> None:
    _setup(state).issue()
    codes = [
        client.post(
            "/api/auth/setup/begin", json={"code": "AAAAA-AAAAA-AAAAA-AAAAA", "username": "ai"}
        ).status_code
        for _ in range(state.settings.login_rate_limit_per_minute + 1)
    ]
    assert codes[-1] == 429


def test_wrong_codes_lock_the_address_not_the_code(client: TestClient, state: AppState) -> None:
    """SEC1-002: five wrong codes lock the address they came from (as wrong passwords do) and
    are written to the security log; the code itself stays good for everybody else, and a new
    code lets the locked address try again."""
    code, _ = OwnerSetup(state.settings.data_dir).issue()
    limit = state.settings.login_max_failures
    wrong = {"code": "AAAAA-AAAAA-AAAAA-AAAAA", "username": "ai"}
    answers = [client.post("/api/auth/setup/begin", json=wrong) for _ in range(limit + 1)]
    assert [a.json()["error"]["code"] for a in answers] == ["wrong_setup_code"] * limit + [
        "account_locked"
    ]
    assert answers[-1].json()["error"]["details"]["retry_after"] > 0
    assert client.get("/api/auth/setup").json()["code_pending"] is True
    # The locked address is turned away even with the right code ...
    right = {"code": code, "username": "chu.eve"}
    assert client.post("/api/auth/setup/begin", json=right).status_code == 403
    # ... while another address sets Eve up with the same code.
    state.auth.throttle.reset()
    assert client.post("/api/auth/setup/begin", json=right).status_code == 200
    events = [
        (e.action, e.outcome, e.actor, (e.details or {}).get("client_locked"))
        for e in state.core.audit.recent(50)
        if e.action == "auth.setup_code"
    ]
    assert events.count(("auth.setup_code", "failure", "setup:testclient", False)) == limit - 1
    assert ("auth.setup_code", "failure", "setup:testclient", True) in events
    assert ("auth.setup_code", "locked", "setup:testclient", None) in events
    assert "AAAAA" not in str([(e.target, e.details) for e in state.core.audit.recent(50)])


def test_a_new_setup_code_lets_a_locked_address_try_again(
    client: TestClient, state: AppState
) -> None:
    setup = OwnerSetup(state.settings.data_dir)
    setup.issue()
    wrong = {"code": "AAAAA-AAAAA-AAAAA-AAAAA", "username": "ai"}
    for _ in range(state.settings.login_max_failures):
        client.post("/api/auth/setup/begin", json=wrong)
    assert client.post("/api/auth/setup/begin", json=wrong).status_code == 403
    code, _ = setup.issue()  # eve owner setup-code
    assert (
        client.post("/api/auth/setup/begin", json={"code": code, "username": "chu.eve"}).status_code
        == 200
    )
