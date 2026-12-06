# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Zalo cá nhân for chatbots (v0.0.3 Đợt 3, 3A): the sidecar's live feed (3D) drives the bot.

The sidecar wakes Eve when an account has new entries (at most every 5 seconds); the bridge
reads them after the account's saved cursor and hands customer messages to the runtime.

What is never answered:

* entries the sidecar replayed from old history after a reconnect (``replayed`` without
  ``recovered``), stickers, reactions, recalls and group events;
* the paired owner of the Zalo owner channel (Q7 of the Đợt 3 questions: the owner talks to
  Eve, everyone else to the bot);
* the account's own messages: the bot's echoes are recognised (by message id, or by text sent a
  moment ago), anything else typed on the nick is the owner writing by hand, and the bot yields
  in that chat for a while (ma_nguon-mau).

A new account starts at the end of its history: nothing written before it was added is
answered.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from eve.channels.zalo_personal import ZaloPersonalAdapter
from eve.chatbots.runtime import ChatbotRuntime, Incoming
from eve.chatbots.store import AccountView, ChatbotStore
from eve.core.errors import EveError

logger = logging.getLogger("eve.chatbots.zalo")

#: Kinds a customer sends that the bot may answer (stickers are noise, as in ma_nguon-mau).
ANSWERABLE = frozenset(
    {"text", "photo", "video", "voice", "file", "gif", "link", "location", "todo", "card"}
)
PAGE = 100
MAX_PAGES = 20
#: The sidecar's feed is the trigger; this is the fallback when a wake-up was missed.
FALLBACK_S = 60.0
ECHO_WINDOW_S = 180.0
LABELS_TTL_S = 300.0
SUPERVISE_S = 10.0
_KIND_NAMES = {"photo": "image", "gif": "image"}


