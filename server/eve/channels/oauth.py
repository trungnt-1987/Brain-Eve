# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Connect Zalo OA and Messenger with a sign-in button (v0.1.0, as in ma_nguon-mau).

Before v0.1.0 the owner copied an access token and a refresh token from Zalo's API Explorer, or
made a Messenger verify token with openssl, pasted a Page token and registered the webhook by
hand. Now the owner types only the app's id and secret (and, for Zalo, the OA secret key), clicks
the button, allows Eve on the platform's own page, and Eve does the rest:

* **Zalo OA** (OAuth v4 with PKCE): the code is exchanged for the access and refresh tokens and
  Eve reads the OA's name. The webhook address and the OA secret key are still set in the Zalo
  app (Zalo has no API for them).
* **Messenger** (Facebook Login): the code becomes a long-lived user token, which lists the Pages
  the owner manages; a Page token read with it does not expire. For the Page the owner picks, Eve
  makes the verify token itself, subscribes the app to the Page and registers the webhook.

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

import asyncio
import base64
import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import urlencode

import httpx

from eve.channels.base import ChannelError
from eve.channels.messenger import GRAPH
from eve.channels.zalo_oa import TOKEN_URL as ZALO_TOKEN_URL
from eve.core.errors import EveError, NotFoundError

if TYPE_CHECKING:
    from eve.channels.service import ChannelService, ChannelView

logger = logging.getLogger(__name__)

#: Channels that connect with a sign-in button.
OAUTH_CHANNELS = ("zalo_oa", "messenger")
#: Path the platform sends the browser back to; the same for every Brain (found by ``state``).
CALLBACK_PATH = "/api/channels/oauth-callback/{channel}"
GRANT_TTL = 600.0
MAX_GRANTS = 5
HTTP_TIMEOUT = 20.0

ZALO_PERMISSION_URL = "https://oauth.zaloapp.com/v4/oa/permission"
ZALO_OA_INFO_URL = "https://openapi.zalo.me/v2.0/oa/getoa"
FACEBOOK_DIALOG = "https://www.facebook.com"
#: Only what Eve needs to answer the owner on one Page: list the Pages, send and receive
#: messages, subscribe the app to the Page. business_management lists Pages that belong to a
#: business portfolio.
MESSENGER_SCOPES = (
    "pages_show_list",
    "pages_messaging",
    "pages_manage_metadata",
    "business_management",
)
MESSENGER_FIELDS = "messages,messaging_postbacks"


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


class PageLink(Protocol):
    """Who registers a Page at Meta (:class:`eve.meta.hub.MetaHub`): the Pages of an app share
    one webhook, so the channel must not point it at itself."""

    def check_free(self, page_id: str) -> None: ...

    async def link_channel(
        self, page_id: str, name: str, token: str, app_id: str, app_secret: str
    ) -> None: ...


