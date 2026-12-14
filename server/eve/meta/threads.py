# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Replies under the owner's Threads posts, in the Hộp thư and answered by a Chatbot (v0.1.3).

Threads has its own sign-in page, its own app id and secret (next to the ones of the Meta app)
and its own webhook, so it is kept apart from the Pages of :mod:`eve.meta.pages`. It has no
private messages for apps: every reply under a post is a public conversation, named after the
first reply of its thread.

Safety:

* The sign-in follows the same rules as the Pages': it starts and finishes in the signed-in
  owner's session, ``state`` is random, used once and lives ten minutes.
* A webhook body is read only after its signature matches the app secret of a connected account,
  and speaks only for the accounts connected with that secret.
* Threads takes the token as a parameter, not as a header. Addresses of requests are never
  logged (:mod:`eve.core.log`), and no token, app secret or code appears in an answer or an error.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hmac
import json
import logging
import math
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Any
from urllib.parse import urlencode

from eve.channels.base import SeenCache, split_text
from eve.chatbots.messenger import COMMENT, HEADER, plain, raw_id, signature
from eve.chatbots.runtime import Incoming
from eve.chatbots.service import Chatbots
from eve.chatbots.store import AccountView
from eve.core.db import utcnow
from eve.core.errors import EveError, NotFoundError
from eve.meta.graph import MetaError
from eve.meta.pages import (
    COMMENT_MODES,
    GRANT_TTL,
    MAX_GRANTS,
    MetaConnectionError,
    MetaPages,
    check_app,
    session_hash,
)
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.meta")

CHANNEL = "threads"
SECRET = "meta.threads"  # noqa: S105  # nosec B105 - the name of a secret, not its value
HOST = "https://graph.threads.net"
API = HOST + "/v1.0"
DIALOG = "https://threads.net/oauth/authorize"
CALLBACK_PATH = "/api/meta/threads/oauth-callback"
UNINSTALL_PATH = "/webhooks/threads-app/uninstall"
DELETE_PATH = "/webhooks/threads-app/delete"
#: Read the account, read the replies under its posts and answer them.
SCOPES = (
    "threads_basic",
    "threads_read_replies",
    "threads_manage_replies",
    "threads_content_publish",
)
MAX_ACCOUNTS = 20
#: Threads takes 500 characters in one post.
MAX_REPLY = 490
DAY = 86_400.0
#: A token lives 60 days and can be renewed from its second day on.
TOKEN_LIFE = 60 * DAY
RENEW_AFTER = 20 * DAY
RENEW_EVERY_S = 3600.0
#: How often the time of the last webhook call is written down.
MARK_EVERY = 3600.0

_ID = re.compile(r"[0-9]{1,32}")
_USERNAME = re.compile(r"[A-Za-z0-9._]{1,64}")


@dataclass(frozen=True)
class ThreadsAccount:
    """One connected Threads account, as stored."""

    id: str
    username: str
    token: str = field(repr=False)
    app_id: str = ""
    app_secret: str = field(default="", repr=False)
    token_at: float = 0.0
    expires_at: float = 0.0
    connected_at: str = ""
    comments: str = "inbox"
    last_webhook: float = 0.0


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
    account: ThreadsAccount | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Reply:
    """One reply under a post of a connected account."""

    account_id: str
    id: str
    thread: str
    post_id: str
    username: str
    text: str