class ZaloChatbots:
    """Feed pumps for every Zalo personal account bound to a bot, and the runtime's sender."""

    def __init__(
        self, store: ChatbotStore, runtime: ChatbotRuntime, adapter: ZaloPersonalAdapter
    ) -> None:
        self.store = store
        self.runtime = runtime
        self.adapter = adapter
        self.paused: Callable[[], bool] = lambda: False
        #: The paired owner of the Zalo owner channel (Q7).
        self.owner_ref: Callable[[], str | None] = lambda: None
        self._pumps: dict[str, asyncio.Task[None]] = {}
        self._wake: dict[str, asyncio.Event] = {}
        #: Text the bot is sending or just sent: (sidecar account, thread) -> [(text, when)].
        self._sending: dict[tuple[str, str], list[tuple[str, float]]] = {}
        self._labels: dict[str, tuple[float, dict[str, list[str]]]] = {}
        runtime.senders["zalo_personal"] = self
        adapter.on_feed(self._on_feed)

    def _on_feed(self, data: dict[str, Any]) -> None:
        event = self._wake.get(str(data.get("account", "")))
        if event is not None:
            event.set()

    # -- Sender --------------------------------------------------------------------------------
    def _remember(self, account: AccountView, chat_id: str, text: str) -> None:
        now = time.monotonic()
        key = (account.external_id, chat_id)
        recent = [(t, at) for t, at in self._sending.get(key, []) if now - at < ECHO_WINDOW_S]
        recent.append((text.strip(), now))
        self._sending[key] = recent[-20:]

    def _is_echo(self, account_ext: str, chat_id: str, text: str) -> bool:
        now = time.monotonic()
        key = (account_ext, chat_id)
        recent = self._sending.get(key, [])
        for index, (sent, at) in enumerate(recent):
            if now - at < ECHO_WINDOW_S and sent == text.strip():
                del recent[index]
                return True
        return False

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
        # Recorded before sending: the echo may come back before the send returns.
        self._remember(account, chat_id, text)
        msg_id = await self.adapter.account_send(
            account.external_id,
            chat_id,
            text,
            "group" if chat_type == "group" else "user",
            reply_to=reply_to or None,
            bot=not owner,
            owner=owner,
            mention=mention if chat_type == "group" and not owner else None,
        )
        return msg_id or ""

    async def typing(self, account: AccountView, chat_id: str, chat_type: str) -> None:
        await self.adapter.account_typing(account.external_id, chat_id, chat_type, bot=True)

    async def react(
        self, account: AccountView, chat_id: str, chat_type: str, msg_id: str, reaction: str
    ) -> None:
        await self.adapter.account_react(
            account.external_id, chat_id, chat_type, msg_id, reaction, bot=True
        )

    # -- pumps ---------------------------------------------------------------------------------
    def _wanted(self) -> dict[str, str]:
        if self.paused() or not self.adapter.available:
            return {}
        return {
            account.id: account.bot_id or ""
            for account in self.store.accounts()
            if account.channel == "zalo_personal"
        }

    async def supervise(self) -> None:
        try:
            while True:
                try:
                    wanted = await asyncio.to_thread(self._wanted)
                except EveError as exc:
                    logger.warning("chatbot accounts not read: %s", exc.message)
                    wanted = {}
                for account_id, task in list(self._pumps.items()):
                    if account_id not in wanted or task.done():
                        task.cancel()
                        del self._pumps[account_id]
                for account_id in wanted:
                    if account_id not in self._pumps:
                        self._pumps[account_id] = asyncio.create_task(
                            self._pump(account_id), name=f"eve-chatbot-zalo-{account_id}"
                        )
                await asyncio.sleep(SUPERVISE_S)
        finally:
            await self.stop()

    async def stop(self) -> None:
        tasks = list(self._pumps.values())
        self._pumps.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _pump(self, account_id: str) -> None:
        delay = 5.0
        while True:
            try:
                account = await asyncio.to_thread(self.store.account, account_id)
                event = self._wake.setdefault(account.external_id, asyncio.Event())
                await self.read_once(account)
                if account.last_error:
                    await asyncio.to_thread(self.store.account_state, account_id, error="")
                delay = 5.0
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(event.wait(), FALLBACK_S)
                event.clear()
            except asyncio.CancelledError:
                raise
            except EveError as exc:
                await asyncio.to_thread(self.store.account_state, account_id, error=exc.message)
                logger.info("chatbot zalo read failed: %s", exc.message)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 300.0)

    async def read_once(self, account: AccountView) -> int:
        """Read what is new after the saved cursor; returns how many messages went to the bot."""
        _, cursor = await asyncio.to_thread(self.store.offsets, account.id)
        if cursor <= 0:
            await self._skip_to_end(account)
            return 0
        handed = 0
        for _ in range(MAX_PAGES):
            data = await self.adapter.account_messages(account.external_id, None, cursor, PAGE)
            entries = data.get("messages") or []
            new_cursor = data.get("cursor")
            for entry in entries:
                if entry.get("from_self") and entry.get("sender_id") and not account.external_uid:
                    # The account's own Zalo id, learnt from its own message (for @mentions).
                    uid = str(entry["sender_id"])
                    await asyncio.to_thread(self.store.account_state, account.id, external_uid=uid)
                    account = replace(account, external_uid=uid)
                if await self._entry(account, entry):
                    handed += 1
            if isinstance(new_cursor, int) and new_cursor > cursor:
                cursor = new_cursor
                await asyncio.to_thread(self.store.account_state, account.id, cursor=cursor)
            if len(entries) < PAGE:
                break
        return handed

    async def _skip_to_end(self, account: AccountView) -> None:
        """A new account: move the cursor past everything already there, answering nothing."""
        cursor = 0
        for _ in range(500):
            data = await self.adapter.account_messages(account.external_id, None, cursor, PAGE)
            entries = data.get("messages") or []
            for entry in entries:
                if entry.get("from_self") and entry.get("sender_id") and not account.external_uid:
                    await asyncio.to_thread(
                        self.store.account_state, account.id, external_uid=entry["sender_id"]
                    )
                    account = await asyncio.to_thread(self.store.account, account.id)
            new_cursor = data.get("cursor")
            if not isinstance(new_cursor, int) or new_cursor <= cursor or len(entries) < PAGE:
                cursor = new_cursor if isinstance(new_cursor, int) else cursor
                break
            cursor = new_cursor
        await asyncio.to_thread(self.store.account_state, account.id, cursor=max(cursor, 1))

    async def _thread_labels(self, account: AccountView) -> dict[str, list[str]]:
        cached = self._labels.get(account.external_id)
        now = time.monotonic()
        if cached is not None and now - cached[0] < LABELS_TTL_S:
            return cached[1]
        by_thread: dict[str, list[str]] = {}
        try:
            for label in await self.adapter.account_labels(account.external_id, None, False):
                for thread in label.get("threads") or []:
                    by_thread.setdefault(thread["thread_id"], []).append(label["name"])
        except EveError as exc:
            logger.info("zalo labels not read: %s", exc.message)
        self._labels[account.external_id] = (now, by_thread)
        return by_thread

    async def _entry(self, account: AccountView, entry: dict[str, Any]) -> bool:
        kind = str(entry.get("kind") or "text")
        if kind not in ANSWERABLE:
            return False
        if entry.get("replayed") and not entry.get("recovered"):
            return False  # old history the sidecar re-read after a reconnect
        chat_id = str(entry.get("thread_id", ""))
        chat_type = "group" if entry.get("type") == "group" else "private"
        text = str(entry.get("text") or "")
        msg_id = str(entry.get("msg_id") or "")
        sender_id = str(entry.get("sender_id") or "")
        if entry.get("from_self"):
            if self._is_echo(account.external_id, chat_id, text) or (
                msg_id and await asyncio.to_thread(self.store.sent_by_bot, account.id, msg_id)
            ):
                return False
            # Someone typed on this nick by hand: the owner. The bot yields in this chat.
            await self.runtime.owner_wrote(
                account.bot_id or "", account.id, chat_id, text, chat_type,
                msg_id=msg_id, title=str(entry.get("group_name") or "")[:200],
            )  # fmt: skip
            return False
        owner = self.owner_ref()
        if owner and sender_id == owner:
            return False  # the paired owner talks to Eve on the owner channel (Q7)
        mentions = entry.get("mentions") or []
        reply = entry.get("reply_to") or {}
        uid = account.external_uid
        mentioned = bool(uid) and (uid in mentions or reply.get("sender_id") == uid)
        labels = (await self._thread_labels(account)).get(chat_id, [])
        item = Incoming(
            bot_id=account.bot_id or "",
            account_id=account.id,
            channel="zalo_personal",
            chat_id=chat_id,
            chat_type=chat_type,
            sender_id=sender_id,
            sender_name=str(entry.get("sender_name") or "")[:100],
            text=text,
            msg_id=msg_id,
            title=str(entry.get("group_name") or "")[:200],
            mentioned=mentioned,
            kind=_KIND_NAMES.get(kind, kind),
            labels=tuple(labels),
        )
        self.runtime.spawn(self.runtime.receive(item))
        return True
