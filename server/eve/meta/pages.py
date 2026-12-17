# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Facebook Pages of one Brain, connected once for everything (v0.1.3).

The owner makes a Meta app of their own, signs in with Facebook from the Meta card and ticks the
Pages to connect. The same connection then serves the customer Chatbots and the Page tools of
the chat (the owner's own Messenger channel is gone since v0.1.14). One app has one webhook
address at Meta, so every Page
of the app arrives at one address of Eve (:mod:`eve.meta.hub` hands the events out by Page).

Safety:

* A sign-in starts only from the signed-in owner's session after the password or PIN (at the
  route); ``state`` is random, single use and lives ten minutes. The callback only exchanges the
  code and keeps the result in memory; finishing needs the session that started.
* App secrets and Page tokens live in one encrypted secret of the Brain. They never appear in a
  response, a log line or an error.
* Pages connected before v0.1.3 are copied in, never moved: the secrets they had stay where an
  older Eve looks for them, so going back to the version before keeps working.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from typing import Any
from urllib.parse import urlencode

from eve.core.db import utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.meta.graph import Graph, MetaError
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.meta")

SECRET = "meta.connection"  # noqa: S105  # nosec B105 - the name of a secret, not its value
VERIFY_SECRET = "meta.verify_token"  # noqa: S105  # nosec B105 - the name of a secret
HOOK_SECRET = "meta.hook_token"  # noqa: S105  # nosec B105 - the name of a secret
CALLBACK_PATH = "/api/meta/oauth-callback"
PRIVACY_PATH = "/privacy/meta"
DIALOG = "https://www.facebook.com"
MAX_PAGES = 50
GRANT_TTL = 600.0
MAX_GRANTS = 5

#: Messages, comments and posts of a Page. business_management lists Pages that belong to a
#: business portfolio.
PAGE_SCOPES = (
    "pages_show_list",
    "pages_messaging",
    "pages_manage_metadata",
    "pages_read_engagement",
    "pages_read_user_content",
    "pages_manage_engagement",
    "pages_manage_posts",
    "business_management",
)
#: Instagram of the Page and the numbers of its posts. Facebook refuses the whole sign-in when
#: the app does not have one of these yet, so the owner can sign in without them.
EXTRA_SCOPES = (
    "read_insights",
    "instagram_basic",
    "instagram_manage_messages",
    "instagram_manage_comments",
    "instagram_manage_insights",
)
INSTAGRAM_SCOPES = ("instagram_basic", "instagram_manage_messages", "instagram_manage_comments")

#: What the app asks Meta to send. The first two are needed; Meta may refuse the others.
PAGE_FIELDS = ("messages", "messaging_postbacks")
PAGE_EXTRA_FIELDS = ("message_echoes", "feed")
INSTAGRAM_FIELDS = ("messages", "messaging_postbacks", "comments")

#: What happens to a comment under a Page's post: nothing, only shown in the Hộp thư, or the
#: bot of the Page answers in public.
COMMENT_MODES = ("off", "inbox", "reply")

_APP_ID = re.compile(r"[0-9]{5,32}")
_APP_SECRET = re.compile(r"[A-Za-z0-9]{16,128}")
_DIGITS = re.compile(r"[0-9]{1,32}")


class MetaConnectionError(EveError):
    """The connection could not be made or used (shown to the owner)."""

    code = "meta_connection"


@dataclass(frozen=True)
class MetaPage:
    """One connected Page, as stored."""

    id: str
    name: str
    token: str = field(repr=False)
    app_secret: str = field(repr=False)
    #: "" for a Page added by hand before v0.1.3 (found out at the first check).
    app_id: str = ""
    instagram_id: str = ""
    instagram_name: str = ""
    connected_at: str = ""
    comments: str = "inbox"
    #: The bot may send a commenter one private message.
    private_reply: bool = False
    #: Messages and comments of the Page's Instagram account.
    instagram: bool = True


