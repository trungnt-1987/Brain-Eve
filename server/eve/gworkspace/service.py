# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Google Workspace connection of one Brain (v0.1.3).

The owner makes an OAuth client of their own on Google's "Personal mode" page, pastes its id and
secret once, ticks the services to connect and signs in. Several Google accounts can be signed in
with the same client; with more than one, every tool takes an ``account``.

Safety:

* A sign-in starts only from the signed-in owner's session after the password or PIN (at the
  route). ``state`` is random, single use and lives ten minutes; PKCE binds the code to this
  Eve. Google sends the browser back without Eve's cookie, so the callback only exchanges the
  code and keeps the result in memory; finishing needs the session that started.
* Client secret and refresh tokens live in one encrypted secret of the Brain. Access tokens stay
  in memory. None of them appears in a response, a log line or an error.
* Every tool goes through the Hub: level, taint, audit. Google's own approval question is handed
  to the Hub as an ``OwnerQuestion``, so only the owner answers it (C04).
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urlencode

import httpx

from eve.core.db import utcnow
from eve.core.errors import EveError, NotFoundError
from eve.core.tls import shared_tls
from eve.gworkspace.client import Approval, GoogleAuthError, GoogleMcp, RemoteTool, render
from eve.gworkspace.services import (
    REACHES_OTHERS,
    SERVICES,
    GoogleService,
    granted_services,
    level_of,
    scopes_for,
)
from eve.mcp.types import (
    Level,
    OwnerQuestion,
    Tool,
    ToolContext,
    ToolError,
    ToolResult,
    safe_name,
)
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.gworkspace")

SECRET = "google.workspace"  # noqa: S105  # nosec B105 - the name of a secret, not its value
CALLBACK_PATH = "/api/google/oauth-callback"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105  # nosec B105 - an address
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
DOC_MIME = "application/vnd.google-apps.document"
FOLDER_MIME = "application/vnd.google-apps.folder"
#: The folder Eve makes and the mark that tells it apart from a folder of the owner's own.
DOC_FOLDER = "Eve"
_FILE_ID = re.compile(r"[A-Za-z0-9_-]{10,120}")
MAX_DOC_BYTES = 5 * 1024 * 1024
#: One call to Drive: four of them (folder, folder, upload, share) stay inside the tool's limit.
DRIVE_TIMEOUT = 25.0
PREFIX = "google"
MAX_ACCOUNTS = 5
GRANT_TTL = 600.0
MAX_GRANTS = 5
HTTP_TIMEOUT = 20.0
#: A mail carries a file.
MAIL_TIMEOUT = 60.0
#: Tool lists are read again this often, and sooner after a failure.
REFRESH_SECONDS = 12 * 3600.0
RETRY_SECONDS = 300.0

_CLIENT_ID = re.compile(r"[0-9A-Za-z_-]{6,120}\.apps\.googleusercontent\.com")
_CLIENT_SECRET = re.compile(r"[\x21-\x7e]{10,200}")


class GoogleError(EveError):
    """The connection could not be made or used (shown to the owner)."""

    code = "google_workspace"


@dataclass
class Account:
    """One signed-in Google account, as stored."""

    email: str
    services: list[str]
    partial: list[str]
    refresh_token: str = field(repr=False)
    connected_at: str
    #: Google no longer accepts the refresh token: the owner signs in again.
    expired: bool = False


@dataclass(frozen=True)
class CreatedDoc:
    """A Google Doc Eve made."""

    file_id: str
    url: str
    #: Anyone with the link can read it (False when the owner asked for private or Google refused).
    shared: bool
    folder: str
    #: Why it is not shared although the owner asked for it (empty otherwise).
    note: str = ""


@dataclass
class _Stored:
    client_id: str = ""
    client_secret: str = field(default="", repr=False)
    accounts: list[Account] = field(default_factory=list)


