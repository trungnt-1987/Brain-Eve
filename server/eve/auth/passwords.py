# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Password hashing with Argon2id (SEC-01) and the password policy.

The policy (M9 PR9, round 12 S3): 12 to 256 characters, not trivially repetitive, not the
username, and not one of the passwords people pick most often. "Most often" is a short list
written for Eve (common words in English and Vietnamese, keyboard rows and number runs, each
with digits or symbols around it); it is not a copy of any published leak list.
"""

from __future__ import annotations

import re
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from eve.core.errors import EveError

MIN_LENGTH = 12
MAX_LENGTH = 256

_hasher = PasswordHasher()  # argon2id, RFC 9106 low-memory profile
#: A hash no password has: the settings of the real ones, zeros for the salt and the result. To
#: check it takes as long as a real check, and starting the server computes nothing (DEV1-11).
_DUMMY_HASH = (
    f"$argon2id$v=19$m={_hasher.memory_cost},t={_hasher.time_cost},p={_hasher.parallelism}"
    f"${'A' * 22}${'A' * 43}"
)


#: Words that make up most weak passwords. A password made only of these words (any number,
#: also written with look-alike digits like P@ssw0rd) with digits, symbols and spaces around
#: is refused, whatever its length.
COMMON_WORDS = frozenset(
    {
        # English
        "password",
        "passwd",
        "qwerty",
        "admin",
        "administrator",
        "welcome",
        "iloveyou",
        "letmein",
        "monkey",
        "dragon",
        "master",
        "sunshine",
        "princess",
        "football",
        "baseball",
        "superman",
        "batman",
        "shadow",
        "trustno",
        "secret",
        "changeme",
        "default",
        "login",
        "hello",
        "freedom",
        "whatever",
        "abc",
        "test",
        "user",
        "root",
        "guest",
        "computer",
        "internet",
        "starwars",
        "pokemon",
        # Vietnamese (no tones, as typed)
        "matkhau",
        "anhyeuem",
        "emyeuanh",
        "yeuem",
        "yeuanh",
        "vietnam",
        "hanoi",
        "saigon",
        "xinchao",
        "baomat",
        "quantri",
        # this product
        "eve",
        "eveone",
        "brain",
        "braineve",
        "javis",
    }
)
#: Keyboard rows and runs. A password made only of a piece of one of these (plus digits or
#: symbols around) is refused.
_RUNS = (
    "12345678901234567890",  # twice, so 123456789012 is a run too
    "09876543210987654321",
    "qwertyuiop",
    "poiuytrewq",
    "asdfghjkl",
    "lkjhgfdsa",
    "zxcvbnm",
    "mnbvcxz",
    "abcdefghijklmnopqrstuvwxyz",
    "1qaz2wsx3edc4rfv5tgb",
    "qazwsxedcrfvtgbyhn",
    "1q2w3e4r5t6y7u8i9o0p",
    "q1w2e3r4t5y6u7i8o9p0",
)
_NOT_LETTERS = re.compile(r"[^a-z]+")


class WeakPasswordError(EveError):
    """Password does not meet the policy. ``reason`` (in details) says which rule failed:
    ``length``, ``repetitive``, ``username``, ``common`` or ``same``."""

    code = "weak_password"


def _in_run(text: str) -> bool:
    """``text`` (4+ characters) is a piece of a keyboard row or a number run."""
    return len(text) >= 4 and any(text in run for run in _RUNS)


#: Digits and symbols people put in place of letters (P@ssw0rd, Qw3rty, Adm1n).
_LEET = (
    str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "@": "a", "5": "s", "$": "s", "7": "t"}),
    str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "@": "a", "5": "s", "$": "s", "7": "t"}),
)
_EDGE = re.compile(r"^[^a-z]+|[^a-z]+$")
_TAIL = re.compile(r"[^a-z]+$")


def _fold(text: str) -> str:
    """Lower case without Vietnamese tones (``mậtkhẩu`` is ``matkhau``; ``đ`` is ``d``)."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return plain.replace("đ", "d").replace("Đ", "D").casefold()


def _made_of_words(letters: str) -> bool:
    """``letters`` is one or more common words back to back (adminadmin, matkhauvietnam)."""
    if not letters:
        return False
    ends = [False] * (len(letters) + 1)
    ends[0] = True
    for stop in range(1, len(letters) + 1):
        ends[stop] = any(
            ends[start] and letters[start:stop] in COMMON_WORDS for start in range(stop)
        )
    return ends[-1]


def _letter_forms(lowered: str) -> set[str]:
    """The letters a password stands for: as typed, and with look-alike digits and symbols
    read as letters (in the middle only, or everywhere except a trailing number)."""
    forms = {_NOT_LETTERS.sub("", lowered)}
    core = _EDGE.sub("", lowered)
    head = _TAIL.sub("", lowered)
    for table in _LEET:
        forms.add(_NOT_LETTERS.sub("", core.translate(table)))
        forms.add(_NOT_LETTERS.sub("", head.translate(table)))
    forms.discard("")
    return forms


def is_common(password: str) -> bool:
    """True for passwords built from common words, a keyboard row or a number run."""
    lowered = _fold(password)
    compact = "".join(lowered.split())
    if _in_run(compact) or _in_run(re.sub(r"[^a-z0-9]+", "", compact)):
        return True
    if not _NOT_LETTERS.sub("", compact):
        # Digits and symbols only: refused when the digits are a run (12345678...).
        digits = re.sub(r"\D+", "", lowered)
        return len(set(digits)) <= 2 or _in_run(digits)
    # "Password123!", "P@ssw0rd2026", "matkhau@2026", "adminadminadmin1", "qwerty 123456":
    # the letters are common words or a run, and everything else is digits and symbols.
    return any(_in_run(f) or _made_of_words(f) for f in _letter_forms(compact))


def check_policy(password: str, username: str | None = None) -> None:
    """Length 12..256, not trivially repetitive, not containing the username, not common."""
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise WeakPasswordError(
            f"password must be {MIN_LENGTH} to {MAX_LENGTH} characters", reason="length"
        )
    if len(set(password)) < 5:
        raise WeakPasswordError("password is too repetitive", reason="repetitive")
    if username and username.lower() in password.lower():
        raise WeakPasswordError("password must not contain the username", reason="username")
    if is_common(password):
        raise WeakPasswordError("password is too common", reason="common")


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
