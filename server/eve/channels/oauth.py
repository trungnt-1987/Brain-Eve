# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Connect Zalo OA with a sign-in button (v0.1.0, as in ma_nguon-mau).

Before v0.1.0 the owner copied an access token and a refresh token from Zalo's API Explorer.
Now the owner types only the app's id and secret and the OA secret key, clicks the button, allows
Eve on the platform's own page, and Eve does the rest:

* **Zalo OA** (OAuth v4 with PKCE): the code is exchanged for the access and refresh tokens and
  Eve reads the OA's name. The webhook address and the OA secret key are still set in the Zalo
  app (Zalo has no API for them).

Facebook Pages are connected on the Meta card (:mod:`eve.meta`) and only the customer Chatbots use
them: since v0.1.14 there is no owner channel on Messenger.

Safety:

* The sign-in starts only from the signed-in owner's session, after the password or PIN
  (step-up, at the route). ``state`` is random, single use and lives 10 minutes.
* The platform sends the browser back without Eve's session cookie (it is SameSite=strict), so
  the callback only exchanges the code and keeps the result in memory. Finishing needs the same
  session that started, so a stolen ``state`` alone gives nothing.
* Tokens stay in memory until finish writes them to the encrypted secret store; they never
  appear in a response, a log line or an address Eve builds.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

from eve.channels.base import ChannelError
from eve.channels.zalo_oa import TOKEN_URL as ZALO_TOKEN_URL
from eve.core.errors import NotFoundError
from eve.core.tls import shared_tls

if TYPE_CHECKING:
    from eve.channels.service import ChannelService, ChannelView

logger = logging.getLogger(__name__)

#: Channels that connect with a sign-in button.
OAUTH_CHANNELS = ("zalo_oa",)
#: Path the platform sends the browser back to; the same for every Brain (found by ``state``).
CALLBACK_PATH = "/api/channels/oauth-callback/{channel}"
GRANT_TTL = 600.0
MAX_GRANTS = 5
HTTP_TIMEOUT = 20.0

ZALO_PERMISSION_URL = "https://oauth.zaloapp.com/v4/oa/permission"
ZALO_OA_INFO_URL = "https://openapi.zalo.me/v2.0/oa/getoa"


class OAuthError(ChannelError):
    """The sign-in could not go on (shown to the owner)."""

    code = "channel_oauth"


@dataclass
class Grant:
    """One sign-in in progress (memory only)."""

    channel: str
    session_hash: str
    created: float
    app_id: str
    app_secret: str
    oa_secret_key: str = ""
    verifier: str = ""
    status: str = "waiting"  # waiting | ready | failed
    error: str = ""
    name: str = ""
    tokens: dict[str, str] = field(default_factory=dict)
    pages: list[dict[str, str]] = field(default_factory=list)


def _session_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


def pkce_pair() -> tuple[str, str]:
    """(verifier, S256 challenge), RFC 7636."""
    verifier = secrets.token_urlsafe(48)[:64]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _clean(value: str | None, limit: int = 256) -> str:
    return (value or "").strip()[:limit]


def _platform_message(payload: Any) -> str:
    """The reason a platform gives in its error body, never a token."""
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    if isinstance(error, dict):  # Graph: {"error": {"message": ..., "code": ...}}
        return str(error.get("message") or "")[:200]
    for key in ("error_description", "error_name", "message"):
        if isinstance(payload.get(key), str) and payload[key]:
            return str(payload[key])[:200]
    return ""


