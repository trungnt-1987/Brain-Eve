# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Time-based one-time passwords, RFC 6238 (SEC-02)."""

from __future__ import annotations

import time

import pyotp

ISSUER = "Eve"
PERIOD = 30
DIGITS = 6
VALID_WINDOW = 1  # accept the previous and next 30 s step for clock drift


def new_secret() -> str:
    """Random base32 secret (160 bits)."""
    return pyotp.random_base32(32)


def provisioning_uri(secret: str, username: str) -> str:
    """``otpauth://`` URI for authenticator apps (Google/Microsoft Authenticator, 2FAS)."""
    return pyotp.TOTP(secret, digits=DIGITS, interval=PERIOD).provisioning_uri(
        name=username, issuer_name=ISSUER
    )


def verify(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """Check ``code``. Returns the matched time step, or None.

    A step that is not newer than ``last_step`` is rejected, so a code cannot be replayed.
    """
    code = code.strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    now = time.time() if now is None else now
    totp = pyotp.TOTP(secret, digits=DIGITS, interval=PERIOD)
    current = int(now // PERIOD)
    for offset in range(-VALID_WINDOW, VALID_WINDOW + 1):
        step = current + offset
        if last_step is not None and step <= last_step:
            continue
        if pyotp.utils.strings_equal(totp.at(step * PERIOD), code):
            return step
    return None


def current_code(secret: str, now: float | None = None) -> str:
    """Code for ``now`` (used by tests and the CLI self-check)."""
    return pyotp.TOTP(secret, digits=DIGITS, interval=PERIOD).at(
        time.time() if now is None else now
    )