@dataclass(frozen=True)
class _Stored:
    app_id: str = ""
    app_secret: str = field(default="", repr=False)
    pages: tuple[MetaPage, ...] = ()


@dataclass
class _Grant:
    """One sign-in in progress (memory only)."""

    session_hash: str
    created: float
    app_id: str
    app_secret: str = field(repr=False)
    redirect: str = ""
    status: str = "waiting"  # waiting | exchanging | ready | failed
    error: str = ""
    pages: list[MetaPage] = field(default_factory=list, repr=False)


def session_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


def check_app(app_id: str, app_secret: str) -> None:
    """Refuse what cannot be the id and the secret of a Meta app before anyone is asked."""
    if not _APP_ID.fullmatch(app_id):
        raise MetaConnectionError("App ID must be the digits shown on the app's page")
    if not _APP_SECRET.fullmatch(app_secret):
        raise MetaConnectionError("the App secret does not look right; copy it again")


def _page(raw: Any) -> MetaPage | None:
    known = MetaPage.__dataclass_fields__
    if not isinstance(raw, dict) or not _DIGITS.fullmatch(str(raw.get("id") or "")):
        return None
    return MetaPage(**{k: v for k, v in raw.items() if k in known})


class MetaPages:
    """The connected Pages, the sign-in and what Meta has to be told about them."""

    def __init__(
        self,
        secrets_store: SecretStore,
        audit: AuditLog,
        graph: Graph,
        *,
        public_url: Callable[[], str | None],
    ) -> None:
        self._secrets = secrets_store
        self._audit = audit
        self.graph = graph
        self._public_url = public_url
        #: ``/b/<Brain id>`` in the webhook address (set by :class:`eve.state.AppState`).
        self.path_prefix = ""
        #: Whether another Brain answers on a Page already (set by :class:`eve.state.AppState`).
        self.taken: Callable[[str], bool] = lambda page_id: False
        #: Called after a Page got a new token (set by :class:`eve.meta.hub.MetaHub`).
        self.on_renewed: Callable[[MetaPage], None] = lambda page: None
        self._grants: dict[str, _Grant] = {}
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
            pages = tuple(p for p in map(_page, raw.get("pages") or []) if p is not None)
            self._cache = _Stored(
                str(raw.get("app_id") or ""), str(raw.get("app_secret") or ""), pages
            )
        except NotFoundError:
            self._cache = _Stored()
        except (ValueError, TypeError, AttributeError):
            logger.exception("meta: the stored connection cannot be read")
            raise MetaConnectionError("the stored Meta connection cannot be read") from None
        return self._cache

    def _save(self, stored: _Stored, actor: str | None = None) -> None:
        body = {
            "app_id": stored.app_id,
            "app_secret": stored.app_secret,
            "pages": [asdict(p) for p in stored.pages],
        }
        self._secrets.set(SECRET, json.dumps(body, ensure_ascii=False), actor=actor)
        self._cache = stored

    def _put(self, pages: Iterable[MetaPage], *, actor: str | None = None) -> None:
        """Add or replace Pages in one step."""
        new = {p.id: p for p in pages}
        with self._guard:
            stored = self._load()
            kept = [new.pop(p.id, p) for p in stored.pages]
            rows = (*kept, *new.values())
            if len(rows) > MAX_PAGES:
                raise MetaConnectionError(f"at most {MAX_PAGES} Pages")
            self._save(replace(stored, pages=rows), actor)

    def pages(self) -> tuple[MetaPage, ...]:
        return self._load().pages

    def page(self, page_id: str) -> MetaPage:
        found = self.find(page_id)
        if found is None:
            raise NotFoundError("this Page is not connected")
        return found

    def find(self, page_id: str) -> MetaPage | None:
        return next((p for p in self.pages() if p.id == page_id), None)

    def by_instagram(self, instagram_id: str) -> MetaPage | None:
        if not instagram_id:
            return None
        return next((p for p in self.pages() if p.instagram_id == instagram_id), None)

    def adopt(
        self, page_id: str, name: str, token: str, app_secret: str, *, app_id: str = "",
        renew: bool = False, actor: str | None = None,
    ) -> None:  # fmt: skip
        """Take in a Page connected another way (a typed token, the old Messenger channel's button,
        a Page from before v0.1.3). ``renew``: its token is newer than the one kept here."""
        if not _DIGITS.fullmatch(page_id) or not token or not app_secret:
            return
        with self._guard:
            current = self.find(page_id)
            if current is not None and not renew:
                return
            base = current or MetaPage(
                page_id, "", "", "", connected_at=utcnow().isoformat(timespec="seconds")
            )
            same_app = base.app_secret == app_secret
            self._put(
                [
                    replace(
                        base,
                        name=(name or base.name or page_id)[:120],
                        token=token,
                        app_secret=app_secret,
                        app_id=app_id or (base.app_id if same_app else ""),
                    )
                ],
                actor=actor,
            )

    def check_taken(self, page_id: str) -> None:
        """One Page, one Brain: two would answer the same person."""
        if self.taken(page_id):
            raise ConflictError("another Brain answers on this Page already")

    def set_options(
        self,
        page_id: str,
        *,
        comments: str | None = None,
        private_reply: bool | None = None,
        instagram: bool | None = None,
        actor: str | None = None,
    ) -> MetaPage:
        with self._guard:
            page = self.page(page_id)
            if comments is not None:
                if comments not in COMMENT_MODES:
                    raise MetaConnectionError("unknown comment mode")
                page = replace(page, comments=comments)
            if private_reply is not None:
                page = replace(page, private_reply=private_reply)
            if instagram is not None:
                page = replace(page, instagram=instagram)
            self._put([page], actor=actor)
        self._audit.record(
            "meta.page.options",
            "success",
            actor=actor,
            target=page_id,
            details={
                "comments": page.comments,
                "private_reply": page.private_reply,
                "instagram": page.instagram,
            },
        )
        return page

    # -- addresses and the secrets Eve makes ---------------------------------------------------

    def _made(self, name: str) -> str:
        """A random secret Eve makes once (the verify token, the webhook path)."""
        with self._guard:
            try:
                return self._secrets.get(name)
            except NotFoundError:
                value = secrets.token_urlsafe(24)
                self._secrets.set(name, value)
                return value

    def verify_token(self) -> str:
        return self._made(VERIFY_SECRET)

    def hook_token(self) -> str:
        return self._made(HOOK_SECRET)

    def address(self, path: str) -> str | None:
        base = self._public_url()
        return base + path if base and base.startswith("https://") else None

    def redirect_url(self) -> str | None:
        """The address to paste into the Meta app; None without public HTTPS."""
        return self.address(CALLBACK_PATH)

    def privacy_url(self) -> str | None:
        return self.address(PRIVACY_PATH)

    def webhook_url(self) -> str | None:
        return self.address(f"/webhooks{self.path_prefix}/meta/{self.hook_token()}")

    def app_id(self) -> str:
        return self._load().app_id

    def app_secrets(self) -> dict[str, frozenset[str]]:
        """App secret -> the Page and Instagram ids its signature speaks for."""
        out: dict[str, frozenset[str]] = {}
        stored = self._load()
        if stored.app_secret:
            out[stored.app_secret] = frozenset()
        for p in stored.pages:
            ids = {p.id, p.instagram_id} - {""}
            out[p.app_secret] = out.get(p.app_secret, frozenset()) | ids
        return out

    # -- sign-in -----------------------------------------------------------------------------

    def _purge(self) -> None:
        now = time.monotonic()
        for state, grant in list(self._grants.items()):
            if now - grant.created > GRANT_TTL:
                self._grants.pop(state, None)

    def _mine(self, session_id: str) -> tuple[str, _Grant] | None:
        self._purge()
        mine = session_hash(session_id)
        for state, grant in list(self._grants.items()):
            if hmac.compare_digest(grant.session_hash, mine):
                return state, grant
        return None

    async def start(
        self,
        session_id: str,
        *,
        app_id: str | None,
        app_secret: str | None,
        basic: bool = False,
        actor: str | None,
    ) -> str:
        """Check the app, begin a sign-in and return Facebook's page. Empty fields mean the
        stored app. ``basic``: without the Instagram and insights permissions."""
        redirect = self.redirect_url()
        if redirect is None:
            raise MetaConnectionError("Eve needs a public HTTPS address before connecting")
        stored = await asyncio.to_thread(self._load)
        app_id = (app_id or "").strip() or stored.app_id
        typed = (app_secret or "").strip()
        # A new app id needs its own secret: the stored one belongs to the stored app.
        app_secret = typed or (stored.app_secret if app_id == stored.app_id else "")
        check_app(app_id, app_secret)
        try:
            # The id and the secret must belong together before Facebook is opened.
            await self.graph.call(
                "GET", app_id, token=f"{app_id}|{app_secret}", params={"fields": "id,name"}
            )
        except MetaError as exc:
            if exc.meta_code:
                raise MetaConnectionError("the App ID or the App secret is wrong") from None
            raise
        self._purge()
        mine = session_hash(session_id)
        for state, grant in list(self._grants.items()):  # one sign-in per session
            if grant.session_hash == mine:
                self._grants.pop(state, None)
        if len(self._grants) >= MAX_GRANTS:
            raise MetaConnectionError("too many sign-ins at once; wait a few minutes")
        state = secrets.token_urlsafe(32)
        self._grants[state] = _Grant(mine, time.monotonic(), app_id, app_secret, redirect)
        scopes = PAGE_SCOPES if basic else PAGE_SCOPES + EXTRA_SCOPES
        query = {
            "client_id": app_id,
            "redirect_uri": redirect,
            "state": state,
            "response_type": "code",
            "scope": ",".join(scopes),
            "auth_type": "rerequest",
        }
        await asyncio.to_thread(self._audit.record, "meta.oauth.start", "success", actor=actor)
        return f"{DIALOG}/{self.graph.version}/dialog/oauth?{urlencode(query)}"

    def waiting_for(self, state: str) -> bool:
        """Whether a sign-in of this Brain waits for ``state``."""
        self._purge()
        return bool(state) and state in self._grants

    async def callback(self, state: str, code: str, error: str = "") -> None:
        """Facebook sent the browser back (no session here): exchange the code, keep the result."""
        self._purge()
        grant = self._grants.get(state) if state else None
        if grant is None or grant.status != "waiting":
            raise MetaConnectionError("this sign-in has expired; click the button again")
        grant.status = "exchanging"  # the code and the state are good for one use
        outcome = "failure"
        try:
            if error or not code:
                raise MetaConnectionError("cancelled")
            grant.pages = await self._exchange(grant, code)
            grant.status, outcome = "ready", "success"
        except (MetaConnectionError, MetaError) as exc:
            grant.status, grant.error = "failed", exc.message
        await asyncio.to_thread(self._audit.record, "meta.oauth.callback", outcome)

    async def _exchange(self, grant: _Grant, code: str) -> list[MetaPage]:
        client = {"client_id": grant.app_id, "client_secret": grant.app_secret}
        short = await self.graph.call(
            "GET",
            "oauth/access_token",
            params={**client, "redirect_uri": grant.redirect, "code": code},
        )
        # Pages read with a long-lived user token get tokens that do not expire; with the short
        # one they would stop within hours, so Eve never goes on without it.
        long = await self.graph.call(
            "GET",
            "oauth/access_token",
            params={
                **client,
                "grant_type": "fb_exchange_token",
                "fb_exchange_token": str(short.get("access_token") or ""),
            },
        )
        user_token = long.get("access_token")
        if not isinstance(user_token, str) or not user_token:
            raise MetaConnectionError("no_long_token")
        rows = await self._accounts(user_token, grant.app_secret)
        now = utcnow().isoformat(timespec="seconds")
        pages = []
        for row in rows:
            page_id, token = str(row.get("id") or ""), row.get("access_token")
            if not _DIGITS.fullmatch(page_id) or not isinstance(token, str) or not token:
                continue
            linked = row.get("instagram_business_account")
            linked = linked if isinstance(linked, dict) else {}
            ig_id = str(linked.get("id") or "")
            pages.append(
                MetaPage(
                    id=page_id,
                    name=str(row.get("name") or page_id)[:120],
                    token=token,
                    app_secret=grant.app_secret,
                    app_id=grant.app_id,
                    instagram_id=ig_id if _DIGITS.fullmatch(ig_id) else "",
                    instagram_name=str(linked.get("username") or "")[:60],
                    connected_at=now,
                )
            )
        if not pages:
            raise MetaConnectionError("no_page")
        return pages

    async def _accounts(self, user_token: str, app_secret: str) -> list[dict[str, Any]]:
        """Every Page the person shared with the app, page by page."""
        rows: list[dict[str, Any]] = []
        after = ""
        fields = "id,name,access_token,instagram_business_account{id,username}"
        for _ in range(5):
            params = {"fields": fields, "limit": "100"} | ({"after": after} if after else {})
            try:
                got = await self.graph.call(
                    "GET", "me/accounts", token=user_token, app_secret=app_secret, params=params
                )
            except MetaError as exc:
                if not exc.permission or "instagram" not in fields:
                    raise
                # Signed in without the Instagram permissions: the Pages still connect.
                fields = "id,name,access_token"
                continue
            rows.extend(r for r in got.get("data") or [] if isinstance(r, dict))
            paging = got.get("paging")
            cursors = paging.get("cursors") if isinstance(paging, dict) else None
            after = str(cursors.get("after") or "") if isinstance(cursors, dict) else ""
            if not after or not (isinstance(paging, dict) and paging.get("next")):
                break
        return rows

    def status(self, session_id: str) -> dict[str, Any]:
        """This session's sign-in, without any token."""
        found = self._mine(session_id)
        if found is None:
            return {"status": "none", "pages": [], "error": ""}
        grant = found[1]
        return {
            "status": "waiting" if grant.status == "exchanging" else grant.status,
            "pages": [
                {"id": p.id, "name": p.name, "instagram": p.instagram_name} for p in grant.pages
            ],
            "error": grant.error,
        }

    def cancel(self, session_id: str) -> None:
        found = self._mine(session_id)
        if found is not None:
            self._grants.pop(found[0], None)

    async def finish(
        self, session_id: str, page_ids: list[str], *, actor: str | None
    ) -> list[MetaPage]:
        """Store the Pages the owner ticked and register the webhook of the app."""
        found = self._mine(session_id)
        if found is None or found[1].status != "ready":
            raise MetaConnectionError("the sign-in is not finished on Facebook's page yet")
        state, grant = found
        chosen = [p for p in grant.pages if p.id in set(page_ids)]
        if not chosen:
            raise MetaConnectionError("tick at least one of the Pages listed")
        saved = await asyncio.to_thread(self._connect, grant, chosen, actor)
        self._grants.pop(state, None)
        await self.register_webhook(grant.app_id, grant.app_secret)
        return saved

    def _connect(self, grant: _Grant, chosen: list[MetaPage], actor: str | None) -> list[MetaPage]:
        with self._guard:
            saved = []
            for new in chosen:
                old = self.find(new.id)
                if old is not None:  # signing in again keeps what the owner chose for the Page
                    new = replace(
                        new,
                        comments=old.comments,
                        private_reply=old.private_reply,
                        instagram=old.instagram,
                    )
                saved.append(new)
            self._put(saved, actor=actor)
            self._save(
                replace(self._load(), app_id=grant.app_id, app_secret=grant.app_secret), actor
            )
        for page in saved:
            self.on_renewed(page)
            self._audit.record("meta.connect", "success", actor=actor, target=page.id)
        return saved

    def remove(self, page_id: str, *, actor: str | None) -> MetaPage:
        """Forget a Page. The app's id and secret stay for the next sign-in while a Page uses
        the app, and go with the last one."""
        with self._guard:
            page = self.page(page_id)
            stored = self._load()
            rows = tuple(p for p in stored.pages if p.id != page_id)
            self._save(replace(stored, pages=rows) if rows else _Stored(), actor)
        self._audit.record("meta.disconnect", "success", actor=actor, target=page_id)
        return page

    # -- what Meta is told ---------------------------------------------------------------------

    async def register_webhook(self, app_id: str, app_secret: str) -> None:
        """Point the app's webhook at Eve. Meta calls the address while this runs."""
        url = self.webhook_url()
        if url is None:
            raise MetaConnectionError("Eve needs a public HTTPS address before connecting")
        token = await asyncio.to_thread(self.verify_token)

        async def subscribe(kind: str, fields: tuple[str, ...]) -> None:
            await self.graph.call(
                "POST",
                f"{app_id}/subscriptions",
                token=f"{app_id}|{app_secret}",
                data={
                    "object": kind,
                    "callback_url": url,
                    "fields": ",".join(fields),
                    "include_values": "true",
                    "verify_token": token,
                },
            )

        try:
            await subscribe("page", PAGE_FIELDS + PAGE_EXTRA_FIELDS)
        except MetaError:
            # Comments and echoes are extras: the messages must not be lost over them.
            await subscribe("page", PAGE_FIELDS)
        if any(p.instagram_id and p.app_secret == app_secret for p in self.pages()):
            try:
                await subscribe("instagram", INSTAGRAM_FIELDS)
            except MetaError as exc:
                logger.info("meta: instagram webhook not registered (code %s)", exc.meta_code)

    async def subscribe_page(self, page: MetaPage) -> None:
        """Ask Meta to send this Page's events. One field more at a time: one that Meta refuses
        must not take the others away."""
        accepted: list[str] = list(PAGE_FIELDS)
        await self._subscribe(page, accepted)
        for extra in PAGE_EXTRA_FIELDS:
            try:
                await self._subscribe(page, [*accepted, extra])
            except MetaError as exc:
                logger.info("meta: %s not subscribed (code %s)", extra, exc.meta_code)
                continue
            accepted.append(extra)

    async def _subscribe(self, page: MetaPage, fields: list[str]) -> None:
        await self.graph.call(
            "POST",
            f"{page.id}/subscribed_apps",
            token=page.token,
            app_secret=page.app_secret,
            data={"subscribed_fields": ",".join(fields)},
        )

    async def unsubscribe_page(self, page: MetaPage) -> None:
        await self.graph.call(
            "DELETE", f"{page.id}/subscribed_apps", token=page.token, app_secret=page.app_secret
        )

    # -- health --------------------------------------------------------------------------------

    async def _debug(self, page: MetaPage) -> dict[str, Any]:
        """Meta's own view of a Page token: app, permissions, expiry."""
        token = f"{page.app_id}|{page.app_secret}" if page.app_id else page.token
        got = await self.graph.call(
            "GET", "debug_token", token=token, params={"input_token": page.token}
        )
        data = got.get("data")
        return data if isinstance(data, dict) else {}

    async def _subscriptions(self, page: MetaPage) -> dict[str, dict[str, Any]]:
        got = await self.graph.call(
            "GET", f"{page.app_id}/subscriptions", token=f"{page.app_id}|{page.app_secret}"
        )
        rows = [r for r in got.get("data") or [] if isinstance(r, dict)]
        return {str(r.get("object")): r for r in rows}

    async def check(self, page_id: str, *, in_use: bool) -> list[dict[str, Any]]:
        """A checklist: ``ok`` is True, False (the Page does not work) or None (an extra is
        missing). The screen has the words; ``detail`` holds only names and dates."""
        page = self.page(page_id)
        rows: list[dict[str, Any]] = []

        def add(name: str, ok: bool | None, detail: str = "", *, repair: bool = False) -> None:
            rows.append(
                {"id": name, "ok": ok, "detail": detail, "repair": repair and ok is not True}
            )

        try:
            info = await self._debug(page)
        except MetaError as exc:
            add("token", False, exc.message)
            return rows
        add("token", bool(info.get("is_valid")) and str(info.get("type")).upper() == "PAGE")
        app_id = str(info.get("app_id") or "")
        if not page.app_id and _APP_ID.fullmatch(app_id):
            page = replace(page, app_id=app_id)
            await asyncio.to_thread(self._put, [page])
        expires = info.get("expires_at")
        if isinstance(expires, int) and expires > 0:
            add("expiry", None, time.strftime("%Y-%m-%d", time.gmtime(expires)))
        scopes = {str(s) for s in info.get("scopes") or []}

        def permission(name: str, wanted: Iterable[str], *, needed: bool = False) -> None:
            lack = [s for s in wanted if s not in scopes]
            add(name, True if not lack else (False if needed else None), ", ".join(lack))

        permission("messages", ("pages_messaging", "pages_manage_metadata"), needed=True)
        permission("comments", ("pages_read_user_content", "pages_manage_engagement"))
        permission("posts", ("pages_manage_posts", "pages_read_engagement"))
        permission("insights", ("read_insights",))
        if page.instagram_id:
            permission("instagram", INSTAGRAM_SCOPES)
        if page.app_id:
            try:
                hooks = await self._subscriptions(page)
            except MetaError as exc:
                add("webhook", False, exc.message, repair=True)
            else:
                add(*self._hook_row(hooks.get("page") or {}), repair=True)
                if page.instagram_id and page.instagram:
                    ours = self._ours(hooks.get("instagram") or {})
                    add("instagram_webhook", True if ours else None, repair=True)
        if in_use:
            await self._check_subscription(page, add)
        return rows

    def _ours(self, hook: dict[str, Any]) -> bool:
        return bool(hook.get("active")) and hook.get("callback_url") == self.webhook_url()

    def _hook_row(self, hook: dict[str, Any]) -> tuple[str, bool | None, str]:
        names = {str(f.get("name") if isinstance(f, dict) else f) for f in hook.get("fields") or []}
        lack = [f for f in PAGE_FIELDS + PAGE_EXTRA_FIELDS if f not in names]
        if not self._ours(hook) or any(f in lack for f in PAGE_FIELDS):
            return "webhook", False, ", ".join(lack)
        return "webhook", None if lack else True, ", ".join(lack)

    async def _check_subscription(self, page: MetaPage, add: Callable[..., None]) -> None:
        try:
            got = await self.graph.call(
                "GET", f"{page.id}/subscribed_apps", token=page.token, app_secret=page.app_secret
            )
        except MetaError as exc:
            add("subscription", False, exc.message, repair=True)
            return
        apps = [a for a in got.get("data") or [] if isinstance(a, dict)]
        mine: dict[str, Any] = next(
            (a for a in apps if not page.app_id or str(a.get("id")) == page.app_id), {}
        )
        fields = {str(f) for f in mine.get("subscribed_fields") or []}
        lack = [f for f in PAGE_FIELDS + PAGE_EXTRA_FIELDS if f not in fields]
        bad = any(f in lack for f in PAGE_FIELDS)
        ok = False if bad else (None if lack else True)
        add("subscription", ok, ", ".join(lack), repair=True)

    async def repair(self, page_id: str, *, in_use: bool, actor: str | None) -> None:
        """Register the webhook and, for a Page in use, its subscription again."""
        page = self.page(page_id)
        if not page.app_id:
            raise ConflictError("sign in with Facebook again for this Page first")
        await self.register_webhook(page.app_id, page.app_secret)
        if in_use:
            await self.subscribe_page(page)
        await asyncio.to_thread(
            self._audit.record, "meta.repair", "success", actor=actor, target=page_id
        )


__all__ = [
    "CALLBACK_PATH",
    "COMMENT_MODES",
    "PRIVACY_PATH",
    "MetaConnectionError",
    "MetaPage",
    "MetaPages",
]