def _account(raw: Any) -> ThreadsAccount | None:
    known = ThreadsAccount.__dataclass_fields__
    if not isinstance(raw, dict) or not _ID.fullmatch(str(raw.get("id") or "")):
        return None
    return ThreadsAccount(**{k: v for k, v in raw.items() if k in known})


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def parse(body: bytes) -> list[Reply]:
    """The new replies of a webhook body.

    Threads names the account in ``target_id`` and the news in ``values``; the ``entry`` and
    ``changes`` form of Meta's other webhooks is read as well."""
    data = _dict(json.loads(body))
    rows: list[tuple[str, dict[str, Any]]] = [
        (str(data.get("target_id") or ""), _dict(v)) for v in _list(data.get("values"))
    ]
    for entry in map(_dict, _list(data.get("entry"))):
        rows += [(str(entry.get("id") or ""), _dict(c)) for c in _list(entry.get("changes"))]
    found: list[Reply] = []
    for target, row in rows:
        if row.get("field") != "replies":
            continue
        value = _dict(row.get("value"))
        post = _dict(value.get("root_post"))
        reply_id = str(value.get("id") or "")
        post_id = str(post.get("id") or "")
        parent = str(_dict(value.get("replied_to")).get("id") or "")
        thread = reply_id if not parent or parent == post_id else parent
        username = str(value.get("username") or "")
        account_id = target or str(post.get("owner_id") or "")
        # These ids become part of an address Eve calls.
        if not all(_ID.fullmatch(i) for i in (account_id, reply_id, thread)):
            continue
        if not _USERNAME.fullmatch(username):
            continue
        found.append(
            Reply(
                account_id,
                reply_id,
                thread,
                post_id if _ID.fullmatch(post_id) else "",
                username,
                str(value.get("text") or "").strip()[:8000],
            )
        )
    return found


#: How long a reply with the very words Eve just published is taken for Eve's own.
OWN_TEXT_S = 120.0
#: Before the name of a writer on Threads: never mixed with the ids of other channels.
WRITER = "th:"


