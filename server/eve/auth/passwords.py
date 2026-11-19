# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Password hashing with Argon2id (SEC-01)."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from eve.core.errors import EveError

MIN_LENGTH = 12
MAX_LENGTH = 256

_hasher = PasswordHasher()  # argon2id, RFC 9106 low-memory profile
_DUMMY_HASH = _hasher.hash("eve-timing-equaliser-not-a-real-password")


class WeakPasswordError(EveError):
    """Password does not meet the policy."""

    code = "weak_password"


def check_policy(password: str, username: str | None = None) -> None:
    """Length 12..256, not trivially repetitive, not containing the username."""
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise WeakPasswordError(f"password must be {MIN_LENGTH} to {MAX_LENGTH} characters")
    if len(set(password)) < 5:
        raise WeakPasswordError("password is too repetitive")
    if username and username.lower() in password.lower():
        raise WeakPasswordError("password must not contain the username")


def hash_password(password: str) -> str:
    """Return an encoded Argon2id hash."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Constant-time verification. Never raises on a wrong password."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when hashing parameters changed since the hash was made."""
    return _hasher.check_needs_rehash(password_hash)


def burn_time(password: str) -> None:
    """Spend the same time as a real check, so unknown users are not distinguishable."""
    verify_password(_DUMMY_HASH, password)
