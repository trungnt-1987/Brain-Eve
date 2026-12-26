# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Sign in to GitHub with a short code: the device flow of Eve's GitHub App (v0.1.0, B8), as in
ma_nguon-mau (``server/github_oauth.py``).

The page shows a short code and github.com/login/device; the owner types the code there and
allows the App; Eve polls GitHub until it hands over a user token. The client id is public
(the device flow is made for apps that cannot keep a secret); there is no client secret.

* One sign-in at a time, kept in memory only: the device code never reaches the browser, and a
  restart simply ends the sign-in.
* GitHub's own pace is kept: a poll that comes earlier than the interval GitHub gave answers
  "pending" without calling GitHub, so Eve never earns a ``slow_down``; when GitHub says
  ``slow_down`` the interval grows as it says.
* The flow can be cancelled, and ends at the expiry GitHub gave.
* Only github.com is called. The answers are read as data: the code shown and the page to type
  it on are checked before they are passed on.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from eve.core.tls import shared_tls

WEB = "https://github.com"
USER_AGENT = "Eve-One"
GRANT = "urn:ietf:params:oauth:grant-type:device_code"
TIMEOUT = 20.0
_USER_CODE = re.compile(r"^[A-Za-z0-9-]{4,20}$")
_CLIENT_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")


class DeviceFlowError(Exception):
    """The sign-in cannot go on. ``reason`` is a short code the page words itself:
    ``unreachable``, ``github_down``, ``disabled``, ``client``, ``denied``, ``expired``,
    ``not_started`` or ``other``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class _Pending:
    user_id: int
    device_code: str
    interval: int
    expires_at: float
    next_at: float


class DeviceFlow:
    def __init__(
        self,
        client_id: str,
        app_slug: str = "",
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client_id = client_id.strip() if _CLIENT_ID.fullmatch(client_id.strip()) else ""
        self.app_slug = app_slug.strip() if _SLUG.fullmatch(app_slug.strip()) else ""
        self._transport = transport
        self._clock = clock
        self._lock = threading.Lock()
        self._pending: _Pending | None = None

    def enabled(self) -> bool:
        """The button is shown only when a client id is set."""
        return bool(self.client_id)

    def install_url(self) -> str | None:
        """Where the owner picks the repositories the App may see (install it, or change it)."""
        return f"{WEB}/apps/{self.app_slug}/installations/new" if self.app_slug else None

    # ------------------------------------------------------------------ calls to GitHub
    def _post(self, path: str, data: dict[str, str]) -> dict[str, Any]:
        try:
            with httpx.Client(
                transport=self._transport,
                timeout=TIMEOUT,
                follow_redirects=False,
                verify=shared_tls(),
            ) as http:
                response = http.post(
                    WEB + path,
                    data=data,
                    headers={"Accept": "application/json", "User-Agent": USER_AGENT},
                )
        except httpx.HTTPError as exc:
            raise DeviceFlowError("unreachable") from exc
        if response.status_code >= 500:
            raise DeviceFlowError("github_down")
        try:
            body = response.json()
        except ValueError as exc:
            raise DeviceFlowError("other") from exc
        return body if isinstance(body, dict) else {}

    @staticmethod
    def _reason(code: str) -> str:
        return {
            "access_denied": "denied",
            "expired_token": "expired",  # nosec B105  # a device-flow status word, no password
            "device_flow_disabled": "disabled",
            "incorrect_client_credentials": "client",
        }.get(code, "other")

    # ------------------------------------------------------------------ the flow
    def start(self, user_id: int) -> dict[str, Any]:
        """Ask GitHub for a code. Returns what the page shows (never the device code)."""
        if not self.enabled():
            raise DeviceFlowError("client")
        body = self._post("/login/device/code", {"client_id": self.client_id})
        if body.get("error"):
            raise DeviceFlowError(self._reason(str(body["error"])))
        device, user = str(body.get("device_code") or ""), str(body.get("user_code") or "")
        if not device or not _USER_CODE.fullmatch(user):
            raise DeviceFlowError("other")
        interval = _bounded(body.get("interval"), 5, 1, 60)
        expires = _bounded(body.get("expires_in"), 900, 60, 3600)
        now = self._clock()
        with self._lock:
            self._pending = _Pending(user_id, device, interval, now + expires, now + interval)
        # Only GitHub's own page is offered, whatever the answer said.
        return {
            "user_code": user,
            "verification_uri": f"{WEB}/login/device",
            "interval": interval,
            "expires_in": expires,
        }

    def poll(self, user_id: int) -> tuple[str, str | None]:
        """One poll: ``("pending", None)``, ``("done", access_token)`` or raises
        :class:`DeviceFlowError`. A poll that comes too early does not reach GitHub."""
        with self._lock:
            pending = self._pending
        if pending is None or pending.user_id != user_id:
            raise DeviceFlowError("not_started")
        now = self._clock()
        if now > pending.expires_at:
            self.cancel(user_id)
            raise DeviceFlowError("expired")
        with self._lock:
            # Only one poll at a time reaches GitHub: the next one has to wait its turn.
            if self._pending is not pending or now < pending.next_at:
                return "pending", None
            pending.next_at = now + pending.interval
        try:
            body = self._post(
                "/login/oauth/access_token",
                {
                    "client_id": self.client_id,
                    "device_code": pending.device_code,
                    "grant_type": GRANT,
                },
            )
        except DeviceFlowError:
            # A moment without network is not the end of the sign-in: try again next time.
            self._later(pending, now, pending.interval)
            return "pending", None
        error = str(body.get("error") or "")
        if error in {"authorization_pending", "slow_down"}:
            interval = pending.interval
            if error == "slow_down":
                interval = max(
                    pending.interval + 5,
                    _bounded(body.get("interval"), pending.interval + 5, 1, 120),
                )
            self._later(pending, now, interval)
            return "pending", None
        if error:
            self.cancel(user_id)
            raise DeviceFlowError(self._reason(error))
        token = str(body.get("access_token") or "")
        if not token:
            self._later(pending, now, pending.interval)
            return "pending", None
        with self._lock:
            # A sign-in that was cancelled or replaced while GitHub was answering stores nothing.
            if self._pending is not pending:
                raise DeviceFlowError("not_started")
            self._pending = None
        return "done", token

    def _later(self, pending: _Pending, now: float, interval: int) -> None:
        with self._lock:
            if self._pending is pending:
                pending.interval = interval
                pending.next_at = now + interval

    def cancel(self, user_id: int | None = None) -> None:
        with self._lock:
            if self._pending is not None and user_id in (None, self._pending.user_id):
                self._pending = None

    def waiting(self) -> bool:
        with self._lock:
            return self._pending is not None


def _bounded(value: object, default: int, low: int, high: int) -> int:
    try:
        number = int(str(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))
