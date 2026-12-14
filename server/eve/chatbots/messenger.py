# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Facebook Messenger for chatbots (v0.1.0): a Facebook Page answers its customers.

Telegram is polled (outbound only); Messenger is the opposite: Meta posts every message to one
public webhook of this Brain, so the address has to be reachable from the internet. The owner
pastes the URL and the verify token into the Meta app once, then adds each Page here with its
Page access token and the app secret (all write-only secrets):

* ``chatbot.<account id>.token``      the Page access token (the same slot as a Telegram token);
* ``chatbot.<account id>.app_secret`` the app secret, which signs every call Meta makes;
* ``chatbot.messenger.verify_token``  made by Eve, one per Brain (Meta's subscription check);
* ``chatbot.messenger.hook_token``    made by Eve, the secret part of the webhook path.

Since v0.1.3 a Page is connected once on the Meta card (:mod:`eve.meta.pages`) and its token comes
from there; the two secrets above remain for Pages added before, and the webhook of the app is
shared (:mod:`eve.meta.hub`), the older address still works.

What is handled: a customer's private messages and postbacks, with attachments told as kinds
(photo, file, voice, video, sticker, location); the Page's own echoes (a person of the staff
answered by hand: the bot yields there, as it does for the owner's Zalo); since v0.1.3 new
comments under the Page's posts, and the messages and comments of its Instagram account. The chat
id tells them apart: ``<person>`` on Messenger, ``cmt:<first comment>`` for a comment thread,
``ig:<person>`` and ``igc:<first comment>`` on Instagram. What is NOT handled: buttons or
templates sent by the bot, files sent by the bot (text only, plain), and anything outside Meta's
24-hour window (Meta refuses it).

Trust: a body is only read after its ``X-Hub-Signature-256`` matches the app secret of one of the
Pages; what a customer writes is data for the model, like any other channel.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import re
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

import httpx

from eve.channels.base import USER_AGENT, SeenCache, split_text
from eve.chatbots.runtime import ChatbotRuntime, Incoming
from eve.chatbots.store import AccountView, ChatbotStore
from eve.core.errors import EveError, NotFoundError
from eve.meta.pages import MetaPage, MetaPages
from eve.security.secrets import SecretStore

logger = logging.getLogger("eve.chatbots.messenger")

GRAPH = "https://graph.facebook.com"
HEADER = "x-hub-signature-256"
HTTP_TIMEOUT = 20.0
#: Messenger accepts 2000 characters; a little less keeps a margin for what it counts as one.
MAX_TEXT = 1900
#: A comment takes 8000 characters; an Instagram message 1000 bytes.
MAX_COMMENT = 7900
MAX_INSTAGRAM_BYTES = 1000
#: Chat ids that are not a person on Messenger.
COMMENT = "cmt:"
INSTAGRAM = "ig:"
INSTAGRAM_COMMENT = "igc:"
_PREFIX = re.compile(r"^(?:cmt|igc?):")
_OBJECT = re.compile(r"^[0-9]{1,32}(?:_[0-9]{1,32})?$")
#: Marks what Eve itself sent, so the echo Meta posts back is not taken for a person of the staff.
EVE_TAG = "eve"
VERIFY_SECRET = "chatbot.messenger.verify_token"  # noqa: S105  # nosec B105 - a secret name
HOOK_SECRET = "chatbot.messenger.hook_token"  # noqa: S105  # nosec B105 - a secret name
_PAGE_ID = re.compile(r"^[0-9]{4,32}$")
_PSID = re.compile(r"^[0-9]{1,32}$")
_APP_SECRET = re.compile(r"^[A-Za-z0-9]{16,128}$")
_CHALLENGE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
#: Subscriptions asked for one by one: a field Meta refuses must not block the ones before it.
SUBSCRIBE = ("messages", "messaging_postbacks", "message_echoes", "feed")
#: Attachment type -> the kind the runtime tells the bot about.
KINDS = {
    "image": "photo",
    "video": "video",
    "audio": "voice",
    "file": "file",
    "location": "location",
    "fallback": "link",
}
STICKER_LIKE = frozenset({"369239263222822", "369239343222814", "369239383222810"})
#: Meta error codes the owner can act on.
EXPLAIN = {
    10: "Messenger: the customer wrote more than 24 hours ago, or the app has no permission to "
    "message them yet (pages_messaging)",
    190: "Messenger: the Page access token was not accepted",
    200: "Messenger: the app has no permission yet (pages_messaging needs Meta's review before "
    "people outside the app's team get answers)",
    613: "Messenger: Meta is limiting how fast this Page sends; try again in a moment",
    1200: "Messenger: Meta had a temporary problem; try again",
    1545041: "Messenger: the customer wrote more than 24 hours ago; Meta only lets the Page "
    "answer within 24 hours of their last message",
    2018278: "Messenger: the customer wrote more than 24 hours ago; Meta only lets the Page "
    "answer within 24 hours of their last message",
}
RETRY_CODES = frozenset({613, 1200})
RETRY_WAIT = (2.0, 4.0)


class MessengerError(EveError):
    """Meta refused or could not be reached (the message never holds a token or a secret)."""

    status_code = 502
    code = "messenger_error"


def token_secret(account_id: str) -> str:
    return f"chatbot.{account_id}.token"


def app_secret_name(account_id: str) -> str:
    return f"chatbot.{account_id}.app_secret"


def signature(app_secret: str, body: bytes) -> str:
    """The header value Meta sends (also used by tests)."""
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


def is_comment(chat_id: str) -> bool:
    return chat_id.startswith((COMMENT, INSTAGRAM_COMMENT))


def raw_id(chat_id: str) -> str:
    """The id Meta knows for a chat id."""
    return _PREFIX.sub("", chat_id)


def split_for(chat_id: str, text: str) -> list[str]:
    """A plain answer in pieces the place it goes to accepts."""
    if is_comment(chat_id):
        return split_text(text, MAX_COMMENT)
    if not chat_id.startswith(INSTAGRAM):
        return split_text(text, MAX_TEXT)
    limit = MAX_INSTAGRAM_BYTES
    while True:
        chunks = split_text(text, limit)
        if limit < 100 or all(len(c.encode()) <= MAX_INSTAGRAM_BYTES for c in chunks):
            return chunks
        limit = limit * 2 // 3


def plain(text: str) -> str:
    """Messenger shows no Markdown: what a model wrote as Markdown becomes plain text."""
    text = re.sub(r"```[a-zA-Z0-9]*\n?", "", text)
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^(\s*)[*-]\s+", r"\1• ", text)
    return text.replace("`", "").strip()


class MessengerApi:
    """The few Graph calls a chatbot needs. No redirects; the token travels in a header."""

    def __init__(
        self,
        page_token: str,
        app_secret: str,
        version: str,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self._token = page_token
        self._secret = app_secret
        self._version = version
        self._transport = transport
        self._sleep = sleep

    def _proof(self) -> str:
        return hmac.new(self._secret.encode(), self._token.encode(), hashlib.sha256).hexdigest()

    async def call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = f"{GRAPH}/{self._version}/{path.lstrip('/')}"
        params = {"appsecret_proof": self._proof()}
        for attempt in range(len(RETRY_WAIT) + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=HTTP_TIMEOUT,
                    headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {self._token}"},
                    transport=self._transport,
                    follow_redirects=False,
                ) as client:
                    response = await client.request(method, url, params=params, json=body)
            except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
                raise MessengerError(
                    f"Messenger: cannot reach Meta ({type(exc).__name__})"
                ) from None
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if response.status_code < 400 and isinstance(payload, dict):
                return payload
            error = payload.get("error") if isinstance(payload, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            code = code if isinstance(code, int) and not isinstance(code, bool) else 0
            retry = response.status_code == 429 or code in RETRY_CODES
            if retry and attempt < len(RETRY_WAIT):
                await self._sleep(RETRY_WAIT[attempt])
                continue
            raise MessengerError(
                EXPLAIN.get(code)
                or f"Messenger: {path.split('/')[-1] or 'call'} was refused "
                f"(HTTP {response.status_code})"
            )
        raise MessengerError("Messenger: Meta did not answer")  # pragma: no cover

    async def whoami(self) -> dict[str, str]:
        info = await self.call("GET", "me?fields=id,name")
        page_id = str(info.get("id", ""))
        if not _PAGE_ID.fullmatch(page_id):
            raise MessengerError("Messenger: the token is not a Page access token")
        return {"id": page_id, "name": str(info.get("name") or "")[:100]}

    async def subscribe(self, page_id: str) -> list[str]:
        """Ask Meta to post this Page's events here. Returns the fields that were accepted."""
        accepted: list[str] = []
        for field in SUBSCRIBE:
            try:
                await self.call(
                    "POST",
                    f"{page_id}/subscribed_apps",
                    {"subscribed_fields": ",".join([*accepted, field])},
                )
            except MessengerError:
                if not accepted:
                    raise  # not even the messages: nothing to listen to
                continue
            accepted.append(field)
        return accepted

    async def unsubscribe(self, page_id: str) -> None:
        await self.call("DELETE", f"{page_id}/subscribed_apps")

    async def send_text(self, chat_id: str, text: str) -> str:
        """One piece of an answer, to a person or under a comment."""
        target = raw_id(chat_id)
        if is_comment(chat_id):
            if not _OBJECT.fullmatch(target):
                raise MessengerError("Messenger: this comment has no usable id")
            edge = "replies" if chat_id.startswith(INSTAGRAM_COMMENT) else "comments"
            out = await self.call("POST", f"{target}/{edge}", {"message": text})
            return str(out.get("id", ""))[:128]
        message = {"text": text}
        if not chat_id.startswith(INSTAGRAM):
            message["metadata"] = EVE_TAG
        out = await self.call(
            "POST",
            "me/messages",
            {"recipient": {"id": target}, "messaging_type": "RESPONSE", "message": message},
        )
        return str(out.get("message_id", ""))[:128]

    async def private_reply(self, comment_id: str, text: str) -> tuple[str, str]:
        """One private message to whoever wrote a comment: ``(person, message id)``. Meta allows
        one per comment, within seven days."""
        out = await self.call(
            "POST",
            "me/messages",
            {
                "recipient": {"comment_id": comment_id},
                "message": {"text": text, "metadata": EVE_TAG},
            },
        )
        return str(out.get("recipient_id", ""))[:32], str(out.get("message_id", ""))[:128]

    async def post_text(self, post_id: str, *, instagram: bool) -> str:
        """What a post says, for the bot that answers a comment under it."""
        name = "caption" if instagram else "message"
        out = await self.call("GET", f"{post_id}?fields={name}")
        return str(out.get(name) or "")[:500]

    async def action(self, psid: str, name: str) -> None:
        await self.call("POST", "me/messages", {"recipient": {"id": psid}, "sender_action": name})

    async def name_of(self, chat_id: str) -> str:
        out = await self.call("GET", f"{raw_id(chat_id)}?fields=name")
        return str(out.get("name") or "")[:100]


@dataclass(frozen=True)
class Event:
    """One thing a Page's webhook said, reduced to what a chatbot needs."""

    page_id: str
    psid: str
    mid: str
    text: str
    kind: str
    echo: bool
    tagged: bool = False
    #: Instagram: ``page_id`` is then the id of the Instagram account.
    instagram: bool = False
    #: A comment: the first comment of its thread ("" for a message), its post, who wrote it.
    thread: str = ""
    post_id: str = ""
    name: str = ""

    @property
    def chat_id(self) -> str:
        if self.thread:
            return (INSTAGRAM_COMMENT if self.instagram else COMMENT) + self.thread
        return (INSTAGRAM if self.instagram else "") + self.psid


def _event_text(message: dict[str, Any], postback: dict[str, Any] | None) -> tuple[str, str]:
    """``(text, kind)`` of a message or a postback."""
    if postback is not None:
        title = postback.get("title")
        payload = postback.get("payload")
        return (str(title or payload or "")[:2000], "text")
    text = message.get("text")
    out = text if isinstance(text, str) else ""
    if not out:
        quick = message.get("quick_reply")
        if isinstance(quick, dict) and isinstance(quick.get("payload"), str):
            return quick["payload"][:2000], "text"
    kind = "text"
    for attachment in message.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        sticker = str((attachment.get("payload") or {}).get("sticker_id") or "")
        if sticker:
            return ("👍" if sticker in STICKER_LIKE else "", "sticker")
        found = KINDS.get(str(attachment.get("type") or ""))
        if found:
            kind = found
            break
    return out[:2000], kind


def _page_comment(page_id: str, value: dict[str, Any]) -> Event | None:
    """A ``feed`` change that is a new comment by somebody else. Edits, removals, reactions and
    the Page's own comments (every answer of Eve is one) are not."""
    if value.get("item") != "comment" or value.get("verb") != "add":
        return None
    comment, post = str(value.get("comment_id") or ""), str(value.get("post_id") or "")
    parent = str(value.get("parent_id") or "")
    who = value.get("from")
    who = who if isinstance(who, dict) else {}
    text = value.get("message")
    kind = "photo" if value.get("photo") else "video" if value.get("video") else "text"
    return Event(
        page_id=page_id,
        psid=str(who.get("id") or ""),
        mid=comment,
        text=text[:8000] if isinstance(text, str) else "",
        kind=kind,
        echo=False,
        # The parent of a first comment is the post; of a reply, the comment it answers.
        thread=comment if not parent or parent == post else parent,
        post_id=post,
        name=str(who.get("name") or "")[:100],
    )


def _instagram_comment(account_id: str, value: dict[str, Any]) -> Event | None:
    comment = str(value.get("id") or "")
    who, media = value.get("from"), value.get("media")
    who = who if isinstance(who, dict) else {}
    media = media if isinstance(media, dict) else {}
    text = value.get("text")
    return Event(
        page_id=account_id,
        psid=str(who.get("id") or ""),
        mid=comment,
        text=text[:8000] if isinstance(text, str) else "",
        kind="text",
        echo=False,
        instagram=True,
        thread=str(value.get("parent_id") or "") or comment,
        post_id=str(media.get("id") or ""),
        name=str(who.get("username") or "")[:100],
    )


def _comments(entry: dict[str, Any], account_id: str, *, instagram: bool) -> list[Event]:
    found: list[Event] = []
    for change in entry.get("changes") or []:
        if not isinstance(change, dict) or not isinstance(change.get("value"), dict):
            continue
        if change.get("field") != ("comments" if instagram else "feed"):
            continue
        read = _instagram_comment if instagram else _page_comment
        event = read(account_id, change["value"])
        if (
            event is None
            or event.psid == account_id
            or not _PSID.fullmatch(event.psid)
            # These ids become part of an address Eve calls.
            or not _OBJECT.fullmatch(event.mid)
            or not _OBJECT.fullmatch(event.thread)
        ):
            continue
        if not _OBJECT.fullmatch(event.post_id):
            event = replace(event, post_id="")
        found.append(event)
    return found


def parse(body: bytes) -> list[Event]:
    """The messages, comments and echoes of a webhook body. Receipts and the rest are ignored."""
    data: Any = json.loads(body)
    if not isinstance(data, dict) or data.get("object") not in ("page", "instagram"):
        return []
    instagram = data["object"] == "instagram"
    found: list[Event] = []
    for entry in data.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        page_id = str(entry.get("id", ""))
        found.extend(_comments(entry, page_id, instagram=instagram))
        for event in entry.get("messaging") or []:
            if not isinstance(event, dict):
                continue
            message = event.get("message")
            postback = event.get("postback")
            if not isinstance(message, dict) and not isinstance(postback, dict):
                continue
            message = message if isinstance(message, dict) else {}
            postback = postback if isinstance(postback, dict) else None
            echo = bool(message.get("is_echo"))
            sender = str((event.get("sender") or {}).get("id", ""))
            recipient = str((event.get("recipient") or {}).get("id", ""))
            # An echo is the Page speaking: the customer is the recipient.
            psid = recipient if echo else sender
            mid = str(message.get("mid") or (postback or {}).get("mid") or "")[:128]
            text, kind = _event_text(message, postback)
            if psid == page_id or not _PSID.fullmatch(psid):
                continue
            if instagram and (echo or message.get("is_deleted")):
                continue  # Instagram does not say which echoes are Eve's own
            found.append(
                Event(
                    page_id=page_id,
                    psid=psid,
                    mid=mid,
                    text=text,
                    kind=kind,
                    echo=echo,
                    tagged=echo and message.get("metadata") == EVE_TAG,
                    instagram=instagram,
                )
            )
    return found


class MessengerChatbots:
    """The webhook of every Messenger Page bound to a bot, and the sender the runtime uses."""

    def __init__(
        self,
        store: ChatbotStore,
        runtime: ChatbotRuntime,
        secrets_store: SecretStore,
        *,
        version: str = "v23.0",
        transport: httpx.AsyncBaseTransport | None = None,
        pages: MetaPages | None = None,
    ) -> None:
        self.store = store
        self.runtime = runtime
        self.secrets = secrets_store
        self.version = version
        self.transport = transport
        #: The Pages connected on the Meta card.
        self.pages = pages
        #: Whether the Brain is paused (the webhook answers 503 then: Meta tries again later).
        self.paused: Callable[[], bool] = lambda: False
        self._seen = SeenCache()
        self._names: dict[str, str] = {}
        self._posts: dict[str, str] = {}
        runtime.senders["messenger"] = self

    # -- secrets -------------------------------------------------------------------------------
    def _secret(self, name: str) -> str:
        try:
            return self.secrets.get(name)
        except NotFoundError:
            return ""

    def _made(self, name: str, *, actor: str = "system") -> str:
        """A random secret Eve makes once (the verify token, the webhook path)."""
        value = self._secret(name)
        if not value:
            value = secrets.token_urlsafe(24)
            self.secrets.set(name, value, actor=actor)
        return value

    def verify_token(self) -> str:
        return self._made(VERIFY_SECRET)

    def hook_token(self) -> str:
        return self._made(HOOK_SECRET)

    def page_of(self, account: AccountView) -> MetaPage | None:
        """The connected Page of an account."""
        return self.pages.find(account.external_id) if self.pages is not None else None

    def api(self, account: AccountView) -> MessengerApi:
        page = self.page_of(account)
        if page is not None:
            return MessengerApi(page.token, page.app_secret, self.version, self.transport)
        token = self._secret(token_secret(account.id))
        app_secret = self._secret(app_secret_name(account.id))
        if not token or not app_secret:
            raise MessengerError("Messenger: this account has no token or app secret")
        return MessengerApi(token, app_secret, self.version, self.transport)

    def accounts(self) -> list[AccountView]:
        return [a for a in self.store.accounts() if a.channel == "messenger"]

    # -- the webhook ---------------------------------------------------------------------------
    def handshake(self, path_token: str, query: Mapping[str, str]) -> str | None:
        """Meta's subscription check: the challenge, only if both secrets match."""
        challenge = query.get("hub.challenge", "")
        ok = (
            hmac.compare_digest(self.hook_token().encode(), path_token[:64].encode())
            and query.get("hub.mode") == "subscribe"
            and hmac.compare_digest(
                self.verify_token().encode(), query.get("hub.verify_token", "")[:128].encode()
            )
            and _CHALLENGE.fullmatch(challenge) is not None
        )
        return challenge if ok else None

    def authentic(
        self, path_token: str, body: bytes, headers: Mapping[str, str]
    ) -> frozenset[str]:
        """The Page and Instagram ids the signature speaks for: those whose own app secret signed
        the body. Empty when the path is wrong or nobody signed it."""
        if not hmac.compare_digest(self.hook_token().encode(), path_token[:64].encode()):
            return frozenset()
        given = headers.get(HEADER, "").encode()
        ids: set[str] = set()
        for account in self.accounts():
            page = self.page_of(account)
            secret = page.app_secret if page else self._secret(app_secret_name(account.id))
            if secret and hmac.compare_digest(signature(secret, body).encode(), given):
                # No early exit: every Page costs the same time.
                ids |= {account.external_id, page.instagram_id if page else ""}
        return frozenset(ids - {""})

    def _account_for(self, event: Event) -> tuple[AccountView | None, MetaPage | None]:
        """The account an event is for, and its connected Page."""
        if event.instagram:
            page = self.pages.by_instagram(event.page_id) if self.pages is not None else None
            if page is None or not page.instagram:
                return None, None
            return self.store.find_account("messenger", page.id), page
        account = self.store.find_account("messenger", event.page_id)
        return account, self.page_of(account) if account is not None else None

    async def handle(self, body: bytes, *, only: Callable[[str], bool] | None = None) -> int:
        """Turn a verified body into incoming messages. Returns how many went to the bot.

        ``only``: whether the signature speaks for this Page or Instagram account."""
        try:
            events = parse(body)
        except ValueError:
            return 0
        sent = 0
        for event in events:
            if only is not None and not only(event.page_id):
                continue
            account, page = await asyncio.to_thread(self._account_for, event)
            if account is None:
                logger.info("messenger event for a Page that is not added: dropped")
                continue
            mode = page.comments if page is not None else "inbox"
            if event.thread and mode == "off":
                continue
            key = f"{account.id}:{'out:' if event.echo else ''}{event.mid}"
            if event.mid and not self._seen.add(key):
                continue
            if event.echo:
                await self._echo(account, event)
                continue
            if not event.text and event.kind == "text":
                continue
            if event.thread and await asyncio.to_thread(
                self.store.sent_by_bot, account.id, event.mid
            ):
                continue  # the bot's own public answer comes back as a comment
            item = Incoming(
                bot_id=account.bot_id or "",
                account_id=account.id,
                channel="messenger",
                chat_id=event.chat_id,
                chat_type="comment" if event.thread else "private",
                # Ids of Instagram people are their own kind: never mixed with Messenger's.
                sender_id=(INSTAGRAM if event.instagram else "") + event.psid,
                sender_name=event.name,
                text=event.text,
                msg_id=event.mid,
                mentioned=True,
                kind=event.kind,
                log_only=bool(event.thread) and mode != "reply",
                may_write_privately=bool(event.thread) and page is not None and page.private_reply,
            )
            self.runtime.spawn(
                self._comment(account, item, event)
                if event.thread
                else self._answer(account, item)
            )
            sent += 1
        return sent

    async def _answer(self, account: AccountView, item: Incoming) -> None:
        # In the task, never in the webhook call: Meta waits for the answer to it.
        await self._seen_action(account, item.chat_id)
        name = await self._name(account, item.chat_id)
        await self.runtime.receive(replace(item, sender_name=name))

    async def _comment(self, account: AccountView, item: Incoming, event: Event) -> None:
        post = await self._post(account, event) if event.post_id else ""
        where = "Bình luận Instagram" if event.instagram else "Bình luận"
        short = re.sub(r"\s+", " ", post).strip()[:60]
        await self.runtime.receive(
            replace(item, title=f"{where}: {short}" if short else where, about=post)
        )

    async def _post(self, account: AccountView, event: Event) -> str:
        """What the post above a comment says, read once (best effort)."""
        key = f"{account.id}:{event.post_id}"
        if key not in self._posts:
            text = ""
            with contextlib.suppress(EveError, TimeoutError):
                text = await asyncio.wait_for(
                    self.api(account).post_text(event.post_id, instagram=event.instagram), 8.0
                )
            if len(self._posts) > 500:
                self._posts.clear()
            self._posts[key] = text
        return self._posts[key]

    async def _seen_action(self, account: AccountView, chat_id: str) -> None:
        try:
            await self.api(account).action(raw_id(chat_id), "mark_seen")
        except EveError as exc:
            logger.info("messenger mark_seen not sent: %s", exc.message)

    async def _echo(self, account: AccountView, event: Event) -> None:
        """The Page wrote: Eve's own words are ignored; a person's words make the bot yield."""
        if event.tagged:
            return
        ours = await asyncio.to_thread(self.store.sent_by_bot, account.id, event.mid)
        if ours:
            return
        if not event.text:
            return
        self.runtime.spawn(
            self.runtime.owner_wrote(
                account.bot_id or "",
                account.id,
                event.psid,
                event.text,
                "private",
                msg_id=event.mid,
            )
        )

    async def _name(self, account: AccountView, chat_id: str) -> str:
        """The customer's name, once (best effort: a Page may not be allowed to read it)."""
        key = f"{account.id}:{chat_id}"
        if key in self._names:
            return self._names[key]
        name = ""
        with contextlib.suppress(EveError, TimeoutError):
            name = await asyncio.wait_for(self.api(account).name_of(chat_id), 5.0)
        if len(self._names) > 2000:
            self._names.clear()
        self._names[key] = name
        return name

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
        api = self.api(account)
        last = ""
        for chunk in split_for(chat_id, plain(text)):
            last = await api.send_text(chat_id, chunk)
        return last

    async def typing(self, account: AccountView, chat_id: str, chat_type: str) -> None:
        if not is_comment(chat_id):
            await self.api(account).action(raw_id(chat_id), "typing_on")

    async def private_reply(
        self, account: AccountView, chat_id: str, comment_id: str, text: str
    ) -> tuple[str, str]:
        """One private message to a commenter; ``(chat id of that person, message id)``."""
        if not _OBJECT.fullmatch(comment_id):
            return "", ""
        chat = INSTAGRAM if chat_id.startswith(INSTAGRAM_COMMENT) else ""
        piece = split_for(chat, plain(text))[:1]
        if not piece:
            return "", ""
        person, message_id = await self.api(account).private_reply(comment_id, piece[0])
        return (chat + person if _PSID.fullmatch(person) else ""), message_id

    async def react(
        self, account: AccountView, chat_id: str, chat_type: str, msg_id: str, reaction: str
    ) -> None:
        return None  # Messenger bots do not react (as in the reference project)
