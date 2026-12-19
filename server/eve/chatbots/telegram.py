# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Telegram for chatbots (v0.0.3 Đợt 3, 3A): one long poll per bot token, outbound only.

A chatbot's Telegram bot is a different bot from the owner's Eve channel (Settings > Kênh): the
owner's token is refused here, so customers never reach the owner's chat. Each token lives in
the secret store as ``chatbot.<account id>.token``; it never appears in a log, an error or the
audit trail (calls go through one client that drops the URL from every error).

Groups: the bot reads every message (privacy mode off in @BotFather, as in ma_nguon-mau) and the
runtime decides whether to answer. ``/id`` answers with the chat's id so the owner can allow a
group; it is the only thing the bot says in a group it is not allowed in.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from typing import Any

import httpx

from eve.channels.base import USER_AGENT
from eve.chatbots.runtime import ChatbotRuntime, Incoming
from eve.chatbots.store import AccountView, ChatbotStore
from eve.core.errors import EveError, NotFoundError
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.chatbots.telegram")

API = "https://api.telegram.org"
POLL_SECONDS = 25
HTTP_TIMEOUT = 20.0
MAX_TEXT = 4096
#: Runtime reaction names -> the emoji Telegram accepts in setMessageReaction.
EMOJI = {"like": "👍", "heart": "❤", "haha": "😁", "wow": "😱", "sad": "😢", "angry": "😡"}
KINDS = (
    ("photo", "photo"),
    ("document", "file"),
    ("voice", "voice"),
    ("audio", "voice"),
    ("video", "video"),
    ("sticker", "sticker"),
    ("location", "location"),
    ("contact", "card"),
)
#: How often the supervisor looks for accounts to start or stop.
SUPERVISE_S = 10.0


class TelegramError(EveError):
    """Telegram refused or could not be reached (the message never holds the token)."""

    status_code = 502
    code = "telegram_error"


def token_secret(account_id: str) -> str:
    return f"chatbot.{account_id}.token"


class TelegramApi:
    """The few Bot API methods a chatbot needs. No redirects (a redirect could leak the token)."""

    def __init__(self, token: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._token = token
        self._transport = transport

    async def call(
        self, method: str, body: dict[str, Any] | None = None, *, read_timeout: float = HTTP_TIMEOUT
    ) -> Any:
        # One deadline over the whole call (v0.1.23): the per-step timeouts of httpx do not cover a
        # name lookup that hangs, and a request that waits longer than the tunnel allows comes back
        # as the tunnel's own page, so the screen said only "Chưa làm được:" with no reason.
        try:
            return await asyncio.wait_for(
                self._call(method, body, read_timeout=read_timeout),
                timeout=read_timeout + 15.0,
            )
        except TimeoutError:
            raise TelegramError(
                "Telegram: no answer from api.telegram.org (the server may not reach Telegram)"
            ) from None

    async def _call(
        self, method: str, body: dict[str, Any] | None, *, read_timeout: float
    ) -> Any:
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(read_timeout, connect=10.0),
                headers={"User-Agent": USER_AGENT},
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                response = await client.post(f"{API}/bot{self._token}/{method}", json=body or {})
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
            raise TelegramError(
                f"Telegram: cannot reach the platform ({type(exc).__name__})"
            ) from None
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict) or not payload.get("ok"):
            status = response.status_code
            if status == 401:
                raise TelegramError("Telegram: the token was not accepted")
            if status == 409:
                raise TelegramError(
                    "Telegram: another program reads this bot's messages (webhook or poller)"
                )
            raise TelegramError(f"Telegram: {method} was refused (HTTP {status})")
        return payload.get("result")

    async def me(self) -> dict[str, str]:
        info = await self.call("getMe")
        if not isinstance(info, dict) or not info.get("is_bot"):
            raise TelegramError("Telegram: the token was not accepted")
        return {
            "uid": str(info.get("id", ""))[:64],
            "username": str(info.get("username") or "")[:64],
            "name": str(info.get("first_name") or "")[:100],
        }


