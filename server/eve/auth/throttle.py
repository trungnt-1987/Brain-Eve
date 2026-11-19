# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Per-client lockout for failed logins (SEC-01, ISO 27001 A.8.5).

A client IP that fails ``max_failures`` times in a row is locked for ``lockout_minutes``,
doubling on each repeat (up to x32). Locking the client rather than the account means a
stranger who knows the username cannot lock the owner out. The account itself is only
locked after a much higher number of failures from all clients together (see
``AuthService``), which still stops a slow attack spread over many IPs.

State is kept in memory: Eve v0 runs one process, and a restart clearing client locks is
acceptable because the account-wide counter is stored in the database.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

MAX_LOCKOUT_EXPONENT = 5
MAX_TRACKED_CLIENTS = 10_000


@dataclass
class _ClientState:
    failures: int = 0
    lockouts: int = 0
    locked_until: datetime | None = None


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

    def fail(self, client: str, now: datetime) -> bool:
        """Record a failure. Returns True when this failure locked the client."""
        with self._lock:
            if client not in self._clients and len(self._clients) >= MAX_TRACKED_CLIENTS:
                self._prune(now)
            state = self._clients.setdefault(client, _ClientState())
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

    def _prune(self, now: datetime) -> None:
        idle = [
            key
            for key, state in self._clients.items()
            if state.locked_until is None or state.locked_until <= now
        ]
        for key in idle:
            del self._clients[key]
        if len(self._clients) >= MAX_TRACKED_CLIENTS:  # all locked: drop the oldest entry
            del self._clients[next(iter(self._clients))]
