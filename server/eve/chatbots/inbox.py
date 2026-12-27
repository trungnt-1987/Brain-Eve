# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Hộp thư of the Chatbot page (v0.0.3 Đợt 3, 3B): every conversation of the channel
accounts, who is handling each one, tags, notes, pins, the Kênh tab and the Thống kê tab.

Rules taken from ma_nguon-mau (``conversations.py``, ``inbox_state.py``), rewritten:

* one state per conversation, worked out here and never in the browser, so two places on the
  screen cannot disagree: ``you`` "Cần bạn" (a customer waits with nobody on it, the bot asks
  to be allowed, or a draft waits), ``ai`` "A.I. đang xử lý", ``owner`` "Bạn đang xử lý",
  ``log`` "Chỉ ghi lại". A customer who waits in a chat the bot answers is "Cần bạn" as soon as
  no answer is coming (v0.1.28): the bot skipped the message (it was off, outside Giờ trực...),
  its reply could not be sent, or the customer has waited longer than ``ANSWER_GRACE_S``;
* a hidden conversation stays out of the list unless asked for, but a search finds it;
* "Cần bạn" per account and in all count the whole Hộp thư, whatever the filters.

Message text, previews, notes and drafts are encrypted with the Brain's key (Q5).
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from sqlalchemy import delete, func, or_, select, tuple_
from sqlalchemy.orm import defer

from eve.chatbots.media import KEEP_SECONDS, MediaRecord, MediaStore, SeenNotes
from eve.chatbots.models import (
    ChatbotAccount,
    ChatbotAgentNote,
    ChatbotChat,
    ChatbotChatTag,
    ChatbotMessage,
    ChatbotTag,
)
from eve.chatbots.names import NAME_MAX, clean_name, name_view, profile_out
from eve.chatbots.store import (
    CHANNEL_NAMES,
    SENDING,
    AccountView,
    BotView,
    ChatbotStore,
    ChatView,
    InvalidChatbotError,
    _chat_view,
    _delete_chat_rows,
    chat_allowed,
    find_email,
    find_phone,
)
from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError

WHO = ("you", "ai", "owner", "log")
STATUSES = ("unread", "hidden", "pinned", "waiting")
TAG_COLORS = ("gray", "red", "orange", "yellow", "green", "teal", "blue", "violet", "pink")
MAX_TAGS = 50

#: Tag hue <-> the colour Zalo draws a label in (v0.1.13). The tags use nine names; Zalo uses
#: RGB strings, so a Zalo colour becomes the nearest hue.
_HUES = {
    "gray": (0x8E, 0x8E, 0x93),
    "red": (0xE5, 0x39, 0x35),
    "orange": (0xF5, 0x7C, 0x00),
    "yellow": (0xFB, 0xC0, 0x2D),
    "green": (0x43, 0xA0, 0x47),
    "teal": (0x00, 0x97, 0xA7),
    "blue": (0x1E, 0x88, 0xE5),
    "violet": (0x7E, 0x57, 0xC2),
    "pink": (0xEC, 0x40, 0x7A),
}


def zalo_hex(hue: str) -> str:
    r, g, b = _HUES.get(hue, _HUES["gray"])
    return f"#{r:02X}{g:02X}{b:02X}"


