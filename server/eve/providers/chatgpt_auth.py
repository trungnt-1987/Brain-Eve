# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Đăng nhập ChatGPT (M12 D2-11, anh Trung chọn "Làm giống bản mẫu" 03/12).

The ChatGPT card signs in with the owner's ChatGPT account instead of an API key, the way
ma_nguon-mau does: the device-code flow of OpenAI's Codex CLI, with Codex's public client id.
Eve asks auth.openai.com for a short code, the owner types it at auth.openai.com/codex/device
while signed in to ChatGPT, and Eve then receives an access token and a refresh token.

**Not yet an official way in.** OpenAI made this sign-in for its own Codex apps. It may stop
working, or be refused for an account, whenever OpenAI changes it; the page says so.

Security:
- Every address is fixed here (auth.openai.com); nothing comes from the page or a setting.
- The tokens go to the encrypted secret store as one compact JSON value and never to the page,
  a log or an error message. Error bodies from OpenAI are never shown.
- A refresh token is spent when used (OpenAI rotates it), so refreshing happens under one lock
  per account and the new pair is written before the next call can read the old one.
- One sign-in runs at a time; it ends by itself after 15 minutes.

Written for Eve from the behaviour described in ma_nguon-mau; no code copied.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from eve.core.errors import EveError
from eve.core.tls import shared_tls
from eve.providers.base import ProviderError

logger = logging.getLogger(__name__)

#: Codex CLI's public OAuth client id (the same one ma_nguon-mau uses).
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
AUTH_BASE = "https://auth.openai.com"
USERCODE_URL = f"{AUTH_BASE}/api/accounts/deviceauth/usercode"
DEVICE_TOKEN_URL = f"{AUTH_BASE}/api/accounts/deviceauth/token"
TOKEN_URL = f"{AUTH_BASE}/oauth/token"
REDIRECT_URI = f"{AUTH_BASE}/deviceauth/callback"
#: Where the owner types the code.
VERIFY_URL = f"{AUTH_BASE}/codex/device"
#: The browser sign-in (M12 D2-39, as in ma_nguon-mau 0.692.0): OpenAI's sign-in page, which
#: sends the browser on to the address Codex CLI registered. Nothing listens there: the owner
#: copies that address (the page does not load) and pastes it into Eve.
AUTHORIZE_URL = f"{AUTH_BASE}/oauth/authorize"
BROWSER_REDIRECT_URI = "http://localhost:1455/auth/callback"
#: The scopes Codex CLI asks for itself.
BROWSER_SCOPE = "openid profile email offline_access api.connectors.read api.connectors.invoke"
#: The longest pasted address Eve reads.
MAX_PASTE = 4096
USER_AGENT = "Eve-One (self-hosted assistant)"
#: The claim of the ID token that holds the ChatGPT account and plan.
AUTH_CLAIM = "https://api.openai.com/auth"

SESSION_S = 15 * 60.0
#: OpenAI's own poll interval when it gives none, and the shortest Eve ever uses.
DEFAULT_INTERVAL_S = 5.0
MIN_INTERVAL_S = 3.0
#: Refresh this long before the access token runs out.
REFRESH_MARGIN_S = 300.0
#: When the token says nothing about its expiry, trust it this long.
UNKNOWN_LIFETIME_S = 3600.0
#: How many times asking for a code is tried (OpenAI's endpoint is slow now and then).
USERCODE_TRIES = 3
HTTP_TIMEOUT_S = 30.0
_CODE_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")


class ChatGPTSignInError(EveError):
    """The ChatGPT sign-in could not start or finish. ``details.reason`` says why."""

    status_code = 422
    code = "chatgpt_signin_failed"


