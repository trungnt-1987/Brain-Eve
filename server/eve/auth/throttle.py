# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Per-client lockout for failed logins (SEC-01, ISO 27001 A.8.5).

A client IP that fails ``max_failures`` times in a row is locked for ``lockout_minutes``,
doubling on each repeat (up to x32). Locking the client rather than the account means a
stranger who knows the username cannot lock the owner out. The account itself is only
locked after a much higher number of failures from all clients together (see
``AuthService``), which still stops a slow attack spread over many IPs.

State is kept in memory: Eve v0 runs one process, and a restart clearing client locks is
acceptable because the account-wide counter is stored in the database. ``eve owner unlock``
runs in another process, so the server asks :meth:`LoginThrottle.forgive` to drop the locks made
before that command (QA1-001).

A try is *reserved* before the password is checked and settled afterwards (SEC1-003): requests
sent at the same moment cannot get more than ``max_failures`` checks out of one lock period.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta

MAX_LOCKOUT_EXPONENT = 5
MAX_TRACKED_CLIENTS = 10_000
#: A reserved try that was never settled (the request died half-way) stops counting after this.
RESERVE_SECONDS = 30


@dataclass
class _ClientState:
    failures: int = 0
    lockouts: int = 0
    locked_until: datetime | None = None
    #: When the last failure was counted (``forgive`` compares it with the unlock time).
    last_failure: datetime | None = None
    #: Tries being checked right now: when each was reserved.
    pending: list[datetime] = field(default_factory=list)


class LoginThrottle:
    """Thread-safe failure counter keyed by client IP."""

    def __init__(self, max_failures: int, lockout_minutes: int) -> None:
        self.max_failures = max_failures
        self.lockout_minutes = lockout_minutes
        self._clients: dict[str, _ClientState] = {}
        self._lock = threading.Lock()

    def wait_seconds(self, client: str, now: datetime) -> int:
        """Seconds until ``client`` may try again, or 0 if it is not locked."""
        with self._lock:
            state = self._clients.get(client)
            if state is None or state.locked_until is None or state.locked_until <= now:
                return 0
            return max(1, math.ceil((state.locked_until - now).total_seconds()))

    def reserve(self, client: str, now: datetime) -> int:
        """Take one of the tries ``client`` has left, before anything is checked.

        Returns 0 when the try may go on: settle it with :meth:`fail`, :meth:`success` or
        :meth:`release`. Otherwise the seconds to wait: the rest of the lock, or 1 while every
        try left is being checked by a request sent at the same moment.
        """
        with self._lock:
            state = self._clients.get(client)
            if state is not None and state.locked_until is not None and state.locked_until > now:
                return max(1, math.ceil((state.locked_until - now).total_seconds()))
            if state is None:
                if len(self._clients) >= MAX_TRACKED_CLIENTS:
                    self._prune(now)
                state = self._clients.setdefault(client, _ClientState())
            horizon = now - timedelta(seconds=RESERVE_SECONDS)
            state.pending = [at for at in state.pending if at > horizon]
            if state.failures + len(state.pending) >= self.max_failures:
                return 1
            state.pending.append(now)
            return 0

    def release(self, client: str) -> None:
        """Give a reserved try back: nothing wrong was typed (a code is still to come, the
        account itself is locked, the request could not be served)."""
        with self._lock:
            state = self._clients.get(client)
            if state is not None and state.pending:
                state.pending.pop(0)

    def fail(self, client: str, now: datetime) -> bool:
        """Record a failure (the reserved try, when there is one, is used up). Returns True
        when this failure locked the client."""
        with self._lock:
            if client not in self._clients and len(self._clients) >= MAX_TRACKED_CLIENTS:
                self._prune(now)
            state = self._clients.setdefault(client, _ClientState())
            if state.pending:
                state.pending.pop(0)
            state.last_failure = now
            if state.locked_until is not None and state.locked_until > now:
                # Already locked: a late failure neither restarts nor doubles the lock.
                return False
            state.failures += 1
            if state.failures < self.max_failures:
                return False
            factor = 2 ** min(state.lockouts, MAX_LOCKOUT_EXPONENT)
            state.locked_until = now + timedelta(minutes=self.lockout_minutes * factor)
            state.lockouts += 1
            state.failures = 0
            return True

    def success(self, client: str) -> None:
        """Forget a client after a successful login."""
        with self._lock:
            self._clients.pop(client, None)

    def reset(self) -> None:
        """Clear every client lock (``eve owner unlock`` in this process, tests)."""
        with self._lock:
            self._clients.clear()

    def forgive(self, before: datetime) -> None:
        """Forget every client whose last failure came before ``before``: the moment the
        administrator ran ``eve owner unlock``. A lock made after it stays."""
        with self._lock:
            for key in [
                key
                for key, state in self._clients.items()
                if state.last_failure is not None and state.last_failure <= before
            ]:
                del self._clients[key]

    def _prune(self, now: datetime) -> None:
        idle = [
            key
            for key, state in self._clients.items()
            if (state.locked_until is None or state.locked_until <= now) and not state.pending
        ]
        for key in idle:
            del self._clients[key]
        if len(self._clients) >= MAX_TRACKED_CLIENTS:  # all locked: drop the oldest entry
            del self._clients[next(iter(self._clients))]