def hue_of_zalo(color: str) -> str:
    """The nearest tag hue to a Zalo colour ("#RRGGBB"); gray when it cannot be read."""
    text = color.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        return "gray"
    rgb = (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    return min(_HUES, key=lambda h: sum((a - b) ** 2 for a, b in zip(_HUES[h], rgb, strict=True)))


TAG_NAME_MAX = 40
NOTE_MAX = 4000
PAGE_MAX = 200
MESSAGES_MAX = 200
PINS_MAX = 20
AGENT_NOTE_MAX = 4000
AGENT_NOTES_KEEP = 200
#: Rows the Thống kê tab reads for one period (a busy month stays bounded).
STATS_ROWS_MAX = 50_000
#: How long a customer may wait in a chat the bot answers before the chat becomes "Cần bạn"
#: (v0.1.28): a bot that answers does so well within this time (the quiet wait is 60 s at most).
ANSWER_GRACE_S = 120
#: The bot holds its answer on purpose and gives it afterwards: not yet "nobody answers".
HOLD_REASONS = frozenset({"owner_yield"})


def who_state(
    chat: ChatView,
    bot: BotView | None,
    running: bool,
    *,
    no_bot_wanted: bool = False,
    unanswered: bool = False,
) -> tuple[str, str]:
    """``(who, who_code)`` of one conversation (ma_nguon-mau ``inbox_state.state``).

    ``unanswered``: the customer waits in a chat the bot answers and no answer is coming (see
    ``Inbox._unanswered``)."""
    if chat.blocked:
        return "log", "blocked"
    allowed = bot is not None and chat_allowed(bot, chat.chat_type, chat.chat_id)
    if chat.pending and not allowed:
        return "you", "pending"
    if chat.has_draft:
        return "you", "draft_ready"
    if not allowed:
        if chat.waiting:
            return "you", "waiting"
        if bot is not None:
            return "log", "not_allowed"
        return "log", "no_bot_wanted" if no_bot_wanted else "no_bot"
    if chat.mode == "human":
        return ("you", "waiting_you") if chat.waiting else ("owner", "you")
    if not running:
        if chat.waiting:
            return "you", "bot_off_waiting"
        return ("ai", "draft_mode") if chat.mode == "draft" else ("log", "bot_off")
    if chat.waiting and unanswered:
        return "you", "no_answer"
    if chat.mode == "draft":
        return "ai", "draft_mode"
    return "ai", "ai"


def _ids(values: Iterable[Any]) -> list[int]:
    out: list[int] = []
    for value in values:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number > 0 and number not in out:
            out.append(number)
    return out[:100]


#: The line Eve keeps for a picture or a file that has no words: "[photo] https://...".
_MEDIA_LINE = re.compile(r"^\[(?:photo|image|gif|file|video|voice)\](?: https://\S+)?$")
_PHOTO_LINE = re.compile(r"^\[(?:photo|gif)\] https://\S+$")
#: Channels whose pictures and files Eve can fetch again from the channel itself (v0.1.25).
MEDIA_CHANNELS = frozenset({"zalo_personal"})
#: Chats that are public comment threads: their pictures are not kept.
COMMENT_CHATS = ("cmt:", "igc:")


def strip_hidden(text: str) -> str:
    """Drop invisible and direction-changing characters (Unicode Cc, Cf, Zl, Zp): a file name
    such as "cv<RLO>fdp.exe" would otherwise read as "cvexe.pdf" on screen."""
    return "".join(c for c in text if unicodedata.category(c) not in {"Cc", "Cf", "Zl", "Zp"})


#: How each kind of message shows on the screen (v0.1.32).
SCREEN_SHAPES = {"image": "image", "photo": "image", "video": "video", "voice": "audio"}


def kept_media(
    record: MediaRecord | None,
    kind: str,
    text: str,
    chat_row_id: int,
    row_id: int,
) -> list[dict[str, Any]] | None:
    """What the screen shows for a customer's pictures, videos and voice messages Eve keeps for
    24 hours. ``state``: ready, pending, failed, or expired (the file is deleted). None: this
    kind of message has nothing to show."""
    shape = SCREEN_SHAPES.get(kind)
    if shape is None:
        return None
    line = text.strip()
    caption = "" if _MEDIA_LINE.match(line) else line
    base = f"/api/chatbot-inbox/{chat_row_id}/media/{row_id}"
    if record is None or not record.files:
        return [{"kind": shape, "src": "", "name": "", "caption": caption, "state": "expired"}]
    out = []
    for index, file in enumerate(record.files):
        out.append(
            {
                "kind": "audio" if file.shape == "voice" else file.shape,
                "src": f"{base}?n={index}" if file.state != "failed" else "",
                "name": "",
                "caption": caption if index == len(record.files) - 1 else "",
                "state": file.state,
            }
        )
    return out


def media_of(
    kind: str, text: str, msg_id: str, channel: str, chat_row_id: int, row_id: int
) -> dict[str, Any] | None:
    """What the screen shows for a picture or a file: its address in Eve, its name (a file)
    and the words that came with it. Only a message with a channel id can be fetched again, and
    only on a channel that keeps it (Zalo cá nhân). An old owner echo saved as text still shows
    its picture."""
    if not msg_id or channel not in MEDIA_CHANNELS:
        return None
    line = text.strip()
    if kind == "image" or (kind == "text" and _PHOTO_LINE.match(line)):
        shape = "image"
    elif kind == "file":
        shape = "file"
    else:
        return None
    src = f"/api/chatbot-inbox/{chat_row_id}/media/{row_id}"
    placeholder = bool(_MEDIA_LINE.match(line))
    if shape == "file":
        return {
            "kind": "file",
            "src": src,
            "name": "" if placeholder else strip_hidden(line)[:200],
            "caption": "",
        }
    return {"kind": "image", "src": src, "name": "", "caption": "" if placeholder else line}


class Inbox:
    """Reads and small changes of the Hộp thư of one Brain."""

    def __init__(self, store: ChatbotStore, paused: Callable[[], bool] | None = None) -> None:
        self.store = store
        self._db = store._db
        self.paused: Callable[[], bool] = paused or (lambda: False)
        #: Called with (account_id, chat_id) after a conversation is deleted (the judge forgets).
        self.deleted: list[Callable[[str, str], None]] = []
        #: What customers sent, kept 24 hours (v0.1.32); set by the Chatbot page.
        self.files: MediaStore | None = None
        self.notes: SeenNotes | None = None

    # ------------------------------------------------------------------ helpers
    def _context(self) -> tuple[dict[str, BotView], dict[str, AccountView], dict[str, bool]]:
        bots = {b.id: b for b in self.store.bots()}
        accounts = {a.id: a for a in self.store.accounts()}
        with self._db.session() as session:
            no_bot = {r.id: r.no_bot for r in session.scalars(select(ChatbotAccount)).all()}
        return bots, accounts, no_bot

    def _unanswered(self, session: Any, chat: ChatView) -> bool:
        """A customer waits in a chat the bot answers and no answer is coming: the wait is past
        ``ANSWER_GRACE_S``, or the newest message of the chat says so already (the reply could
        not be sent, or the bot skipped the customer's message: off, outside Giờ trực...)."""
        if not chat.waiting or not chat.bot_id or chat.mode == "human":
            return False
        if (chat.account_id, chat.chat_id) in self.store.sending:
            return False  # the answer is written and waits its turn at the channel
        if chat.last_at is None or (utcnow() - chat.last_at).total_seconds() > ANSWER_GRACE_S:
            return True
        newest = session.execute(
            select(ChatbotMessage.error, ChatbotMessage.skip_reason)
            .where(
                ChatbotMessage.bot_id == chat.bot_id,
                ChatbotMessage.account_id == chat.account_id,
                ChatbotMessage.chat_id == chat.chat_id,
            )
            .order_by(ChatbotMessage.at.desc(), ChatbotMessage.id.desc())
            .limit(1)
        ).first()
        if newest is None:
            return False
        return bool(newest.error) or bool(
            newest.skip_reason and newest.skip_reason not in HOLD_REASONS
        )

    def _state(
        self,
        session: Any,
        chat: ChatView,
        bots: dict[str, BotView],
        no_bot: dict[str, bool],
    ) -> tuple[str, str]:
        bot = bots.get(chat.bot_id) if chat.bot_id else None
        running = bot is not None and bot.enabled and not self.paused()
        return who_state(
            chat,
            bot,
            running,
            no_bot_wanted=no_bot.get(chat.account_id, False),
            unanswered=running and self._unanswered(session, chat),
        )

    def _chat_row(self, session: Any, chat_row_id: int) -> ChatbotChat:
        row: ChatbotChat | None = session.get(ChatbotChat, chat_row_id)
        if row is None:
            raise NotFoundError("conversation not found")
        return row

    def chat_account(self, chat_row_id: int) -> str:
        """The channel account a conversation belongs to."""
        with self._db.session() as session:
            return str(self._chat_row(session, chat_row_id).account_id)

    def _tags_of(self, session: Any, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        if not ids:
            return {}
        rows = session.execute(
            select(ChatbotChatTag.chat_row_id, ChatbotTag.id, ChatbotTag.name, ChatbotTag.color)
            .join(ChatbotTag, ChatbotTag.id == ChatbotChatTag.tag_id)
            .where(ChatbotChatTag.chat_row_id.in_(ids))
            .order_by(ChatbotTag.position, ChatbotTag.id)
        ).all()
        out: dict[int, list[dict[str, Any]]] = {}
        for chat_id, tag_id, name, color in rows:
            out.setdefault(chat_id, []).append({"id": tag_id, "name": name, "color": color})
        return out

    def _profile(self, chat: ChatView) -> dict[str, Any]:
        return self._profiles([chat])[chat.id]

    def _profiles(self, chats: Iterable[ChatView]) -> dict[int, dict[str, Any]]:
        """The customer of each conversation, by conversation ({} outside private chats)."""
        chats = list(chats)
        private = [c for c in chats if c.chat_type == "private"]
        known = self.store.profiles((c.account_id, c.chat_id) for c in private)
        out: dict[int, dict[str, Any]] = {c.id: {} for c in chats}
        for c in private:
            # ``name`` is the name to show: the owner's (v0.1.16), else the channel's.
            out[c.id] = profile_out(known.get((c.account_id, c.chat_id), {}), c.title)
        return out

    def _row(
        self,
        chat: ChatView,
        raw: ChatbotChat,
        bots: dict[str, BotView],
        accounts: dict[str, AccountView],
        no_bot: dict[str, bool],
        tags: dict[int, list[dict[str, Any]]],
        avatars: dict[int, int],
        state: tuple[str, str],
        profile: dict[str, Any],
    ) -> dict[str, Any]:
        who, code = state
        bot = bots.get(chat.bot_id)
        account = accounts.get(chat.account_id)
        # The name the owner (or the profile writer) gave comes first; then the one from Zalo.
        title = str(profile.get("name") or "") or chat.title or chat.chat_id
        return {
            "id": chat.id,
            "account_id": chat.account_id,
            "account_label": account.label if account else "",
            "channel": account.channel if account else "",
            "channel_name": CHANNEL_NAMES.get(account.channel, "") if account else "",
            "bot_id": chat.bot_id,
            "bot_name": bot.name if bot else "",
            "chat_id": chat.chat_id,
            "chat_type": chat.chat_type,
            "title": title,
            "preview": self.store._dec(raw.last_preview_enc),
            "last_at": chat.last_at,
            "last_direction": chat.last_direction,
            "unread": chat.unread,
            "pinned": chat.pinned,
            "hidden": chat.hidden,
            "blocked": chat.blocked,
            "mode": chat.mode,
            "waiting": chat.waiting,
            "who": who,
            "who_code": code,
            "has_draft": chat.has_draft,
            "phone": str(profile.get("phone") or ""),
            "tags": tags.get(chat.id, []),
            # Eve serves the picture itself (the browser may not load it from Zalo); the number
            # in the address changes when the picture does, so the browser fetches the new one.
            "avatar": (
                f"/api/chatbot-inbox/{chat.id}/avatar?v={avatars[chat.id]}"
                if chat.id in avatars
                else ""
            ),
        }

    # ------------------------------------------------------------------ list
    def conversations(
        self,
        *,
        who: str = "",
        account_ids: Iterable[str] = (),
        bot_id: str = "",
        q: str = "",
        status: str = "",
        chat_type: str = "",
        tags_any: Iterable[Any] = (),
        has_phone: bool = False,
        sort: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """One page of conversations, newest first (pinned on top), with the counts."""
        bots, accounts, no_bot = self._context()
        wanted_accounts = [a for a in account_ids if a in accounts][:50]
        tag_ids = _ids(tags_any)
        query = q.strip().casefold()[:100]
        with self._db.session() as session:
            stmt = select(ChatbotChat).options(defer(ChatbotChat.note_enc))
            if wanted_accounts:
                stmt = stmt.where(ChatbotChat.account_id.in_(wanted_accounts))
            if bot_id:
                stmt = stmt.where(ChatbotChat.bot_id == bot_id)
            if chat_type in ("private", "group", "comment"):
                stmt = stmt.where(ChatbotChat.chat_type == chat_type)
            if status == "hidden":
                stmt = stmt.where(or_(ChatbotChat.hidden.is_(True), ChatbotChat.blocked.is_(True)))
            elif not query:
                stmt = stmt.where(ChatbotChat.hidden.is_(False), ChatbotChat.blocked.is_(False))
            if status == "unread":
                stmt = stmt.where(ChatbotChat.unread > 0)
            elif status == "pinned":
                stmt = stmt.where(ChatbotChat.pinned.is_(True))
            elif status == "waiting":
                stmt = stmt.where(ChatbotChat.waiting.is_(True))
            if tag_ids:
                stmt = stmt.where(
                    ChatbotChat.id.in_(
                        select(ChatbotChatTag.chat_row_id).where(ChatbotChatTag.tag_id.in_(tag_ids))
                    )
                )
            rows = session.scalars(stmt).all()
            views = [(_chat_view(r), r) for r in rows]
            if query or has_phone:
                kept = []
                profiles = self._profiles(v for v, _ in views)
                for view, raw in views:
                    profile = profiles[view.id]
                    # Like ma_nguon-mau: name, title, chat id and the last message (decrypted
                    # here in memory; nothing is stored in clear for searching).
                    hay = " ".join(
                        [view.title, view.chat_id, str(profile.get("name") or ""),
                         str(profile.get("name_platform") or ""),
                         str(profile.get("phone") or ""), str(profile.get("email") or ""),
                         self.store._dec(raw.last_preview_enc)]
                    ).casefold()  # fmt: skip
                    if query and query not in hay:
                        continue
                    if has_phone and not profile.get("phone"):
                        continue
                    kept.append((view, raw))
                views = kept
            states = {v.id: self._state(session, v, bots, no_bot) for v, _ in views}
            who_counts = dict.fromkeys(WHO, 0)
            for w, _ in states.values():
                who_counts[w] += 1
            if who in WHO:
                views = [(v, r) for v, r in views if states[v.id][0] == who]
            epoch = datetime.min.replace(tzinfo=utcnow().tzinfo)

            def newest(pair: tuple[ChatView, ChatbotChat]) -> tuple[bool, datetime]:
                return (pair[0].pinned, pair[0].last_at or epoch)

            if sort == "waiting":
                views.sort(key=lambda p: (not p[0].waiting, p[0].last_at or epoch))
            else:
                views.sort(key=newest, reverse=True)
            total = len(views)
            page = views[max(0, offset) : max(0, offset) + max(1, min(limit, PAGE_MAX))]
            ids = [v.id for v, _ in page]
            tags = self._tags_of(session, ids)
            avatars = self.store.avatar_versions(session, ids)
            customers = self._profiles(v for v, _ in page)
            items = [
                self._row(v, r, bots, accounts, no_bot, tags, avatars, states[v.id],
                          customers[v.id])
                for v, r in page
            ]  # fmt: skip
            # The states worked out above are used again: one answer per conversation.
            you_by_account = self._you_by_account(session, bots, no_bot, states)
        return {
            "items": items,
            "total": total,
            "who_counts": who_counts,
            "you_total": sum(you_by_account.values()),
            "you_by_account": you_by_account,
        }

    def _you_by_account(
        self,
        session: Any,
        bots: dict[str, BotView],
        no_bot: dict[str, bool],
        states: dict[int, tuple[str, str]] | None = None,
    ) -> dict[str, int]:
        """How many conversations wait for the owner, per account. Only the ones :func:`who_state`
        can answer "you" for are read: pending, with a draft, or with a customer waiting."""
        out: dict[str, int] = {}
        for row in session.scalars(
            select(ChatbotChat)
            .options(defer(ChatbotChat.note_enc), defer(ChatbotChat.last_preview_enc))
            .where(
                ChatbotChat.hidden.is_(False),
                ChatbotChat.blocked.is_(False),
                or_(
                    ChatbotChat.pending.is_(True),
                    ChatbotChat.waiting.is_(True),
                    ChatbotChat.draft_enc != "",
                ),
            )
        ):
            view = _chat_view(row)
            state = (states or {}).get(view.id) or self._state(session, view, bots, no_bot)
            if state[0] == "you":
                out[view.account_id] = out.get(view.account_id, 0) + 1
        return out

    def needs_you(self) -> int:
        """How many conversations wait for the owner (the badge on the tab)."""
        bots, _, no_bot = self._context()
        with self._db.session() as session:
            return sum(self._you_by_account(session, bots, no_bot).values())

    # ------------------------------------------------------------------ one conversation
    def detail(self, chat_row_id: int) -> dict[str, Any]:
        bots, accounts, no_bot = self._context()
        with self._db.session() as session:
            raw = self._chat_row(session, chat_row_id)
            view = _chat_view(raw)
            tags = self._tags_of(session, [view.id])
            avatars = self.store.avatar_versions(session, [view.id])
            state = self._state(session, view, bots, no_bot)
            profile = self._profile(view)
            out = self._row(view, raw, bots, accounts, no_bot, tags, avatars, state, profile)
            note = self.store._dec(raw.note_enc)
            pins = session.scalars(
                select(ChatbotMessage)
                .where(
                    ChatbotMessage.account_id == view.account_id,
                    ChatbotMessage.chat_id == view.chat_id,
                    ChatbotMessage.pinned.is_(True),
                )
                .order_by(ChatbotMessage.id.desc())
                .limit(PINS_MAX)
            ).all()
            pinned = [
                {
                    "id": m.id,
                    "text": self.store._dec(m.text_enc)[:300],
                    "at": m.at,
                    "direction": m.direction,
                    "sender_name": m.sender_name,
                }
                for m in pins
            ]
        bot = bots.get(view.bot_id)
        out.update(
            note=note,
            draft=self.store.draft(view.id),
            profile=profile,
            pins=pinned,
            ai_allowed=bot is not None and chat_allowed(bot, view.chat_type, view.chat_id),
            pending=view.pending,
        )
        return out

    def messages(
        self, chat_row_id: int, *, before: int = 0, limit: int = 50, only: int = 0
    ) -> list[dict[str, Any]]:
        """Messages oldest first; ``before``: only those older than this message row id (by the
        time they were written: a message that came late has a newer id than its place);
        ``only``: that one message."""
        channel = self.store.account(self.chat_account(chat_row_id)).channel
        with self._db.session() as session:
            chat = self._chat_row(session, chat_row_id)
            stmt = select(ChatbotMessage).where(
                ChatbotMessage.account_id == chat.account_id,
                ChatbotMessage.chat_id == chat.chat_id,
            )
            if only:
                stmt = stmt.where(ChatbotMessage.id == only)
            elif before > 0:
                edge = session.get(ChatbotMessage, before)
                stmt = stmt.where(
                    ChatbotMessage.id < before
                    if edge is None or edge.chat_id != chat.chat_id
                    else tuple_(ChatbotMessage.at, ChatbotMessage.id) < (edge.at, edge.id)
                )
            rows = session.scalars(
                stmt.order_by(ChatbotMessage.at.desc(), ChatbotMessage.id.desc()).limit(
                    max(1, min(limit, MESSAGES_MAX))
                )
            ).all()
            # In a group each member has a picture of their own (v0.1.8); a private chat shows the
            # contact's picture from the conversation itself.
            member_pics: dict[str, int] = {}
            if chat.chat_type == "group":
                member_pics = self.store.member_avatar_versions(
                    session,
                    chat.account_id,
                    sorted({r.sender_id for r in rows if r.direction == "in" and r.sender_id}),
                )
            texts = {r.id: self.store._dec(r.text_enc) for r in rows}
            failed = {r.id for r in rows if r.direction == "out" and r.error not in ("", SENDING)}
            newest = self.store.answered_after(session, chat) if failed else None
            return [
                {
                    "id": r.id,
                    "direction": r.direction,
                    "sender_id": r.sender_id,
                    "sender_name": r.sender_name,
                    "sender_avatar": (
                        f"/api/chatbot-inbox/{chat_row_id}/member-avatar/"
                        f"{quote(r.sender_id, safe='')}?v={member_pics[r.sender_id]}"
                        if r.direction == "in" and r.sender_id in member_pics
                        else ""
                    ),
                    "text": texts[r.id],
                    "kind": r.kind,
                    **self._shown(r, texts[r.id], channel, chat_row_id),
                    "error": r.error,
                    "can_resend": r.id in failed and (newest is None or r.at >= newest),
                    "skip_reason": r.skip_reason,
                    "pinned": r.pinned,
                    "at": r.at,
                }
                for r in reversed(rows)
            ]

    def _shown(
        self, row: ChatbotMessage, text: str, channel: str, chat_row_id: int
    ) -> dict[str, Any]:
        """``media`` (the first file) and ``more`` (the others of an album) of a message. What
        Eve keeps comes first; an older picture on Zalo is still read from Zalo."""
        far = media_of(row.kind, text, row.msg_id, channel, chat_row_id, row.id)
        if (
            self.files is None
            or row.direction != "in"
            or not row.msg_id
            or row.kind not in SCREEN_SHAPES
            or row.chat_id.startswith(COMMENT_CHATS)
        ):
            return {"media": far, "more": []}
        record = self.files.load(row.account_id, row.chat_id, row.msg_id)
        ready = record is not None and any(f.state != "failed" for f in record.files)
        if far is not None and not ready:
            return {"media": far, "more": []}
        kept = kept_media(record, row.kind, text, chat_row_id, row.id) or []
        if record is None and utcnow() - row.at < timedelta(seconds=KEEP_SECONDS):
            # Never fetched (a blocked chat), or removed early to make room: not "24 hours".
            kept = [{**k, "state": "failed"} for k in kept]
        return {"media": kept[0] if kept else far, "more": kept[1:]}

    def message(self, chat_row_id: int, message_row_id: int) -> dict[str, Any]:
        for m in self.messages(chat_row_id, only=message_row_id, limit=1):
            return m
        raise NotFoundError("message not found")

    def media_source(self, chat_row_id: int, message_row_id: int) -> dict[str, Any]:
        """Where a message's picture or file can be fetched again: its channel account, the
        chat, the channel's id of the message and what the screen shows (``media_of``). The
        chat comes from the address and the message must belong to it."""
        with self._db.session() as session:
            chat = self._chat_row(session, chat_row_id)
            row = session.get(ChatbotMessage, message_row_id)
            if row is None or row.account_id != chat.account_id or row.chat_id != chat.chat_id:
                raise NotFoundError("message not found")
            account_id, chat_id = str(chat.account_id), str(chat.chat_id)
            kind, msg_id, text = str(row.kind), str(row.msg_id), self.store._dec(row.text_enc)
        account = self.store.account(account_id)
        media = media_of(kind, text, msg_id, account.channel, chat_row_id, message_row_id)
        kept = kind in SCREEN_SHAPES and self.files is not None
        if media is None and not kept:
            raise NotFoundError("this message has no picture or file to show")
        return {
            "account": account,
            "chat_id": chat_id,
            "msg_id": msg_id,
            "media": media,
            "kept": kept,
        }

    # ------------------------------------------------------------------ small changes
    def mark_read(self, chat_row_id: int, read: bool = True) -> None:
        with self._db.session() as session:
            row = self._chat_row(session, chat_row_id)
            row.unread = 0 if read else max(1, row.unread)

    def set_flags(
        self,
        chat_row_id: int,
        *,
        hidden: bool | None = None,
        pinned: bool | None = None,
        blocked: bool | None = None,
    ) -> None:
        with self._db.session() as session:
            row = self._chat_row(session, chat_row_id)
            if hidden is not None:
                row.hidden = hidden
            if pinned is not None:
                row.pinned = pinned
            if blocked is not None:
                row.blocked = blocked
                row.hidden = blocked
                if blocked:
                    row.waiting = False
                    row.draft_enc = ""

    def delete(self, chat_row_id: int, *, actor: str) -> None:
        """Delete one conversation and its messages from Eve (not from the channel)."""
        with self._db.session() as session:
            row = self._chat_row(session, chat_row_id)
            account_id, chat_id = row.account_id, row.chat_id
            session.execute(
                delete(ChatbotMessage).where(
                    ChatbotMessage.account_id == account_id, ChatbotMessage.chat_id == chat_id
                )
            )
            _delete_chat_rows(session, [chat_row_id])
        self.store._audit.record(
            "chatbot.conversation.delete", "success", actor=actor, target=str(chat_row_id)
        )
        for listener in list(self.deleted):
            listener(account_id, chat_id)

    def set_note(self, chat_row_id: int, note: str) -> None:
        text = note.strip()[:NOTE_MAX]
        with self._db.session() as session:
            row = self._chat_row(session, chat_row_id)
            row.note_enc = self.store._enc(text)

    def set_contact(
        self,
        chat_row_id: int,
        *,
        phone: str | None = None,
        email: str | None = None,
        xung_ho: str | None = None,
        notes: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        """The owner edits the customer's name, phone, email, form of address or profile text
        ("" clears it; a wrong phone or email is refused). A form of address the owner sets is
        never overwritten by the model; clearing it hands the choice back to the model. A name
        the owner sets wins over the channel's; clearing it brings the channel's name back
        (v0.1.16). It is kept here as "local"; for a personal Zalo chat the caller then sets
        the friend's alias and the sync state (ChatbotService.save_contact_name)."""
        chat = self.store.chat_by_row(chat_row_id)
        if chat.chat_type != "private":
            raise InvalidChatbotError("contacts belong to private chats")
        changes: dict[str, Any] = {}
        if name is not None:
            clean = clean_name(name)
            if len(clean) > NAME_MAX:
                raise InvalidChatbotError(f"a name has at most {NAME_MAX} characters")
            changes.update(
                name_owner=clean,
                name_owner_at=int(time.time() * 1000),
                name_sync="local",
                name_sync_reason="",
                name_sync_tries=0,
                name_sync_failed_at=0,  # a new name starts a new count (QA S2)
                name_sync_revived=0,
            )
        if phone is not None:
            value = find_phone(phone) if phone.strip() else ""
            if phone.strip() and not value:
                raise InvalidChatbotError("not a phone number")
            changes["phone"] = value
        if email is not None:
            value = find_email(email) if email.strip() else ""
            if email.strip() and not value:
                raise InvalidChatbotError("not an email address")
            changes["email"] = value
        if xung_ho is not None:
            changes["xung_ho"] = xung_ho
            changes["xung_ho_from"] = "owner" if xung_ho.strip() else ""
        if notes is not None:
            changes["notes"] = notes
        saved = self.store.save_profile(chat.bot_id, chat.account_id, chat.chat_id, changes)
        return profile_out(saved, chat.title)

    def name_state(self, chat_row_id: int) -> dict[str, Any]:
        """The name of a conversation and where it stands with Zalo (see eve.chatbots.names)."""
        chat = self.store.chat_by_row(chat_row_id)
        if chat.chat_type != "private":
            return name_view({}, chat.title or chat.chat_id)
        return name_view(self.store.profile(chat.account_id, chat.chat_id), chat.title)

    def set_customer_rules(self, chat_row_id: int, rules: list[str]) -> list[str]:
        """ "Bài học chỉ cho khách này": kept in the customer's profile, read by the bot."""
        chat = self.store.chat_by_row(chat_row_id)
        if chat.chat_type != "private":
            raise InvalidChatbotError("rules for one customer belong to private chats")
        saved = self.store.save_profile(
            chat.bot_id, chat.account_id, chat.chat_id, {"rules": rules}
        )
        return list(saved.get("rules") or [])

    def pin_message(self, chat_row_id: int, message_row_id: int, on: bool) -> None:
        with self._db.session() as session:
            chat = self._chat_row(session, chat_row_id)
            row = session.get(ChatbotMessage, message_row_id)
            if row is None or row.account_id != chat.account_id or row.chat_id != chat.chat_id:
                raise NotFoundError("message not found")
            if on and not row.pinned:
                count = session.scalar(
                    select(func.count())
                    .select_from(ChatbotMessage)
                    .where(
                        ChatbotMessage.account_id == chat.account_id,
                        ChatbotMessage.chat_id == chat.chat_id,
                        ChatbotMessage.pinned.is_(True),
                    )
                )
                if (count or 0) >= PINS_MAX:
                    raise ConflictError("at most 20 pinned messages per conversation")
            row.pinned = on

    # ------------------------------------------------------------------ tags
    def tags(self) -> list[dict[str, Any]]:
        with self._db.session() as session:
            counts = dict(
                session.execute(
                    select(ChatbotChatTag.tag_id, func.count()).group_by(ChatbotChatTag.tag_id)
                ).all()
            )
            return [
                {"id": t.id, "name": t.name, "color": t.color, "count": int(counts.get(t.id, 0))}
                for t in session.scalars(
                    select(ChatbotTag).order_by(ChatbotTag.position, ChatbotTag.id)
                ).all()
            ]

    @staticmethod
    def _tag_values(name: str | None, color: str | None) -> tuple[str | None, str | None]:
        clean = re.sub(r"\s+", " ", name).strip()[:TAG_NAME_MAX] if name is not None else None
        if clean is not None and not clean:
            raise InvalidChatbotError("the tag needs a name")
        hue = color if color in TAG_COLORS else ("gray" if color is not None else None)
        return clean, hue

    def create_tag(self, name: str, color: str = "gray") -> dict[str, Any]:
        clean, hue = self._tag_values(name, color)
        with self._db.session() as session:
            existing = session.scalars(select(ChatbotTag)).all()
            if len(existing) >= MAX_TAGS:
                raise InvalidChatbotError("at most 50 tags")
            if any(t.name.casefold() == (clean or "").casefold() for t in existing):
                raise ConflictError("a tag with this name already exists")
            row = ChatbotTag(name=clean, color=hue or "gray", position=len(existing))
            session.add(row)
            session.flush()
            return {"id": row.id, "name": row.name, "color": row.color, "count": 0}

    def update_tag(self, tag_id: int, *, name: str | None, color: str | None) -> None:
        clean, hue = self._tag_values(name, color)
        with self._db.session() as session:
            row = session.get(ChatbotTag, tag_id)
            if row is None:
                raise NotFoundError("tag not found")
            if clean is not None:
                clash = session.scalars(
                    select(ChatbotTag.id).where(
                        func.lower(ChatbotTag.name) == clean.lower(), ChatbotTag.id != tag_id
                    )
                ).first()
                if clash is not None:
                    raise ConflictError("a tag with this name already exists")
                row.name = clean
            if hue is not None:
                row.color = hue

    def delete_tag(self, tag_id: int) -> None:
        with self._db.session() as session:
            row = session.get(ChatbotTag, tag_id)
            if row is None:
                raise NotFoundError("tag not found")
            session.execute(delete(ChatbotChatTag).where(ChatbotChatTag.tag_id == tag_id))
            session.delete(row)

    def set_tag(self, chat_row_id: int, tag_id: int, on: bool) -> None:
        with self._db.session() as session:
            self._chat_row(session, chat_row_id)
            if session.get(ChatbotTag, tag_id) is None:
                raise NotFoundError("tag not found")
            row = session.get(ChatbotChatTag, (chat_row_id, tag_id))
            if on and row is None:
                session.add(ChatbotChatTag(chat_row_id=chat_row_id, tag_id=tag_id))
            elif not on and row is not None:
                session.delete(row)

    # ------------------------------------------------------------------ Zalo labels (v0.1.13)
    def apply_zalo_labels(self, account_id: str, labels: list[dict[str, Any]]) -> dict[str, int]:
        """Pull: the labels of one Zalo account become tags, and the chats they hold get the tag.

        A label with no tag of the same name makes a tag (colour from Zalo). For a tag that has
        a label of the same name, Zalo is the truth for its colour and for this account's chats:
        chats the label holds get the tag, chats it no longer holds lose it. Tags with no label
        are left alone."""
        counts = {"created": 0, "assigned": 0, "removed": 0, "recoloured": 0}
        with self._db.session() as session:
            tags = list(
                session.scalars(select(ChatbotTag).order_by(ChatbotTag.position, ChatbotTag.id))
            )
            by_name = {t.name.casefold(): t for t in tags}
            rows = session.execute(
                select(ChatbotChat.id, ChatbotChat.chat_id).where(
                    ChatbotChat.account_id == account_id
                )
            ).all()
            chats_of: dict[str, list[int]] = {}
            for row_id, chat_id in rows:
                chats_of.setdefault(chat_id, []).append(row_id)
            mine = {row_id for row_id, _ in rows}
            for label in labels:
                name = re.sub(r"\s+", " ", str(label.get("name") or "")).strip()[:TAG_NAME_MAX]
                if not name:
                    continue
                tag = by_name.get(name.casefold())
                if tag is None:
                    if len(tags) >= MAX_TAGS:
                        continue
                    tag = ChatbotTag(
                        name=name,
                        color=hue_of_zalo(str(label.get("color") or "")),
                        position=len(tags),
                    )
                    session.add(tag)
                    session.flush()
                    tags.append(tag)
                    by_name[name.casefold()] = tag
                    counts["created"] += 1
                else:
                    # Zalo draws the label, so its colour wins (v0.1.14): the tag follows it.
                    hue = hue_of_zalo(str(label.get("color") or ""))
                    if label.get("color") and tag.color != hue:
                        tag.color = hue
                        counts["recoloured"] += 1
                want: set[int] = set()
                for thread in label.get("threads") or []:
                    want.update(chats_of.get(str(thread.get("thread_id")), []))
                have = set(
                    session.scalars(
                        select(ChatbotChatTag.chat_row_id).where(
                            ChatbotChatTag.tag_id == tag.id, ChatbotChatTag.chat_row_id.in_(mine)
                        )
                    )
                )
                for row_id in want - have:
                    session.add(ChatbotChatTag(chat_row_id=row_id, tag_id=tag.id))
                    counts["assigned"] += 1
                for row_id in have - want:
                    session.execute(
                        delete(ChatbotChatTag).where(
                            ChatbotChatTag.chat_row_id == row_id, ChatbotChatTag.tag_id == tag.id
                        )
                    )
                    counts["removed"] += 1
        return counts

    def zalo_push_plan(self, account_id: str, zalo_names: set[str]) -> list[dict[str, Any]]:
        """Push: what this Zalo account lacks of the Eve tags (labels by name, then the chats)."""
        ops: list[dict[str, Any]] = []
        with self._db.session() as session:
            have = {n.casefold() for n in zalo_names}
            chats = {
                row_id: (chat_id, chat_type)
                for row_id, chat_id, chat_type in session.execute(
                    select(ChatbotChat.id, ChatbotChat.chat_id, ChatbotChat.chat_type).where(
                        ChatbotChat.account_id == account_id
                    )
                )
            }
            for tag in session.scalars(
                select(ChatbotTag).order_by(ChatbotTag.position, ChatbotTag.id)
            ):
                if tag.name.casefold() in have:
                    continue
                ops.append({"op": "create", "label": tag.name, "color": zalo_hex(tag.color)})
                for row_id in session.scalars(
                    select(ChatbotChatTag.chat_row_id).where(ChatbotChatTag.tag_id == tag.id)
                ):
                    if row_id in chats:
                        chat_id, chat_type = chats[row_id]
                        ops.append(
                            {
                                "op": "assign",
                                "label": tag.name,
                                "thread_id": chat_id,
                                "thread_type": "group" if chat_type == "group" else "user",
                                "on": True,
                            }
                        )
        return ops

    def tag_chat_info(self, chat_row_id: int, tag_id: int) -> tuple[str, str, str, str] | None:
        """(account_id, chat_id, chat_type, tag name) for a push of one assignment."""
        with self._db.session() as session:
            chat = session.get(ChatbotChat, chat_row_id)
            tag = session.get(ChatbotTag, tag_id)
            if chat is None or tag is None:
                return None
            return chat.account_id, chat.chat_id, chat.chat_type, tag.name

    def tag_info(self, tag_id: int) -> tuple[str, str] | None:
        with self._db.session() as session:
            tag = session.get(ChatbotTag, tag_id)
            return (tag.name, tag.color) if tag is not None else None

    # ------------------------------------------------------------------ Bàn với Trợ lý
    def agent_notes(self, chat_row_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._db.session() as session:
            self._chat_row(session, chat_row_id)
            rows = session.scalars(
                select(ChatbotAgentNote)
                .where(ChatbotAgentNote.chat_row_id == chat_row_id)
                .order_by(ChatbotAgentNote.id.desc())
                .limit(max(1, min(limit, AGENT_NOTES_KEEP)))
            ).all()
            return [
                {"id": r.id, "role": r.role, "text": self.store._dec(r.text_enc), "at": r.at}
                for r in reversed(rows)
            ]

    def add_agent_note(self, chat_row_id: int, role: str, text: str) -> int:
        with self._db.session() as session:
            self._chat_row(session, chat_row_id)
            row = ChatbotAgentNote(
                chat_row_id=chat_row_id,
                role="agent" if role == "agent" else "owner",
                text_enc=self.store._enc(text[:AGENT_NOTE_MAX]),
            )
            session.add(row)
            session.flush()
            ids = session.scalars(
                select(ChatbotAgentNote.id)
                .where(ChatbotAgentNote.chat_row_id == chat_row_id)
                .order_by(ChatbotAgentNote.id.desc())
                .offset(AGENT_NOTES_KEEP)
            ).all()
            if ids:
                session.execute(delete(ChatbotAgentNote).where(ChatbotAgentNote.id.in_(ids)))
            return row.id

    def clear_agent_notes(self, chat_row_id: int) -> None:
        with self._db.session() as session:
            session.execute(
                delete(ChatbotAgentNote).where(ChatbotAgentNote.chat_row_id == chat_row_id)
            )

    # ------------------------------------------------------------------ Kênh tab
    def set_no_bot(self, account_id: str, on: bool) -> None:
        with self._db.session() as session:
            row = session.get(ChatbotAccount, account_id)
            if row is None:
                raise NotFoundError("channel account not found")
            row.no_bot = on

    def channels(self) -> list[dict[str, Any]]:
        """Each account with its bot, "Không cần bot" and how many chats / "Cần bạn"."""
        bots, accounts, no_bot = self._context()
        with self._db.session() as session:
            waiting = self._you_by_account(session, bots, no_bot)
            counts = dict(
                session.execute(
                    select(ChatbotChat.account_id, func.count()).group_by(ChatbotChat.account_id)
                ).all()
            )
        out = []
        for account in accounts.values():
            bot = bots.get(account.bot_id or "")
            out.append(
                {
                    "id": account.id,
                    "channel": account.channel,
                    "channel_name": CHANNEL_NAMES.get(account.channel, account.channel),
                    "label": account.label,
                    "bot_id": account.bot_id or "",
                    "bot_name": bot.name if bot else "",
                    "bot_enabled": bool(bot and bot.enabled),
                    "no_bot": no_bot.get(account.id, False),
                    "chats": int(counts.get(account.id, 0)),
                    "needs_you": waiting.get(account.id, 0),
                    "last_error": account.last_error,
                }
            )
        return out

    # ------------------------------------------------------------------ Thống kê tab
    def _period(self, since: datetime, until: datetime, account_id: str) -> dict[str, Any]:
        with self._db.session() as session:
            stmt = (
                select(
                    ChatbotMessage.account_id,
                    ChatbotMessage.chat_id,
                    ChatbotMessage.bot_id,
                    ChatbotMessage.direction,
                    ChatbotMessage.at,
                )
                .where(
                    ChatbotMessage.at >= since,
                    ChatbotMessage.at < until,
                    ChatbotMessage.error == "",
                )
                .order_by(ChatbotMessage.account_id, ChatbotMessage.chat_id, ChatbotMessage.at)
                .limit(STATS_ROWS_MAX)
            )
            if account_id:
                stmt = stmt.where(ChatbotMessage.account_id == account_id)
            rows = session.execute(stmt).all()
            channel_of = dict(
                session.execute(select(ChatbotAccount.id, ChatbotAccount.channel)).all()
            )
        out: dict[str, Any] = {
            "customer": 0,
            "ai": 0,
            "owner": 0,
            "chats": 0,
            "wait_avg_s": None,
            "by_bot": {},
            "by_channel": {},
        }
        waits: list[float] = []
        chats: set[tuple[str, str]] = set()
        open_since: dict[tuple[str, str], datetime] = {}
        for acc, chat_id, bot_id, direction, at in rows:
            key = (acc, chat_id)
            chats.add(key)
            channel = channel_of.get(acc, "")
            by_channel = out["by_channel"].setdefault(channel, {"customer": 0, "ai": 0, "owner": 0})
            if direction == "in":
                out["customer"] += 1
                by_channel["customer"] += 1
                open_since.setdefault(key, at)
                continue
            role = "ai" if direction == "out" else "owner"
            out[role] += 1
            by_channel[role] += 1
            if bot_id:
                by_bot = out["by_bot"].setdefault(bot_id, {"ai": 0, "owner": 0})
                by_bot[role] += 1
            started = open_since.pop(key, None)
            if started is not None:
                waits.append((at - started).total_seconds())
        out["chats"] = len(chats)
        if waits:
            out["wait_avg_s"] = round(sum(waits) / len(waits))
        out["truncated"] = len(rows) >= STATS_ROWS_MAX
        return out

    def insights(self, *, days: int = 7, account_id: str = "") -> dict[str, Any]:
        """This period against the one of the same length right before it (Thống kê tab)."""
        days = days if days in (1, 7, 30) else 7
        until = utcnow()
        since = until - timedelta(days=days)
        bots, _, _ = self._context()
        now = self._period(since, until, account_id)
        before = self._period(since - timedelta(days=days), since, account_id)
        listing = self.conversations(limit=1, account_ids=[account_id] if account_id else ())
        names = {
            bid: bots[bid].name for bid in set(now["by_bot"]) | set(before["by_bot"]) if bid in bots
        }
        return {
            "days": days,
            "since": since,
            "until": until,
            "now": now,
            "before": before,
            "needs_you": listing["who_counts"]["you"],
            "bot_names": names,
        }

    # ------------------------------------------------------------------ export
    def export_rows(self, chat_row_id: int) -> dict[str, Any]:
        """A conversation as JSON-ready data (owner's download)."""
        detail = self.detail(chat_row_id)
        messages = self.messages(chat_row_id, limit=MESSAGES_MAX)
        detail["messages"] = messages
        if self.notes is not None:
            # What the bot read in the pictures, videos and voice messages is their data too.
            with self._db.session() as session:
                chat = self._chat_row(session, chat_row_id)
                account_id, chat_id = chat.account_id, chat.chat_id
                ids = {
                    r.id: r.msg_id
                    for r in session.scalars(
                        select(ChatbotMessage).where(
                            ChatbotMessage.id.in_([m["id"] for m in messages]),
                            ChatbotMessage.kind.in_(sorted(SCREEN_SHAPES)),
                        )
                    )
                }
            seen = self.notes.read(account_id, chat_id, ids.values())
            for m in messages:
                if ids.get(m["id"], "") in seen:
                    m["media_text"] = seen[ids[m["id"]]]
        out: dict[str, Any] = json.loads(json.dumps(detail, default=str))
        return out


__all__ = ["WHO", "Inbox", "who_state"]
