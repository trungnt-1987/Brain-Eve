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
answered. An account with no bot only logs its chats for the Hộp thư (3B).

Friend requests (3B, ma_nguon-mau ``zalo_friend_intake``, off by default per bot): once an hour
the oldest requests are accepted, at most 10 a round and 3 seconds apart, only inside the bot's
hours and never when the bot answers only chosen people (a stranger would be accepted under
the owner's name only to wait). The introduction the request carries becomes the person's first
message, so the bot can greet them without asking again who they are.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from eve.channels.zalo_personal import ZaloAccountError, ZaloPersonalAdapter
from eve.chatbots.look import MediaFetchError
from eve.chatbots.media import SHAPES, Attachment
from eve.chatbots.names import MAX_TRIES
from eve.chatbots.runtime import ChatbotRuntime, HandOver, Incoming
from eve.chatbots.store import LATE_ARRIVAL, AccountView, ChatbotStore, in_hours, moment
from eve.core.db import utcnow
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
#: How long an answer may wait in the sidecar's queue (one message every 3 to 4.5 seconds).
SEND_PATIENCE_S = 3600.0
LABELS_TTL_S = 300.0
SUPERVISE_S = 10.0
FRIEND_POLL_S = 3600.0
#: Groups seen before their names were kept: asked from Zalo, a few at a time.
TITLE_POLL_S = 600.0
TITLE_MAX_PER_ROUND = 20
#: A chat Zalo could not name is asked again after this many seconds.
TITLE_RETRY_S = 6 * 3600.0
#: Pictures of the conversations: a small batch each minute (v0.1.5).
AVATAR_POLL_S = 60.0
AVATAR_MAX_PER_ROUND = 8
FRIEND_MAX_PER_ROUND = 10
FRIEND_GAP_S = 3.0
FRIEND_FAIL_BACKOFF_S = 600.0
FRIEND_INTRO_MAX = 500
#: Friends' aliases (v0.1.16): the sidecar pulls Zalo every 15 minutes; Eve reads its copy
#: this often (no Zalo call), and one person's when a conversation is opened, at most once a
#: minute per conversation. A few names waiting to reach Zalo are sent each round.
ALIAS_POLL_S = 300.0
ALIAS_OPEN_GAP_S = 60.0
ALIAS_PUSH_PER_ROUND = 5
FRIEND_NO_INTRO = "(Vừa kết bạn, không có lời giới thiệu.)"
_KIND_NAMES = {"photo": "image", "gif": "image"}


@dataclass
class _Said:
    """A text sent to a chat, and when it was over (infinite: still on its way)."""

    text: str
    at: float = math.inf


def _written(entry: dict[str, Any]) -> datetime | None:
    """When the entry was written, as Zalo says."""
    try:
        return datetime.fromisoformat(str(entry.get("at") or ""))
    except ValueError:
        return None


def _when(entry: dict[str, Any]) -> tuple[datetime | None, bool]:
    """When the entry was written, and whether that can be set beside Eve's own clock. The
    sidecar numbers its entries by the time they came (microseconds, this machine's clock); one
    it read again after a gap came late, so there Zalo's time puts it among the others
    (RQA4-02)."""
    written = _written(entry)
    if written is None or entry.get("replayed"):
        return written, written is not None
    came = moment((entry.get("seq") or 0) / 1e6)
    if came is not None and abs(came - written) < LATE_ARRIVAL:
        return came, True
    return written, False


def _attachments(kind: str) -> tuple[Attachment, ...]:
    """What the message holds; its address stays in the sidecar."""
    shape = SHAPES.get(_KIND_NAMES.get(kind, kind))
    return (Attachment(shape),) if shape else ()


def _after_push(
    name: str, changes: dict[str, Any], now_ms: int, profile: dict[str, Any]
) -> dict[str, Any] | None:
    """What a push of ``name`` to Zalo saves, decided on the profile as it is now (QA S6): if
    the owner saved another name meanwhile, that save keeps its own state (nothing here). A
    name that fails again is stamped, so it is tried once more later, a bounded number of
    times (QA S2)."""
    if str(profile.get("name_owner") or "") != name:
        return None
    out = dict(changes)
    if out.get("name_sync") == "failed":
        revived = profile.get("name_sync_revived")
        revived = revived if isinstance(revived, int) else 0
        out["name_sync_failed_at"] = now_ms
        out["name_sync_revived"] = revived + 1 if profile.get("name_sync") == "failed" else revived
    elif out.get("name_sync") != "pending":
        out["name_sync_failed_at"] = 0
        out["name_sync_revived"] = 0
    return out


class ZaloChatbots:
    """Feed pumps for every Zalo personal account bound to a bot, and the runtime's sender."""

    #: ``send`` takes the name of the message (``ref``): the sidecar never sends one twice.
    takes_ref = True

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
        #: Text the bot is sending or just sent: (sidecar account, thread) -> [[text, when]].
        #: ``when`` is infinite while it still waits its turn in the sidecar's queue.
        self._sending: dict[tuple[str, str], list[_Said]] = {}
        self._labels: dict[str, tuple[float, dict[str, list[str]]]] = {}
        #: Next friend-request round per account, and people whose accept failed: until when.
        self._friend_next: dict[str, float] = {}
        self._title_next: dict[str, float] = {}
        self._title_failed: dict[tuple[str, str], float] = {}
        self._avatar_next: dict[str, float] = {}
        self._friend_fail: dict[tuple[str, str], float] = {}
        self._alias_next: dict[str, float] = {}
        self._alias_opened: dict[int, float] = {}
        self._alias_tasks: dict[str, asyncio.Task[None]] = {}
        self._alias_seen: dict[str, int] = {}  # account id -> fetched_at of the list applied
        runtime.senders["zalo_personal"] = self
        adapter.on_feed(self._on_feed)

    def _on_feed(self, data: dict[str, Any]) -> None:
        event = self._wake.get(str(data.get("account", "")))
        if event is not None:
            event.set()

    # -- Sender --------------------------------------------------------------------------------
    def _remember(self, account: AccountView, chat_id: str, text: str) -> _Said:
        now = time.monotonic()
        key = (account.external_id, chat_id)
        recent = [said for said in self._sending.get(key, []) if now - said.at < ECHO_WINDOW_S]
        said = _Said(text.strip())
        self._sending[key] = [*recent, said][-20:]
        return said

    def _is_echo(self, account_ext: str, chat_id: str, text: str) -> bool:
        now = time.monotonic()
        key = (account_ext, chat_id)
        recent = self._sending.get(key, [])
        for index, said in enumerate(recent):
            if now - said.at < ECHO_WINDOW_S and said.text == text.strip():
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
        ref: str = "",
    ) -> str:
        # Recorded before sending: the echo may come back before the send returns. A tag in a
        # group comes back as "@Name text" (the sidecar puts it in front), so that is kept too.
        tag = mention if chat_type == "group" and not owner else None
        said = [self._remember(account, chat_id, text)]
        if tag is not None:
            name = " ".join(str(tag[1] or "").split())[:80]
            if name:
                said.append(self._remember(account, chat_id, f"@{name} {text}"))
        try:
            msg_id = await self.adapter.account_send(
                account.external_id,
                chat_id,
                text,
                "group" if chat_type == "group" else "user",
                reply_to=reply_to or None,
                bot=not owner,
                owner=owner,
                mention=tag,
                ref=ref,
                patience=SEND_PATIENCE_S,
            )
        finally:
            for one in said:
                one.at = time.monotonic()
        return msg_id or ""

    async def send_file(
        self,
        account: AccountView,
        chat_id: str,
        chat_type: str,
        name: str,
        data: bytes,
        caption: str,
    ) -> None:
        """The owner's picture or file from the Hộp thư (v0.1.25). Its echo comes back on the feed
        as the owner's own message with the picture's address, and is stored from there."""
        await self.adapter.account_send_file(
            account.external_id,
            chat_id,
            "group" if chat_type == "group" else "user",
            name,
            data,
            caption,
            owner=True,
        )

    async def media(self, account: AccountView, chat_id: str, msg_id: str) -> dict[str, Any]:
        """The bytes of a customer's (or the owner's) picture or file, from the sidecar."""
        return await self.adapter.account_media(account.external_id, chat_id, msg_id)

    async def fetch(
        self, account: AccountView, chat_id: str, msg_id: str, file: Attachment
    ) -> bytes:
        """The bytes of a customer's picture, video or voice message, for the bot. The sidecar
        knows the address by the message and downloads only from Zalo's own hosts."""
        try:
            got = await self.media(account, chat_id, msg_id)
        except EveError as exc:
            reason = str(exc.details.get("reason") or "")
            raise MediaFetchError("too_large" if reason == "too_large" else "unavailable") from None
        data = got["data"]
        return data if isinstance(data, bytes) else b""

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
        tasks = list(self._pumps.values()) + list(self._alias_tasks.values())
        self._pumps.clear()
        self._alias_tasks.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _pump(self, account_id: str) -> None:
        delay = 5.0
        event = asyncio.Event()
        while True:
            try:
                account = await asyncio.to_thread(self.store.account, account_id)
                event = self._wake.setdefault(account.external_id, asyncio.Event())
                await self.read_once(account)
                if time.monotonic() >= self._title_next.get(account.id, 0.0):
                    self._title_next[account.id] = time.monotonic() + TITLE_POLL_S
                    await self.title_round(account)
                if time.monotonic() >= self._avatar_next.get(account.id, 0.0):
                    self._avatar_next[account.id] = time.monotonic() + AVATAR_POLL_S
                    await self.avatar_round(account)
                    await self.member_avatar_round(account)
                if time.monotonic() >= self._alias_next.get(account.id, 0.0):
                    self._alias_next[account.id] = time.monotonic() + ALIAS_POLL_S
                    self._spawn_alias_round(account)
                if time.monotonic() >= self._friend_next.get(account.id, 0.0):
                    self._friend_next[account.id] = time.monotonic() + FRIEND_POLL_S
                    await self.friend_round(account)
                if self.store.needs_ok(account):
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
                # A wake-up means the sidecar is there again: do not sit out the pause.
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(event.wait(), delay)
                event.clear()
                delay = min(delay * 2, 300.0)

    async def read_once(self, account: AccountView) -> int:
        """Read what is new after the saved cursor; returns how many messages went to the bot.
        The cursor moves past a page only when all of it is stored (RQA4-01)."""
        _, cursor = await asyncio.to_thread(self.store.offsets, account.id)
        if cursor <= 0:
            await self._skip_to_end(account)
            return 0
        handed = 0
        for _ in range(MAX_PAGES):
            data = await self.adapter.account_messages(
                account.external_id, None, cursor, PAGE, oldest_first=True
            )
            entries = data.get("messages") or []
            new_cursor = data.get("cursor")
            given: list[HandOver] = []
            for entry in entries:
                if entry.get("from_self") and entry.get("sender_id") and not account.external_uid:
                    # The account's own Zalo id, learnt from its own message (for @mentions).
                    uid = str(entry["sender_id"])
                    await asyncio.to_thread(self.store.account_state, account.id, external_uid=uid)
                    account = replace(account, external_uid=uid)
                if await self._entry(account, entry, given):
                    handed += 1
            await self.runtime.take_all(given)
            if isinstance(new_cursor, int) and new_cursor > cursor:
                cursor = new_cursor
                await asyncio.to_thread(self.store.account_state, account.id, cursor=cursor)
            has_more = data.get("has_more")
            if not (len(entries) >= PAGE if has_more is None else has_more):
                break
        else:  # a long backlog: the next round starts at once
            self._wake.setdefault(account.external_id, asyncio.Event()).set()
        return handed

    async def title_round(self, account: AccountView) -> int:
        """Name the chats that show only an id: a group's name comes with each new message now,
        but groups seen before that (or whose lookup failed) are asked from Zalo here, by id;
        a person whose name no message carried (the account wrote first) is asked the same way
        (v0.1.6). A chat Zalo cannot name waits TITLE_RETRY_S before the next try, so it does
        not take the place of the others."""
        now = time.monotonic()
        failed = {k: t for k, t in self._title_failed.items() if now - t < TITLE_RETRY_S}
        self._title_failed = failed
        skip = {chat_id for acc, chat_id in failed if acc == account.id}
        try:
            groups = await asyncio.to_thread(
                self.store.untitled_groups, account.id, TITLE_MAX_PER_ROUND, skip
            )
            people = await asyncio.to_thread(
                self.store.unnamed_privates, account.id, TITLE_MAX_PER_ROUND, skip
            )
        except EveError:
            return 0
        done = 0
        names: dict[str, str] = {}
        for chat_id in groups:
            try:
                found = await self.adapter.account_threads(account.external_id, chat_id, "group")
            except EveError as exc:
                logger.info("zalo group names not read: %s", exc.message)
                break
            name = next(
                (str(t["name"]) for t in found if t.get("thread_id") == chat_id and t.get("name")),
                "",
            )
            if name:
                names[chat_id] = name
            else:
                self._title_failed[(account.id, chat_id)] = time.monotonic()
        if names:
            done += await asyncio.to_thread(self.store.fill_titles, account.id, names, "group")
        names = {}
        for chat_id in people:
            try:
                name = await self.adapter.account_profile_name(account.external_id, chat_id)
            except EveError as exc:
                logger.info("zalo person names not read: %s", exc.message)
                break
            if name:
                names[chat_id] = name
            else:
                self._title_failed[(account.id, chat_id)] = time.monotonic()
        if names:
            done += await asyncio.to_thread(self.store.fill_titles, account.id, names, "private")
        return done

    async def avatar_round(self, account: AccountView) -> int:
        """Fetch the pictures (group photo, contact avatar) of a few conversations that have none
        or an old one; returns how many were kept. The sidecar downloads them with its own
        checks; Eve keeps them small and encrypted and serves them itself."""
        try:
            wanted = await asyncio.to_thread(
                self.store.avatar_candidates, account.id, AVATAR_MAX_PER_ROUND
            )
        except EveError:
            return 0
        kept = none = 0
        for row_id, chat_id, chat_type in wanted:
            try:
                found = await self.adapter.account_avatar(account.external_id, chat_id, chat_type)
            except EveError as exc:
                logger.info("zalo avatars not read: %s", exc.message)
                break
            saved = False
            if found:
                saved = await asyncio.to_thread(
                    self.store.save_avatar, row_id, str(found["content_type"]), found["data"]
                )
            if saved:
                kept += 1
            else:
                none += 1
                await asyncio.to_thread(self.store.fail_avatar, row_id)
        if wanted:
            # One line per round (at most one a minute): how many pictures came, so a screen
            # full of initials can be told apart from "Zalo gave none" in the log (v0.1.7).
            logger.info("zalo avatars: asked %d, kept %d, none %d", len(wanted), kept, none)
        return kept

    async def member_avatar_round(self, account: AccountView) -> int:
        """Fetch the pictures of a few people who write in group chats (v0.1.8), as avatar_round
        does for conversations; the sidecar asks Zalo for a person's avatar, never a group's.
        Returns how many were kept."""
        try:
            wanted = await asyncio.to_thread(
                self.store.member_avatar_candidates, account.id, AVATAR_MAX_PER_ROUND
            )
        except EveError:
            return 0
        kept = none = 0
        for member_id in wanted:
            try:
                found = await self.adapter.account_avatar(account.external_id, member_id, "private")
            except EveError as exc:
                logger.info("zalo member avatars not read: %s", exc.message)
                break
            saved = False
            if found:
                saved = await asyncio.to_thread(
                    self.store.save_member_avatar,
                    account.id,
                    member_id,
                    str(found["content_type"]),
                    found["data"],
                )
            if saved:
                kept += 1
            else:
                none += 1
                await asyncio.to_thread(self.store.fail_member_avatar, account.id, member_id)
        if wanted:
            logger.info("zalo member avatars: asked %d, kept %d, none %d", len(wanted), kept, none)
        return kept

    async def friend_round(self, account: AccountView) -> int:
        """Accept waiting friend requests for a bot that asked for it; returns how many."""
        if not account.bot_id:
            return 0
        try:
            bot = await asyncio.to_thread(self.store.bot, account.bot_id)
        except EveError:
            return 0
        if not bot.accept_friends or not bot.enabled or self.paused():
            return 0
        if bot.audience == "chon" or not in_hours(
            bot.hours, utcnow().astimezone(self.runtime.zone())
        ):
            return 0
        try:
            requests = await self.adapter.account_friend_requests(account.external_id)
        except EveError as exc:
            logger.info("zalo friend requests not read: %s", exc.message)
            return 0
        now = time.monotonic()
        done = 0
        for request in sorted(requests, key=lambda r: r.get("at") or "")[:50]:
            if done >= FRIEND_MAX_PER_ROUND:
                break
            uid = str(request["user_id"])
            if self._friend_fail.get((account.id, uid), 0.0) > now:
                continue
            if done:
                await asyncio.sleep(FRIEND_GAP_S)
            try:
                await self.adapter.account_accept_friend(account.external_id, uid)
            except EveError as exc:
                logger.info("zalo friend request not accepted: %s", exc.message)
                self._friend_fail[(account.id, uid)] = now + FRIEND_FAIL_BACKOFF_S
                break
            done += 1
            intro = " ".join(str(request.get("message") or "").split())[:FRIEND_INTRO_MAX]
            item = Incoming(
                bot_id=bot.id,
                account_id=account.id,
                channel="zalo_personal",
                chat_id=uid,
                chat_type="private",
                sender_id=uid,
                sender_name=str(request.get("name") or "")[:100],
                text=intro or FRIEND_NO_INTRO,
                # A fixed id per request: a repeat never writes the introduction twice.
                msg_id=f"friend-{uid}-{request.get('at') or ''}"[:128],
            )
            self.runtime.spawn(self.runtime.receive(item))
        return done

    # -- friends' aliases <-> the customer's name (v0.1.16) -------------------------------------
    async def push_alias(self, account: AccountView, chat_id: str, name: str) -> tuple[str, str]:
        """Set (or, for "", remove) a friend's alias on Zalo: the sync state and its reason
        (eve.chatbots.names). Never raises and never retries here."""
        if not self.adapter.available:
            return "pending", "unavailable"
        try:
            status = await self.adapter.account_set_alias(account.external_id, chat_id, name)
        except ZaloAccountError as exc:
            reason = str(exc.details.get("reason") or "sidecar_error")
            if reason == "not_allowed":
                return "local", "zalo_refused"
            if reason == "invalid_text":
                return "local", reason
            # "not_found": no such account there now, or a sidecar older than this server
            # (no alias route yet): tried again on the next rounds (v0.1.17), never given up.
            return "pending", reason  # not logged in, busy: the next round tries again
        except EveError:
            return "pending", "unreachable"
        if status == "not_friend":
            return "local", "not_friend"
        return "zalo", ""

    def _spawn_alias_round(self, account: AccountView) -> None:
        """Run the alias round beside the pump, never inside it (v0.1.17): a slow alias list
        (up to 50 pages on Zalo) or a name push must not hold up reading messages, and an
        error there must never mark the account as disconnected or end the pump."""
        running = self._alias_tasks.get(account.id)
        if running is not None and not running.done():
            return
        self._alias_tasks[account.id] = asyncio.create_task(
            self._alias_round_safe(account), name=f"eve-chatbot-zalo-alias-{account.id}"
        )

    async def _alias_round_safe(self, account: AccountView) -> None:
        try:
            await self.alias_round(account)
        except asyncio.CancelledError:
            raise
        except Exception:  # name sync is a side job: log it, keep the bot going
            logger.warning("zalo alias round failed", exc_info=True)

    async def alias_round(
        self, account: AccountView, *, user_id: str | None = None, refresh: bool = False
    ) -> int:
        """Bring Zalo's alias changes into Eve (all people, or one), then send a few names
        that wait to reach Zalo. Returns how many names changed here."""
        try:
            data = await self.adapter.account_aliases(account.external_id, user_id, refresh=refresh)
        except EveError as exc:
            logger.info("zalo aliases not read: %s", exc.message)
            return 0
        changed = 0
        fetched = data.get("fetched_at")
        # The same list as last round (no new pull from Zalo): nothing to bring in (v0.1.17),
        # so an idle round no longer reads and decrypts every 1:1 chat of the account.
        same = (
            user_id is None and fetched is not None and self._alias_seen.get(account.id) == fetched
        )
        if fetched is not None and not same:  # None: the sidecar has not read Zalo's list yet
            changed = await asyncio.to_thread(
                functools.partial(
                    self.store.apply_zalo_aliases,
                    account.id,
                    data["aliases"],
                    data.get("update_time"),
                    int(time.time() * 1000),
                    user_id,
                    complete=data.get("complete") is not False,
                )
            )
            if changed:
                logger.info("zalo aliases: %d names changed", changed)
            if user_id is None:
                self._alias_seen[account.id] = fetched
        if user_id is None:
            await self._push_pending(account)
        return changed

    async def _push_pending(self, account: AccountView) -> None:
        now_ms = int(time.time() * 1000)
        waiting = await asyncio.to_thread(
            self.store.pending_names, account.id, ALIAS_PUSH_PER_ROUND, now_ms
        )
        for chat_id, bot_id, name, tries in waiting:
            sync, reason = await self.push_alias(account, chat_id, name)
            changes: dict[str, Any] = {"name_sync": sync, "name_sync_reason": reason}
            if sync == "zalo":
                changes["name_alias_seen"] = name
                changes["name_sync_tries"] = 0
            elif sync == "pending":
                changes["name_sync_tries"] = tries + 1
                if tries + 1 >= MAX_TRIES:
                    changes["name_sync"] = "failed"
            await asyncio.to_thread(
                self.store.change_profile,
                bot_id,
                account.id,
                chat_id,
                functools.partial(_after_push, name, changes, now_ms),
            )
            if sync == "pending" and reason in {"unavailable", "unreachable", "not_logged_in"}:
                break  # the account is not reachable now: the others wait for the next round

    async def refresh_alias(self, chat_row_id: int) -> None:
        """A conversation was opened: read the person's alias now (personal Zalo 1:1 only), at
        most once a minute per conversation. Never raises."""
        now = time.monotonic()
        if now - self._alias_opened.get(chat_row_id, -ALIAS_OPEN_GAP_S) < ALIAS_OPEN_GAP_S:
            return
        self._alias_opened = {
            k: t for k, t in self._alias_opened.items() if now - t < ALIAS_OPEN_GAP_S
        }
        self._alias_opened[chat_row_id] = now
        try:
            chat = await asyncio.to_thread(self.store.chat_by_row, chat_row_id)
            account = await asyncio.to_thread(self.store.account, chat.account_id)
        except EveError:
            return
        if account.channel != "zalo_personal" or chat.chat_type != "private":
            return
        try:
            await self.alias_round(account, user_id=chat.chat_id, refresh=True)
        except Exception:  # opening a conversation never fails on name sync
            logger.warning("zalo alias refresh failed", exc_info=True)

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

    def _reaction(self, account: AccountView, entry: dict[str, Any]) -> None:
        """Someone reacted in a group: the Bộ phán xử may learn from it (3C). Never answered."""
        reaction = entry.get("reaction") or {}
        if (
            entry.get("type") != "group"
            or entry.get("from_self")
            or entry.get("replayed")
            or reaction.get("removed")
            or not reaction.get("name")
            or not entry.get("target_msg_id")
            or not account.bot_id
        ):
            return
        self.runtime.spawn(
            self.runtime.reaction_seen(
                account,
                str(entry.get("thread_id", "")),
                str(entry.get("sender_id") or ""),
                str(entry["target_msg_id"]),
                str(reaction["name"]),
            )
        )

    async def _entry(
        self, account: AccountView, entry: dict[str, Any], given: list[HandOver]
    ) -> bool:
        """Sort one entry of the feed; what is to be stored is added to ``given``. True: a
        customer's message."""
        kind = str(entry.get("kind") or "text")
        if kind == "reaction":
            self._reaction(account, entry)
            return False
        if kind not in ANSWERABLE:
            return False
        if entry.get("replayed") and not entry.get("recovered"):
            return False  # old history the sidecar re-read after a reconnect
        chat_id = str(entry.get("thread_id", ""))
        chat_type = "group" if entry.get("type") == "group" else "private"
        text = str(entry.get("text") or "")
        msg_id = str(entry.get("msg_id") or "")
        sender_id = str(entry.get("sender_id") or "")
        written, exact = _when(entry)
        if entry.get("from_self"):
            echo = self._is_echo(account.external_id, chat_id, text)
            if await asyncio.to_thread(self.store.sent_by_bot, account.id, msg_id):
                return False
            # A message whose end nobody saw (Eve or the sidecar stopped, a long queue) did
            # arrive: here it is (RQA4-03).
            settled = await asyncio.to_thread(
                self.store.settle_echo, account.bot_id or "", account.id, chat_id, text, msg_id
            )
            if settled:
                self.runtime.spawn(self.runtime.echoed(settled))
            if settled or echo:
                return False
            # Someone typed on this nick by hand: the owner. The bot yields in this chat. A task
            # like every message, so it is written after the customer messages before it.
            given.append(
                lambda stored: self.runtime.owner_wrote(
                    account.bot_id or "", account.id, chat_id, text, chat_type,
                    msg_id=msg_id, title=str(entry.get("group_name") or "")[:200],
                    reply_to_sender=str((entry.get("reply_to") or {}).get("sender_id") or ""),
                    kind=_KIND_NAMES.get(kind, kind), sent=written, exact=exact, stored=stored,
                )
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
            files=_attachments(kind),
            labels=tuple(labels),
            at=written or utcnow(),
            exact=exact,
        )
        given.append(lambda stored: self.runtime.receive(item, stored))
        return True