def _mentioned(message: dict[str, Any], text: str, username: str, uid: str) -> bool:
    """Tagged (@username or a text mention), a reply to the bot, or a /command@thisbot."""
    low = text.lower()
    user = username.lower()
    for entity in message.get("entities") or message.get("caption_entities") or []:
        if not isinstance(entity, dict):
            continue
        kind = entity.get("type")
        start, length = entity.get("offset"), entity.get("length")
        if not isinstance(start, int) or not isinstance(length, int):
            continue
        part = low[start : start + length]
        if kind == "mention" and user and part == "@" + user:
            return True
        if kind == "text_mention" and str((entity.get("user") or {}).get("id", "")) == uid:
            return True
        if kind == "bot_command" and user and part.endswith("@" + user):
            return True
    reply = message.get("reply_to_message")
    return isinstance(reply, dict) and str((reply.get("from") or {}).get("id", "")) == uid


def parse_update(
    update: object, account: AccountView, bot_id: str, username: str
) -> tuple[Incoming | None, str | None]:
    """``(message for the bot, chat id that asked /id)``; both None for anything else."""
    if not isinstance(update, dict):
        return None, None
    message = update.get("message")
    if not isinstance(message, dict):
        return None, None  # edits, channel posts, member changes: not customer messages
    chat, sender = message.get("chat"), message.get("from")
    if not isinstance(chat, dict) or not isinstance(sender, dict) or sender.get("is_bot"):
        return None, None
    chat_kind = chat.get("type")
    if chat_kind not in ("private", "group", "supergroup"):
        return None, None
    chat_id = str(chat.get("id", ""))[:128]
    raw = message.get("text")
    if not isinstance(raw, str):
        raw = message.get("caption") if isinstance(message.get("caption"), str) else ""
    text = str(raw)[:4000]
    command = text.strip().split("@", 1)[0].split(" ", 1)[0].lower()
    if command == "/id":
        target = text.strip().split(" ", 1)[0].lower()
        if chat_kind == "private" or "@" not in target or target.endswith("@" + username.lower()):
            return None, chat_id
    if command == "/start" and chat_kind == "private":
        text = "Xin chào"
    kind = next((name for key, name in KINDS if key in message), "text")
    first = str(sender.get("first_name") or "")
    last = str(sender.get("last_name") or "")
    name = (f"{first} {last}".strip() or str(sender.get("username") or ""))[:100]
    item = Incoming(
        bot_id=bot_id,
        account_id=account.id,
        channel="telegram",
        chat_id=chat_id,
        chat_type="private" if chat_kind == "private" else "group",
        sender_id=str(sender.get("id", ""))[:128],
        sender_name=name,
        text=text,
        msg_id=str(message.get("message_id", ""))[:128],
        title=str(chat.get("title") or "")[:200],
        mentioned=chat_kind != "private"
        and _mentioned(message, text, username, account.external_uid),
        kind=kind,
    )
    return item, None


