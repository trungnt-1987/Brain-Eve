# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
from __future__ import annotations

import pytest
from argon2 import extract_parameters
from argon2.exceptions import VerifyMismatchError

from eve.auth import passwords, totp
from tests.conftest import current_code


@pytest.mark.parametrize(
    "password", ["short", "a" * 300, "aaaaaaaaaaaaaaaa", "trung-is-the-owner-2026"]
)
def test_policy_rejects(password: str) -> None:
    with pytest.raises(passwords.WeakPasswordError):
        passwords.check_policy(password, "trung")


def test_hash_and_verify() -> None:
    hashed = passwords.hash_password("correct horse battery")
    assert hashed.startswith("$argon2id$")
    assert passwords.verify_password(hashed, "correct horse battery")
    assert not passwords.verify_password(hashed, "wrong")
    assert not passwords.verify_password("not-a-hash", "x")
    assert not passwords.needs_rehash(hashed)


def test_an_unknown_name_costs_a_full_check() -> None:
    """The stand-in hash is written, not computed at import (DEV1-11), with the settings of the
    real ones: a check that stopped at its form would tell which names exist."""
    real = extract_parameters(passwords.hash_password("correct horse battery"))
    assert extract_parameters(passwords._DUMMY_HASH) == real
    with pytest.raises(VerifyMismatchError):  # not InvalidHashError: argon2 ran to the end
        passwords._hasher.verify(passwords._DUMMY_HASH, "x")
    passwords.burn_time("x")


def test_totp_accepts_current_and_rejects_replay() -> None:
    secret = totp.new_secret()
    now = 1_800_000_000.0
    step = totp.verify(secret, current_code(secret, now), None, now)
    assert step == int(now // 30)
    assert totp.verify(secret, current_code(secret, now), step, now) is None


def test_totp_window_and_format() -> None:
    secret = totp.new_secret()
    now = 1_800_000_000.0
    assert totp.verify(secret, current_code(secret, now - 30), None, now) is not None
    assert totp.verify(secret, current_code(secret, now - 90), None, now) is None
    assert totp.verify(secret, "12ab56", None, now) is None
    assert totp.verify(secret, "123", None, now) is None
    code = current_code(secret, now)
    assert totp.verify(secret, f"{code[:3]} {code[3:]}", None, now) is not None


def test_provisioning_uri() -> None:
    uri = totp.provisioning_uri(totp.new_secret(), "trung")
    assert uri.startswith("otpauth://totp/Eve:trung?")
    assert "issuer=Eve" in uri
