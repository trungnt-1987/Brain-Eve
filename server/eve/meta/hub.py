# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Who a connected Page works for, and the one webhook all Pages of an app share (v0.1.3).

Meta keeps one callback address per app, while one app serves the owner's Messenger channel and
the customer Chatbots, maybe in several Brains. Every event therefore arrives at one address and
is handed out here by the id of the Page or Instagram account it names. The two addresses from
before v0.1.3 (the channel's and the Chatbots') still work and hand events out the same way, so
nothing has to change at Meta for a Page that already answers.

Trust: a body is read only after its ``X-Hub-Signature-256`` matches an app secret Eve knows, and
that signature speaks only for the Pages connected with the same app secret.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hmac
import json
import logging
import re
from collections.abc import Mapping
from typing import Any

from eve.channels.service import ChannelService
from eve.chatbots.messenger import HEADER, app_secret_name, signature, token_secret
from eve.chatbots.service import Chatbots
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.meta.pages import MetaPage, MetaPages
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.meta")

OWNER_CHANNEL = "messenger"
OWNER_KEYS = ("page_id", "page_token", "app_id", "app_secret", "verify_token")
_CHALLENGE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


def same(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode(), right.encode())


class MetaHub:
    """Pages, the channel and the Chatbots of one Brain, joined."""

    def __init__(
        self,
        pages: MetaPages,
        channels: ChannelService,
        chatbots: Chatbots,
        secrets_store: SecretStore,
    ) -> None:
        self.pages = pages
        self.channels = channels
        self.chatbots = chatbots
        self._secrets = secrets_store
        pages.on_renewed = self._renewed

    # -- secrets of the owner's channel --------------------------------------------------------

    def _channel(self, key: str) -> str:
        return self.channels.adapter(OWNER_CHANNEL).secret(key) or ""

    def _secret(self, name: str) -> str:
        try:
            return self._secrets.get(name)
        except NotFoundError:
            return ""

    def import_existing(self) -> int:
        """Take in the Pages connected before v0.1.3. Only copies: what they were kept as stays,
        for a return to the version before. Safe to run at every start."""
        before = len(self.pages.pages())
        for account in self.chatbots.messenger.accounts():
            self.pages.adopt(
                account.external_id,
                account.label,
                self._secret(token_secret(account.id)),
                self._secret(app_secret_name(account.id)),
            )
        self.pages.adopt(
            self._channel("page_id"),
            "",
            self._channel("page_token"),
            self._channel("app_secret"),
            app_id=self._channel("app_id"),
        )
        return len(self.pages.pages()) - before

    async def settle(self) -> None:
        """At start: take in older Pages, and learn which Page an older channel is on (it was
        typed by hand, without its id). Only reads at Meta; a failure changes nothing."""
        try:
            await asyncio.to_thread(self.import_existing)
            token, secret = self._channel("page_token"), self._channel("app_secret")
            if not token or not secret or self._channel("page_id"):
                return
            me = await self.pages.graph.call(
                "GET", "me", token=token, app_secret=secret, params={"fields": "id,name"}
            )
            page_id = str(me.get("id") or "")
            if not page_id.isascii() or not page_id.isdigit():
                return
            name = self.channels.adapter(OWNER_CHANNEL).secret_name("page_id")
            await asyncio.to_thread(self._secrets.set, name, page_id)
            await asyncio.to_thread(self.import_existing)
        except EveError as exc:
            logger.warning("meta: older Pages not taken in: %s", exc.message)

    def _renewed(self, page: MetaPage) -> None:
        """A Page got a new token: what still keeps a copy of the old one gets it too."""
        account = self.chatbots.store.find_account("messenger", page.id)
        if account is not None and self._secret(token_secret(account.id)):
            self._secrets.replace_many(
                {token_secret(account.id): page.token, app_secret_name(account.id): page.app_secret}
            )
        if self._channel("page_id") == page.id:
            self._store_owner(page, actor=None)

    def _store_owner(self, page: MetaPage, *, actor: str | None) -> None:
        adapter = self.channels.adapter(OWNER_CHANNEL)
        values = {
            "page_id": page.id,
            "page_token": page.token,
            "app_secret": page.app_secret,
            "verify_token": self._channel("verify_token") or self.pages.verify_token(),
        }
        if page.app_id:
            values["app_id"] = page.app_id
        self._secrets.replace_many(
            {adapter.secret_name(k): v for k, v in values.items()}, actor=actor
        )

    # -- who uses a Page -----------------------------------------------------------------------

    def use_of(self, page_id: str) -> dict[str, Any]:
        """What a Page is used for: the owner's own chat, a Chatbot account, or nothing yet."""
        if self._channel("page_id") == page_id and self.channels.get(OWNER_CHANNEL).enabled:
            return {"use": "owner", "bot": "", "account_id": ""}
        account = self.chatbots.store.find_account("messenger", page_id)
        if account is None:
            return {"use": "", "bot": "", "account_id": ""}
        name = ""
        if account.bot_id:
            with contextlib.suppress(NotFoundError):
                name = self.chatbots.store.bot(account.bot_id).name
        return {"use": "chatbot", "bot": name, "account_id": account.id}

    def in_use(self, page_id: str) -> bool:
        return bool(self.use_of(page_id)["use"])

    def view(self) -> dict[str, Any]:
        """What the owner's screen shows: no secret, no token."""
        return {
            "redirect_url": self.pages.redirect_url(),
            "privacy_url": self.pages.privacy_url(),
            "app_id": self.pages.app_id() or None,
            "pages": [
                {
                    "id": p.id,
                    "name": p.name,
                    "instagram_name": p.instagram_name,
                    "has_instagram": bool(p.instagram_id),
                    "connected_at": p.connected_at,
                    "comments": p.comments,
                    "private_reply": p.private_reply,
                    "instagram": p.instagram,
                }
                | self.use_of(p.id)
                for p in self.pages.pages()
            ],
        }

    def check_free(self, page_id: str) -> None:
        """Refuse the owner's channel on a Page whose messages a Chatbot answers."""
        if self.chatbots.store.find_account("messenger", page_id) is not None:
            raise ConflictError("a customer Chatbot answers on this Page: use another Page")
        self.pages.check_taken(page_id)

    async def link_channel(
        self, page_id: str, name: str, token: str, app_id: str, app_secret: str
    ) -> None:
        """The channel's own sign-in picked a Page: keep it here, register it like the others."""
        await asyncio.to_thread(
            functools.partial(
                self.pages.adopt, page_id, name, token, app_secret, app_id=app_id, renew=True
            )
        )
        await self.pages.register_webhook(app_id, app_secret)
        await self.pages.subscribe_page(self.pages.page(page_id))

    async def use_for_owner(self, page_id: str, *, actor: str | None) -> None:
        """Make a connected Page the one the owner chats with Eve on."""
        page = self.pages.page(page_id)
        await asyncio.to_thread(self.check_free, page_id)
        # First what Meta may refuse: a channel that works is not touched by a Page that does not.
        await self.pages.subscribe_page(page)
        await asyncio.to_thread(functools.partial(self._store_owner, page, actor=actor))
        await asyncio.to_thread(
            functools.partial(self.channels.set_enabled, OWNER_CHANNEL, True, actor=actor)
        )

    async def use_for_chatbot(self, page_id: str, label: str, *, actor: str) -> Any:
        """Add a connected Page as a channel of the Chatbots."""
        page = self.pages.page(page_id)
        if self._channel("page_id") == page_id:
            raise ConflictError(
                "this is the owner's Eve Page (Settings > Kênh): use another Page for customers"
            )
        await asyncio.to_thread(self.pages.check_taken, page_id)
        store = self.chatbots.store
        account = await asyncio.to_thread(
            functools.partial(
                store.add_account,
                "messenger",
                label or page.name,
                external_id=page.id,
                actor=actor,
            )
        )
        error = ""
        try:
            await self.pages.subscribe_page(page)
        except EveError as exc:
            error = exc.message  # shown on the account, with the way to check again
        await asyncio.to_thread(functools.partial(store.account_state, account.id, error=error))
        return await asyncio.to_thread(store.account, account.id)

    async def connected(self, pages: list[MetaPage]) -> None:
        """After a sign-in: Pages already in use listen again, with the new token."""
        for page in pages:
            if not await asyncio.to_thread(self.in_use, page.id):
                continue
            try:
                await self.pages.subscribe_page(page)
            except EveError as exc:
                logger.info("meta: a Page in use was not subscribed: %s", exc.message)

    async def disconnect(self, page_id: str, *, actor: str | None) -> None:
        """Forget a Page nobody uses, and tell Meta to stop sending its events (best effort)."""
        page = self.pages.page(page_id)
        if await asyncio.to_thread(self.in_use, page_id):
            raise ConflictError("this Page is in use; take it off the Chatbot or the channel first")
        await asyncio.to_thread(self._forget, page_id, actor)
        with contextlib.suppress(EveError):
            await self.pages.unsubscribe_page(page)

    def _forget(self, page_id: str, actor: str | None) -> None:
        self.pages.remove(page_id, actor=actor)
        if self._channel("page_id") != page_id:
            return
        # The channel is off and its copy would bring the Page back at the next start.
        adapter = self.channels.adapter(OWNER_CHANNEL)
        for key in OWNER_KEYS:
            with contextlib.suppress(EveError):
                self._secrets.delete(adapter.secret_name(key), actor=actor)

    # -- the webhook ---------------------------------------------------------------------------

    def handshake(self, path_token: str, query: Mapping[str, str]) -> str | None:
        """Meta's subscription check: the challenge, only if both secrets match."""
        challenge = query.get("hub.challenge", "")
        ok = (
            same(self.pages.hook_token(), path_token[:64])
            and query.get("hub.mode") == "subscribe"
            and same(self.pages.verify_token(), query.get("hub.verify_token", "")[:128])
            and _CHALLENGE.fullmatch(challenge) is not None
        )
        return challenge if ok else None

    def path_ok(self, path_token: str) -> bool:
        return same(self.pages.hook_token(), path_token[:64])

    def signed_for(self, body: bytes, headers: Mapping[str, str]) -> frozenset[str] | None:
        """The Page and Instagram ids the signature speaks for; None when no app signed it."""
        known = self.pages.app_secrets()
        owner = self._channel("app_secret")
        if owner:
            known.setdefault(owner, frozenset())
        given = headers.get(HEADER, "")
        found: frozenset[str] | None = None
        for secret, ids in known.items():  # no early exit: every app costs the same time
            if same(signature(secret, body), given):
                found = (found or frozenset()) | ids
        return found

    def concerns(self, body: bytes, headers: Mapping[str, str]) -> bool:
        """Whether a signed body names a Page that works in this Brain."""
        ids = self.signed_for(body, headers) or frozenset()
        try:
            data = json.loads(body)
            named = {str(e.get("id")) for e in data.get("entry") or [] if isinstance(e, dict)}
        except (ValueError, AttributeError, TypeError):
            return False
        for name in named & (ids | {self._channel("page_id")} - {""}):
            page = self.pages.by_instagram(name)
            if self.in_use(page.id if page is not None else name):
                return True
        return False

    async def deliver(
        self,
        body: bytes,
        headers: Mapping[str, str],
        *,
        owner: bool = True,
        bots: bool = True,
    ) -> bool:
        """Hand a signed body to whoever its Pages work for. False: not signed by an app of this
        Brain, nothing was read."""
        ids = await asyncio.to_thread(self.signed_for, body, headers)
        if ids is None:
            return False
        if owner:
            messages = await asyncio.to_thread(
                self.channels.receive_shared, OWNER_CHANNEL, body, headers
            )
            self.channels.spawn(OWNER_CHANNEL, messages)
        if bots and ids:
            await self.chatbots.messenger.handle(body, only=ids.__contains__)
        return True