class TelegramChatbots:
    """Pollers for every Telegram account bound to a bot, and the sender the runtime uses."""

    def __init__(
        self,
        store: ChatbotStore,
        runtime: ChatbotRuntime,
        secrets: SecretStore,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.store = store
        self.runtime = runtime
        self.secrets = secrets
        self.transport = transport
        #: Whether the Brain is paused (no polling then: messages wait at Telegram).
        self.paused: Callable[[], bool] = lambda: False
        self._pollers: dict[str, asyncio.Task[None]] = {}
        runtime.senders["telegram"] = self

    def api(self, account: AccountView | str) -> TelegramApi:
        account_id = account if isinstance(account, str) else account.id
        try:
            token = self.secrets.get(token_secret(account_id))
        except NotFoundError:
            token = ""  # nosec B105 - no token stored
        if not token:
            raise TelegramError("Telegram: this account has no token")
        return TelegramApi(token, self.transport)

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
        # Plain text (no parse_mode): a model's answer can never break Markdown/HTML parsing.
        body: dict[str, Any] = {"chat_id": chat_id, "text": text[:MAX_TEXT]}
        if reply_to and reply_to.isdigit():
            body["reply_parameters"] = {
                "message_id": int(reply_to),
                "allow_sending_without_reply": True,
            }
        result = await self.api(account).call("sendMessage", body)
        return str(result.get("message_id", "")) if isinstance(result, dict) else ""

    async def typing(self, account: AccountView, chat_id: str, chat_type: str) -> None:
        await self.api(account).call("sendChatAction", {"chat_id": chat_id, "action": "typing"})

    async def react(
        self, account: AccountView, chat_id: str, chat_type: str, msg_id: str, reaction: str
    ) -> None:
        emoji = EMOJI.get(reaction)
        if not emoji or not msg_id.isdigit():
            return
        await self.api(account).call(
            "setMessageReaction",
            {
                "chat_id": chat_id,
                "message_id": int(msg_id),
                "reaction": [{"type": "emoji", "emoji": emoji}],
            },
        )

    # -- polling -------------------------------------------------------------------------------
    def _wanted(self) -> dict[str, str]:
        """Telegram accounts of the Hộp thư: ``{account id: bot id}`` ("" = only logged)."""
        if self.paused():
            return {}
        return {
            account.id: account.bot_id or ""
            for account in self.store.accounts()
            if account.channel == "telegram"
        }

    async def supervise(self) -> None:
        """Start a poller for each account and stop the ones removed."""
        try:
            while True:
                try:
                    wanted = await asyncio.to_thread(self._wanted)
                except EveError as exc:
                    logger.warning("chatbot accounts not read: %s", exc.message)
                    wanted = {}
                for account_id, task in list(self._pollers.items()):
                    if account_id not in wanted or task.done():
                        task.cancel()
                        del self._pollers[account_id]
                for account_id in wanted:
                    if account_id not in self._pollers:
                        self._pollers[account_id] = asyncio.create_task(
                            self._poll(account_id), name=f"eve-chatbot-tg-{account_id}"
                        )
                await asyncio.sleep(SUPERVISE_S)
        finally:
            await self.stop()

    async def stop(self) -> None:
        tasks = list(self._pollers.values())
        self._pollers.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _poll(self, account_id: str) -> None:
        delay = 5.0
        started = False
        while True:
            try:
                account = await asyncio.to_thread(self.store.account, account_id)
                api = self.api(account)
                if not started:
                    # getUpdates is refused while a webhook is set; keep what waited meanwhile.
                    await api.call("deleteWebhook", {"drop_pending_updates": False})
                    me = await api.me()
                    if me["uid"] != account.external_uid or me["username"] != account.external_id:
                        await asyncio.to_thread(
                            self.store.account_state, account_id, external_uid=me["uid"]
                        )
                    started = True
                offset, _ = await asyncio.to_thread(self.store.offsets, account_id)
                body: dict[str, Any] = {
                    "timeout": POLL_SECONDS,
                    "allowed_updates": ["message"],
                }
                if offset:
                    body["offset"] = offset
                updates = await api.call("getUpdates", body, read_timeout=POLL_SECONDS + 10)
                await self._handle(account, updates if isinstance(updates, list) else [])
                if self.store.needs_ok(account):
                    await asyncio.to_thread(self.store.account_state, account_id, error="")
                delay = 5.0
            except asyncio.CancelledError:
                raise
            except EveError as exc:
                await asyncio.to_thread(self.store.account_state, account_id, error=exc.message)
                logger.info("chatbot telegram poll failed: %s", exc.message)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 300.0)
                started = False

    async def _handle(self, account: AccountView, updates: list[Any]) -> None:
        if not updates:
            return
        top = max(
            (
                u["update_id"]
                for u in updates
                if isinstance(u, dict) and _is_int(u.get("update_id"))
            ),
            default=None,
        )
        if top is not None:
            # Saved before answering: a message is never answered twice after a restart.
            await asyncio.to_thread(self.store.account_state, account.id, offset=top + 1)
        for update in updates:
            item, asked_id = parse_update(
                update, account, account.bot_id or "", account.external_id
            )
            if asked_id is not None:
                try:
                    await self.send(account, asked_id, "", f"Mã cuộc chat này: {asked_id}")
                except EveError as exc:
                    logger.info("chatbot /id not answered: %s", exc.message)
            elif item is not None:
                self.runtime.spawn(self.runtime.receive(item))


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
