# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Two-level lockout, atomic counters and TOTP single use under concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from eve.auth import totp
from eve.auth.models import AuthSession, User
from eve.auth.service import AccountLockedError, AuthService, RecoveryResetError, TotpRequiredError
from eve.auth.throttle import MAX_TRACKED_CLIENTS, LoginThrottle
from eve.core.db import utcnow
from eve.core.errors import AuthenticationError
from eve.security.models import AuditEvent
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
        now += timedelta(seconds=waits[-1] + 1)  # the next round starts after the lock ended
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


# ---- v0.1.28: QA1-001, SEC1-003, SEC1-004, SEC1-005 ---------------------------------------
def test_a_failure_while_locked_does_not_double_the_lock() -> None:
    """SEC1-003: late failures of requests sent together must not lock a second time."""
    throttle = LoginThrottle(max_failures=3, lockout_minutes=10)
    now = utcnow()
    assert [throttle.fail("ip", now) for _ in range(6)] == [False, False, True, False, False, False]
    assert throttle.wait_seconds("ip", now) == 600
    assert throttle._clients["ip"].lockouts == 1


def test_reserved_tries_cap_what_parallel_requests_can_check() -> None:
    throttle = LoginThrottle(max_failures=3, lockout_minutes=10)
    now = utcnow()
    assert [throttle.reserve("ip", now) for _ in range(5)] == [0, 0, 0, 1, 1]
    throttle.release("ip")  # e.g. the right password, the code is still to come
    assert throttle.reserve("ip", now) == 0
    assert [throttle.fail("ip", now) for _ in range(3)] == [False, False, True]
    assert throttle.reserve("ip", now) == 600
    # A try that was never settled stops counting, so a broken request locks nobody out.
    throttle.reset()
    assert [throttle.reserve("ip", now) for _ in range(3)] == [0, 0, 0]
    assert throttle.reserve("ip", now + timedelta(seconds=5)) == 1
    assert throttle.reserve("ip", now + timedelta(seconds=31)) == 0


def test_parallel_wrong_passwords_get_five_checks_and_one_lock(
    state: AppState, owner_secret: str
) -> None:
    """SEC1-003: 20 sign-ins at the same moment from one address: only ``login_max_failures``
    passwords are checked, and the client is locked once (15 minutes, not 30)."""
    limit = state.settings.login_max_failures
    with ThreadPoolExecutor(20) as pool:
        results = list(
            pool.map(lambda i: _try(state, f"wrong-password-{i}", "203.0.113.7"), range(20))
        )
    assert results.count("denied") == limit
    assert results.count("locked") == 20 - limit
    assert _user(state).failed_logins == limit
    wait = state.auth.throttle.wait_seconds("203.0.113.7", utcnow())
    assert 0 < wait <= state.settings.login_lockout_minutes * 60


def test_asking_for_the_code_does_not_use_up_a_try(state: AppState, owner_secret: str) -> None:
    ip = "203.0.113.8"
    for _ in range(state.settings.login_max_failures - 1):
        assert _try(state, "wrong-password!", ip) == "denied"
    for _ in range(3):
        with pytest.raises(TotpRequiredError):
            state.auth.login("trung", PASSWORD, "", ip=ip)
    assert _try(state, PASSWORD, ip, totp.current_code(owner_secret)) == "ok"


def test_owner_unlock_from_another_process_opens_a_locked_client(
    state: AppState, owner_secret: str
) -> None:
    """QA1-001: ``eve owner unlock`` runs in its own process; the client lock lives in the
    memory of the running server and must be gone at the next try all the same."""
    ip = "203.0.113.9"
    results = [
        _try(state, "wrong-password!", ip) for _ in range(state.settings.login_max_failures + 1)
    ]
    assert results[-1] == "locked"
    assert _try(state, PASSWORD, ip, totp.current_code(owner_secret)) == "locked"
    core = state.core
    cli = AuthService(core.db, core.vault, core.audit, core.settings)  # the CLI's own process
    cli.unlock("trung")
    assert _try(state, PASSWORD, ip, totp.current_code(owner_secret)) == "ok"


def test_an_unlock_does_not_open_locks_made_after_it(state: AppState, owner_secret: str) -> None:
    core = state.core
    AuthService(core.db, core.vault, core.audit, core.settings).unlock("trung")
    ip = "203.0.113.10"
    results = [
        _try(state, "wrong-password!", ip) for _ in range(state.settings.login_max_failures + 1)
    ]
    assert results[-1] == "locked"
    assert _try(state, PASSWORD, ip, totp.current_code(owner_secret)) == "locked"