@dataclass
class _Grant:
    """One sign-in in progress (memory only)."""

    session_hash: str
    created: float
    client_id: str
    client_secret: str = field(repr=False)
    services: list[str]
    verifier: str = field(repr=False)
    redirect: str
    status: str = "waiting"  # waiting | exchanging | ready | failed
    error: str = ""
    account: Account | None = None


def _hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


def _email_of(id_token: Any) -> str:
    """The address in an ID token. It came straight from Google's token endpoint over TLS, so
    its signature needs no second check (OpenID Connect Core 3.1.3.7)."""
    try:
        payload = str(id_token).split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        email = str(data.get("email") or "").strip().lower()
    except (IndexError, ValueError, AttributeError):
        return ""
    return email if re.fullmatch(r"[^\s@\"'<>]{1,100}@[^\s@\"'<>]{1,150}", email) else ""


class GoogleWorkspace:
    """Accounts, sign-ins and tools. A tool provider of the Hub."""

    def __init__(
        self,
        secrets_store: SecretStore,
        audit: AuditLog,
        *,
        version: str,
        public_url: Callable[[], str | None],
        call_timeout: float = 55.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._secrets = secrets_store
        self._audit = audit
        self._public_url = public_url
        self._transport = transport
        self._mcp = GoogleMcp(version, timeout=call_timeout, transport=transport)
        self._grants: dict[str, _Grant] = {}
        self._access: dict[str, tuple[str, float]] = {}  # email -> (access token, good until)
        self._locks: dict[str, asyncio.Lock] = {}
        self._remote: dict[str, list[RemoteTool]] = {}
        self._errors: dict[str, str] = {}
        self._wake = asyncio.Event()
        self._cache: _Stored | None = None
        #: Held while the stored connection is read, changed and written back.
        self._guard = threading.RLock()

    # -- storage -----------------------------------------------------------------------------

    def _load(self) -> _Stored:
        with self._guard:  # a slow first read must not bring back what was just changed
            return self._cache if self._cache is not None else self._read()

    def _read(self) -> _Stored:
        try:
            raw = json.loads(self._secrets.get(SECRET))
            self._cache = _Stored(
                client_id=str(raw.get("client_id") or ""),
                client_secret=str(raw.get("client_secret") or ""),
                accounts=[Account(**item) for item in raw.get("accounts") or []],
            )
        except NotFoundError:
            self._cache = _Stored()
        except (ValueError, TypeError, AttributeError):
            logger.exception("google workspace: the stored connection cannot be read")
            return _Stored()  # not cached: never overwrite what could not be read by accident
        return self._cache

    def _save(self, stored: _Stored, actor: str | None = None) -> None:
        self._secrets.set(
            SECRET,
            json.dumps(
                {
                    "client_id": stored.client_id,
                    "client_secret": stored.client_secret,
                    "accounts": [vars(a) for a in stored.accounts],
                }
            ),
            actor=actor,
        )
        self._cache = stored

    def _change(
        self, accounts: Callable[[list[Account]], list[Account]], *, actor: str | None = None
    ) -> None:
        """Replace the account list in one step."""
        with self._guard:
            stored = self._load()
            rows = accounts(stored.accounts)
            # With the last account the client secret goes as well: nothing is left behind.
            client = (stored.client_id, stored.client_secret) if rows else ("", "")
            self._save(_Stored(*client, rows), actor)

    def _account(self, email: str) -> Account | None:
        return next((a for a in self._load().accounts if a.email == email), None)

    # -- state for the screen ----------------------------------------------------------------

    def redirect_url(self) -> str | None:
        """The address to paste into the OAuth client; None without public HTTPS."""
        base = self._public_url()
        return base + CALLBACK_PATH if base and base.startswith("https://") else None

    def view(self) -> dict[str, Any]:
        """What the owner's screen shows: no secret, no token."""
        stored = self._load()
        return {
            "redirect_url": self.redirect_url(),
            "client_id": stored.client_id or None,
            "services": [{"id": s.id, "product": s.product} for s in SERVICES],
            "accounts": [
                {
                    "email": a.email,
                    "services": a.services,
                    "partial": a.partial,
                    "connected_at": a.connected_at,
                    "expired": a.expired,
                }
                for a in stored.accounts
            ],
            "tools": len(self.tools()),
            "errors": [
                {"service": sid, "message": text}
                for sid, text in sorted(self._errors.items())
                if any(sid in a.services for a in stored.accounts)
            ],
        }

    # -- sign-in -----------------------------------------------------------------------------

    def _purge(self) -> None:
        now = time.monotonic()
        for state, grant in list(self._grants.items()):
            if now - grant.created > GRANT_TTL:
                self._grants.pop(state, None)

    def _mine(self, session_id: str) -> tuple[str, _Grant] | None:
        self._purge()
        mine = _hash(session_id)
        for state, grant in list(self._grants.items()):
            if hmac.compare_digest(grant.session_hash, mine):
                return state, grant
        return None

    def start(
        self,
        session_id: str,
        *,
        client_id: str | None,
        client_secret: str | None,
        services: list[str],
        email: str | None,
        actor: str | None,
    ) -> str:
        """Begin a sign-in and return Google's page. Empty client fields mean the stored ones."""
        redirect = self.redirect_url()
        if redirect is None:
            raise GoogleError("Eve needs a public HTTPS address before connecting")
        stored = self._load()
        client_id = (client_id or "").strip() or stored.client_id
        typed = (client_secret or "").strip()
        # A new client id needs its own secret: the stored one belongs to the stored client.
        client_secret = typed or (stored.client_secret if client_id == stored.client_id else "")
        if not _CLIENT_ID.fullmatch(client_id):
            raise GoogleError("the Client ID must end with .apps.googleusercontent.com")
        if not _CLIENT_SECRET.fullmatch(client_secret):
            raise GoogleError("the Client secret does not look right; copy it again")
        wanted = [s.id for s in SERVICES if s.id in services]
        if not wanted:
            raise GoogleError("choose at least one Google service")
        self._purge()
        mine = _hash(session_id)
        for state, grant in list(self._grants.items()):  # one sign-in per session
            if grant.session_hash == mine:
                self._grants.pop(state, None)
        if len(self._grants) >= MAX_GRANTS:
            raise GoogleError("too many sign-ins at once; wait a few minutes")
        verifier = secrets.token_urlsafe(48)[:64]
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        state = secrets.token_urlsafe(32)
        self._grants[state] = _Grant(
            session_hash=mine,
            created=time.monotonic(),
            client_id=client_id,
            client_secret=client_secret,
            services=wanted,
            verifier=verifier,
            redirect=redirect,
        )
        query = {
            "client_id": client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": " ".join(scopes_for(wanted)),
            "state": state,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii"),
            "code_challenge_method": "S256",
            # A refresh token comes only with offline access and a fresh consent.
            "access_type": "offline",
            "prompt": "consent",
        }
        if email and self._account(email) is not None:
            query["login_hint"] = email
        self._audit.record("google.oauth.start", "success", actor=actor, details={"for": wanted})
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def waiting_for(self, state: str) -> bool:
        """Whether a sign-in of this Brain waits for ``state``."""
        self._purge()
        return bool(state) and state in self._grants

    async def callback(self, state: str, code: str, error: str = "") -> None:
        """Google sent the browser back (no session here): exchange the code, keep the result."""
        self._purge()
        grant = self._grants.get(state) if state else None
        if grant is None or grant.status != "waiting":
            raise GoogleError("this sign-in has expired; click the button again")
        grant.status = "exchanging"  # the code and the state are good for one use
        try:
            if error or not code:
                raise GoogleError("cancelled")
            grant.account = await self._exchange(grant, code)
        except GoogleError as exc:
            grant.status, grant.error = "failed", exc.message
            self._audit.record("google.oauth.callback", "failure")
            return
        grant.status = "ready"
        self._audit.record("google.oauth.callback", "success")

    async def _token_call(self, form: dict[str, str]) -> dict[str, Any]:
        """Google's token endpoint. Errors carry Google's error code, never what was sent."""
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=HTTP_TIMEOUT,
                follow_redirects=False,
                verify=shared_tls(),
            ) as client:
                response = await client.post(TOKEN_URL, data=form)
            payload = response.json()
        except httpx.HTTPError as exc:
            logger.warning("google sign-in: no answer (%s)", type(exc).__name__)
            raise GoogleError("cannot reach Google") from None
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise GoogleError("Google sent an answer Eve cannot read")
        if response.status_code >= 400 or not payload.get("access_token"):
            raise GoogleError(str(payload.get("error") or f"HTTP {response.status_code}")[:80])
        return payload

    async def _exchange(self, grant: _Grant, code: str) -> Account:
        got = await self._token_call(
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": grant.client_id,
                "client_secret": grant.client_secret,
                "redirect_uri": grant.redirect,
                "code_verifier": grant.verifier,
            }
        )
        email, refresh = _email_of(got.get("id_token")), got.get("refresh_token")
        if not email:
            raise GoogleError("no_email")
        if not isinstance(refresh, str) or not refresh:
            raise GoogleError("no_refresh_token")
        usable, partial = granted_services(grant.services, str(got.get("scope") or "").split())
        if not usable:
            raise GoogleError("no_scope")
        return Account(
            email=email,
            services=usable,
            partial=partial,
            refresh_token=refresh,
            connected_at=utcnow().isoformat(),
        )

    def status(self, session_id: str) -> dict[str, str]:
        """This session's sign-in, without any token."""
        found = self._mine(session_id)
        if found is None:
            return {"status": "none", "email": "", "error": ""}
        grant = found[1]
        status = "waiting" if grant.status == "exchanging" else grant.status
        return {
            "status": status,
            "email": grant.account.email if grant.account else "",
            "error": grant.error,
        }

    def cancel(self, session_id: str) -> None:
        found = self._mine(session_id)
        if found is not None:
            self._grants.pop(found[0], None)

    async def finish(self, session_id: str, *, actor: str | None) -> None:
        """Store what this session's sign-in gave."""
        found = self._mine(session_id)
        if found is None or found[1].status != "ready" or found[1].account is None:
            raise GoogleError("the sign-in is not finished on Google's page yet")
        state, grant = found
        account = found[1].account
        await asyncio.to_thread(self._add, grant, account, actor)
        self._grants.pop(state, None)
        self._access.pop(account.email, None)
        self._wake.set()

    def _add(self, grant: _Grant, account: Account, actor: str | None) -> None:
        with self._guard:
            stored = self._load()
            same_client = grant.client_id == stored.client_id
            # Tokens belong to the client that got them: another client means signing in again.
            others = [
                a if same_client else replace(a, expired=True)
                for a in stored.accounts
                if a.email != account.email
            ]
            if len(others) >= MAX_ACCOUNTS:
                raise GoogleError(f"at most {MAX_ACCOUNTS} Google accounts")
            self._save(_Stored(grant.client_id, grant.client_secret, [*others, account]), actor)
        self._audit.record(
            "google.connect",
            "success",
            actor=actor,
            target=account.email,
            details={"services": account.services},
        )

    async def disconnect(self, email: str, *, actor: str | None) -> None:
        """Forget an account and tell Google to cancel Eve's access (best effort)."""
        account = self._account(email)
        if account is None:
            raise NotFoundError("this Google account is not connected")
        await asyncio.to_thread(
            self._change, lambda rows: [a for a in rows if a.email != email], actor=actor
        )
        self._access.pop(email, None)
        revoked = False
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=HTTP_TIMEOUT,
                follow_redirects=False,
                verify=shared_tls(),
            ) as client:
                answer = await client.post(REVOKE_URL, data={"token": account.refresh_token})
            revoked = answer.status_code == 200
        except httpx.HTTPError:
            logger.warning("google: the access could not be cancelled at Google")
        self._audit.record(
            "google.disconnect",
            "success",
            actor=actor,
            target=email,
            details={"revoked": revoked},
        )

    # -- access tokens -----------------------------------------------------------------------

    async def _access_token(self, email: str, *, rejected: str = "") -> str:
        """A working access token. ``rejected``: the one Google just refused."""
        lock = self._locks.setdefault(email, asyncio.Lock())
        async with lock:
            account = self._account(email)
            if account is None or account.expired:
                raise ToolError(_SIGN_IN_AGAIN.format(email=email))
            token, until = self._access.get(email, ("", 0.0))
            if token and token != rejected and time.monotonic() < until:
                return token
            stored = self._load()
            try:
                got = await self._token_call(
                    {
                        "grant_type": "refresh_token",
                        "refresh_token": account.refresh_token,
                        "client_id": stored.client_id,
                        "client_secret": stored.client_secret,
                    }
                )
            except GoogleError as exc:
                if exc.message in ("invalid_grant", "invalid_client", "unauthorized_client"):
                    await asyncio.to_thread(self._expire, email, account.refresh_token)
                    raise ToolError(_SIGN_IN_AGAIN.format(email=email)) from None
                raise ToolError(f"Google sign-in: {exc.message}") from None
            token = str(got["access_token"])
            try:
                life = float(got.get("expires_in") or 3600)
            except (TypeError, ValueError):
                life = 3600.0
            if self._account(email) is None:  # disconnected while Google answered
                raise ToolError(_SIGN_IN_AGAIN.format(email=email))
            self._access[email] = (token, time.monotonic() + max(60.0, life - 120))
            return token

    def _expire(self, email: str, refresh_token: str) -> None:
        """Mark an account as signed out, unless the owner signed in again meanwhile."""
        self._change(
            lambda rows: [
                replace(a, expired=True)
                if a.email == email and a.refresh_token == refresh_token
                else a
                for a in rows
            ]
        )
        self._audit.record("google.token", "failure", target=email)

    # -- mail with a file (v0.1.30) -----------------------------------------------------------

    def mail_accounts(self) -> list[str]:
        """Accounts that may send: signed in, Gmail switched on."""
        return [a.email for a in self._load().accounts if "gmail" in a.services and not a.expired]

    async def send_mail(self, email: str, raw: str) -> str:
        """Send one finished mail (base64url) the owner approved in Eve. The Gmail API instead
        of Google's MCP server: that one asks for its own approval of every mail.

        "sent", or why not: ``refused`` (this mail), ``mail_api`` (the Gmail API is off in the
        owner's Google Cloud project or the right was not given), ``busy``, ``mail_off`` (Google
        cannot be reached), ``no_answer`` (nobody knows whether it was sent). Raises
        ``ToolError`` when the sign-in is not valid any more."""
        token = await self._access_token(email)
        for last in (False, True):
            try:
                async with httpx.AsyncClient(
                    transport=self._transport,
                    timeout=MAIL_TIMEOUT,
                    follow_redirects=False,
                    verify=shared_tls(),
                ) as client:
                    response = await client.post(
                        SEND_URL, json={"raw": raw}, headers={"Authorization": f"Bearer {token}"}
                    )
            except (httpx.ConnectError, httpx.ConnectTimeout):  # nothing left the server
                return "mail_off"
            except httpx.HTTPError as exc:
                logger.warning("gmail: no answer (%s)", type(exc).__name__)
                return "no_answer"
            if response.status_code != 401:
                break
            if last:
                raise ToolError(_REFUSED.format(email=email))
            token = await self._access_token(email, rejected=token)
        code = response.status_code
        if code < 300:
            return "sent"
        logger.warning("gmail: the mail was refused (%s)", code)
        if code == 429 or (code == 403 and b"imitExceeded" in response.content):
            return "busy"
        if code in (403, 404):
            return "mail_api"
        return "no_answer" if code >= 500 else "refused"

    # -- Google Docs made by Eve (v0.1.35) ----------------------------------------------------

    def doc_accounts(self) -> list[str]:
        """Accounts that may keep a document: signed in, Drive (or Docs) switched on."""
        return [
            a.email
            for a in self._load().accounts
            if not a.expired and ({"drive", "docs"} & set(a.services))
        ]

    async def _drive(
        self,
        email: str,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        content: bytes | None = None,
        content_type: str = "",
    ) -> httpx.Response:
        """One call to Google Drive with the owner's token; one retry when the token is stale."""
        token = await self._access_token(email)
        for last in (False, True):
            headers = {"Authorization": f"Bearer {token}"}
            if content_type:
                headers["Content-Type"] = content_type
            try:
                async with httpx.AsyncClient(
                    transport=self._transport,
                    timeout=DRIVE_TIMEOUT,
                    follow_redirects=False,
                    verify=shared_tls(),
                ) as client:
                    response = await client.request(
                        method,
                        url,
                        params=params,
                        json=json_body,
                        content=content,
                        headers=headers,
                    )
            except httpx.HTTPError as exc:
                logger.warning("drive: no answer (%s)", type(exc).__name__)
                raise ToolError(_DRIVE_OFF) from None
            if response.status_code != 401:
                return response
            if last:
                raise ToolError(_REFUSED.format(email=email))
            token = await self._access_token(email, rejected=token)
        raise ToolError(_DRIVE_OFF)  # pragma: no cover - the loop always returns or raises

    @staticmethod
    def _drive_failed(response: httpx.Response) -> ToolError:
        """What the owner needs to hear for a refusal of Google Drive."""
        code = response.status_code
        body = response.text[:2000]
        logger.warning("drive: refused (%s)", code)
        if code == 403 and ("accessNotConfigured" in body or "SERVICE_DISABLED" in body):
            return ToolError(_DRIVE_API_OFF)
        if code == 403 and ("insufficientPermissions" in body or "SCOPE_INSUFFICIENT" in body):
            return ToolError(_DRIVE_SCOPE)
        if code == 403 and "storageQuotaExceeded" in body:
            return ToolError("Google Drive của tài khoản này đã đầy. Cần xoá bớt tệp rồi thử lại.")
        if code == 429 or (code == 403 and "imitExceeded" in body):
            return ToolError("Google đang giới hạn số lần gọi. Chờ vài phút rồi thử lại.")
        if code >= 500:
            return ToolError(_DRIVE_OFF)
        return ToolError(f"Google Drive từ chối yêu cầu (mã {code}).")

    async def _doc_folder(self, email: str, name: str) -> str:
        """The id of the folder Eve keeps its documents in; made when it is not there yet.

        ``drive.file`` only shows files Eve made, so the folder is looked up by the mark Eve put
        on it, and never a folder of the owner's own with the same name."""
        safe = name.replace("\\", "\\\\").replace("'", "\\'")
        query = (
            f"name = '{safe}' and mimeType = '{FOLDER_MIME}' and trashed = false "
            "and appProperties has { key='eve' and value='docs' }"
        )
        found = await self._drive(
            email,
            "GET",
            DRIVE_FILES_URL,
            params={"q": query, "fields": "files(id)", "pageSize": "1", "spaces": "drive"},
        )
        if found.status_code >= 300:
            raise self._drive_failed(found)
        files = found.json().get("files") or []
        if files and _FILE_ID.fullmatch(str(files[0].get("id", ""))):
            return str(files[0]["id"])
        made = await self._drive(
            email,
            "POST",
            DRIVE_FILES_URL,
            params={"fields": "id"},
            json_body={"name": name, "mimeType": FOLDER_MIME, "appProperties": {"eve": "docs"}},
        )
        if made.status_code >= 300:
            raise self._drive_failed(made)
        folder_id = str(made.json().get("id", ""))
        if not _FILE_ID.fullmatch(folder_id):
            raise ToolError(_DRIVE_OFF)
        return folder_id

    async def create_doc(
        self,
        email: str,
        title: str,
        html: str,
        *,
        folder: str = DOC_FOLDER,
        share: bool = True,
    ) -> CreatedDoc:
        """Make a Google Doc from finished HTML (Google converts it) in the folder "Eve".

        ``share``: anyone with the link may read it (never edit). When Google refuses to share
        (a workspace rule), the document stays private and ``note`` says so.
        Raises ``ToolError`` with a sentence the owner can act on."""
        if email not in self.doc_accounts():
            raise ToolError(_NO_DRIVE)
        data = html.encode("utf-8")
        if not data or len(data) > MAX_DOC_BYTES:
            raise ToolError("Nội dung tài liệu trống hoặc quá lớn (tối đa 5 MB).")
        name = " ".join("".join(c for c in title if c.isprintable()).split())[:150]
        folder_name = " ".join("".join(c for c in folder if c.isprintable()).split())[:80]
        folder_id = await self._doc_folder(email, folder_name or DOC_FOLDER)
        boundary = "eve" + secrets.token_hex(16)
        meta = json.dumps(
            {"name": name or "Tài liệu Eve", "mimeType": DOC_MIME, "parents": [folder_id]},
            ensure_ascii=False,
        ).encode()
        body = b"".join(
            (
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(),
                meta,
                f"\r\n--{boundary}\r\nContent-Type: text/html; charset=UTF-8\r\n\r\n".encode(),
                data,
                f"\r\n--{boundary}--".encode(),
            )
        )
        made = await self._drive(
            email,
            "POST",
            DRIVE_UPLOAD_URL,
            params={"uploadType": "multipart", "fields": "id"},
            content=body,
            content_type=f"multipart/related; boundary={boundary}",
        )
        if made.status_code >= 300:
            raise self._drive_failed(made)
        file_id = str(made.json().get("id", ""))
        if not _FILE_ID.fullmatch(file_id):
            raise ToolError(_DRIVE_OFF)
        shared, note = False, ""
        if share:
            granted = await self._drive(
                email,
                "POST",
                f"{DRIVE_FILES_URL}/{file_id}/permissions",
                params={"fields": "id"},
                json_body={"role": "reader", "type": "anyone", "allowFileDiscovery": False},
            )
            shared = granted.status_code < 300
            if not shared:
                logger.warning("drive: sharing refused (%s)", granted.status_code)
                note = (
                    "Google không cho chia sẻ bằng link (có thể quản trị viên tên miền đã chặn). "
                    "Tài liệu đang để riêng tư."
                )
        url = f"https://docs.google.com/document/d/{file_id}/edit?usp=sharing"
        return CreatedDoc(file_id, url, shared, folder_name or DOC_FOLDER, note)

    # -- tools -------------------------------------------------------------------------------

    async def refresh_tools(self) -> None:
        """Read the tool lists of the services in use; one that fails keeps its last list."""
        used = {sid for a in self._load().accounts for sid in a.services}

        async def read(service: GoogleService) -> None:
            try:
                self._remote[service.id] = await self._mcp.list_tools(service.url)
                self._errors.pop(service.id, None)
            except ToolError as exc:
                self._errors[service.id] = exc.message

        await asyncio.gather(*(read(s) for s in SERVICES if s.id in used))

    async def loop(self) -> None:
        """Keep the tool lists fresh; wakes at once after a new sign-in."""
        while True:
            self._wake.clear()
            wait = REFRESH_SECONDS
            try:
                await self.refresh_tools()
                if self._errors:
                    wait = RETRY_SECONDS
            except Exception:
                logger.exception("google workspace: reading the tool lists failed")
                wait = RETRY_SECONDS
            try:
                await asyncio.wait_for(self._wake.wait(), wait)
            except TimeoutError:
                continue

    def tools(self) -> list[Tool]:
        accounts = self._load().accounts
        out: list[Tool] = []
        for service in SERVICES:
            emails = [a.email for a in accounts if service.id in a.services]
            if emails:
                out.extend(
                    self._tool(service, remote, emails, ask=len(accounts) > 1)
                    for remote in self._remote.get(service.id, [])
                )
        return out

    def _tool(
        self, service: GoogleService, remote: RemoteTool, emails: list[str], *, ask: bool
    ) -> Tool:
        known = f"{service.id}_{remote.name}"
        level = level_of(known, remote.read_only)
        parameters = remote.parameters
        if ask:
            parameters = copy.deepcopy(parameters)
            parameters.setdefault("type", "object")
            properties = parameters.setdefault("properties", {})
            properties["account"] = {
                "type": "string",
                "enum": emails,
                "description": "Which of the owner's Google accounts to use. Ask the owner when "
                "it is not clear.",
            }
            parameters["required"] = [*(parameters.get("required") or []), "account"]

        async def handler(args: dict[str, Any], _: ToolContext) -> ToolResult:
            arguments = dict(args)
            email = emails[0]
            if ask:
                email = str(arguments.pop("account", "")).strip().lower()
                if email not in emails:
                    raise ToolError("account must be one of: " + ", ".join(emails))
            # The call Google asks about is repeated exactly, whatever happens to ``args``.
            return await self._run(service, remote.name, copy.deepcopy(arguments), email)

        return Tool(
            name=safe_name(PREFIX, f"{service.id}_{remote.name}"),
            description=f"[{service.product}] {remote.description}"[:1500],
            parameters=parameters,
            level=level,
            source=f"google:{service.id}",
            handler=handler,
            untrusted_output=True,
            # After outside text: what sends, deletes or shares is the owner's alone, also at
            # "Toàn quyền" and in unattended work; what could carry text to others is asked each
            # time. Drafts, labels and tasks stay in the owner's account and run.
            public=level is Level.FULL,
            egress=known in REACHES_OTHERS,
            lazy=True,
        )

    async def _run(
        self,
        service: GoogleService,
        tool: str,
        arguments: dict[str, Any],
        email: str,
        answer: dict[str, Any] | None = None,
    ) -> ToolResult:
        token = await self._access_token(email)
        try:
            result = await self._mcp.call(service.url, tool, arguments, token, answer)
        except GoogleAuthError:
            # Expired early or cancelled: one new token, one more try.
            token = await self._access_token(email, rejected=token)
            try:
                result = await self._mcp.call(service.url, tool, arguments, token, answer)
            except GoogleAuthError:
                raise ToolError(_REFUSED.format(email=email)) from None
        if isinstance(result, Approval):
            approval = result

            async def resume() -> ToolResult:
                return await self._run(service, tool, arguments, email, approval.answer)

            return OwnerQuestion(service.product, approval.preview, resume)
        text = render(result)
        if result.get("isError") is True:
            raise ToolError(text[:2000] or "Google reported an error")
        return text or "Done."