class ThreadsAccounts:
    """The connected Threads accounts: sign-in, tokens, webhook and the answers of the bots."""

    def __init__(
        self,
        secrets_store: SecretStore,
        audit: AuditLog,
        pages: MetaPages,
        chatbots: Chatbots,
        *,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._secrets = secrets_store
        self._audit = audit
        self.pages = pages
        self.chatbots = chatbots
        self._now = now
        self._grants: dict[str, _Grant] = {}
        self._cache: tuple[ThreadsAccount, ...] | None = None
        #: Held while the stored accounts are read, changed and written back.
        self._guard = threading.RLock()
        self._seen = SeenCache()
        self._posts: dict[str, str] = {}
        #: Ids and texts Eve published last. They come back through the webhook, sometimes before
        #: the conversation is stored, and the account may have a new name by then.
        #: A text counts only for a moment: a customer may well write "Dạ" too.
        self._own: deque[tuple[str, str, float]] = deque(maxlen=500)
        #: Whether another Brain answers on this account already (set by the state).
        self.taken: Callable[[str], bool] = lambda account_id: False
        chatbots.runtime.senders[CHANNEL] = self
        chatbots.on_removed[CHANNEL] = self.forget
        chatbots.checks[CHANNEL] = self._problem

    # -- storage -----------------------------------------------------------------------------

    def accounts(self) -> tuple[ThreadsAccount, ...]:
        with self._guard:  # a slow first read must not bring back what was just changed
            return self._cache if self._cache is not None else self._read()

    def _read(self) -> tuple[ThreadsAccount, ...]:
        try:
            raw = json.loads(self._secrets.get(SECRET))
            self._cache = tuple(a for a in map(_account, raw) if a is not None)
        except NotFoundError:
            self._cache = ()
        except (ValueError, TypeError):
            logger.exception("threads: the stored accounts cannot be read")
            raise MetaConnectionError("the stored Threads accounts cannot be read") from None
        return self._cache

    def _save(self, accounts: tuple[ThreadsAccount, ...], actor: str | None = None) -> None:
        if accounts:
            body = json.dumps([asdict(a) for a in accounts], ensure_ascii=False)
            self._secrets.set(SECRET, body, actor=actor)
        else:
            with contextlib.suppress(NotFoundError):
                self._secrets.delete(SECRET, actor=actor)
        self._cache = accounts

    def find(self, account_id: str) -> ThreadsAccount | None:
        return next((a for a in self.accounts() if a.id == account_id), None)

    def account(self, account_id: str) -> ThreadsAccount:
        found = self.find(account_id)
        if found is None:
            raise NotFoundError("this Threads account is not connected")
        return found

    def _change(self, account_id: str, *, actor: str | None = None, **values: Any) -> None:
        with self._guard:
            changed = replace(self.account(account_id), **values)
            rows = tuple(changed if a.id == account_id else a for a in self.accounts())
            self._save(rows, actor)

    def _put(self, account: ThreadsAccount, actor: str | None) -> None:
        with self._guard:
            old = self.find(account.id)
            if old is not None:
                account = replace(
                    account,
                    comments=old.comments,
                    connected_at=old.connected_at,
                    last_webhook=old.last_webhook,
                )
            rest = tuple(a for a in self.accounts() if a.id != account.id)
            if len(rest) >= MAX_ACCOUNTS:
                raise MetaConnectionError(f"at most {MAX_ACCOUNTS} Threads accounts")
            self._save((*rest, account), actor)

    def forget(self, account_id: str, actor: str | None = None) -> None:
        """The channel was taken off the Chatbots: its token goes with it."""
        with self._guard:
            if self.find(account_id) is not None:
                rest = tuple(a for a in self.accounts() if a.id != account_id)
                self._save(rest, actor)

    def set_comments(self, account_id: str, mode: str, *, actor: str | None) -> None:
        if mode not in COMMENT_MODES:
            raise MetaConnectionError("unknown comment mode")
        self._change(account_id, actor=actor, comments=mode)
        self._audit.record(
            "meta.threads.options", "success", actor=actor, target=account_id,
            details={"comments": mode},
        )  # fmt: skip

    def _channel(self, account_id: str) -> AccountView | None:
        return self.chatbots.store.find_account(CHANNEL, account_id)

    def _bot_name(self, account_id: str) -> str:
        view = self._channel(account_id)
        if view is None or not view.bot_id:
            return ""
        with contextlib.suppress(NotFoundError):
            return self.chatbots.store.bot(view.bot_id).name
        return ""

    def view(self) -> dict[str, Any]:
        """What the owner's screen shows. The verify token is pasted into the Threads app by the
        owner; without the path and the app secret it opens nothing."""
        base = self.pages.redirect_url() is not None
        return {
            "redirect_url": self.pages.address(CALLBACK_PATH),
            "uninstall_url": self.pages.address(UNINSTALL_PATH),
            "delete_url": self.pages.address(DELETE_PATH),
            "webhook_url": self.webhook_url(),
            "verify_token": self.pages.verify_token() if base else "",
            "accounts": [
                {
                    "id": a.id,
                    "username": a.username,
                    "app_id": a.app_id,
                    "connected_at": a.connected_at,
                    "comments": a.comments,
                    "bot": self._bot_name(a.id),
                }
                for a in self.accounts()
            ],
        }

    def webhook_url(self) -> str | None:
        return self.pages.address(
            f"/webhooks{self.pages.path_prefix}/threads/{self.pages.hook_token()}"
        )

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
        self, session_id: str, *, app_id: str, app_secret: str, actor: str | None
    ) -> str:
        """Begin a sign-in and return Threads' page. Empty fields mean the app of the account
        connected last."""
        redirect = self.pages.address(CALLBACK_PATH)
        if redirect is None:
            raise MetaConnectionError("Eve needs a public HTTPS address before connecting")
        known = await asyncio.to_thread(self.accounts)
        app_id, app_secret = app_id.strip(), app_secret.strip()
        if known and not app_secret and app_id in ("", known[-1].app_id):
            app_id, app_secret = known[-1].app_id, known[-1].app_secret
        check_app(app_id, app_secret)
        self.cancel(session_id)
        if len(self._grants) >= MAX_GRANTS:
            raise MetaConnectionError("too many sign-ins at once; wait a few minutes")
        state = secrets.token_urlsafe(32)
        self._grants[state] = _Grant(
            session_hash(session_id), time.monotonic(), app_id, app_secret, redirect
        )
        query = {
            "client_id": app_id,
            "redirect_uri": redirect,
            "scope": ",".join(SCOPES),
            "response_type": "code",
            "state": state,
        }
        await asyncio.to_thread(self._audit.record, "meta.threads.start", "success", actor=actor)
        return f"{DIALOG}?{urlencode(query)}"

    def waiting_for(self, state: str) -> bool:
        self._purge()
        return bool(state) and state in self._grants

    async def callback(self, state: str, code: str, error: str = "") -> None:
        """Threads sent the browser back (no session here): exchange the code, keep the result."""
        self._purge()
        grant = self._grants.get(state) if state else None
        if grant is None or grant.status != "waiting":
            raise MetaConnectionError("this sign-in has expired; click the button again")
        grant.status = "exchanging"  # the code and the state are good for one use
        outcome = "failure"
        try:
            if error or not code:
                raise MetaConnectionError("cancelled")
            grant.account = await self._exchange(grant, code)
            grant.status, outcome = "ready", "success"
        except EveError as exc:
            grant.status, grant.error = "failed", exc.message
        await asyncio.to_thread(self._audit.record, "meta.threads.callback", outcome)

    async def _exchange(self, grant: _Grant, code: str) -> ThreadsAccount:
        call = self.pages.graph.call
        short = await call(
            "POST",
            "oauth/access_token",
            host=HOST,
            versioned=False,
            data={
                "client_id": grant.app_id,
                "client_secret": grant.app_secret,
                "grant_type": "authorization_code",
                "redirect_uri": grant.redirect,
                # Threads ends the address with "#_", which is not a part of the code.
                "code": code.split("#", 1)[0],
            },
        )
        long = await call(
            "GET",
            "access_token",
            host=HOST,
            versioned=False,
            params={
                "grant_type": "th_exchange_token",
                "client_secret": grant.app_secret,
                "access_token": str(short.get("access_token") or ""),
            },
        )
        token = str(long.get("access_token") or "")
        if not token:
            raise MetaConnectionError("no_long_token")
        account = await self._whoami(token)
        now = self._now()
        return replace(
            account,
            app_id=grant.app_id,
            app_secret=grant.app_secret,
            token_at=now,
            expires_at=now + _seconds(long.get("expires_in")),
            connected_at=utcnow().isoformat(timespec="seconds"),
        )

    async def _whoami(self, token: str) -> ThreadsAccount:
        me = await self.pages.graph.call(
            "GET",
            "me",
            host=API,
            versioned=False,
            params={"fields": "id,username", "access_token": token},
        )
        account_id, username = str(me.get("id") or ""), str(me.get("username") or "")
        if not _ID.fullmatch(account_id):
            raise MetaConnectionError("Threads did not name the account")
        return ThreadsAccount(
            account_id, username if _USERNAME.fullmatch(username) else account_id, token
        )

    def status(self, session_id: str) -> dict[str, Any]:
        mine = self._mine(session_id)
        if mine is None:
            return {"status": "none", "username": "", "error": ""}
        grant = mine[1]
        return {
            "status": "waiting" if grant.status == "exchanging" else grant.status,
            "username": grant.account.username if grant.account is not None else "",
            "error": grant.error,
        }

    def cancel(self, session_id: str) -> None:
        mine = self._mine(session_id)
        if mine is not None:
            del self._grants[mine[0]]

    async def finish(self, session_id: str, *, actor: str) -> None:
        """Keep the account that signed in and add it to the channels of the Chatbots."""
        mine = self._mine(session_id)
        account = mine[1].account if mine is not None else None
        if mine is None or mine[1].status != "ready" or account is None:
            raise MetaConnectionError("this sign-in has expired; click the button again")
        if await asyncio.to_thread(self.taken, account.id):
            raise MetaConnectionError("another Brain answers on this account already")
        del self._grants[mine[0]]
        await asyncio.to_thread(self._put, account, actor)
        view = await asyncio.to_thread(self._channel, account.id)
        if view is None:
            view = await asyncio.to_thread(
                functools.partial(
                    self.chatbots.store.add_account,
                    CHANNEL,
                    "@" + account.username,
                    external_id=account.id,
                    actor=actor,
                )
            )
        await asyncio.to_thread(
            functools.partial(self.chatbots.store.account_state, view.id, error="")
        )
        self._audit.record("meta.threads.connect", "success", actor=actor, target=account.id)

    async def disconnect(self, account_id: str, *, actor: str) -> None:
        """Forget the account, with its channel and the conversations kept for it."""
        self.account(account_id)
        view = await asyncio.to_thread(self._channel, account_id)
        if view is not None:
            await self.chatbots.remove_account(view.id, actor=actor)
        await asyncio.to_thread(self.forget, account_id, actor)
        self._audit.record("meta.threads.disconnect", "success", actor=actor, target=account_id)

    # -- the token -----------------------------------------------------------------------------

    async def renew_due(self) -> None:
        """Renew the tokens that are a few weeks old. A failure is tried again an hour later and
        shown on the channel once the token is gone."""
        for account in await asyncio.to_thread(self.accounts):
            now = self._now()
            if now - account.token_at < RENEW_AFTER:
                continue
            try:
                fresh = await self.pages.graph.call(
                    "GET",
                    "refresh_access_token",
                    host=HOST,
                    versioned=False,
                    params={"grant_type": "th_refresh_token", "access_token": account.token},
                )
                token = str(fresh.get("access_token") or "")
                if not token:
                    raise MetaError("Threads sent no token")
                await asyncio.to_thread(
                    functools.partial(
                        self._change,
                        account.id,
                        token=token,
                        token_at=now,
                        expires_at=now + _seconds(fresh.get("expires_in")),
                    )
                )
                await self._rename(account.id, await self._whoami(token))
            except EveError as exc:
                logger.warning("threads: a sign-in was not renewed: %s", exc.message)
                gone = isinstance(exc, MetaError) and exc.token_gone
                view = await asyncio.to_thread(self._channel, account.id) if gone else None
                if view is not None:
                    await asyncio.to_thread(
                        functools.partial(
                            self.chatbots.store.account_state, view.id, error=exc.message
                        )
                    )

    async def loop(self) -> None:
        while True:
            try:
                await self.renew_due()
            except Exception:
                logger.exception("threads: renewing tokens failed")
            await asyncio.sleep(RENEW_EVERY_S)

    async def _problem(self, account_id: str) -> str:
        """What the channel list shows after a check; "" when the account works."""
        await self._rename(account_id, await self._whoami(self.account(account_id).token))
        return ""

    async def _rename(self, account_id: str, me: ThreadsAccount) -> None:
        """The account may have a new name; Eve tells its own replies by it."""
        if me.id == account_id and me.username not in (me.id, self.account(account_id).username):
            await asyncio.to_thread(
                functools.partial(self._change, account_id, username=me.username)
            )

    async def check(self, account_id: str) -> list[dict[str, Any]]:
        """What works and what is missing, in the words of the Meta card."""
        account = self.account(account_id)

        def row(name: str, ok: bool | None, detail: str = "") -> dict[str, Any]:
            return {"id": name, "ok": ok, "detail": detail, "repair": False}

        try:
            me = await self._whoami(account.token)
            await self._rename(account_id, me)
            token = row("token", me.id == account.id, "@" + me.username)
        except EveError as exc:
            token = row("token", False, exc.message)
        days = int((account.expires_at - self._now()) // DAY)
        bot = await asyncio.to_thread(self._bot_name, account_id)
        return [
            token,
            row("renewal", days > 7, str(max(days, 0))),
            row("received", True if account.last_webhook else None),
            row("bot", True if bot else None, bot),
        ]

    # -- the webhook ---------------------------------------------------------------------------

    def signed_for(self, body: bytes, headers: Mapping[str, str]) -> frozenset[str] | None:
        """The accounts the signature speaks for; None when no app of theirs signed it."""
        given = headers.get(HEADER, "").encode()
        found: set[str] = set()
        for account in self.accounts():  # no early exit: every account costs the same time
            made = signature(account.app_secret, body).encode()
            if hmac.compare_digest(made, given) and account.app_secret:
                found.add(account.id)
        return frozenset(found) if found else None

    def concerns(self, body: bytes, headers: Mapping[str, str]) -> bool:
        """Whether a signed body holds a reply for an account of this Brain."""
        ids = self.signed_for(body, headers) or frozenset()
        try:
            return any(r.account_id in ids for r in parse(body))
        except ValueError:
            return False

    async def deliver(self, body: bytes, headers: Mapping[str, str]) -> bool:
        """Hand the replies of a signed body to the Chatbots. False: not signed, nothing read."""
        ids = await asyncio.to_thread(self.signed_for, body, headers)
        if ids is None:
            return False
        try:
            replies = parse(body)
        except ValueError:
            return True
        for reply in replies:
            if reply.account_id in ids:
                await self._receive(reply)
        return True

    def _is_own(self, account_id: str, reply: Reply) -> bool:
        now = time.monotonic()
        return any(
            account_id == owner and what in (reply.id, reply.text) and now < until
            for owner, what, until in tuple(self._own)
        )

    async def _receive(self, reply: Reply) -> None:
        account = self.account(reply.account_id)
        if self._now() - account.last_webhook > MARK_EVERY:
            await asyncio.to_thread(
                functools.partial(self._change, account.id, last_webhook=self._now())
            )
        view = await asyncio.to_thread(self._channel, account.id)
        if view is None or account.comments == "off" or not reply.text:
            return
        # What the account itself wrote comes back here: answering it would never end.
        if reply.username.lower() == account.username.lower():
            return
        if self._is_own(account.id, reply):
            return
        if await asyncio.to_thread(self.chatbots.store.sent_by_bot, view.id, reply.id):
            return
        if not self._seen.add(f"{view.id}:{reply.id}"):
            return
        item = Incoming(
            bot_id=view.bot_id or "",
            account_id=view.id,
            channel=CHANNEL,
            chat_id=COMMENT + reply.thread,
            chat_type="comment",
            sender_id=WRITER + reply.username.lower(),
            sender_name="@" + reply.username,
            text=reply.text,
            msg_id=reply.id,
            mentioned=True,
            log_only=account.comments != "reply",
        )
        # In a task, never in the webhook call: Threads waits for the answer to it.
        self.chatbots.runtime.spawn(self._hand_over(account, item, reply.post_id))

    async def _hand_over(self, account: ThreadsAccount, item: Incoming, post_id: str) -> None:
        post = await self._post(account, post_id) if post_id else ""
        short = re.sub(r"\s+", " ", post).strip()[:60]
        title = f"Bình luận Threads: {short}" if short else "Bình luận Threads"
        await self.chatbots.runtime.receive(replace(item, title=title, about=post))

    async def _post(self, account: ThreadsAccount, post_id: str) -> str:
        """What the post above a reply says, read once (best effort)."""
        if post_id not in self._posts:
            text = ""
            with contextlib.suppress(EveError, TimeoutError):
                found = await asyncio.wait_for(
                    self.pages.graph.call(
                        "GET",
                        post_id,
                        host=API,
                        versioned=False,
                        params={"fields": "text", "access_token": account.token},
                    ),
                    8.0,
                )
                text = str(found.get("text") or "")[:2000]
            if len(self._posts) > 500:
                self._posts.clear()
            self._posts[post_id] = text
        return self._posts[post_id]

    # -- Sender --------------------------------------------------------------------------------

    async def send(
        self,
        account: AccountView,
        chat_id: str,
        chat_type: str,
        text: str,
        *,
        reply_to: str | None = None,
        mention: tuple[str, str] | None = None,
        owner: bool = False,
    ) -> str:
        """Answer in public under the reply a conversation is named after."""
        found = self.account(account.external_id)
        target = raw_id(chat_id)
        if not _ID.fullmatch(target):
            raise MetaError("not a Threads reply")
        last = ""
        for chunk in split_text(plain(text), MAX_REPLY):
            made = await self._write(
                found, "threads", {"media_type": "TEXT", "text": chunk, "reply_to_id": target}
            )
            self._own.append((found.id, chunk.strip(), time.monotonic() + OWN_TEXT_S))
            last = await self._write(found, "threads_publish", {"creation_id": made})
            self._own.append((found.id, last, math.inf))
        return last

    async def _write(self, account: ThreadsAccount, path: str, data: dict[str, str]) -> str:
        answer = await self.pages.graph.call(
            "POST",
            f"{account.id}/{path}",
            host=API,
            versioned=False,
            data=data | {"access_token": account.token},
        )
        found = str(answer.get("id") or "")
        if not found:
            raise MetaError("Threads did not confirm the reply")
        return found

    async def typing(self, account: AccountView, chat_id: str, chat_type: str) -> None:
        return None  # nothing shows under a public post

    async def react(
        self, account: AccountView, chat_id: str, chat_type: str, msg_id: str, reaction: str
    ) -> None:
        return None


def _seconds(value: Any) -> float:
    """The life of a token as Threads says it; 60 days when it does not."""
    good = isinstance(value, int) and not isinstance(value, bool) and value > 0
    return float(value) if good else TOKEN_LIFE


__all__ = [
    "CALLBACK_PATH",
    "CHANNEL",
    "DELETE_PATH",
    "UNINSTALL_PATH",
    "ThreadsAccount",
    "ThreadsAccounts",
    "parse",
]