class ChannelOAuth:
    """Sign-ins of one Brain's channels."""

    def __init__(
        self, service: ChannelService, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._service = service
        self._transport = transport
        self._grants: dict[str, Grant] = {}

    # -- helpers -----------------------------------------------------------------------------

    def redirect_url(self, channel: str) -> str | None:
        """Where the platform sends the browser back; None without a public HTTPS address."""
        base = self._service.public_url()
        if not base or not base.startswith("https://"):
            return None
        return base + CALLBACK_PATH.format(channel=channel)

    def _purge(self, now: float) -> None:
        for state, grant in list(self._grants.items()):
            if now - grant.created > GRANT_TTL:
                del self._grants[state]

    def waiting_for(self, state: str) -> bool:
        """Whether a sign-in of this Brain waits for ``state``."""
        self._purge(time.time())
        return bool(state) and state in self._grants

    def _mine(self, channel: str, session_id: str) -> tuple[str, Grant]:
        self._purge(time.time())
        mine = _session_hash(session_id)
        for state, grant in self._grants.items():
            if grant.channel == channel and hmac.compare_digest(grant.session_hash, mine):
                return state, grant
        raise NotFoundError("no sign-in in progress; click the button again")

    async def _call(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        what: str,
    ) -> dict[str, Any]:
        label = what
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=HTTP_TIMEOUT,
                follow_redirects=False,
                verify=shared_tls(),
            ) as client:
                response = await client.request(
                    method, url, params=params, data=data, headers=headers
                )
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
            logger.warning("channel sign-in: %s failed (%s)", label, type(exc).__name__)
            raise OAuthError(f"{label}: cannot reach the platform") from None
        try:
            payload = response.json()
        except ValueError:
            payload = None
        reason = _platform_message(payload)
        zalo_error = isinstance(payload, dict) and payload.get("error") not in (None, 0, "0")
        if response.status_code >= 400 or not isinstance(payload, dict) or zalo_error:
            logger.warning("channel sign-in: %s refused (HTTP %s)", label, response.status_code)
            raise OAuthError(f"{label}: " + (reason or f"refused (HTTP {response.status_code})"))
        return payload

    # -- start -------------------------------------------------------------------------------

    async def start(
        self,
        channel: str,
        session_id: str,
        *,
        app_id: str | None,
        app_secret: str | None,
        oa_secret_key: str | None = None,
        actor: str | None,
    ) -> str:
        """Begin a sign-in and return the platform page to open. Empty fields fall back to the
        values stored before, so connecting again needs no typing."""
        if channel not in OAUTH_CHANNELS:
            raise NotFoundError("this channel has no sign-in button")
        adapter = self._service.adapter(channel)
        redirect = self.redirect_url(channel)
        if redirect is None:
            raise OAuthError("Eve needs a public HTTPS address before connecting")
        app_id = _clean(app_id) or (adapter.secret("app_id") or "")
        app_secret = _clean(app_secret) or (adapter.secret("app_secret") or "")
        if not app_id.isdigit() or len(app_id) > 32:
            raise OAuthError("App ID must be the digits shown on the app's page")
        if not 16 <= len(app_secret) <= 128 or not app_secret.isascii() or " " in app_secret:
            raise OAuthError("the App secret does not look right; copy it again")
        now = time.time()
        self._purge(now)
        mine = _session_hash(session_id)
        for state, grant in list(self._grants.items()):  # one sign-in per channel and session
            if grant.channel == channel and grant.session_hash == mine:
                del self._grants[state]
        if len(self._grants) >= MAX_GRANTS:
            raise OAuthError("too many sign-ins at once; wait a few minutes")
        state = secrets.token_urlsafe(32)
        grant = Grant(
            channel=channel,
            session_hash=mine,
            created=now,
            app_id=app_id,
            app_secret=app_secret,
            oa_secret_key=_clean(oa_secret_key) or (adapter.secret("oa_secret_key") or ""),
        )
        grant.verifier, challenge = pkce_pair()
        query = {
            "app_id": app_id,
            "redirect_uri": redirect,
            "code_challenge": challenge,
            "state": state,
        }
        url = f"{ZALO_PERMISSION_URL}?{urlencode(query)}"
        self._grants[state] = grant
        self._service.audit.record("channel.oauth.start", "success", actor=actor, target=channel)
        return url

    # -- callback ----------------------------------------------------------------------------

    async def callback(self, channel: str, state: str, code: str, error: str = "") -> None:
        """The platform sent the browser back: exchange the code (no session here)."""
        self._purge(time.time())
        grant = self._grants.get(state)
        if grant is None or grant.channel != channel or grant.status != "waiting":
            raise OAuthError("this sign-in has expired; click the button again")
        if error or not code:
            grant.status, grant.error = "failed", "cancelled"
            self._service.audit.record("channel.oauth.callback", "failure", target=channel)
            return
        try:
            await self._zalo_exchange(grant, code)
        except OAuthError as exc:
            grant.status, grant.error = "failed", exc.message
            self._service.audit.record("channel.oauth.callback", "failure", target=channel)
            return
        grant.status = "ready"
        self._service.audit.record("channel.oauth.callback", "success", target=channel)

    async def _zalo_exchange(self, grant: Grant, code: str) -> None:
        result = await self._call(
            "POST",
            ZALO_TOKEN_URL,
            data={
                "app_id": grant.app_id,
                "code": code,
                "grant_type": "authorization_code",
                "code_verifier": grant.verifier,
            },
            headers={"secret_key": grant.app_secret},
            what="Zalo",
        )
        access, refresh = result.get("access_token"), result.get("refresh_token")
        if not isinstance(access, str) or not isinstance(refresh, str) or not access or not refresh:
            raise OAuthError("Zalo: no token in the answer")
        grant.tokens = {"access_token": access, "refresh_token": refresh}
        try:
            info = await self._call(
                "GET", ZALO_OA_INFO_URL, headers={"access_token": access}, what="Zalo OA"
            )
            data = info.get("data")
            grant.name = str(data.get("name") or "")[:120] if isinstance(data, dict) else ""
        except OAuthError:
            grant.name = ""  # the tokens work; the name is only shown

    # -- status, finish, cancel --------------------------------------------------------------

    def status(self, channel: str, session_id: str) -> dict[str, Any]:
        """This session's sign-in, without any token."""
        try:
            _, grant = self._mine(channel, session_id)
        except NotFoundError:
            return {"status": "none", "name": "", "pages": [], "error": ""}
        return {
            "status": grant.status,
            "name": grant.name,
            "pages": list(grant.pages),
            "error": grant.error,
        }

    def cancel(self, channel: str, session_id: str) -> None:
        """Forget this session's sign-in."""
        try:
            state, _ = self._mine(channel, session_id)
        except NotFoundError:
            return
        self._grants.pop(state, None)

    async def finish(
        self, channel: str, session_id: str, *, page_id: str | None, actor: str | None
    ) -> ChannelView:
        """Store what the sign-in gave and connect the channel."""
        state, grant = self._mine(channel, session_id)
        if grant.status != "ready":
            raise OAuthError("the sign-in is not finished on the platform yet")
        adapter = self._service.adapter(channel)
        self._service.check_secret(adapter.secret_name("app_id"), grant.app_id)
        values = {
            "app_id": grant.app_id,
            "app_secret": grant.app_secret,
            "access_token": grant.tokens["access_token"],
            "refresh_token": grant.tokens["refresh_token"],
        }
        if grant.oa_secret_key:
            values["oa_secret_key"] = grant.oa_secret_key
        self._store(adapter, values, actor)
        self._grants.pop(state, None)
        view = self._service.get(channel)
        if not view.enabled and not view.missing_secrets:
            view = self._service.set_enabled(channel, True, actor=actor)
        self._service.audit.record("channel.oauth.finish", "success", actor=actor, target=channel)
        return view

    def _store(self, adapter: Any, values: dict[str, str], actor: str | None) -> None:
        self._service.secrets.replace_many(
            {adapter.secret_name(k): v for k, v in values.items()}, actor=actor
        )