_SIGN_IN_AGAIN = (
    "the Google sign-in of {email} is no longer valid. Tell the owner to sign in again in "
    "Kết nối MCP > Đang kết nối > Google Workspace."
)
_NO_DRIVE = (
    "Chưa có tài khoản Google nào bật Google Drive. Mở Kết nối MCP > Đang kết nối > Google "
    "Workspace, bật Google Drive rồi đăng nhập lại để Eve tạo được Google Doc."
)
_DRIVE_OFF = "Không nối được Google Drive lúc này. Thử lại sau ít phút."
_DRIVE_API_OFF = (
    "Google Drive API chưa được bật trong dự án Google Cloud của chủ. Bật Google Drive API tại "
    "APIs & Services > Library rồi thử lại."
)
_DRIVE_SCOPE = (
    "Tài khoản Google chưa cấp quyền tạo tệp trên Drive. Đăng nhập lại trong Kết nối MCP > Đang "
    "kết nối > Google Workspace và tick quyền Drive."
)
_REFUSED = (
    "Google refuses the sign-in of {email}. The OAuth client may lack 'Use this client for an "
    "AI-powered agent', or access was cancelled. Tell the owner to check the client in Google "
    "Cloud and sign in again in Kết nối MCP > Đang kết nối > Google Workspace."
)
