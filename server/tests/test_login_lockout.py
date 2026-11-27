# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Two-level lockout, atomic counters and TOTP single use under concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from eve.auth import totp
from eve.auth.models import AuthSession, User
from eve.auth.service import AccountLockedError
from eve.auth.throttle import MAX_TRACKED_CLIENTS, LoginThrottle
from eve.core.db import utcnow
from eve.core.errors import AuthenticationError
from eve.state import AppState
from tests.conftest import PASSWORD


def _try(state: AppState, password: str, ip: str, code: str = "000000") -> str:
    try:
        state.auth.login("trung", password, code, ip=ip)
    except AccountLockedError:
        return "locked"
    except AuthenticationError:
        return "denied"
    return "ok"


def _user(state: AppState) -> User:
    with state.core.db.session() as session:
        user = session.query(User).one()
        session.expunge(user)
        return user


def test_stranger_cannot_lock_out_the_owner(state: AppState, owner_secret: str) -> None:
    limit = state.settings.login_max_failures
    results = [_try(state, "wrong-password!", "203.0.113.9") for _ in range(limit + 1)]
    assert results[-1] == "locked"
    # The owner on another IP still gets in.
    assert _try(state, PASSWORD, "192.168.1.20", totp.current_code(owner_secret)) == "ok"


def test_parallel_failures_are_all_counted(state: AppState, owner_secret: str) -> None:
    with ThreadPoolExecutor(16) as pool:
        results = list(
            pool.map(lambda i: _try(state, "wrong-password!", f"198.51.100.{i}"), range(40))
        )
    assert results.count("denied") == 40
    assert _user(state).failed_logins == 40  # no lost updates


def test_account_locks_after_global_threshold(state: AppState, owner_secret: str) -> None:
    limit = state.settings.login_account_max_failures
    for i in range(limit):
        assert _try(state, "wrong-password!", f"10.0.{i // 250}.{i % 250}") == "denied"
    user = _user(state)
    assert user.locked_until is not None
    assert user.lockouts == 1
    assert _try(state, PASSWORD, "192.168.1.20", totp.current_code(owner_secret)) == "locked"
    state.auth.unlock("trung")
    assert _try(state, PASSWORD, "192.168.1.20", totp.current_code(owner_secret)) == "ok"


def test_totp_code_works_once_under_race(state: AppState, owner_secret: str) -> None:
    code = totp.current_code(owner_secret)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda i: _try(state, PASSWORD, f"10.1.0.{i}", code), range(8)))
    assert results.count("ok") == 1
    assert results.count("denied") == 7


def test_login_purges_dead_sessions(state: AppState, owner_secret: str) -> None:
    first = state.auth.login("trung", PASSWORD, totp.current_code(owner_secret), ip="x")
    state.auth.logout(state.auth.validate(first.token).session_id)
    with state.core.db.session() as session:
        session.query(User).update({User.totp_last_step: None})
    state.auth.login("trung", PASSWORD, totp.current_code(owner_secret), ip="x")
    with state.core.db.session() as session:
        assert session.query(AuthSession).count() == 1


def test_throttle_doubles_and_resets() -> None:
    throttle = LoginThrottle(max_failures=3, lockout_minutes=10)
    now = utcnow()
    waits = []
    for _ in range(3):
        for _ in range(3):
            throttle.fail("ip", now)
        waits.append(throttle.wait_seconds("ip", now))
    assert waits == [600, 1200, 2400]
    assert throttle.wait_seconds("ip", now + timedelta(hours=1)) == 0
    assert throttle.wait_seconds("other", now) == 0
    throttle.success("ip")
    assert throttle.wait_seconds("ip", now) == 0
    throttle.fail("ip", now)
    throttle.reset()
    assert throttle.wait_seconds("ip", now) == 0


def test_throttle_memory_is_bounded() -> None:
    throttle = LoginThrottle(max_failures=1, lockout_minutes=1)
    now = utcnow()
    for i in range(MAX_TRACKED_CLIENTS + 5):
        throttle.fail(f"c{i}", now)
    assert len(throttle._clients) <= MAX_TRACKED_CLIENTS
    later = now + timedelta(minutes=5)
    throttle.fail("new", later)
    assert len(throttle._clients) <= MAX_TRACKED_CLIENTS


@pytest.mark.parametrize("field", ["login_max_failures", "login_account_max_failures"])
def test_lockout_settings_exist(state: AppState, field: str) -> None:
    assert getattr(state.settings, field) > 0