def _targets(state: AppState) -> list[tuple[str, str, str | None]]:
    with state.core.db.session() as session:
        rows = session.query(AuditEvent).filter(AuditEvent.action.like("auth.%")).all()
        return [(r.action, r.outcome, r.target) for r in rows]


def test_a_name_nobody_has_is_never_stored_as_typed(
    state: AppState, owner_secret: str, caplog: pytest.LogCaptureFixture
) -> None:
    """SEC1-004: it may be a password typed into the wrong box. Database and server log keep
    the first character and the length only; the owner's own name stays readable."""
    typo = "mat-khau-go-nham-2026"
    with caplog.at_level("INFO", logger="eve.audit"):
        for _ in range(state.settings.login_max_failures + 1):  # failures, then "locked"
            with pytest.raises((AuthenticationError, AccountLockedError)):
                state.auth.login(typo, "whatever-password", "", ip="203.0.113.12")
        with pytest.raises((RecoveryResetError, AccountLockedError)):
            state.auth.reset_password_with_recovery(
                typo, "AAAA-BBBB", "a new long password 2027", ip="203.0.113.13"
            )
    targets = _targets(state)
    assert all(typo not in (t or "") for _, _, t in targets)
    assert ("auth.login", "failure", "m…(21)") in targets
    assert ("auth.login", "locked", "m…(21)") in targets
    assert ("auth.password_recovery", "failure", "m…(21)") in targets
    logged = [str(getattr(r, "audit_target", "")) for r in caplog.records] + [
        r.getMessage() for r in caplog.records
    ]
    assert all(typo not in line for line in logged)
    _try(state, "wrong-password!", "203.0.113.14")
    assert ("auth.login", "failure", "trung") in _targets(state)


def test_old_raw_names_are_masked_at_start(state: AppState, owner_secret: str) -> None:
    """SEC1-004: rows written by v0.1.27 and older are cleaned once, real names stay."""
    audit = state.core.audit
    audit.record("auth.login", "failure", target="hunter2-is-my-password", ip="1.1.1.1")
    audit.record("auth.login", "locked", target="hunter2-is-my-password", ip="1.1.1.1")
    audit.record("auth.password_recovery", "failure", target="oops", ip="1.1.1.1")
    audit.record("auth.login", "failure", target="trung", ip="1.1.1.1")
    audit.record("secret.set", "failure", actor="trung", target="hunter2.key")
    assert state.auth.mask_unknown_names() == 3
    assert state.auth.mask_unknown_names() == 0
    with state.core.db.session() as session:
        rows = session.query(AuditEvent).filter(AuditEvent.ip == "1.1.1.1").all()
        targets = sorted(str(r.target) for r in rows)
        kept = session.query(AuditEvent).filter(AuditEvent.action == "secret.set").one().target
    assert targets == ["h…(22)", "h…(22)", "o…(4)", "trung"]
    assert kept == "hunter2.key"


def test_a_name_nobody_has_locks_like_a_real_account(state: AppState, owner_secret: str) -> None:
    """SEC1-005: "account temporarily locked" must not tell which sign-in names exist. A name
    nobody has gets that answer after as many failures, from as many addresses, as a real one."""
    limit = state.settings.login_account_max_failures

    def tries(name: str, base: str) -> list[str]:
        out = []
        for i in range(limit + 2):
            try:
                state.auth.login(name, "wrong-password!", "", ip=f"{base}.{i // 250}.{i % 250}")
                out.append("ok")
            except AccountLockedError as exc:
                out.append(f"locked:{exc.args[0]}")
            except AuthenticationError as exc:
                out.append(f"denied:{exc.args[0]}")
        return out

    real = tries("trung", "10.7")
    ghost = tries("nobody.here", "10.8")
    assert real == ghost
    assert real[limit - 1].startswith("denied")
    assert real[limit] == "locked:account temporarily locked"
    # The same holds for "Quên mật khẩu?".
    with pytest.raises(AccountLockedError, match="account temporarily locked"):
        state.auth.reset_password_with_recovery(
            "nobody.here", "AAAA-BBBB", "a new long password 2027", ip="10.9.0.1"
        )
    with pytest.raises(AccountLockedError, match="account temporarily locked"):
        state.auth.reset_password_with_recovery(
            "trung", "AAAA-BBBB", "a new long password 2027", ip="10.9.0.2"
        )
