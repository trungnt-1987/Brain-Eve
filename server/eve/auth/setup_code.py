# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One-time setup code for the first owner account (v0.0.3 Đợt 1, D2, 05/12/2026).

The installer (or ``eve owner setup-code``) issues a code on the server; the person who will own
this Eve opens it in a browser, types the code, and picks their own name, password and TOTP, so
whoever ran the installer never learns them. ma_nguon-mau dropped its setup code (0.64.47) and
lets the first visitor create the account; here the form only opens with a valid code:

- 20 characters from a 31-letter alphabet (about 99 bits), shown once, stored only as SHA-256;
- valid for 24 hours, gone after the account is created, or after 5 wrong tries;
- of no use once an owner exists: the routes check that first.

The state is one JSON file in the data folder (mode 0600), so the CLI container and the server
share it without a migration. Every read-change-write holds an ``flock`` on a lock file next to
it (one kernel, so it holds across the two containers too): two wrong tries at once both count,
and a try that started before ``eve owner setup-code`` cannot write the old code back over the
new one (security review 05/12, L6).
"""

from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from eve.core.errors import EveError

FILE_NAME = "owner-setup.json"
LOCK_NAME = ".owner-setup.lock"
#: No 0/O, 1/I/L: the code is read off a terminal and typed on a phone.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LENGTH = 20
GROUP = 5
VALID_FOR = timedelta(hours=24)
MAX_TRIES = 5


class WrongSetupCodeError(EveError):
    """The code is wrong, used up or expired. One answer for all three, like a wrong login."""

    code = "wrong_setup_code"


@dataclass(frozen=True)
class SetupStatus:
    pending: bool
    expires_at: datetime | None


def _now() -> datetime:
    return datetime.now(UTC)


def normalize(code: str) -> str:
    """Upper case, without the dashes and spaces people type or paste."""
    return "".join(ch for ch in code.upper() if ch not in "- \t")


def _digest(code: str) -> str:
    return hashlib.sha256(f"eve-owner-setup:{normalize(code)}".encode()).hexdigest()


def format_code(code: str) -> str:
    return "-".join(code[i : i + GROUP] for i in range(0, len(code), GROUP))


class OwnerSetup:
    """The pending setup code, if any, in ``<data_dir>/owner-setup.json``."""

    def __init__(self, data_dir: Path, clock: Callable[[], datetime] = _now) -> None:
        self.path = data_dir / FILE_NAME
        self._clock = clock

    # ---- file ---------------------------------------------------------------------------
    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(
            self.path.with_name(LOCK_NAME),
            os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
        )
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _read(self) -> dict[str, object] | None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            # Unreadable or broken: treat as no code; a new one can be issued from the CLI.
            return None
        return raw if isinstance(raw, dict) else None

    def _write(self, doc: dict[str, object]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{FILE_NAME}.{secrets.token_hex(4)}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        os.replace(tmp, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def _live(self) -> dict[str, object] | None:
        doc = self._read()
        if not doc:
            return None
        try:
            expires = datetime.fromisoformat(str(doc["expires_at"]))
            tries = int(str(doc.get("tries", 0)))
        except (KeyError, ValueError):
            self.clear()
            return None
        if expires <= self._clock() or tries >= MAX_TRIES or not isinstance(doc.get("digest"), str):
            self.clear()
            return None
        return doc

    # ---- API ----------------------------------------------------------------------------
    def issue(self) -> tuple[str, datetime]:
        """A new code; any earlier one stops working. Returns the code (dashed) and its expiry."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
        expires = self._clock() + VALID_FOR
        with self._locked():
            self._write({"digest": _digest(code), "expires_at": expires.isoformat(), "tries": 0})
        return format_code(code), expires

    def status(self) -> SetupStatus:
        doc = self._live()
        if doc is None:
            return SetupStatus(False, None)
        return SetupStatus(True, datetime.fromisoformat(str(doc["expires_at"])))

    def check(self, code: str) -> None:
        """Raise :class:`WrongSetupCodeError` unless ``code`` is the live one. A wrong code counts
        as a try; the fifth wrong try ends the code."""
        with self._locked():
            doc = self._live()
            if doc is None:
                raise WrongSetupCodeError("the setup code is wrong or no longer valid")
            given = normalize(code)
            ok = len(given) == LENGTH and hmac.compare_digest(_digest(given), str(doc["digest"]))
            if not ok:
                tries = int(str(doc.get("tries", 0))) + 1
                if tries >= MAX_TRIES:
                    self.clear()
                else:
                    self._write({**doc, "tries": tries})
                raise WrongSetupCodeError("the setup code is wrong or no longer valid")