def jwt_claims(token: str) -> dict[str, Any]:
    """The claims of a JWT, read without checking its signature.

    Only used to read the account id, plan, e-mail and expiry of tokens that came straight from
    auth.openai.com over TLS; nothing here is trusted for access control."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        value = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
    except (IndexError, ValueError, binascii.Error, UnicodeError):
        return {}
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class ChatGPTTokens:
    """One signed-in ChatGPT account. Never logged, never sent to the page."""

    access: str
    refresh: str
    account_id: str = ""
    #: When the access token stops working (seconds since the epoch).
    expires: float = 0.0
    plan: str = ""
    email: str = ""

    def dumps(self) -> str:
        """The value kept in the secret store (short keys keep it small)."""
        return json.dumps(
            {
                "v": 1,
                "a": self.access,
                "r": self.refresh,
                "i": self.account_id,
                "e": int(self.expires),
                "p": self.plan,
                "m": self.email,
            },
            separators=(",", ":"),
        )

    @classmethod
    def loads(cls, raw: str | None) -> ChatGPTTokens:
        """Read a stored value; a broken one raises :class:`ValueError`."""
        try:
            data = json.loads(raw or "")
        except ValueError as exc:
            raise ValueError("not a ChatGPT sign-in") from exc
        if not isinstance(data, dict) or data.get("v") != 1:
            raise ValueError("not a ChatGPT sign-in")
        access, refresh = data.get("a"), data.get("r")
        if not isinstance(access, str) or not isinstance(refresh, str) or not access:
            raise ValueError("not a ChatGPT sign-in")
        return cls(
            access=access,
            refresh=refresh,
            account_id=str(data.get("i") or ""),
            expires=float(data.get("e") or 0),
            plan=str(data.get("p") or ""),
            email=str(data.get("m") or ""),
        )

    def fresh(self, now: float) -> bool:
        """Whether the access token is good for a few more minutes."""
        return now < self.expires - REFRESH_MARGIN_S

    def label(self) -> str:
        """A name for the account on the page: its e-mail, else its plan."""
        if self.email:
            return self.email[:40]
        return f"ChatGPT {self.plan}".strip()[:40]


def tokens_from(
    data: dict[str, Any], now: float, previous: ChatGPTTokens | None = None
) -> ChatGPTTokens:
    """Tokens from an ``/oauth/token`` answer. A refresh answer may leave out the ID token or
    the refresh token; then the previous ones stand."""
    access = data.get("access_token")
    if not isinstance(access, str) or not access:
        raise ProviderError("ChatGPT gave no access token", provider="chatgpt", kind="auth")
    refresh = data.get("refresh_token")
    if not isinstance(refresh, str) or not refresh:
        refresh = previous.refresh if previous else ""
    if not refresh:
        raise ProviderError("ChatGPT gave no refresh token", provider="chatgpt", kind="auth")
    id_token = data.get("id_token")
    claims = jwt_claims(id_token) if isinstance(id_token, str) else {}
    auth = claims.get(AUTH_CLAIM)
    auth = auth if isinstance(auth, dict) else {}
    expires = jwt_claims(access).get("exp")
    if isinstance(expires, (int, float)) and expires > 0:
        until = float(expires)
    else:
        try:
            until = now + float(data.get("expires_in") or UNKNOWN_LIFETIME_S)
        except (TypeError, ValueError):
            until = now + UNKNOWN_LIFETIME_S
    keep = previous or ChatGPTTokens(access="", refresh="")
    email = claims.get("email")
    return ChatGPTTokens(
        access=access,
        refresh=refresh,
        account_id=str(auth.get("chatgpt_account_id") or keep.account_id or ""),
        expires=until,
        plan=str(auth.get("chatgpt_plan_type") or keep.plan or ""),
        email=str(email) if isinstance(email, str) and email else keep.email,
    )


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(HTTP_TIMEOUT_S, connect=10.0),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        transport=transport,
        follow_redirects=False,
        verify=shared_tls(),
    )


async def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        value = response.json()
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


async def refresh_tokens(
    tokens: ChatGPTTokens,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Callable[[], float] = time.time,
) -> ChatGPTTokens:
    """A new access token (and, usually, a new refresh token: the old one is then spent)."""
    if not tokens.refresh:
        raise ProviderError("the ChatGPT sign-in has expired", provider="chatgpt", kind="auth")
    try:
        async with _client(transport) as client:
            response = await client.post(
                TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "client_id": CLIENT_ID,
                    "refresh_token": tokens.refresh,
                },
            )
    except httpx.HTTPError as exc:
        raise ProviderError("could not reach ChatGPT", provider="chatgpt", kind="down") from exc
    if response.status_code >= 500:
        raise ProviderError("ChatGPT sign-in is not answering", provider="chatgpt", kind="down")
    if response.status_code != 200:
        # 400/401 invalid_grant: the refresh token was spent or revoked. Never log the body.
        logger.warning("chatgpt refresh refused", extra={"status": response.status_code})
        raise ProviderError(
            "the ChatGPT sign-in has expired: sign in again on the Models page",
            provider="chatgpt",
            kind="auth",
        )
    return tokens_from(await _json(response), clock(), tokens)


# -- refreshing a stored account ---------------------------------------------------------------


@dataclass(frozen=True)
class TokenStore:
    """Where one account's tokens live: read and write the secret (both blocking calls).

    ``write(new, expected)`` is a compare-and-swap: it saves ``new`` only while the secret still
    holds ``expected`` (the value the refresh started from) and says whether it did. A sign-in
    made again meanwhile, or an account removed, is never overwritten by an older chain.

    Only the server process refreshes ChatGPT tokens: the lock below is per process, so a
    command-line tool must never call this card while the server runs."""

    key: str
    read: Callable[[], str | None]
    write: Callable[[str, str | None], bool]


_LOCKS: dict[tuple[int, str], asyncio.Lock] = {}


def _lock(key: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    return _LOCKS.setdefault((id(loop), key), asyncio.Lock())


async def valid_tokens(
    current: ChatGPTTokens,
    store: TokenStore | None,
    *,
    force: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Callable[[], float] = time.time,
) -> ChatGPTTokens:
    """Tokens whose access token works now, refreshed (and saved) when needed.

    Under the account's lock the stored value is read again first: another call may have
    refreshed already, and the refresh token held here would then be spent. ``force`` refreshes
    even a token that looks fresh (after a 401), unless another call already replaced it."""
    if not force and current.fresh(clock()):
        return current
    if store is None:
        # A refresh spends the refresh token: without a place to keep the new one the account
        # would be lost, so a sign-in that is only being looked at is never refreshed.
        raise ProviderError(
            "the ChatGPT sign-in has expired: sign in again on the Models page",
            provider="chatgpt",
            kind="auth",
        )

    async def locked() -> ChatGPTTokens:
        async with _lock(store.key):
            raw = await asyncio.to_thread(store.read)
            try:
                stored = ChatGPTTokens.loads(raw)
            except ValueError:
                stored = current
            if stored.access != current.access and stored.fresh(clock()):
                return stored  # someone refreshed while this call waited
            if not force and stored.fresh(clock()):
                return stored
            renewed = await refresh_tokens(stored, transport=transport, clock=clock)
            try:
                kept = await asyncio.to_thread(store.write, renewed.dumps(), raw)
            except Exception:
                logger.error("a refreshed ChatGPT sign-in could not be saved", exc_info=True)
                raise
            if not kept:
                logger.info("a ChatGPT account changed during a refresh; the new sign-in stays")
            return renewed

    # Shielded: a chat stopped halfway must not drop a refresh OpenAI already answered (the old
    # refresh token is spent by then), and the lock stays held until the new pair is saved.
    return await asyncio.shield(locked())


# -- the device-code sign-in -------------------------------------------------------------------


@dataclass(frozen=True)
class ChatGPTSignInState:
    """What the page shows: the code to type and where. Never a token."""

    state: str  # "idle", "waiting", "done" or "ended"
    link: str = ""
    user_code: str = ""
    account: str | None = None
    reason: str = ""
    run: str = ""
    #: "device" (a code to type at ``link``) or "browser" (sign in at ``link``, paste back the
    #: address it ends on).
    way: str = "device"


@dataclass
class _Run:
    run: str
    device_id: str
    user_code: str
    interval: float
    started: float
    account: str | None
    label: str
    last_poll: float = 0.0
    state: str = "waiting"
    reason: str = ""
    #: The account the finished sign-in was saved as.
    saved: str | None = None
    way: str = "device"
    #: Browser sign-in: the PKCE verifier and the state, never shown; the page to open.
    verifier: str = ""
    state_token: str = ""
    link: str = ""


@dataclass(frozen=True)
class SignInResult:
    """A finished sign-in: the tokens, and what the run was for."""

    tokens: ChatGPTTokens
    account: str | None
    label: str


class ChatGPTSignIn:
    """At most one ChatGPT device-code sign-in at a time."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        retry_wait: float = 1.5,
    ) -> None:
        self._transport = transport
        self._clock = clock
        self._wall = wall
        self._retry_wait = retry_wait
        self._run: _Run | None = None
        self._lock = asyncio.Lock()

    def _current(self, run: str | None) -> _Run | None:
        current = self._run
        if current is None or (run is not None and current.run != run):
            return None
        if current.state == "waiting" and self._clock() - current.started > SESSION_S:
            current.state, current.reason = "ended", "expired"
        return current

    def state(self, run: str | None = None) -> ChatGPTSignInState:
        """The sign-in ``run`` (or the running one) as the page shows it."""
        current = self._current(run)
        if current is None:
            return ChatGPTSignInState(state="idle")
        # "saving" (the tokens are being stored) still looks like waiting to the page.
        shown = "waiting" if current.state == "saving" else current.state
        return ChatGPTSignInState(
            state=shown,
            link=(current.link or VERIFY_URL) if current.state == "waiting" else "",
            user_code=current.user_code if current.state == "waiting" else "",
            account=current.saved or current.account,
            reason=current.reason,
            run=current.run,
            way=current.way,
        )

    async def start(self, *, account: str | None, label: str) -> ChatGPTSignInState:
        """Ask OpenAI for a code; a sign-in already running is dropped."""
        data: dict[str, Any] = {}
        failure = "unreachable"
        async with _client(self._transport) as client:
            for attempt in range(USERCODE_TRIES):
                try:
                    response = await client.post(USERCODE_URL, json={"client_id": CLIENT_ID})
                except httpx.HTTPError:
                    failure = "unreachable"
                else:
                    if response.status_code == 200:
                        data = await _json(response)
                        break
                    if response.status_code < 500:
                        logger.warning(
                            "chatgpt usercode refused", extra={"status": response.status_code}
                        )
                        raise ChatGPTSignInError(
                            "OpenAI refused to start the sign-in", reason="refused"
                        )
                    failure = "down"
                if attempt + 1 < USERCODE_TRIES:
                    await asyncio.sleep(self._retry_wait * (attempt + 1))
        if not data:
            raise ChatGPTSignInError("OpenAI did not give a sign-in code", reason=failure)
        device_id = data.get("device_auth_id")
        user_code = data.get("user_code") or data.get("usercode")
        if not isinstance(device_id, str) or not device_id or len(device_id) > 512:
            raise ChatGPTSignInError("OpenAI did not give a sign-in code", reason="refused")
        if (
            not isinstance(user_code, str)
            or not 4 <= len(user_code) <= 32
            or not set(user_code.upper()) <= _CODE_CHARS
        ):
            raise ChatGPTSignInError("OpenAI did not give a sign-in code", reason="refused")
        try:
            interval = max(MIN_INTERVAL_S, float(data.get("interval") or DEFAULT_INTERVAL_S))
        except (TypeError, ValueError):
            interval = DEFAULT_INTERVAL_S
        self._run = _Run(
            run=secrets.token_urlsafe(16),
            device_id=device_id,
            user_code=user_code,
            interval=min(interval, 30.0),
            started=self._clock(),
            account=account,
            label=label,
        )
        return self.state(self._run.run)

    def start_browser(self, *, account: str | None, label: str) -> ChatGPTSignInState:
        """The browser sign-in: the link to OpenAI's sign-in page (PKCE S256 and a random
        state, as Codex CLI builds it); a sign-in already running is dropped."""
        verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        state_token = secrets.token_urlsafe(24)
        query = urlencode(
            {
                "response_type": "code",
                "client_id": CLIENT_ID,
                "redirect_uri": BROWSER_REDIRECT_URI,
                "scope": BROWSER_SCOPE,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "id_token_add_organizations": "true",  # nosec B105  # an OAuth flag, not a secret
                "codex_cli_simplified_flow": "true",
                "state": state_token,
                "originator": "codex_cli_rs",
            }
        )
        self._run = _Run(
            run=secrets.token_urlsafe(16),
            device_id="",
            user_code="",
            interval=0.0,
            started=self._clock(),
            account=account,
            label=label,
            way="browser",
            verifier=verifier,
            state_token=state_token,
            link=f"{AUTHORIZE_URL}?{query}",
        )
        return self.state(self._run.run)

    async def finish_browser(self, run: str, pasted: str) -> SignInResult:
        """The address the browser ended on (or the bare code in it): its code is exchanged for
        tokens once. A wrong state, an error from OpenAI or a refused exchange ends the run."""
        async with self._lock:
            current = self._current(run)
            if current is None or current.way != "browser":
                raise ChatGPTSignInError("no browser sign-in is waiting", reason="expired")
            if current.state != "waiting":
                raise ChatGPTSignInError(
                    "this sign-in has ended", reason=current.reason or "expired"
                )
            code = _code_from(pasted.strip()[:MAX_PASTE], current.state_token)
            if code is None:
                # A paste that is not the address asked for: say so, let the owner try again.
                raise ChatGPTSignInError(
                    "paste the whole address the browser went to after signing in",
                    reason="paste",
                )
            if code == "":
                current.state, current.reason = "ended", "refused"
                raise ChatGPTSignInError("the sign-in was refused", reason="refused")
            try:
                async with _client(self._transport) as client:
                    exchanged = await client.post(
                        TOKEN_URL,
                        data={
                            "grant_type": "authorization_code",
                            "code": code,
                            "redirect_uri": BROWSER_REDIRECT_URI,
                            "client_id": CLIENT_ID,
                            "code_verifier": current.verifier,
                        },
                    )
            except httpx.HTTPError as exc:
                raise ChatGPTSignInError("could not reach OpenAI", reason="unreachable") from exc
            if exchanged.status_code != 200:
                logger.warning(
                    "chatgpt browser exchange refused", extra={"status": exchanged.status_code}
                )
                current.state, current.reason = "ended", "refused"
                raise ChatGPTSignInError("OpenAI refused the code", reason="refused")
            try:
                tokens = tokens_from(await _json(exchanged), self._wall())
            except ProviderError as exc:
                current.state, current.reason = "ended", "refused"
                raise ChatGPTSignInError("OpenAI gave no tokens", reason="refused") from exc
            current.state = "saving"
            return SignInResult(tokens=tokens, account=current.account, label=current.label)

    async def poll(self, run: str) -> SignInResult | None:
        """Ask OpenAI once whether the owner typed the code (at most once per interval).
        Returns the tokens once, when the sign-in is done; the run then waits for
        :meth:`finish`."""
        async with self._lock:
            current = self._current(run)
            if current is None or current.state != "waiting" or current.way != "device":
                return None
            now = self._clock()
            if now - current.last_poll < current.interval:
                return None
            current.last_poll = now
            try:
                async with _client(self._transport) as client:
                    response = await client.post(
                        DEVICE_TOKEN_URL,
                        json={"device_auth_id": current.device_id, "user_code": current.user_code},
                    )
                    if response.status_code in {403, 404}:
                        return None  # not typed yet
                    if response.status_code != 200:
                        logger.warning(
                            "chatgpt device poll refused", extra={"status": response.status_code}
                        )
                        if response.status_code >= 500:
                            return None
                        current.state, current.reason = "ended", "refused"
                        return None
                    data = await _json(response)
                    code, verifier = data.get("authorization_code"), data.get("code_verifier")
                    if not isinstance(code, str) or not isinstance(verifier, str):
                        return None
                    exchanged = await client.post(
                        TOKEN_URL,
                        data={
                            "grant_type": "authorization_code",
                            "code": code,
                            "redirect_uri": REDIRECT_URI,
                            "client_id": CLIENT_ID,
                            "code_verifier": verifier,
                        },
                    )
            except httpx.HTTPError:
                return None  # the next look tries again
            if exchanged.status_code != 200:
                logger.warning(
                    "chatgpt token exchange refused", extra={"status": exchanged.status_code}
                )
                current.state, current.reason = "ended", "refused"
                return None
            try:
                tokens = tokens_from(await _json(exchanged), self._wall())
            except ProviderError:
                current.state, current.reason = "ended", "refused"
                return None
            current.state = "saving"
            return SignInResult(tokens=tokens, account=current.account, label=current.label)

    def saving(self, run: str) -> bool:
        """Whether ``run`` is still the sign-in on show and its tokens are waiting to be saved
        (false once it was cancelled or a new one started while OpenAI was being asked)."""
        current = self._run
        return current is not None and current.run == run and current.state == "saving"

    def finish(self, run: str, saved: str | None, *, reason: str = "") -> None:
        """The tokens of ``run`` were saved as account ``saved`` (None: saving failed)."""
        current = self._run
        if current is None or current.run != run:
            return
        if saved is None:
            current.state, current.reason = "ended", reason or "failed"
        else:
            current.state, current.saved = "done", saved

    def stop(self, run: str | None = None) -> None:
        """Forget the sign-in (``run``: only that one)."""
        if self._current(run) is not None:
            self._run = None


