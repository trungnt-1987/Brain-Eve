# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Hộp thư of the Chatbot page (v0.0.3 Đợt 3, 3B): every conversation of the channel
accounts, who is handling each one, tags, notes, pins, the Kênh tab and the Thống kê tab.

Rules taken from ma_nguon-mau (``conversations.py``, ``inbox_state.py``), rewritten:

* one state per conversation, worked out here and never in the browser, so two places on the
  screen cannot disagree: ``you`` "Cần bạn" (a customer waits with nobody on it, the bot asks
  to be allowed, or a draft waits), ``ai`` "A.I. đang xử lý", ``owner`` "Bạn đang xử lý",
  ``log`` "Chỉ ghi lại";
* a hidden conversation stays out of the list unless asked for, but a search finds it;
* "Cần bạn" per account and in all count the whole Hộp thư, whatever the filters.

Message text, previews, notes and drafts are encrypted with the Brain's key (Q5).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from sqlalchemy import delete, func, or_, select

from eve.chatbots.models import (
    ChatbotAccount,
    ChatbotAgentNote,
    ChatbotChat,
    ChatbotChatTag,
    ChatbotMessage,
    ChatbotTag,
)
from eve.chatbots.store import (
    CHANNEL_NAMES,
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
TAG_NAME_MAX = 40
NOTE_MAX = 4000
PAGE_MAX = 200
MESSAGES_MAX = 200
PINS_MAX = 20
AGENT_NOTE_MAX = 4000
AGENT_NOTES_KEEP = 200
#: Rows the Thống kê tab reads for one period (a busy month stays bounded).
STATS_ROWS_MAX = 50_000


def who_state(
    chat: ChatView, bot: BotView | None, running: bool, *, no_bot_wanted: bool = False
) -> tuple[str, str]:
    """``(who, who_code)`` of one conversation (ma_nguon-mau ``inbox_state.state``)."""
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
    if chat.mode == "draft":
        return "ai", "draft_mode"
    if not running:
        return ("you", "bot_off_waiting") if chat.waiting else ("log", "bot_off")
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


class Inbox:
    """Reads and small changes of the Hộp thư of one Brain."""

    def __init__(self, store: ChatbotStore, paused: Callable[[], bool] | None = None) -> None:
        self.store = store
        self._db = store._db
        self.paused: Callable[[], bool] = paused or (lambda: False)
        #: Called with (account_id, chat_id) after a conversation is deleted (the judge forgets).
        self.deleted: list[Callable[[str, str], None]] = []

    # ------------------------------------------------------------------ helpers
    def _context(self) -> tuple[dict[str, BotView], dict[str, AccountView], dict[str, bool]]:
        bots = {b.id: b for b in self.store.bots()}
        accounts = {a.id: a for a in self.store.accounts()}
        with self._db.session() as session:
            no_bot = {r.id: r.no_bot for r in session.scalars(select(ChatbotAccount)).all()}
        return bots, accounts, no_bot

    def _state(
        self,
        chat: ChatView,
        bots: dict[str, BotView],
        no_bot: dict[str, bool],
    ) -> tuple[str, str]:
        bot = bots.get(chat.bot_id) if chat.bot_id else None
        running = bot is not None and bot.enabled and not self.paused()
        return who_state(chat, bot, running, no_bot_wanted=no_bot.get(chat.account_id, False))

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
        if chat.chat_type != "private":
            return {}
        data = self.store.profile(chat.account_id, chat.chat_id)
        data.pop("_avatar_checked", None)
        return data

    def _row(
        self,
        chat: ChatView,
        raw: ChatbotChat,
        bots: dict[str, BotView],
        accounts: dict[str, AccountView],
        no_bot: dict[str, bool],
        tags: dict[int, list[dict[str, Any]]],
        avatars: dict[int, int],
    ) -> dict[str, Any]:
        who, code = self._state(chat, bots, no_bot)
        bot = bots.get(chat.bot_id)
        account = accounts.get(chat.account_id)
        profile = self._profile(chat)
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
            stmt = select(ChatbotChat)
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
                for view, raw in views:
                    profile = self._profile(view)
                    # Like ma_nguon-mau: name, title, chat id and the last message (decrypted
                    # here in memory; nothing is stored in clear for searching).
                    hay = " ".join(
                        [view.title, view.chat_id, str(profile.get("name") or ""),
                         str(profile.get("phone") or ""), str(profile.get("email") or ""),
                         self.store._dec(raw.last_preview_enc)]
                    ).casefold()  # fmt: skip
                    if query and query not in hay:
                        continue
                    if has_phone and not profile.get("phone"):
                        continue
                    kept.append((view, raw))
                views = kept
            states = {v.id: self._state(v, bots, no_bot) for v, _ in views}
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
            items = [self._row(v, r, bots, accounts, no_bot, tags, avatars) for v, r in page]
            you_by_account: dict[str, int] = {}
            you_total = 0
            for row in session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.hidden.is_(False), ChatbotChat.blocked.is_(False)
                )
            ).all():
                view = _chat_view(row)
                if self._state(view, bots, no_bot)[0] == "you":
                    you_total += 1
                    you_by_account[view.account_id] = you_by_account.get(view.account_id, 0) + 1
        return {
            "items": items,
            "total": total,
            "who_counts": who_counts,
            "you_total": you_total,
            "you_by_account": you_by_account,
        }

    def needs_you(self) -> int:
        """How many conversations wait for the owner (the badge on the tab)."""
        return int(self.conversations(limit=1)["you_total"])

    # ------------------------------------------------------------------ one conversation
    def detail(self, chat_row_id: int) -> dict[str, Any]:
        bots, accounts, no_bot = self._context()
        with self._db.session() as session:
            raw = self._chat_row(session, chat_row_id)
            view = _chat_view(raw)
            tags = self._tags_of(session, [view.id])
            avatars = self.store.avatar_versions(session, [view.id])
            out = self._row(view, raw, bots, accounts, no_bot, tags, avatars)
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
            profile=self._profile(view),
            pins=pinned,
            ai_allowed=bot is not None and chat_allowed(bot, view.chat_type, view.chat_id),
            pending=view.pending,
        )
        return out

    def messages(
        self, chat_row_id: int, *, before: int = 0, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Messages oldest first; ``before``: only those older than this message row id."""
        with self._db.session() as session:
            chat = self._chat_row(session, chat_row_id)
            stmt = select(ChatbotMessage).where(
                ChatbotMessage.account_id == chat.account_id,
                ChatbotMessage.chat_id == chat.chat_id,
            )
            if before > 0:
                stmt = stmt.where(ChatbotMessage.id < before)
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
                    "text": self.store._dec(r.text_enc),
                    "kind": r.kind,
                    "error": r.error,
                    "skip_reason": r.skip_reason,
                    "pinned": r.pinned,
                    "at": r.at,
                }
                for r in reversed(rows)
            ]

    def message(self, chat_row_id: int, message_row_id: int) -> dict[str, Any]:
        for m in self.messages(chat_row_id, before=message_row_id + 1, limit=1):
            if m["id"] == message_row_id:
                return m
        raise NotFoundError("message not found")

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
    ) -> dict[str, Any]:
        """The owner edits the customer's phone, email, form of address or profile text ("" clears
        it; a wrong phone or email is refused). A form of address the owner sets is never
        overwritten by the model; clearing it hands the choice back to the model."""
        chat = self.store.chat_by_row(chat_row_id)
        if chat.chat_type != "private":
            raise InvalidChatbotError("contacts belong to private chats")
        changes: dict[str, Any] = {}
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
        return self.store.save_profile(chat.bot_id, chat.account_id, chat.chat_id, changes)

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

    # ------------------------------------------------------------------ Bàn với Cộng sự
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
        listing = self.conversations(limit=1)
        with self._db.session() as session:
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
                    "needs_you": int(listing["you_by_account"].get(account.id, 0)),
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
        detail["messages"] = self.messages(chat_row_id, limit=MESSAGES_MAX)
        out: dict[str, Any] = json.loads(json.dumps(detail, default=str))
        return out


__all__ = ["WHO", "Inbox", "who_state"]
