# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Time-based one-time passwords, RFC 6238 (SEC-02)."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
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


# ---- recovery codes (v0.0.3 Đợt 5, 5B) ------------------------------------------------------

#: No 0/O/1/I/L, so a code copied by hand onto paper is typed back without mistakes.
RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
RECOVERY_COUNT = 10
#: Three groups of four (about 59 bits): long enough that a fast hash is safe to store.
RECOVERY_GROUPS = 3
RECOVERY_GROUP_LEN = 4


def new_recovery_codes(count: int = RECOVERY_COUNT) -> list[str]:
    """Fresh one-time codes such as ``ABCD-EFGH-JKMN``, shown to the owner once."""

    def group() -> str:
        return "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_GROUP_LEN))

    return ["-".join(group() for _ in range(RECOVERY_GROUPS)) for _ in range(count)]


def normalize_recovery(code: str) -> str | None:
    """The code as stored (upper case, no spaces or dashes), or None if it cannot be one."""
    cleaned = "".join(ch for ch in code.upper() if ch not in " -")
    if len(cleaned) != RECOVERY_GROUPS * RECOVERY_GROUP_LEN:
        return None
    if not set(cleaned) <= set(RECOVERY_ALPHABET):
        return None
    return cleaned


def hash_recovery(code: str, salt: str) -> str:
    """Salted SHA-256 of a normalized code. Codes are random, so a slow hash adds nothing."""
    return hashlib.sha256(f"eve-recovery:{salt}:{code}".encode("ascii")).hexdigest()


def store_recovery(codes: list[str]) -> str:
    """JSON for ``users.totp_recovery``: one salt and hash per code, never the code."""
    rows = []
    for code in codes:
        salt = secrets.token_hex(8)
        rows.append({"s": salt, "h": hash_recovery(normalize_recovery(code) or "", salt)})
    return json.dumps(rows, separators=(",", ":"))


def recovery_rows(raw: str | None) -> list[dict[str, str]]:
    """The stored rows; anything malformed counts as no codes."""
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return [
        row
        for row in data
        if isinstance(row, dict) and isinstance(row.get("s"), str) and isinstance(row.get("h"), str)
    ]


def use_recovery(raw: str | None, code: str) -> str | None:
    """The stored JSON without the matching code, or None when nothing matches.

    Every row is compared, so the time taken does not say which one matched.
    """
    cleaned = normalize_recovery(code)
    rows = recovery_rows(raw)
    if cleaned is None or not rows:
        return None
    match = -1
    for index, row in enumerate(rows):
        if hmac.compare_digest(hash_recovery(cleaned, row["s"]), row["h"]) and match < 0:
            match = index
    if match < 0:
        return None
    del rows[match]
    return json.dumps(rows, separators=(",", ":"))