def _code_from(pasted: str, expected_state: str) -> str | None:
    """The authorization code in what the owner pasted. ``None``: not a usable paste (try
    again); ``""``: OpenAI said no (``error=`` in the address). An address must carry the
    state Eve made; a bare code is accepted as in ma_nguon-mau (the PKCE verifier still binds
    it to this sign-in)."""
    if not pasted or any(ch.isspace() for ch in pasted):
        return None
    if pasted.startswith(("http://", "https://")):
        try:
            query = parse_qs(urlparse(pasted).query)
        except ValueError:
            return None
        state = (query.get("state") or [""])[0]
        # Only an address of this sign-in (its state) can end it, an error one included.
        if not secrets.compare_digest(state.encode(), expected_state.encode()):
            return None
        if query.get("error"):
            return ""
        code = (query.get("code") or [""])[0]
        if not code:
            return None
    else:
        code = pasted
    if not 8 <= len(code) <= 2048 or not all(ch.isalnum() or ch in "-_.~" for ch in code):
        return None
    return code


__all__ = [
    "AUTHORIZE_URL",
    "BROWSER_REDIRECT_URI",
    "CLIENT_ID",
    "VERIFY_URL",
    "ChatGPTSignIn",
    "ChatGPTSignInError",
    "ChatGPTSignInState",
    "ChatGPTTokens",
    "SignInResult",
    "TokenStore",
    "jwt_claims",
    "refresh_tokens",
    "tokens_from",
    "valid_tokens",
]