class ChannelOAuth:
    """Sign-ins of one Brain's channels."""

    def __init__(
        self, service: ChannelService, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._service = service
        self._transport = transport
        self._grants: dict[str, Grant] = {}
        #: Set by :class:`eve.state.AppState` (v0.1.3).
        self.page_link: PageLink | None = None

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
                transport=self._transport, timeout=HTTP_TIMEOUT, follow_redirects=False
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
        if channel == "zalo_oa":
            grant.verifier, challenge = pkce_pair()
            query = {
                "app_id": app_id,
                "redirect_uri": redirect,
                "code_challenge": challenge,
                "state": state,
            }
            url = f"{ZALO_PERMISSION_URL}?{urlencode(query)}"
        else:
            version = self._service.settings.messenger_graph_version
            # The app id and secret must belong together before Facebook is opened.
            await self._call(
                "GET",
                f"{GRAPH}/{version}/{app_id}",
                params={"fields": "id,name"},
                headers={"Authorization": f"Bearer {app_id}|{app_secret}"},
                what="Facebook app",
            )
            query = {
                "client_id": app_id,
                "redirect_uri": redirect,
                "state": state,
                "response_type": "code",
                "scope": ",".join(MESSENGER_SCOPES),
                "auth_type": "rerequest",
            }
            url = f"{FACEBOOK_DIALOG}/{version}/dialog/oauth?{urlencode(query)}"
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
            if channel == "zalo_oa":
                await self._zalo_exchange(grant, code)
            else:
                await self._facebook_exchange(grant, code)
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

    async def _facebook_exchange(self, grant: Grant, code: str) -> None:
        version = self._service.settings.messenger_graph_version
        redirect = self.redirect_url(grant.channel) or ""
        short = await self._call(
            "GET",
            f"{GRAPH}/{version}/oauth/access_token",
            params={
                "client_id": grant.app_id,
                "client_secret": grant.app_secret,
                "redirect_uri": redirect,
                "code": code,
            },
            what="Facebook",
        )
        short_token = short.get("access_token")
        if not isinstance(short_token, str) or not short_token:
            raise OAuthError("Facebook: no token in the answer")
        # A long-lived user token gives Page tokens that do not expire; never go on without it.
        long = await self._call(
            "GET",
            f"{GRAPH}/{version}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": grant.app_id,
                "client_secret": grant.app_secret,
                "fb_exchange_token": short_token,
            },
            what="Facebook",
        )
        user_token = long.get("access_token")
        if not isinstance(user_token, str) or not user_token:
            raise OAuthError("Facebook: no long-lived token in the answer")
        proof = hmac.new(grant.app_secret.encode(), user_token.encode(), hashlib.sha256)
        accounts = await self._call(
            "GET",
            f"{GRAPH}/{version}/me/accounts",
            params={
                "fields": "id,name,access_token",
                "limit": "100",
                "appsecret_proof": proof.hexdigest(),
            },
            headers={"Authorization": f"Bearer {user_token}"},
            what="Facebook Pages",
        )
        pages = []
        for item in accounts.get("data") or []:
            if not isinstance(item, dict):
                continue
            page_id, token = str(item.get("id") or ""), item.get("access_token")
            if page_id.isdigit() and isinstance(token, str) and token:
                pages.append({"id": page_id, "name": str(item.get("name") or "")[:120]})
                grant.tokens[page_id] = token
        if not pages:
            raise OAuthError("Facebook: no Page was shared with Eve; allow at least one Page")
        grant.pages = pages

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
        if channel == "zalo_oa":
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
        else:
            view = await self._finish_messenger(grant, page_id, actor)
            self._grants.pop(state, None)
        self._service.audit.record("channel.oauth.finish", "success", actor=actor, target=channel)
        return view

    def _store(self, adapter: Any, values: dict[str, str], actor: str | None) -> None:
        self._service.secrets.replace_many(
            {adapter.secret_name(k): v for k, v in values.items()}, actor=actor
        )

    async def _finish_messenger(
        self, grant: Grant, page_id: str | None, actor: str | None
    ) -> ChannelView:
        page = next((p for p in grant.pages if p["id"] == (page_id or "")), None)
        if page is None:
            raise OAuthError("pick one of the Pages listed")
        if self.page_link is not None:
            await asyncio.to_thread(self.page_link.check_free, page["id"])
        page_token = grant.tokens[page["id"]]
        adapter = self._service.adapter("messenger")
        self._service.check_secret(adapter.secret_name("app_secret"), grant.app_secret)
        verify_token = secrets.token_hex(24)
        self._store(
            adapter,
            {
                "app_id": grant.app_id,
                "app_secret": grant.app_secret,
                "page_id": page["id"],
                "page_token": page_token,
                "verify_token": verify_token,
            },
            actor,
        )
        was_on = self._service.get("messenger").enabled
        # On first: Meta checks the webhook (GET handshake) while the subscription is made.
        view = self._service.set_enabled("messenger", True, actor=actor)
        try:
            if self.page_link is not None:
                await self.page_link.link_channel(
                    page["id"], page["name"], page_token, grant.app_id, grant.app_secret
                )
            else:
                await self._subscribe(grant, page["id"], page_token, verify_token, view)
        except EveError:
            if not was_on:
                self._service.set_enabled("messenger", False, actor=actor)
            raise
        return self._service.get("messenger")

    async def _subscribe(
        self, grant: Grant, page_id: str, page_token: str, verify_token: str, view: ChannelView
    ) -> None:
        if not view.webhook_url:
            raise OAuthError("Eve needs a public HTTPS address before connecting")
        version = self._service.settings.messenger_graph_version
        await self._call(
            "POST",
            f"{GRAPH}/{version}/{grant.app_id}/subscriptions",
            data={
                "object": "page",
                "callback_url": view.webhook_url,
                "fields": MESSENGER_FIELDS,
                "include_values": "true",
                "verify_token": verify_token,
                "access_token": f"{grant.app_id}|{grant.app_secret}",
            },
            what="Facebook webhook",
        )
        await self._call(
            "POST",
            f"{GRAPH}/{version}/{page_id}/subscribed_apps",
            data={"subscribed_fields": MESSENGER_FIELDS},
            headers={"Authorization": f"Bearer {page_token}"},
            what="Facebook Page",
        )
