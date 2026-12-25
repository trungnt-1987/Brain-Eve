# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One-time setup code for the first owner account (v0.0.3 Đợt 1, D2, 05/12/2026).

The installer (or ``eve owner setup-code``) issues a code on the server; the person who will own
this Eve opens it in a browser, types the code, and picks their own name, password and TOTP, so
whoever ran the installer never learns them. ma_nguon-mau dropped its setup code (0.64.47) and
lets the first visitor create the account; here the form only opens with a valid code:

- 20 characters from a 31-letter alphabet (about 99 bits), shown once, stored only as SHA-256;
- valid for 24 hours, gone after the account is created;
- of no use once an owner exists: the routes check that first.

Wrong tries never end the code (SEC1-002: until v0.1.27 five of them did, so anyone who could
reach the web port could cancel every code the administrator issued, without signing in). They
count against the address they come from, as wrong passwords do at sign-in
(``setup_routes.check_setup_code``); with about 99 bits nothing can be guessed that way.

The state is one JSON file in the data folder (mode 0600), so the CLI container and the server
share it without a migration. Every read-change-write holds an ``flock`` on a lock file next to
it (one kernel, so it holds across the two containers too).
"""

from __future__ import annotations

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

from eve.core import hostos
from eve.core.errors import EveError

FILE_NAME = "owner-setup.json"
LOCK_NAME = ".owner-setup.lock"
#: No 0/O, 1/I/L: the code is read off a terminal and typed on a phone.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LENGTH = 20
GROUP = 5
VALID_FOR = timedelta(hours=24)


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
        fd = hostos.open_fd(
            self.path.with_name(LOCK_NAME),
            os.O_RDWR | os.O_CREAT | hostos.O_NOFOLLOW | hostos.O_CLOEXEC,
            0o600,
        )
        try:
            hostos.lock(fd)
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
        fd = hostos.open_fd(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh)
        hostos.replace(tmp, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def _live(self) -> dict[str, object] | None:
        doc = self._read()
        if not doc:
            return None
        try:
            expires = datetime.fromisoformat(str(doc["expires_at"]))
        except (KeyError, ValueError):
            self.clear()
            return None
        if expires <= self._clock() or not isinstance(doc.get("digest"), str):
            self.clear()
            return None
        return doc

    # ---- API ----------------------------------------------------------------------------
    def issue(self) -> tuple[str, datetime]:
        """A new code; any earlier one stops working. Returns the code (dashed) and its expiry."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
        expires = self._clock() + VALID_FOR
        with self._locked():
            self._write({"digest": _digest(code), "expires_at": expires.isoformat()})
        return format_code(code), expires

    def fingerprint(self) -> str:
        """A short name for the code that is waiting ("none" without one). It changes with every
        new code, so the wrong tries counted against an address start again from zero when the
        administrator issues a new code."""
        doc = self._live()
        return str(doc["digest"])[:12] if doc else "none"

    def status(self) -> SetupStatus:
        doc = self._live()
        if doc is None:
            return SetupStatus(False, None)
        return SetupStatus(True, datetime.fromisoformat(str(doc["expires_at"])))

    def check(self, code: str) -> None:
        """Raise :class:`WrongSetupCodeError` unless ``code`` is the live one. The code stays
        valid whatever is typed (see the module text)."""
        with self._locked():
            doc = self._live()
            if doc is None:
                raise WrongSetupCodeError("the setup code is wrong or no longer valid")
            given = normalize(code)
            ok = len(given) == LENGTH and hmac.compare_digest(_digest(given), str(doc["digest"]))
            if not ok:
                raise WrongSetupCodeError("the setup code is wrong or no longer valid")
