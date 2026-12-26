# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The bots of one Brain, their channel accounts, chats, customers and log (v0.0.3 Đợt 3, 3A).

Rules taken from ma_nguon-mau (``chatbot_store.py``), rewritten:

* a new bot is OFF; switching it on is a separate click;
* "Được ghi" and "Toàn quyền", and the audience "every chat", need the owner's tick on the
  risks; the server refuses without it (not only the form);
* a bad stored value reads as the NARROWEST choice (silence), never the widest;
* an account serves one bot; a bot may serve several accounts;
* the bot points to its Trợ lý; the Trợ lý cannot be deleted while a bot uses it.

Eve's own additions (keep/remove table 3A): the folder ``chatbot/<slug>/`` made with the bot
and added to the Trợ lý's documents (Q1), message text and customer data encrypted (Q5).
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import re
import secrets
import unicodedata
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from eve.agents.store import AgentStore
from eve.brain.store import BrainStore
from eve.chatbots.models import (
    Chatbot,
    ChatbotAccount,
    ChatbotAgentNote,
    ChatbotAvatar,
    ChatbotChat,
    ChatbotChatTag,
    ChatbotCustomer,
    ChatbotEvent,
    ChatbotMemberAvatar,
    ChatbotMessage,
)
from eve.chatbots.names import (
    FAILED_RETRY_MS,
    FAILED_REVIVALS,
    MAX_TRIES,
    SYNC_STATES,
    clean_name,
    effective_name,
    profile_out,
    stamp_ms,
    zalo_alias_change,
)
from eve.chatbots.names import NAME_MAX as CUSTOMER_NAME_MAX
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.security.audit import AuditLog
from eve.security.vault import Vault, VaultError

_log = logging.getLogger(__name__)


def _count(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


LEVELS: tuple[str, ...] = ("suggest", "read_docs", "auto", "full")
LEVEL_NAMES = {
    "suggest": "Chỉ đọc",
    "read_docs": "Đọc tài liệu",
    "auto": "Được ghi",
    "full": "Toàn quyền",
}
#: Levels the owner must confirm after reading the risks.
RAISED_LEVELS = ("auto", "full")
AUDIENCES: tuple[str, ...] = ("all", "nhom", "chon")
AUDIENCE_DEFAULT = "nhom"
REPLY_WHEN: tuple[str, ...] = ("mention", "always", "auto")
CHANNELS: tuple[str, ...] = ("telegram", "zalo_personal", "messenger", "threads")
CHANNEL_NAMES = {
    "telegram": "Telegram",
    "zalo_personal": "Zalo cá nhân",
    "messenger": "Messenger",
    "threads": "Threads",
}
#: How the chat ids of public comments begin (Page and Threads, Instagram).
COMMENT_CHATS = ("cmt:", "igc:")
NAME_MAX = 60
MAX_IDS = 500
#: Accounts one bot may serve, per channel (ma_nguon-mau: 20 per channel).
MAX_ACCOUNTS_PER_CHANNEL = 20
#: Events kept per bot.
KEEP_EVENTS = 2000
#: How often a customer's profile is read again when it changed under a save (QA S6).
_PROFILE_TRIES = 5
#: Telegram group ids are negative numbers, users positive; Zalo ids are digits. Instagram people,
#: comment threads and the writers on Threads carry a prefix (v0.1.3).
_CHAT_ID = re.compile(
    r"^(-?\d{1,20}|[0-9a-fA-F]{8,40}|(?:ig|igc|cmt):[0-9A-Za-z_]{1,100}|th:[0-9A-Za-z_.]{1,64})$"
)
_ICON = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_AGENT_SLUG = re.compile(r"^[^/\\\x00-\x1f\x7f.][^/\\\x00-\x1f\x7f]{0,63}$")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
#: Who answers a conversation (3B): the bot, the bot writes and the owner approves, the owner.
MODES = ("ai", "draft", "human")
PREVIEW_MAX = 160
#: What stands in the ``error`` of a message on its way out: it waits its turn at the channel, or
#: Eve cannot say whether it arrived (RQA4-03). Any other text there is why it did not go out.
SENDING = "sending"
UNKNOWN = "it is not known whether the message went out"
#: How long after a send its echo from the platform still settles it.
ECHO_LATE = timedelta(hours=24)
#: "Bài học chỉ cho khách này" kept in the customer's profile (3B Bàn với Trợ lý).
MAX_CUSTOMER_RULES = 10
DOCS_ROOT = "chatbot"
README = "README.md"
README_BODY = (
    "# Tài liệu của bot {name}\n\n"
    "Bot chỉ đọc các tài liệu trong thư mục này và các tài liệu gắn ở mục Tài liệu của "
    "Trợ lý {agent}. Mọi người nhắn cho bot đều có thể nhận được nội dung ở đây, nên chỉ "
    "để những gì được phép nói ra ngoài.\n\n"
    "Hồ sơ riêng của từng nhóm hoặc từng người đặt trong `rieng-theo-nhom/<id cuộc chat>/`.\n"
)


class InvalidChatbotError(EveError):
    """A bot or account cannot be saved as given."""

    code = "invalid_chatbot"
    status_code = 422


class RiskNotConfirmedError(EveError):
    """A raised level or "every chat" without the owner's tick on the risks."""

    code = "risk_not_confirmed"
    status_code = 422


def _json_list(text: str | None) -> list[str]:
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    return [str(x) for x in data if isinstance(x, str | int)] if isinstance(data, list) else []


MAX_ALIASES = 10
MAX_TRAINERS = 20


def clean_ids(values: Iterable[Any]) -> list[str]:
    """Chat ids as the channels write them; anything else is dropped."""
    out: list[str] = []
    for value in values or []:
        text = str(value).strip()
        if _CHAT_ID.fullmatch(text) and text not in out:
            out.append(text)
    if len(out) > MAX_IDS:
        raise InvalidChatbotError("too many chats")
    return out


def clean_labels(values: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for value in values or []:
        text = re.sub(r"\s+", " ", str(value)).strip()[:40]
        if text and text.casefold() not in {x.casefold() for x in out}:
            out.append(text)
    return out[:20]


def parse_hours(value: Any) -> dict[str, Any]:
    """Giờ trực: ``{}`` (all day) or ``{"from": "HH:MM", "to": "HH:MM", "days": [0..6]}``."""
    if not value:
        return {}
    if not isinstance(value, dict):
        raise InvalidChatbotError("invalid hours")
    start, end = str(value.get("from", "")), str(value.get("to", ""))
    if not (_HHMM.fullmatch(start) and _HHMM.fullmatch(end)) or start == end:
        raise InvalidChatbotError("hours need from and to as HH:MM")
    days = value.get("days")
    clean_days = (
        sorted({int(d) for d in days if isinstance(d, int) and 0 <= d <= 6})
        if isinstance(days, list)
        else []
    )
    return {"from": start, "to": end, "days": clean_days or list(range(7))}


def in_hours(hours: dict[str, Any], now_local: datetime) -> bool:
    """Whether ``now_local`` is inside the hours (an overnight range is allowed)."""
    if not hours:
        return True
    try:
        start = hours["from"]
        end = hours["to"]
        days = hours.get("days") or list(range(7))
    except (KeyError, TypeError):
        return True  # a broken value reads as all day, as in ma_nguon-mau
    clock = now_local.strftime("%H:%M")
    if start < end:
        return now_local.weekday() in days and start <= clock < end
    # Overnight (22:00-06:00): the part after midnight belongs to the day before.
    if clock >= start:
        return now_local.weekday() in days
    return clock < end and (now_local.weekday() - 1) % 7 in days


def slugify(name: str) -> str:
    text = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return (text or "bot")[:48]


@dataclass(frozen=True)
class AccountView:
    id: str
    channel: str
    label: str
    external_id: str
    external_uid: str
    bot_id: str | None
    last_error: str
    last_ok_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class BotView:
    id: str
    slug: str
    name: str
    icon: str
    agent_slug: str
    enabled: bool
    audience: str
    reply_when: str
    level: str
    groups: list[str]
    people: list[str]
    blocked: list[str]
    skip_labels: list[str]
    hours: dict[str, Any]
    yield_minutes: int | None
    quiet_wait_s: int
    group_typing: bool
    avatar_hint: bool
    customer_profile: bool
    accounts: list[AccountView] = field(default_factory=list)
    accept_friends: bool = False
    judge_aliases: list[str] = field(default_factory=list)
    judge_trainers: list[str] = field(default_factory=list)
    use_guide: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def folder(self) -> str:
        return f"{DOCS_ROOT}/{self.slug}"

    @property
    def channels(self) -> list[str]:
        return sorted({a.channel for a in self.accounts})


@dataclass(frozen=True)
class ChatView:
    id: int
    bot_id: str
    account_id: str
    chat_id: str
    chat_type: str
    title: str
    pending: bool
    pending_count: int
    ignored: bool
    last_customer_at: datetime | None
    last_bot_at: datetime | None
    last_owner_at: datetime | None
    mode: str = "ai"
    profile_read_id: int = 0
    waiting: bool = False
    unread: int = 0
    pinned: bool = False
    hidden: bool = False
    blocked: bool = False
    last_at: datetime | None = None
    last_direction: str = ""
    message_count: int = 0
    has_draft: bool = False

    @property
    def taken_over(self) -> bool:
        """The owner answers here ("Tôi trả lời"): the bot stays silent."""
        return self.mode == "human"


@dataclass(frozen=True)
class MessageView:
    id: int
    direction: str
    sender_id: str
    sender_name: str
    text: str
    kind: str
    msg_id: str
    error: str
    at: datetime

    @property
    def lost(self) -> bool:
        """Did not go out, as far as Eve knows; one still waiting its turn is not lost."""
        return self.error not in ("", SENDING)


@dataclass(frozen=True)
class EventView:
    id: int
    bot_id: str
    kind: str
    account_id: str
    chat_id: str
    reason: str
    text: str
    resolved: bool
    at: datetime


def _account_view(row: ChatbotAccount) -> AccountView:
    return AccountView(
        id=row.id,
        channel=row.channel,
        label=row.label,
        external_id=row.external_id,
        external_uid=row.external_uid,
        bot_id=row.bot_id,
        last_error=row.last_error,
        last_ok_at=row.last_ok_at,
        created_at=row.created_at,
    )


def _chat_view(row: ChatbotChat) -> ChatView:
    return ChatView(
        id=row.id,
        bot_id=row.bot_id,
        account_id=row.account_id,
        chat_id=row.chat_id,
        chat_type=row.chat_type,
        title=row.title,
        pending=row.pending,
        pending_count=row.pending_count,
        ignored=row.ignored,
        last_customer_at=row.last_customer_at,
        last_bot_at=row.last_bot_at,
        last_owner_at=row.last_owner_at,
        mode=row.mode if row.mode in MODES else "human",
        profile_read_id=row.profile_read_id,
        waiting=row.waiting,
        unread=row.unread,
        pinned=row.pinned,
        hidden=row.hidden,
        blocked=row.blocked,
        last_at=row.last_at,
        last_direction=row.last_direction,
        message_count=row.message_count,
        has_draft=bool(row.draft_enc),
    )


_KIND_PREVIEW = {
    "image": "[Ảnh]",
    "file": "[Tệp]",
    "audio": "[Tin thoại]",
    "video": "[Video]",
    "sticker": "[Nhãn dán]",
    "link": "[Liên kết]",
    "location": "[Vị trí]",
    "contact": "[Danh thiếp]",
}


def map_link(lat: object, long: object) -> str:
    """A place a customer sent, in words: the bot and the owner both read messages as text."""
    if isinstance(lat, (int, float)) and isinstance(long, (int, float)):
        return f"https://www.google.com/maps?q={lat:.5f},{long:.5f}"
    return ""


def file_title(name: object) -> str:
    """The name of a file a customer sent, on one line."""
    text = name if isinstance(name, str) else ""
    return " ".join("".join(c for c in text if c.isprintable()).split())[:120]


def preview(text: str, kind: str = "text") -> str:
    """The list line of a message: its first words, or what kind of message it is."""
    line = re.sub(r"\s+", " ", text or "").strip()
    if not line or kind == "location":
        return _KIND_PREVIEW.get(kind, "[Tin nhắn]")
    return line if len(line) <= PREVIEW_MAX else line[: PREVIEW_MAX - 1] + "…"


_PHONE = re.compile(r"(?<![\d+])(?:\+?84|0)[ .-]?([35789](?:[ .-]?\d){8})(?!\d)")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,120}\.[A-Za-z]{2,24}")


def find_phone(text: str) -> str:
    """A Vietnamese mobile number in the text, as 0xxxxxxxxx ("" if none)."""
    match = _PHONE.search(text or "")
    return "0" + re.sub(r"\D", "", match.group(1)) if match else ""


def redact_contacts(text: str) -> str:
    """Phone numbers and emails replaced by placeholders."""
    return _EMAIL.sub("[email]", _PHONE.sub("[số điện thoại]", text or ""))


def find_email(text: str) -> str:
    match = _EMAIL.search(text or "")
    return match.group(0).lower() if match else ""


def chat_allowed(bot: BotView, chat_type: str, chat_id: str) -> bool:
    """Whether the bot may answer in this chat at all (its audience and lists)."""
    if chat_id in bot.blocked:
        return False
    if chat_type == "group":
        return bot.audience == "all" or chat_id in bot.groups
    return bot.audience != "chon" or chat_id in bot.people


def _move_account_rows(session: Any, account_id: str, bot_id: str) -> None:
    """Every conversation of an account carries the account's current bot ("" = none)."""
    for model in (ChatbotChat, ChatbotMessage, ChatbotCustomer):
        session.execute(update(model).where(model.account_id == account_id).values(bot_id=bot_id))


#: Pictures of conversations (v0.1.5): small, of an image type only, looked up again after a week,
#: and after a failed try only a few hours later.
AVATAR_MAX_BYTES = 300 * 1024
AVATAR_TYPES = frozenset({"image/jpeg", "image/png", "image/webp", "image/gif"})
AVATAR_KEEP = timedelta(days=7)
AVATAR_RETRY = timedelta(hours=1)
AVATAR_SCAN = 500
#: A message handed over again after a restart is still answered when it is no older than this.
LATE_ANSWER = timedelta(hours=24)
#: The platform's own time of a message is kept only when it says the message came late: below
#: this the clocks of the platform and of this machine may simply differ, and a customer's answer
#: must never sort before the message it answers.
LATE_ARRIVAL = timedelta(minutes=2)
OLDEST_ARRIVAL = timedelta(days=7)


def moment(seconds: object) -> datetime | None:
    """A platform's time (seconds since 1970), or None when it is not one."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (ValueError, OverflowError, OSError):
        return None


def sent_time(sent: datetime | None) -> datetime:
    """The time to keep for a message the platform says was written at ``sent`` (v0.1.34):
    messages that waited while Eve was off keep their own time and order."""
    now = utcnow()
    if sent is None or now - sent < LATE_ARRIVAL:
        return now
    return max(sent, now - OLDEST_ARRIVAL)


def _aware(value: datetime | None) -> datetime | None:
    """A stored time as an aware UTC one (SQLite gives naive values back)."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _delete_chat_rows(session: Any, ids: list[int]) -> None:
    """Delete conversations by row id with their tags and "Bàn với Trợ lý" notes."""
    if not ids:
        return
    session.execute(delete(ChatbotChatTag).where(ChatbotChatTag.chat_row_id.in_(ids)))
    session.execute(delete(ChatbotAgentNote).where(ChatbotAgentNote.chat_row_id.in_(ids)))
    session.execute(delete(ChatbotAvatar).where(ChatbotAvatar.chat_row_id.in_(ids)))
    session.execute(delete(ChatbotChat).where(ChatbotChat.id.in_(ids)))


class ChatbotStore:
    """Bots, accounts, chats, messages, customers and log of one Brain."""

    def __init__(
        self,
        db: Database,
        vault: Vault,
        audit: AuditLog,
        brain: BrainStore,
        agents: AgentStore,
    ) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self.brain = brain
        self.agents = agents
        #: Called with a bot id after a change (the runtime restarts pollers).
        self.changed: list[Callable[[str], None]] = []
        #: (account id, chat id) with a message waiting its turn at the channel.
        self.sending: Counter[tuple[str, str]] = Counter()
        agents.blockers.append(self.bots_using_agent)

    # ------------------------------------------------------------------ crypto
    def _enc(self, text: str) -> str:
        return self._vault.encrypt(text) if text else ""

    def _dec(self, token: str) -> str:
        if not token:
            return ""
        try:
            return self._vault.decrypt(token)
        except VaultError:
            return ""

    def _notify(self, bot_id: str) -> None:
        for listener in list(self.changed):
            try:
                listener(bot_id)
            except Exception:  # a listener must never fail a save
                _log.debug("chatbot change listener failed", exc_info=True)

    # ------------------------------------------------------------------ views
    def _bot_view(self, row: Chatbot, accounts: list[AccountView]) -> BotView:
        try:
            hours = json.loads(row.hours or "{}")
        except ValueError:
            hours = {}
        return BotView(
            id=row.id,
            slug=row.slug,
            name=row.name,
            icon=row.icon,
            agent_slug=row.agent_slug,
            enabled=row.enabled,
            # A broken value reads as the narrowest choice (ma_nguon-mau).
            audience=row.audience if row.audience in AUDIENCES else "chon",
            reply_when=row.reply_when if row.reply_when in REPLY_WHEN else "mention",
            level=row.level if row.level in LEVELS else "suggest",
            groups=_json_list(row.groups),
            people=_json_list(row.people),
            blocked=_json_list(row.blocked),
            skip_labels=_json_list(row.skip_labels),
            hours=hours if isinstance(hours, dict) else {},
            yield_minutes=row.yield_minutes,
            quiet_wait_s=max(0, min(row.quiet_wait_s, 60)),
            group_typing=row.group_typing,
            avatar_hint=row.avatar_hint,
            customer_profile=row.customer_profile,
            accept_friends=row.accept_friends,
            judge_aliases=_json_list(row.judge_aliases)[:MAX_ALIASES],
            judge_trainers=_json_list(row.judge_trainers)[:MAX_TRAINERS],
            use_guide=row.use_guide,
            accounts=accounts,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def bots(self) -> list[BotView]:
        with self._db.session() as session:
            rows = session.scalars(select(Chatbot).order_by(Chatbot.created_at)).all()
            accounts = session.scalars(select(ChatbotAccount)).all()
            by_bot: dict[str, list[AccountView]] = {}
            for acc in accounts:
                if acc.bot_id:
                    by_bot.setdefault(acc.bot_id, []).append(_account_view(acc))
            return [self._bot_view(r, by_bot.get(r.id, [])) for r in rows]

    def bot(self, bot_id: str) -> BotView:
        with self._db.session() as session:
            row = session.get(Chatbot, bot_id)
            if row is None:
                raise NotFoundError("chatbot not found")
            accounts = session.scalars(
                select(ChatbotAccount).where(ChatbotAccount.bot_id == bot_id)
            ).all()
            return self._bot_view(row, [_account_view(a) for a in accounts])

    def bots_using_agent(self, slug: str) -> list[str]:
        with self._db.session() as session:
            return list(
                session.scalars(select(Chatbot.name).where(Chatbot.agent_slug == slug)).all()
            )

    # ------------------------------------------------------------------ saving bots
    def _check(self, data: dict[str, Any], current: BotView | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        name = re.sub(r"\s+", " ", str(data.get("name", current.name if current else ""))).strip()
        if not name or len(name) > NAME_MAX:
            raise InvalidChatbotError("the bot needs a name of at most 60 characters")
        out["name"] = name
        agent = str(data.get("agent_slug", current.agent_slug if current else "")).strip()
        if not _AGENT_SLUG.fullmatch(agent) or ".." in agent:
            raise InvalidChatbotError("choose a Trợ lý")
        if not self.agents.exists(agent):
            raise InvalidChatbotError("the Trợ lý does not exist", agent=agent)
        out["agent_slug"] = agent
        icon = str(data.get("icon") or (current.icon if current else "headset"))
        out["icon"] = icon if _ICON.fullmatch(icon) else "headset"
        level = str(data.get("level", current.level if current else "suggest"))
        if level not in LEVELS:
            raise InvalidChatbotError("unknown level")
        audience = str(data.get("audience", current.audience if current else AUDIENCE_DEFAULT))
        if audience not in AUDIENCES:
            raise InvalidChatbotError("unknown audience")
        reply_when = str(data.get("reply_when", current.reply_when if current else "mention"))
        if reply_when not in REPLY_WHEN:
            raise InvalidChatbotError("unknown reply_when")
        # A raised level or "every chat" needs the tick each time it is newly chosen.
        newly_raised = level in RAISED_LEVELS and (current is None or current.level != level)
        newly_all = audience == "all" and (current is None or current.audience != "all")
        if (newly_raised or newly_all) and data.get("risk_ack") is not True:
            raise RiskNotConfirmedError("confirm the risks first", level=level, audience=audience)
        if newly_raised or newly_all:
            out["risk_ack_at"] = utcnow()
        out.update(level=level, audience=audience, reply_when=reply_when)
        for key in ("groups", "people", "blocked"):
            if key in data or current is None:
                out[key] = json.dumps(clean_ids(data.get(key) or []))
        if "skip_labels" in data or current is None:
            out["skip_labels"] = json.dumps(clean_labels(data.get("skip_labels") or []))
        # Bộ phán xử: other names customers call the bot by, and who may teach it in a group.
        if "judge_aliases" in data or current is None:
            aliases = clean_labels(data.get("judge_aliases") or [])
            if len(aliases) > MAX_ALIASES:
                raise InvalidChatbotError("at most 10 other names")
            out["judge_aliases"] = json.dumps(aliases)
        if "judge_trainers" in data or current is None:
            trainers = clean_ids(data.get("judge_trainers") or [])
            if len(trainers) > MAX_TRAINERS:
                raise InvalidChatbotError("at most 20 trainers")
            out["judge_trainers"] = json.dumps(trainers)
        if "hours" in data or current is None:
            out["hours"] = json.dumps(parse_hours(data.get("hours")))
        if "yield_minutes" in data:
            value = data.get("yield_minutes")
            if value is not None and (not isinstance(value, int) or not 0 <= value <= 240):
                raise InvalidChatbotError("yield minutes must be 0 to 240")
            out["yield_minutes"] = value
        if "quiet_wait_s" in data:
            value = data.get("quiet_wait_s")
            if not isinstance(value, int) or not 0 <= value <= 60:
                raise InvalidChatbotError("quiet wait must be 0 to 60 seconds")
            out["quiet_wait_s"] = value
        flags = ("group_typing", "avatar_hint", "customer_profile", "accept_friends", "use_guide")
        for key in flags:
            if key in data:
                out[key] = bool(data[key])
        return out

    def _bind_accounts(self, session: Any, bot_id: str, ids: list[str]) -> None:
        wanted = list(dict.fromkeys(ids))
        rows = session.scalars(select(ChatbotAccount).where(ChatbotAccount.id.in_(wanted))).all()
        if len(rows) != len(wanted):
            raise InvalidChatbotError("unknown channel account")
        per_channel: dict[str, int] = {}
        for row in rows:
            if row.bot_id and row.bot_id != bot_id:
                other = session.get(Chatbot, row.bot_id)
                raise ConflictError(
                    "this account already serves another bot",
                    account=row.id,
                    bot=other.name if other else row.bot_id,
                )
            per_channel[row.channel] = per_channel.get(row.channel, 0) + 1
        if any(n > MAX_ACCOUNTS_PER_CHANNEL for n in per_channel.values()):
            raise InvalidChatbotError("one bot serves at most 20 accounts per channel")
        for row in session.scalars(
            select(ChatbotAccount).where(ChatbotAccount.bot_id == bot_id)
        ).all():
            if row.id not in wanted:
                row.bot_id = None
                _move_account_rows(session, row.id, "")
        for row in rows:
            if row.bot_id != bot_id:
                _move_account_rows(session, row.id, bot_id)
            row.bot_id = bot_id

    def create(self, data: dict[str, Any], *, actor: str) -> BotView:
        """A new bot, OFF, with its folder ``chatbot/<slug>/`` added to the Trợ lý (Q1)."""
        values = self._check(data, None)
        with self._db.session() as session:
            taken = set(session.scalars(select(Chatbot.slug)).all())
        base = slugify(values["name"])
        slug, n = base, 2
        while slug in taken or self.brain.exists(f"{DOCS_ROOT}/{slug}/{README}"):
            slug, n = f"{base}-{n}", n + 1
        bot_id = "bot_" + secrets.token_hex(6)
        readme = f"{DOCS_ROOT}/{slug}/{README}"
        self.brain.write(
            readme,
            README_BODY.format(name=values["name"], agent=values["agent_slug"]),
            {"title": f"Tài liệu của bot {values['name']}"},
            actor=actor,
            message=f"eve: chatbot folder {DOCS_ROOT}/{slug} ({actor})",
        )
        # The bot still reads its folder if this fails; the Trợ lý page shows what it holds.
        with contextlib.suppress(EveError):
            self.agents.add_file(values["agent_slug"], readme, actor=actor, name=values["name"])
        with self._db.session() as session:
            row = Chatbot(id=bot_id, slug=slug, enabled=False, **values)
            session.add(row)
            session.flush()
            self._bind_accounts(session, bot_id, list(data.get("account_ids") or []))
        self._audit.record(
            "chatbot.create",
            "success",
            actor=actor,
            target=bot_id,
            details={"level": values["level"], "audience": values["audience"]},
        )
        self._notify(bot_id)
        return self.bot(bot_id)

    def update(self, bot_id: str, data: dict[str, Any], *, actor: str) -> BotView:
        current = self.bot(bot_id)
        values = self._check(data, current)
        with self._db.session() as session:
            row = session.get(Chatbot, bot_id)
            if row is None:
                raise NotFoundError("chatbot not found")
            for key, value in values.items():
                setattr(row, key, value)
            if "account_ids" in data:
                self._bind_accounts(session, bot_id, list(data.get("account_ids") or []))
        changes = {
            "level": [current.level, values["level"]],
            "audience": [current.audience, values["audience"]],
        }
        self._audit.record("chatbot.update", "success", actor=actor, target=bot_id, details=changes)
        self._notify(bot_id)
        return self.bot(bot_id)

    def add_judge_alias(self, bot_id: str, alias: str) -> bool:
        """A chủ bot taught a new name in a group ("gọi em là ..."): kept with the owner's
        names, up to the limit, any name like ma_nguon-mau (bảng 3C, C5). False when it is empty,
        there already, or the list is full."""
        name = re.sub(r"\s+", " ", alias).strip()[:40]
        if not name:
            return False
        with self._db.session() as session:
            row = session.get(Chatbot, bot_id)
            if row is None:
                return False
            names = _json_list(row.judge_aliases)
            if name.casefold() in {x.casefold() for x in names} or len(names) >= MAX_ALIASES:
                return False
            row.judge_aliases = json.dumps([*names, name])
        self._audit.record(
            "chatbot.judge.alias", "success", actor="trainer", target=bot_id, details={"n": 1}
        )
        self._notify(bot_id)
        return True

    def set_enabled(self, bot_id: str, on: bool, *, actor: str) -> BotView:
        with self._db.session() as session:
            row = session.get(Chatbot, bot_id)
            if row is None:
                raise NotFoundError("chatbot not found")
            row.enabled = on
        self._audit.record(
            "chatbot.on" if on else "chatbot.off", "success", actor=actor, target=bot_id
        )
        self._notify(bot_id)
        return self.bot(bot_id)

    def delete(self, bot_id: str, *, actor: str) -> None:
        """Delete the bot and its log. The conversations belong to the channel accounts and
        stay in the Hộp thư as "Chỉ ghi lại" (ma_nguon-mau: deleting a bot keeps the
        conversations); removing an account deletes them. The bot's folder of documents stays
        in the Brain (the owner's notes)."""
        self.bot(bot_id)
        with self._db.session() as session:
            session.execute(delete(ChatbotEvent).where(ChatbotEvent.bot_id == bot_id))
            for acc in session.scalars(
                select(ChatbotAccount).where(ChatbotAccount.bot_id == bot_id)
            ).all():
                acc.bot_id = None
                _move_account_rows(session, acc.id, "")
            # Rows of accounts removed earlier, if any, go with the bot.
            for model in (ChatbotChat, ChatbotMessage, ChatbotCustomer):
                session.execute(delete(model).where(model.bot_id == bot_id))
            row = session.get(Chatbot, bot_id)
            if row is not None:
                session.delete(row)
        self._audit.record("chatbot.delete", "success", actor=actor, target=bot_id)
        self._notify(bot_id)

    # ------------------------------------------------------------------ allow lists
    def allow(self, bot_id: str, chat_ids: list[str], on: bool, *, actor: str) -> BotView:
        """ "Cho phép" (on) or "Tắt ở cuộc chat này" (off) for chats the bot has seen."""
        ids = clean_ids(chat_ids)
        bot = self.bot(bot_id)
        with self._db.session() as session:
            chats = {
                c.chat_id: c
                for c in session.scalars(
                    select(ChatbotChat).where(
                        ChatbotChat.bot_id == bot_id, ChatbotChat.chat_id.in_(ids)
                    )
                ).all()
            }
            groups, people, blocked = list(bot.groups), list(bot.people), list(bot.blocked)
            for cid in ids:
                chat = chats.get(cid)
                is_group = (chat.chat_type == "group") if chat else cid.startswith("-")
                target = groups if is_group else people
                if on:
                    if cid in blocked:
                        blocked.remove(cid)
                    if cid not in target:
                        target.append(cid)
                    if chat is not None:
                        chat.pending = False
                        chat.ignored = False
                else:
                    if cid in target:
                        target.remove(cid)
                    if cid not in blocked:
                        blocked.append(cid)
            row = session.get(Chatbot, bot_id)
            if row is None:
                raise NotFoundError("chatbot not found")
            row.groups = json.dumps(clean_ids(groups))
            row.people = json.dumps(clean_ids(people))
            row.blocked = json.dumps(clean_ids(blocked))
        self._audit.record(
            "chatbot.allow" if on else "chatbot.block",
            "success",
            actor=actor,
            target=bot_id,
            details={"chats": len(ids)},
        )
        return self.bot(bot_id)

    def ignore(self, bot_id: str, chat_ids: list[str], *, actor: str) -> int:
        """ "Bỏ qua": off the waiting list until someone calls the bot there again."""
        ids = clean_ids(chat_ids)
        with self._db.session() as session:
            rows = session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.bot_id == bot_id, ChatbotChat.chat_id.in_(ids)
                )
            ).all()
            for row in rows:
                row.pending = False
                row.ignored = True
        return len(rows)

    # ------------------------------------------------------------------ accounts
    def accounts(self) -> list[AccountView]:
        with self._db.session() as session:
            rows = session.scalars(select(ChatbotAccount).order_by(ChatbotAccount.created_at)).all()
            return [_account_view(r) for r in rows]

    def account(self, account_id: str) -> AccountView:
        with self._db.session() as session:
            row = session.get(ChatbotAccount, account_id)
            if row is None:
                raise NotFoundError("channel account not found")
            return _account_view(row)

    def find_account(self, channel: str, external_id: str) -> AccountView | None:
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotAccount).where(
                    ChatbotAccount.channel == channel, ChatbotAccount.external_id == external_id
                )
            ).first()
            return _account_view(row) if row else None

    def add_account(
        self,
        channel: str,
        label: str,
        *,
        external_id: str,
        external_uid: str = "",
        actor: str,
    ) -> AccountView:
        if channel not in CHANNELS:
            raise InvalidChatbotError("unknown channel")
        label = re.sub(r"\s+", " ", label).strip()[:NAME_MAX] or CHANNEL_NAMES[channel]
        if self.find_account(channel, external_id) is not None:
            raise ConflictError("this account is already added", external_id=external_id)
        account_id = "acc_" + secrets.token_hex(6)
        with self._db.session() as session:
            session.add(
                ChatbotAccount(
                    id=account_id,
                    channel=channel,
                    label=label,
                    external_id=external_id[:128],
                    external_uid=external_uid[:64],
                )
            )
        self._audit.record(
            "chatbot.account.add", "success", actor=actor, target=account_id,
            details={"channel": channel},
        )  # fmt: skip
        return self.account(account_id)

    def rename_account(self, account_id: str, label: str, *, actor: str) -> AccountView:
        label = re.sub(r"\s+", " ", label).strip()[:NAME_MAX]
        if not label:
            raise InvalidChatbotError("the account needs a name")
        with self._db.session() as session:
            row = session.get(ChatbotAccount, account_id)
            if row is None:
                raise NotFoundError("channel account not found")
            row.label = label
        return self.account(account_id)

    def chat_ids(self, account_id: str) -> list[str]:
        """The channel ids of every conversation of an account."""
        with self._db.session() as session:
            return list(
                session.scalars(
                    select(ChatbotChat.chat_id).where(ChatbotChat.account_id == account_id)
                ).all()
            )

    def remove_account(self, account_id: str, *, actor: str) -> AccountView:
        """Remove an account and every conversation, message and customer kept for it."""
        with self._db.session() as session:
            row = session.get(ChatbotAccount, account_id)
            if row is None:
                raise NotFoundError("channel account not found")
            view = _account_view(row)
            chat_rows = session.scalars(
                select(ChatbotChat.id).where(ChatbotChat.account_id == account_id)
            ).all()
            _delete_chat_rows(session, list(chat_rows))
            for model in (ChatbotMessage, ChatbotCustomer, ChatbotEvent, ChatbotMemberAvatar):
                session.execute(delete(model).where(model.account_id == account_id))
            session.delete(row)
        self._audit.record("chatbot.account.remove", "success", actor=actor, target=account_id)
        if view.bot_id:
            self._notify(view.bot_id)
        return view

    def account_state(
        self,
        account_id: str,
        *,
        offset: int | None = None,
        cursor: int | None = None,
        error: str | None = None,
        external_uid: str | None = None,
    ) -> None:
        with self._db.session() as session:
            row = session.get(ChatbotAccount, account_id)
            if row is None:
                return
            if offset is not None:
                row.poll_offset = offset
            if cursor is not None:
                row.cursor = cursor
            if external_uid is not None:
                row.external_uid = external_uid[:64]
            if error is not None:
                row.last_error = error[:300]
                if not error:
                    row.last_ok_at = utcnow()

    @staticmethod
    def needs_ok(account: AccountView) -> bool:
        """Whether a working poller should write "all well" now: an error to clear, or the last
        good time is over two minutes old (the screen shows it as the account's health)."""
        if account.last_error or account.last_ok_at is None:
            return True
        return utcnow() - account.last_ok_at > timedelta(minutes=2)

    def offsets(self, account_id: str) -> tuple[int, int]:
        """``(telegram offset, zalo cursor)`` of an account."""
        with self._db.session() as session:
            row = session.get(ChatbotAccount, account_id)
            return (row.poll_offset, row.cursor) if row else (0, 0)

    # ------------------------------------------------------------------ chats
    def seen(
        self,
        bot_id: str,
        account_id: str,
        chat_id: str,
        chat_type: str,
        title: str = "",
        *,
        customer: bool = True,
    ) -> ChatView:
        """Record that the bot saw this chat now. Two messages of a new chat may arrive at the
        same moment (a customer and the owner): the second insert finds the first row."""
        for attempt in (1, 2):
            try:
                return self._seen(bot_id, account_id, chat_id, chat_type, title, customer)
            except IntegrityError:
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    def _seen(
        self,
        bot_id: str,
        account_id: str,
        chat_id: str,
        chat_type: str,
        title: str,
        customer: bool,
    ) -> ChatView:
        now = utcnow()
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.bot_id == bot_id,
                    ChatbotChat.account_id == account_id,
                    ChatbotChat.chat_id == chat_id,
                )
            ).first()
            if row is None:
                row = ChatbotChat(
                    bot_id=bot_id,
                    account_id=account_id,
                    chat_id=chat_id[:128],
                    chat_type=chat_type if chat_type in ("group", "comment") else "private",
                )
                session.add(row)
            if title:
                row.title = title[:200]
            if customer:
                row.last_customer_at = now
            session.flush()
            return _chat_view(row)

    def untitled_groups(
        self, account_id: str, limit: int = 20, skip: Collection[str] = ()
    ) -> list[str]:
        """Group chats of this account that still have no name (seen before names were kept),
        the newest first; ``skip`` holds the ones Zalo could not name lately."""
        with self._db.session() as session:
            rows = session.execute(
                select(ChatbotChat.chat_id, ChatbotChat.last_at)
                .where(
                    ChatbotChat.account_id == account_id,
                    ChatbotChat.chat_type == "group",
                    ChatbotChat.title == "",
                )
                .order_by(ChatbotChat.last_at.desc(), ChatbotChat.id.desc())
            ).all()
        out: list[str] = []
        for chat_id, _ in rows:
            if chat_id not in skip and chat_id not in out:
                out.append(chat_id)
            if len(out) >= limit:
                break
        return out

    def unnamed_privates(
        self, account_id: str, limit: int = 20, skip: Collection[str] = ()
    ) -> list[str]:
        """Private chats of this account that show only an id: no name from Zalo, none in the
        customer's profile (v0.1.6), the newest first."""
        with self._db.session() as session:
            rows = session.execute(
                select(ChatbotChat.chat_id)
                .where(
                    ChatbotChat.account_id == account_id,
                    ChatbotChat.chat_type == "private",
                    ChatbotChat.title == "",
                )
                .order_by(ChatbotChat.last_at.desc(), ChatbotChat.id.desc())
                .limit(AVATAR_SCAN)
            ).all()
        out: list[str] = []
        for (chat_id,) in rows:
            if chat_id in skip or chat_id in out:
                continue
            if effective_name(self.profile(account_id, chat_id)):
                continue
            out.append(chat_id)
            if len(out) >= limit:
                break
        return out

    def fill_titles(self, account_id: str, titles: dict[str, str], chat_type: str) -> int:
        """Give a name to the chats (``group`` or ``private``) that have none; a name already
        there is kept."""
        done = 0
        with self._db.session() as session:
            for chat_id, title in titles.items():
                name = " ".join(str(title or "").split())[:200]
                if not name:
                    continue
                for row in session.scalars(
                    select(ChatbotChat).where(
                        ChatbotChat.account_id == account_id,
                        ChatbotChat.chat_type == chat_type,
                        ChatbotChat.chat_id == chat_id,
                        ChatbotChat.title == "",
                    )
                ):
                    row.title = name
                    done += 1
        return done

    # ------------------------------------------------------------------ avatars
    def avatar_candidates(self, account_id: str, limit: int = 8) -> list[tuple[int, str, str]]:
        """Conversations of this account whose picture is missing or old, newest chats first, as
        (row id, chat id, "group" | "private"); a failed try waits AVATAR_RETRY."""
        now = utcnow()
        with self._db.session() as session:
            chats = session.execute(
                select(ChatbotChat.id, ChatbotChat.chat_id, ChatbotChat.chat_type)
                .where(ChatbotChat.account_id == account_id)
                .order_by(ChatbotChat.last_at.desc(), ChatbotChat.id.desc())
                .limit(AVATAR_SCAN)
            ).all()
            # Never the pictures themselves: this runs every minute (``fetched_at`` is set only
            # together with a picture).
            have = {
                row.chat_row_id: row
                for row in session.execute(
                    select(
                        ChatbotAvatar.chat_row_id, ChatbotAvatar.fetched_at, ChatbotAvatar.failed_at
                    ).where(ChatbotAvatar.chat_row_id.in_([c[0] for c in chats]))
                )
            }
        out: list[tuple[int, str, str]] = []
        for row_id, chat_id, chat_type in chats:
            row = have.get(row_id)
            if row is not None:
                failed = _aware(row.failed_at)
                if failed is not None and now - failed < AVATAR_RETRY:
                    continue
                fetched = _aware(row.fetched_at)
                if fetched is not None and now - fetched < AVATAR_KEEP:
                    continue
            out.append((row_id, chat_id, chat_type))
            if len(out) >= limit:
                break
        return out

    def save_avatar(self, chat_row_id: int, mime: str, data: bytes) -> bool:
        """Keep the picture of a conversation (encrypted); false when it is not a small image."""
        if mime not in AVATAR_TYPES or not data or len(data) > AVATAR_MAX_BYTES:
            return False
        token = self._enc(base64.b64encode(data).decode("ascii"))
        with self._db.session() as session:
            if session.get(ChatbotChat, chat_row_id) is None:
                return False
            row = session.scalars(
                select(ChatbotAvatar).where(ChatbotAvatar.chat_row_id == chat_row_id)
            ).first()
            if row is None:
                row = ChatbotAvatar(chat_row_id=chat_row_id)
                session.add(row)
            row.mime = mime
            row.data_enc = token
            row.fetched_at = utcnow()
            row.failed_at = None
        return True

    def fail_avatar(self, chat_row_id: int) -> None:
        """A picture could not be fetched: note the time (an older picture, if any, is kept)."""
        with self._db.session() as session:
            if session.get(ChatbotChat, chat_row_id) is None:
                return
            row = session.scalars(
                select(ChatbotAvatar).where(ChatbotAvatar.chat_row_id == chat_row_id)
            ).first()
            if row is None:
                row = ChatbotAvatar(chat_row_id=chat_row_id)
                session.add(row)
            row.failed_at = utcnow()

    def avatar_of(self, chat_row_id: int) -> tuple[str, bytes] | None:
        """(mime, bytes) of a conversation's picture, or None."""
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotAvatar).where(ChatbotAvatar.chat_row_id == chat_row_id)
            ).first()
            if row is None or not row.data_enc or row.mime not in AVATAR_TYPES:
                return None
            mime, token = row.mime, row.data_enc
        try:
            return mime, base64.b64decode(self._dec(token), validate=True)
        except ValueError:
            return None

    def avatar_versions(self, session: Any, ids: list[int]) -> dict[int, int]:
        """For the given conversations that have a picture: when it was fetched (epoch seconds),
        used as the cache key of its address. Read inside the caller's session."""
        if not ids:
            return {}
        rows = session.execute(
            select(ChatbotAvatar.chat_row_id, ChatbotAvatar.fetched_at).where(
                ChatbotAvatar.chat_row_id.in_(ids), ChatbotAvatar.data_enc != ""
            )
        ).all()
        return {rid: int((_aware(at) or utcnow()).timestamp()) for rid, at in rows}

    # ------------------------------------------------------- pictures of group members (v0.1.8)
    def member_avatar_candidates(self, account_id: str, limit: int = 8) -> list[str]:
        """People who wrote in a group chat of this account and whose picture is missing or old,
        the latest speakers first; a failed try waits AVATAR_RETRY."""
        now = utcnow()
        with self._db.session() as session:
            speakers = [
                row[0]
                for row in session.execute(
                    select(ChatbotMessage.sender_id, func.max(ChatbotMessage.id))
                    .join(
                        ChatbotChat,
                        (ChatbotChat.account_id == ChatbotMessage.account_id)
                        & (ChatbotChat.chat_id == ChatbotMessage.chat_id),
                    )
                    .where(
                        ChatbotMessage.account_id == account_id,
                        ChatbotMessage.direction == "in",
                        ChatbotMessage.sender_id != "",
                        ChatbotChat.chat_type == "group",
                    )
                    .group_by(ChatbotMessage.sender_id)
                    .order_by(func.max(ChatbotMessage.id).desc())
                    .limit(AVATAR_SCAN)
                ).all()
            ]
            have = {
                row.member_id: row
                for row in session.execute(
                    select(
                        ChatbotMemberAvatar.member_id,
                        ChatbotMemberAvatar.fetched_at,
                        ChatbotMemberAvatar.failed_at,
                    ).where(
                        ChatbotMemberAvatar.account_id == account_id,
                        ChatbotMemberAvatar.member_id.in_(speakers),
                    )
                )
            }
        out: list[str] = []
        for member_id in speakers:
            row = have.get(member_id)
            if row is not None:
                failed = _aware(row.failed_at)
                if failed is not None and now - failed < AVATAR_RETRY:
                    continue
                fetched = _aware(row.fetched_at)
                if fetched is not None and now - fetched < AVATAR_KEEP:
                    continue
            out.append(member_id)
            if len(out) >= limit:
                break
        return out

    def _member_avatar_row(
        self, session: Any, account_id: str, member_id: str
    ) -> ChatbotMemberAvatar:
        row = session.scalars(
            select(ChatbotMemberAvatar).where(
                ChatbotMemberAvatar.account_id == account_id,
                ChatbotMemberAvatar.member_id == member_id,
            )
        ).first()
        if row is None:
            row = ChatbotMemberAvatar(account_id=account_id, member_id=member_id)
            session.add(row)
        return row  # type: ignore[no-any-return]

    def save_member_avatar(self, account_id: str, member_id: str, mime: str, data: bytes) -> bool:
        """Keep the picture of a group member (encrypted); false when it is not a small image."""
        if (
            mime not in AVATAR_TYPES
            or not data
            or len(data) > AVATAR_MAX_BYTES
            or not member_id
            or len(member_id) > 128
        ):
            return False
        token = self._enc(base64.b64encode(data).decode("ascii"))
        with self._db.session() as session:
            row = self._member_avatar_row(session, account_id, member_id)
            row.mime = mime
            row.data_enc = token
            row.fetched_at = utcnow()
            row.failed_at = None
        return True

    def fail_member_avatar(self, account_id: str, member_id: str) -> None:
        """A member's picture could not be fetched: note the time (an older one is kept)."""
        if not member_id or len(member_id) > 128:
            return
        with self._db.session() as session:
            self._member_avatar_row(session, account_id, member_id).failed_at = utcnow()

    def member_avatar_of(self, account_id: str, member_id: str) -> tuple[str, bytes] | None:
        """(mime, bytes) of a group member's picture, or None."""
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotMemberAvatar).where(
                    ChatbotMemberAvatar.account_id == account_id,
                    ChatbotMemberAvatar.member_id == member_id,
                )
            ).first()
            if row is None or not row.data_enc or row.mime not in AVATAR_TYPES:
                return None
            mime, token = row.mime, row.data_enc
        try:
            return mime, base64.b64decode(self._dec(token), validate=True)
        except ValueError:
            return None

    def member_avatar_versions(
        self, session: Any, account_id: str, member_ids: list[str]
    ) -> dict[str, int]:
        """For the given members that have a picture: when it was fetched (epoch seconds), the
        cache key of its address. Read inside the caller's session."""
        if not member_ids:
            return {}
        rows = session.execute(
            select(ChatbotMemberAvatar.member_id, ChatbotMemberAvatar.fetched_at).where(
                ChatbotMemberAvatar.account_id == account_id,
                ChatbotMemberAvatar.member_id.in_(member_ids),
                ChatbotMemberAvatar.data_enc != "",
            )
        ).all()
        return {mid: int((_aware(at) or utcnow()).timestamp()) for mid, at in rows}

    def chat(self, bot_id: str, account_id: str, chat_id: str) -> ChatView | None:
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.bot_id == bot_id,
                    ChatbotChat.account_id == account_id,
                    ChatbotChat.chat_id == chat_id,
                )
            ).first()
            return _chat_view(row) if row else None

    def mark_chat(
        self,
        bot_id: str,
        account_id: str,
        chat_id: str,
        *,
        pending: bool | None = None,
        bot_spoke: bool = False,
        owner_spoke: bool = False,
        mode: str | None = None,
        sent: datetime | None = None,
    ) -> None:
        now = utcnow()
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.bot_id == bot_id,
                    ChatbotChat.account_id == account_id,
                    ChatbotChat.chat_id == chat_id,
                )
            ).first()
            if row is None:
                return
            if pending is True:
                # "Bỏ qua" lasts until someone calls the bot there again (ma_nguon-mau).
                row.pending_count += 1
                row.pending = True
                row.ignored = False
            elif pending is False:
                row.pending = False
            if bot_spoke:
                row.last_bot_at = now
            if owner_spoke:
                before = _aware(row.last_owner_at)
                row.last_owner_at = max(before or sent_time(sent), sent_time(sent))
            if mode in MODES:
                row.mode = mode

    def chats(self, bot_id: str, *, pending_only: bool = False, limit: int = 500) -> list[ChatView]:
        with self._db.session() as session:
            query = select(ChatbotChat).where(ChatbotChat.bot_id == bot_id)
            if pending_only:
                query = query.where(ChatbotChat.pending.is_(True))
            rows = session.scalars(
                query.order_by(ChatbotChat.last_customer_at.desc()).limit(limit)
            ).all()
            return [_chat_view(r) for r in rows]

    def with_unread(self, chats: Iterable[ChatView]) -> list[ChatView]:
        """Those of ``chats`` with a customer message the profile writer has not read yet. Asked
        every few minutes, so nothing is decrypted here."""
        chats = list(chats)
        with self._db.session() as session:
            unread = set(
                session.scalars(
                    select(ChatbotChat.id).where(
                        ChatbotChat.id.in_([c.id for c in chats]),
                        exists().where(
                            ChatbotMessage.bot_id == ChatbotChat.bot_id,
                            ChatbotMessage.account_id == ChatbotChat.account_id,
                            ChatbotMessage.chat_id == ChatbotChat.chat_id,
                            ChatbotMessage.id > ChatbotChat.profile_read_id,
                            ChatbotMessage.direction == "in",
                        ),
                    )
                )
            )
        return [c for c in chats if c.id in unread]

    # ------------------------------------------------------------------ messages
    def add_message(
        self,
        bot_id: str,
        account_id: str,
        chat_id: str,
        direction: str,
        text: str,
        *,
        sender_id: str = "",
        sender_name: str = "",
        kind: str = "text",
        msg_id: str = "",
        error: str = "",
        wait: bool | None = None,
        count_unread: bool = True,
        sent: datetime | None = None,
        recovered: bool = False,
    ) -> int:
        """Store one message and keep the conversation's list fields up to date.

        A message id seen before in the same chat is not stored twice (ma_nguon-mau rule 3:
        a channel re-read never makes two rows); its row id comes back. ``wait``: whether a
        customer now waits for an answer (default: a customer message in a private chat).
        ``sent``: when it was written, as the platform says (see ``sent_time``). ``recovered``:
        the channel read it again after a gap, so newer ones may be here already.
        """
        with self._db.session() as session:
            if msg_id:
                known = session.scalars(
                    select(ChatbotMessage).where(
                        ChatbotMessage.account_id == account_id,
                        ChatbotMessage.chat_id == chat_id[:128],
                        ChatbotMessage.msg_id == msg_id[:128],
                    )
                ).first()
                if known is not None:
                    if known.direction == "owner" and direction == "out":
                        # The bot's own message whose echo arrived first and was taken for the
                        # owner typing: it is the bot's.
                        known.direction = "out"
                        known.sender_name = sender_name[:100]
                    return known.id
            row = ChatbotMessage(
                bot_id=bot_id,
                account_id=account_id,
                chat_id=chat_id[:128],
                direction=direction,
                sender_id=sender_id[:128],
                sender_name=sender_name[:100],
                text_enc=self._enc(text[:20_000]),
                kind=kind[:16],
                msg_id=msg_id[:128],
                error=error[:300],
                at=self._place(session, bot_id, account_id, chat_id, sent, recovered),
            )
            session.add(row)
            session.flush()
            chat = session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.bot_id == bot_id,
                    ChatbotChat.account_id == account_id,
                    ChatbotChat.chat_id == chat_id[:128],
                )
            ).first()
            if chat is not None and not error:
                if (last_at := _aware(chat.last_at)) is None or row.at >= last_at:
                    chat.last_at = row.at
                    chat.last_direction = direction
                    chat.last_preview_enc = self._enc(preview(text, kind))
                chat.message_count += 1
                if direction == "in":
                    if count_unread:
                        chat.unread += 1
                    chat.waiting = (chat.chat_type == "private") if wait is None else wait
                else:
                    chat.waiting = False
            return row.id

    @staticmethod
    def _place(
        session: Session,
        bot_id: str,
        account_id: str,
        chat_id: str,
        sent: datetime | None,
        recovered: bool,
    ) -> datetime:
        """Where a message stands in its chat. A recent one keeps the platform's time too, but
        never before what the chat holds already (the clocks may differ, and an answer must not
        sort before its question); one recovered after a gap goes to its own place among the
        others (RQA4-02)."""
        at = sent_time(sent)
        if sent is None or utcnow() - sent >= LATE_ARRIVAL:
            return at
        if recovered:
            return min(sent, at)
        newest = _aware(
            session.scalar(
                select(func.max(ChatbotMessage.at)).where(
                    ChatbotMessage.bot_id == bot_id,
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.chat_id == chat_id[:128],
                )
            )
        )
        return min(max(sent, newest or sent), at)

    def known_message(self, account_id: str, chat_id: str, msg_id: str) -> tuple[int, bool] | None:
        """A message the channel hands over again: ``(row id, still without an answer)``, or None
        when it was never stored.

        "Without an answer" is what an Eve that stopped halfway leaves behind: a customer message
        of the last day, no reason noted why the bot stayed silent (yielding to the owner only
        puts the answer off), and nobody, bot or owner, wrote in the chat after it."""
        with self._db.session() as session:
            row = session.execute(
                select(
                    ChatbotMessage.id,
                    ChatbotMessage.bot_id,
                    ChatbotMessage.direction,
                    ChatbotMessage.skip_reason,
                    ChatbotMessage.at,
                ).where(
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.chat_id == chat_id[:128],
                    ChatbotMessage.msg_id == msg_id[:128],
                )
            ).first()
            if row is None:
                return None
            at = _aware(row.at) or utcnow()
            if (
                row.direction != "in"
                or row.skip_reason not in ("", "owner_yield")
                or utcnow() - at > LATE_ANSWER
            ):
                return row.id, False
            replied = session.scalars(
                select(ChatbotMessage.id)
                .where(
                    ChatbotMessage.bot_id == row.bot_id,
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.chat_id == chat_id[:128],
                    ChatbotMessage.at >= row.at,
                    ChatbotMessage.id > row.id,
                    ChatbotMessage.direction != "in",
                )
                .limit(1)
            ).first()
            return row.id, replied is None

    def history(
        self, bot_id: str, account_id: str, chat_id: str, *, limit: int = 30
    ) -> list[MessageView]:
        """The newest ``limit`` messages of one chat, oldest first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(ChatbotMessage)
                .where(
                    ChatbotMessage.bot_id == bot_id,
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.chat_id == chat_id,
                )
                .order_by(ChatbotMessage.at.desc(), ChatbotMessage.id.desc())
                .limit(limit)
            ).all()
            return [self._message_view(r) for r in reversed(rows)]

    def sent_files(
        self,
        bot_id: str,
        account_id: str,
        chat_id: str,
        kinds: Iterable[str],
        since: datetime,
        *,
        sender_id: str = "",
        limit: int = 12,
    ) -> list[MessageView]:
        """The newest messages of one chat with a picture, a video or a voice message since a
        moment, oldest first; ``sender_id``: only that person's (a group)."""
        with self._db.session() as session:
            stmt = select(ChatbotMessage).where(
                ChatbotMessage.bot_id == bot_id,
                ChatbotMessage.account_id == account_id,
                ChatbotMessage.chat_id == chat_id,
                ChatbotMessage.direction == "in",
                ChatbotMessage.kind.in_(sorted(kinds)),
                ChatbotMessage.msg_id != "",
                ChatbotMessage.at >= since,
            )
            if sender_id:
                stmt = stmt.where(ChatbotMessage.sender_id == sender_id)
            rows = session.scalars(
                stmt.order_by(ChatbotMessage.at.desc(), ChatbotMessage.id.desc()).limit(limit)
            ).all()
            return [self._message_view(r) for r in reversed(rows)]

    def _message_view(self, r: ChatbotMessage) -> MessageView:
        return MessageView(
            id=r.id,
            direction=r.direction,
            sender_id=r.sender_id,
            sender_name=r.sender_name,
            text=self._dec(r.text_enc),
            kind=r.kind,
            msg_id=r.msg_id,
            error=r.error,
            at=r.at,
        )

    @contextlib.contextmanager
    def on_the_way(self, account_id: str, chat_id: str) -> Iterator[None]:
        """While a message to this chat waits its turn: nobody has to answer there meanwhile."""
        key = (account_id, chat_id)
        self.sending[key] += 1
        try:
            yield
        finally:
            self.sending[key] -= 1
            if self.sending[key] <= 0:
                del self.sending[key]

    def last_message_id(self) -> int:
        with self._db.session() as session:
            return session.scalar(select(func.max(ChatbotMessage.id))) or 0

    def sends_cut_off(self, up_to: int) -> int:
        """Messages an earlier process was sending when it stopped (up to this row): nobody saw
        how it ended. Returns how many."""
        with self._db.session() as session:
            return _count(
                session.execute(
                    update(ChatbotMessage)
                    .where(ChatbotMessage.id <= up_to, ChatbotMessage.error == SENDING)
                    .values(error=UNKNOWN)
                )
            )

    def settle_echo(
        self, bot_id: str, account_id: str, chat_id: str, text: str, msg_id: str
    ) -> int:
        """The platform shows a message this account sent: when it is one whose end Eve has not
        seen, it did arrive. Returns its row, 0 when it is none of Eve's."""
        said = text.strip()
        with self._db.session() as session:
            rows = session.execute(
                select(ChatbotMessage.id, ChatbotMessage.text_enc, ChatbotMessage.error)
                .where(
                    ChatbotMessage.bot_id == bot_id,
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.chat_id == chat_id,
                    ChatbotMessage.at >= utcnow() - ECHO_LATE,
                    ChatbotMessage.direction.in_(("out", "owner")),
                    ChatbotMessage.error.in_((SENDING, UNKNOWN)),
                )
                .order_by(ChatbotMessage.id)
            ).all()
        for row in sorted(rows, key=lambda r: r.error != SENDING):
            sent = self._dec(row.text_enc).strip()
            # In a group the sidecar puts "@Name " in front.
            if sent and (said == sent or (said.startswith("@") and said.endswith(f" {sent}"))):
                self.settle(row.id, msg_id)
                return int(row.id)
        return 0

    def failed_message(self, chat: ChatView, message_row_id: int) -> MessageView:
        """A message of the bot in this chat that did not go out."""
        with self._db.session() as session:
            row = session.get(ChatbotMessage, message_row_id)
            if (
                row is None
                or (row.account_id, row.chat_id) != (chat.account_id, chat.chat_id)
                or row.direction != "out"
                or not row.error
            ):
                raise NotFoundError("no failed message of the bot here")
            return self._message_view(row)

    def written_since(self, chat: ChatView, message_row_id: int, sender_id: str) -> bool:
        """Whether something was said in the chat after a message was stored: in a private chat
        by anybody, in a group by this person or the owner."""
        with self._db.session() as session:
            stmt = select(ChatbotMessage.id).where(
                ChatbotMessage.account_id == chat.account_id,
                ChatbotMessage.chat_id == chat.chat_id,
                ChatbotMessage.id > message_row_id,
            )
            if chat.chat_type != "private":
                stmt = stmt.where(
                    or_(ChatbotMessage.sender_id == sender_id, ChatbotMessage.direction == "owner")
                )
            return session.scalars(stmt.limit(1)).first() is not None

    def answered_after(self, session: Session, chat: ChatView | ChatbotChat) -> datetime | None:
        """In a private chat a failed answer that stands before this moment (the newest message
        of the bot or the owner that went out) is out of date: it is not to be sent again. In a
        group the newer one may be for somebody else: None."""
        if chat.chat_type != "private":
            return None
        return _aware(
            session.scalar(
                select(func.max(ChatbotMessage.at)).where(
                    ChatbotMessage.bot_id == chat.bot_id,
                    ChatbotMessage.account_id == chat.account_id,
                    ChatbotMessage.chat_id == chat.chat_id,
                    ChatbotMessage.direction != "in",
                    ChatbotMessage.error == "",
                )
            )
        )

    def out_of_date(self, chat: ChatView, message_row_id: int) -> bool:
        with self._db.session() as session:
            row = session.get(ChatbotMessage, message_row_id)
            newest = self.answered_after(session, chat)
            at = _aware(row.at) if row is not None else None
            return bool(row and row.error and at and newest and newest > at)

    def settle(self, message_row_id: int, msg_id: str = "", error: str = "") -> bool:
        """How the send of a message ended; whether it went out. One that did stands where the
        customer gets it. An echo may have settled it before: then it stays sent."""
        with self._db.session() as session:
            row = session.get(ChatbotMessage, message_row_id)
            if row is None:
                return not error
            if not row.error:
                row.msg_id = row.msg_id or msg_id[:128]
                return True
            if error:
                row.error = error[:300]
                return False
            echo = (
                session.scalars(
                    select(ChatbotMessage).where(
                        ChatbotMessage.account_id == row.account_id,
                        ChatbotMessage.chat_id == row.chat_id,
                        ChatbotMessage.msg_id == msg_id[:128],
                        ChatbotMessage.id != row.id,
                        ChatbotMessage.direction == "owner",
                    )
                ).first()
                if msg_id
                else None
            )
            if echo is not None:  # it came first and was taken for the owner typing
                session.delete(echo)
            row.error, row.msg_id, row.at = "", msg_id[:128], utcnow()
            chat = session.scalars(
                select(ChatbotChat).where(
                    ChatbotChat.bot_id == row.bot_id,
                    ChatbotChat.account_id == row.account_id,
                    ChatbotChat.chat_id == row.chat_id,
                )
            ).first()
            if chat is not None:
                chat.last_at = row.at
                chat.last_direction = row.direction
                chat.last_preview_enc = self._enc(preview(self._dec(row.text_enc), row.kind))
                chat.message_count += echo is None
                chat.waiting = False
                if row.direction == "out":
                    chat.last_bot_at = row.at
            return True

    def send_again(self, message_row_id: int) -> None:
        """A message that did not go out is on its way once more."""
        with self._db.session() as session:
            row = session.get(ChatbotMessage, message_row_id)
            if row is not None and row.error:
                row.error = SENDING

    def drop_unsent(self, message_row_id: int) -> None:
        """The owner's reply did not go out: its text is still in the box, so no row is kept."""
        with self._db.session() as session:
            row = session.get(ChatbotMessage, message_row_id)
            if row is not None and row.error:
                session.delete(row)

    def set_skip_reason(self, message_row_id: int, reason: str) -> None:
        """Why the bot stayed silent after this customer message ("Bot im: lý do")."""
        with self._db.session() as session:
            row = session.get(ChatbotMessage, message_row_id)
            if row is not None:
                row.skip_reason = reason[:40]

    def chat_by_row(self, chat_row_id: int) -> ChatView:
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            if row is None:
                raise NotFoundError("conversation not found")
            return _chat_view(row)

    def set_mode(self, chat_row_id: int, mode: str) -> ChatView:
        if mode not in MODES:
            raise InvalidChatbotError("unknown mode")
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            if row is None:
                raise NotFoundError("conversation not found")
            row.mode = mode
            return _chat_view(row)

    def save_draft(
        self, chat_row_id: int, text: str, *, instruction: str = "", for_msg: str = ""
    ) -> None:
        """Keep the reply the bot wrote for the owner to send, rewrite or drop."""
        blob = json.dumps(
            {
                "text": text[:8000],
                "instruction": instruction[:1000],
                "for_msg": for_msg[:128],
                "at": utcnow().isoformat(),
            },
            ensure_ascii=False,
        )
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            if row is not None:
                row.draft_enc = self._enc(blob)

    def draft(self, chat_row_id: int) -> dict[str, Any] | None:
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            token = row.draft_enc if row is not None else ""
        try:
            data = json.loads(self._dec(token) or "null")
        except ValueError:
            return None
        if not isinstance(data, dict) or not str(data.get("text") or "").strip():
            return None
        return data

    def take_draft(self, chat_row_id: int) -> dict[str, Any] | None:
        """Claim the waiting draft: it is cleared in the same step (compare-and-set), so two
        "Gửi" clicks never both get it. None when no draft waits."""
        with self._db.session() as session:
            token = session.scalars(
                select(ChatbotChat.draft_enc).where(ChatbotChat.id == chat_row_id)
            ).first()
            if not token:
                return None
            claimed = session.execute(
                update(ChatbotChat)
                .where(ChatbotChat.id == chat_row_id, ChatbotChat.draft_enc == token)
                .values(draft_enc="")
            )
            if _count(claimed) != 1:
                return None
        try:
            data = json.loads(self._dec(token) or "null")
        except ValueError:
            return None
        if not isinstance(data, dict) or not str(data.get("text") or "").strip():
            return None
        return data

    def restore_draft(self, chat_row_id: int, data: dict[str, Any]) -> None:
        """Put a claimed draft back (its send failed), unless a newer one is waiting."""
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            if row is not None and not row.draft_enc:
                row.draft_enc = self._enc(json.dumps(data, ensure_ascii=False))

    def clear_draft(self, chat_row_id: int) -> None:
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            if row is not None:
                row.draft_enc = ""

    def set_profile_read(self, chat_row_id: int, message_id: int) -> None:
        """The customer-profile writer has read the chat up to ``message_id``."""
        with self._db.session() as session:
            row = session.get(ChatbotChat, chat_row_id)
            if row is not None:
                row.profile_read_id = max(row.profile_read_id, message_id)

    def sent_by_bot(self, account_id: str, msg_id: str) -> bool:
        """Whether a message id is one the bot itself sent (an echo, not the owner typing)."""
        if not msg_id:
            return False
        with self._db.session() as session:
            return (
                session.scalars(
                    select(ChatbotMessage.id).where(
                        ChatbotMessage.account_id == account_id,
                        ChatbotMessage.msg_id == msg_id,
                        ChatbotMessage.direction == "out",
                    )
                ).first()
                is not None
            )

    # ------------------------------------------------------------------ customers
    def profile(self, account_id: str, sender_id: str) -> dict[str, Any]:
        with self._db.session() as session:
            row = session.scalars(
                select(ChatbotCustomer).where(
                    ChatbotCustomer.account_id == account_id,
                    ChatbotCustomer.sender_id == sender_id,
                )
            ).first()
            return self._profile_data(row) if row is not None else {}

    def profiles(self, people: Iterable[tuple[str, str]]) -> dict[tuple[str, str], dict[str, Any]]:
        """:meth:`profile` of many ``(account id, sender id)`` at once; unknown people are left
        out."""
        by_account: dict[str, set[str]] = {}
        for account_id, sender_id in people:
            by_account.setdefault(account_id, set()).add(sender_id)
        out: dict[tuple[str, str], dict[str, Any]] = {}
        with self._db.session() as session:
            for account_id, wanted in by_account.items():
                ids = sorted(wanted)
                for start in range(0, len(ids), 500):
                    for row in session.scalars(
                        select(ChatbotCustomer).where(
                            ChatbotCustomer.account_id == account_id,
                            ChatbotCustomer.sender_id.in_(ids[start : start + 500]),
                        )
                    ):
                        out[account_id, row.sender_id] = self._profile_data(row)
        return out

    def _profile_data(self, row: ChatbotCustomer) -> dict[str, Any]:
        try:
            data = json.loads(self._dec(row.profile_enc) or "{}")
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        data["_avatar_checked"] = row.avatar_checked
        return data

    def save_profile(
        self,
        bot_id: str,
        account_id: str,
        sender_id: str,
        changes: dict[str, Any],
        *,
        avatar_checked: bool | None = None,
    ) -> dict[str, Any]:
        """Merge ``changes`` into a customer's profile (values cut to sane sizes)."""
        saved = self.change_profile(
            bot_id, account_id, sender_id, lambda _: changes, avatar_checked=avatar_checked
        )
        return saved if saved is not None else {}  # never None: the changes are given

    def change_profile(
        self,
        bot_id: str,
        account_id: str,
        sender_id: str,
        decide: Callable[[dict[str, Any]], dict[str, Any] | None],
        *,
        avatar_checked: bool | None = None,
    ) -> dict[str, Any] | None:
        """Read a customer's profile, let ``decide`` say what changes (None: nothing) and save
        the merge, as one step (QA S6): the save only lands if the stored profile is still the
        one ``decide`` saw (compare-and-swap); otherwise it reads again and decides again, so
        an alias round never overwrites a name the owner saved meanwhile (or the other way).
        Returns the saved profile, or None when ``decide`` changed nothing."""
        for _ in range(_PROFILE_TRIES):
            with self._db.session() as session:
                row = session.scalars(
                    select(ChatbotCustomer).where(
                        ChatbotCustomer.account_id == account_id,
                        ChatbotCustomer.sender_id == sender_id,
                    )
                ).first()
                before = row.profile_enc if row is not None else None
                current = self._profile_of(before)
                changes = decide(dict(current))
                if changes is None:
                    return None
                self._merge_profile(current, changes)
                blob = self._enc(json.dumps(current, ensure_ascii=False))
                if row is None:
                    row = ChatbotCustomer(
                        bot_id=bot_id, account_id=account_id, sender_id=sender_id,
                        profile_enc=blob,
                    )  # fmt: skip
                    if avatar_checked is not None:
                        row.avatar_checked = avatar_checked
                    session.add(row)
                    try:
                        session.flush()
                    except IntegrityError:
                        session.rollback()
                        continue  # made by someone else meanwhile: read it and decide again
                    return current
                values: dict[str, Any] = {"profile_enc": blob}
                if bot_id:  # a log-only chat (no bot) never takes the customer from its bot
                    values["bot_id"] = bot_id
                if avatar_checked is not None:
                    values["avatar_checked"] = avatar_checked
                result = session.execute(
                    update(ChatbotCustomer)
                    .where(ChatbotCustomer.id == row.id, ChatbotCustomer.profile_enc == before)
                    .values(**values, updated_at=utcnow())
                    .execution_options(synchronize_session=False)
                )
                done = int(getattr(result, "rowcount", 0) or 0)
                if done:
                    return current
        raise ConflictError("the customer's profile keeps changing; try again")

    def _profile_of(self, blob: str | None) -> dict[str, Any]:
        if not blob:
            return {}
        try:
            data = json.loads(self._dec(blob) or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _merge_profile(current: dict[str, Any], changes: dict[str, Any]) -> None:
        for key, value in changes.items():
            if key == "rules":
                rules = [
                    re.sub(r"\s+", " ", str(x)).strip()[:300]
                    for x in (value if isinstance(value, list) else [])
                ]
                rules = [x for x in rules if x][:MAX_CUSTOMER_RULES]
                if rules:
                    current["rules"] = rules
                else:
                    current.pop("rules", None)
                continue
            if key == "name_owner_at":
                # A time outside 2000..2100 is never kept (v0.1.17): it broke the whole list.
                stamp = stamp_ms(value) if isinstance(value, int) else None
                if stamp is not None:
                    current[key] = stamp
                else:
                    current.pop(key, None)
                continue
            if key in (
                "name_sync_tries",
                "name_sync_failed_at",
                "name_sync_revived",
            ):
                number = value if isinstance(value, int) and not isinstance(value, bool) else 0
                if number > 0:
                    current[key] = number
                else:
                    current.pop(key, None)
                continue
            if key in ("name_owner", "name_alias_seen"):
                # The owner's name for this person (v0.1.16): untrusted text, kept clean.
                text = clean_name(value)[:CUSTOMER_NAME_MAX]
                if text:
                    current[key] = text
                else:
                    current.pop(key, None)
                continue
            if key in ("name_sync", "name_sync_reason"):
                text = re.sub(r"[^a-z_]", "", str(value or ""))[:40]
                if key == "name_sync" and text not in SYNC_STATES:
                    text = ""
                if text:
                    current[key] = text
                else:
                    current.pop(key, None)
                continue
            if key in (
                "name", "xung_ho", "xung_ho_from", "notes", "gioi_tinh", "do_tuoi", "phone",
                "email",
            ):  # fmt: skip
                text = re.sub(r"\s+", " ", str(value or "")).strip()
                limit = 1500 if key == "notes" else 120 if key == "email" else 60
                if text:
                    current[key] = text[:limit]
                else:
                    current.pop(key, None)

    def private_profiles(self, account_id: str) -> dict[str, tuple[str, dict[str, Any]]]:
        """Every person of this account Eve has a 1:1 chat with: chat id -> (bot id, profile).
        Read by the Zalo alias round (v0.1.16), at most every 15 minutes."""
        with self._db.session() as session:
            chats = session.execute(
                select(ChatbotChat.chat_id, ChatbotChat.bot_id).where(
                    ChatbotChat.account_id == account_id, ChatbotChat.chat_type == "private"
                )
            ).all()
            rows = {
                r.sender_id: r
                for r in session.scalars(
                    select(ChatbotCustomer).where(ChatbotCustomer.account_id == account_id)
                )
            }
            out: dict[str, tuple[str, dict[str, Any]]] = {}
            for chat_id, bot_id in chats:
                row = rows.get(chat_id)
                data: Any = {}
                if row is not None:
                    try:
                        data = json.loads(self._dec(row.profile_enc) or "{}")
                    except ValueError:
                        data = {}
                out[chat_id] = (bot_id or "", data if isinstance(data, dict) else {})
            return out

    def _private_chats(self, account_id: str, only: str | None = None) -> list[tuple[str, str]]:
        """(chat id, bot id) of this account's 1:1 chats; ``only``: that person's alone."""
        with self._db.session() as session:
            stmt = select(ChatbotChat.chat_id, ChatbotChat.bot_id).where(
                ChatbotChat.account_id == account_id, ChatbotChat.chat_type == "private"
            )
            if only is not None:
                stmt = stmt.where(ChatbotChat.chat_id == only)
            return [(str(c), str(b or "")) for c, b in session.execute(stmt).all()]

    def apply_zalo_aliases(
        self,
        account_id: str,
        aliases: dict[str, str],
        update_ms: int | None,
        now_ms: int,
        only: str | None = None,
        *,
        complete: bool = True,
    ) -> int:
        """Zalo's friend aliases into the owner's names of this account's 1:1 chats (v0.1.16):
        ``aliases`` is the whole list (or, with ``only``, that person's; only that profile is
        read). Returns how many names changed. Last write wins
        (eve.chatbots.names.zalo_alias_change); each person is read, decided and saved as one
        step (QA S6). A list the sidecar had to cut (``complete`` False) says nothing about a
        friend missing from it, so that friend's name is left alone (QA S7)."""
        changed = 0
        for chat_id, bot_id in self._private_chats(account_id, only):
            if not complete and chat_id not in aliases:
                continue
            alias = aliases.get(chat_id, "")
            decided: list[dict[str, Any]] = []

            def decide(
                profile: dict[str, Any], alias: str = alias, decided: list[Any] = decided
            ) -> dict[str, Any] | None:
                change = zalo_alias_change(profile, alias, update_ms, now_ms)
                decided[:] = [change] if change is not None else []
                return change

            self.change_profile(bot_id, account_id, chat_id, decide)
            if decided and "name_owner" in decided[0]:
                changed += 1
        return changed

    def pending_names(
        self, account_id: str, limit: int, now_ms: int | None = None
    ) -> list[tuple[str, str, str, int]]:
        """Names set in Eve still waiting to reach Zalo: (chat id, bot id, name, tries). A name
        that ``failed`` is tried once more after ``FAILED_RETRY_MS``, at most
        ``FAILED_REVIVALS`` times (QA S2): an account logged out for a day gets its names out
        when it is back, and a name Zalo keeps not taking is not tried forever."""
        out = []
        for chat_id, (bot_id, profile) in self.private_profiles(account_id).items():
            sync = profile.get("name_sync")
            tries = profile.get("name_sync_tries")
            tries = tries if isinstance(tries, int) else 0
            if sync == "failed" and now_ms is not None:
                failed_at = profile.get("name_sync_failed_at")
                # A name that failed before this field existed is due now (QA re-check).
                failed_at = failed_at if isinstance(failed_at, int) else 0
                revived = profile.get("name_sync_revived")
                revived = revived if isinstance(revived, int) else 0
                if now_ms - failed_at >= FAILED_RETRY_MS and revived < FAILED_REVIVALS:
                    out.append((chat_id, bot_id, str(profile.get("name_owner") or ""),
                                MAX_TRIES - 1))  # fmt: skip  # one more try
            elif sync == "pending":
                out.append((chat_id, bot_id, str(profile.get("name_owner") or ""), tries))
            if len(out) >= limit:
                break
        return out

    def customers(self, bot_id: str, *, limit: int = 500) -> list[dict[str, Any]]:
        with self._db.session() as session:
            rows = session.scalars(
                select(ChatbotCustomer)
                .where(ChatbotCustomer.bot_id == bot_id)
                .order_by(ChatbotCustomer.updated_at.desc())
                .limit(limit)
            ).all()
            out = []
            for r in rows:
                try:
                    data = json.loads(self._dec(r.profile_enc) or "{}")
                except ValueError:
                    data = {}
                out.append(
                    {
                        "account_id": r.account_id,
                        "sender_id": r.sender_id,
                        "profile": profile_out(data) if isinstance(data, dict) else {},
                        "updated_at": r.updated_at,
                    }
                )
            return out

    def export_customer(self, bot_id: str, account_id: str, sender_id: str) -> dict[str, Any]:
        """Everything kept about one person (Q5: export per customer)."""
        profile = self.profile(account_id, sender_id)
        profile.pop("_avatar_checked", None)
        with self._db.session() as session:
            rows = session.scalars(
                select(ChatbotMessage)
                .where(
                    ChatbotMessage.bot_id == bot_id,
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.chat_id == sender_id,
                )
                .order_by(ChatbotMessage.at)
            ).all()
            said = session.scalars(
                select(ChatbotMessage)
                .where(
                    ChatbotMessage.bot_id == bot_id,
                    ChatbotMessage.account_id == account_id,
                    ChatbotMessage.sender_id == sender_id,
                    ChatbotMessage.chat_id != sender_id,
                )
                .order_by(ChatbotMessage.at)
            ).all()
            messages = [
                {
                    "at": r.at.isoformat(),
                    "chat_id": r.chat_id,
                    "direction": r.direction,
                    "text": self._dec(r.text_enc),
                }
                for r in [*rows, *said]
            ]
        self._audit.record(
            "chatbot.customer.export", "success", actor="owner", target=bot_id,
            details={"account": account_id},
        )  # fmt: skip
        return {
            "account_id": account_id,
            "sender_id": sender_id,
            "profile": profile,
            "messages": messages,
        }

    @staticmethod
    def _comment_chats(session: Session, bot_id: str, account_id: str, sender_id: str) -> list[str]:
        """The comment threads where this person is the only one who wrote to the bot."""
        wrote = (
            ChatbotMessage.bot_id == bot_id,
            ChatbotMessage.account_id == account_id,
            ChatbotMessage.direction == "in",
        )
        threads = set(
            session.scalars(
                select(ChatbotMessage.chat_id).where(*wrote, ChatbotMessage.sender_id == sender_id)
            )
        )
        threads = {c for c in threads if c.startswith(COMMENT_CHATS)}
        return sorted(
            chat_id
            for chat_id in threads
            if session.scalars(
                select(ChatbotMessage.id).where(
                    *wrote,
                    ChatbotMessage.chat_id == chat_id,
                    ChatbotMessage.sender_id != sender_id,
                )
            ).first()
            is None
        )

    def erase_customer(
        self, bot_id: str, account_id: str, sender_id: str, *, actor: str
    ) -> dict[str, int]:
        """Delete one person's profile, private chat and messages in groups (Q5), and the public
        comment threads nobody else wrote in (the bot's answers there name or quote them)."""
        with self._db.session() as session:
            alone = self._comment_chats(session, bot_id, account_id, sender_id)
            counts = {
                "profile": _count(
                    session.execute(
                        delete(ChatbotCustomer).where(
                            ChatbotCustomer.account_id == account_id,
                            ChatbotCustomer.sender_id == sender_id,
                        )
                    )
                ),
                "messages": _count(
                    session.execute(
                        delete(ChatbotMessage).where(
                            ChatbotMessage.bot_id == bot_id,
                            ChatbotMessage.account_id == account_id,
                            ChatbotMessage.chat_id.in_([sender_id, *alone])
                            | (ChatbotMessage.sender_id == sender_id),
                        )
                    )
                ),
                "events": _count(
                    session.execute(
                        delete(ChatbotEvent).where(
                            ChatbotEvent.bot_id == bot_id,
                            ChatbotEvent.account_id == account_id,
                            ChatbotEvent.chat_id.in_([sender_id, *alone]),
                        )
                    )
                ),
            }
            # Their picture as a member of groups goes too (v0.1.8).
            session.execute(
                delete(ChatbotMemberAvatar).where(
                    ChatbotMemberAvatar.account_id == account_id,
                    ChatbotMemberAvatar.member_id == sender_id,
                )
            )
            ids = list(
                session.scalars(
                    select(ChatbotChat.id).where(
                        ChatbotChat.account_id == account_id,
                        ChatbotChat.chat_id.in_([sender_id, *alone]),
                    )
                )
            )
            _delete_chat_rows(session, ids)
            counts["chats"] = len(ids)
        self._audit.record(
            "chatbot.customer.erase", "success", actor=actor, target=bot_id, details=counts
        )
        return counts

    # ------------------------------------------------------------------ log
    def log(
        self,
        bot_id: str,
        kind: str,
        reason: str = "",
        *,
        account_id: str = "",
        chat_id: str = "",
        text: str = "",
    ) -> None:
        with self._db.session() as session:
            session.add(
                ChatbotEvent(
                    bot_id=bot_id,
                    kind=kind[:12],
                    account_id=account_id[:16],
                    chat_id=chat_id[:128],
                    reason=reason[:200],
                    text_enc=self._enc(text[:1000]),
                )
            )
            session.flush()
            total = session.scalar(
                select(func.count()).select_from(ChatbotEvent).where(ChatbotEvent.bot_id == bot_id)
            )
            if total and total > KEEP_EVENTS:
                old = session.scalars(
                    select(ChatbotEvent.id)
                    .where(ChatbotEvent.bot_id == bot_id)
                    .order_by(ChatbotEvent.id)
                    .limit(total - KEEP_EVENTS)
                ).all()
                session.execute(delete(ChatbotEvent).where(ChatbotEvent.id.in_(old)))

    def events(
        self, bot_id: str, *, kinds: tuple[str, ...] = (), limit: int = 100, open_only: bool = False
    ) -> list[EventView]:
        with self._db.session() as session:
            query = select(ChatbotEvent).where(ChatbotEvent.bot_id == bot_id)
            if kinds:
                query = query.where(ChatbotEvent.kind.in_(kinds))
            if open_only:
                query = query.where(ChatbotEvent.resolved.is_(False))
            rows = session.scalars(query.order_by(ChatbotEvent.id.desc()).limit(limit)).all()
            return [
                EventView(
                    id=r.id,
                    bot_id=r.bot_id,
                    kind=r.kind,
                    account_id=r.account_id,
                    chat_id=r.chat_id,
                    reason=r.reason,
                    text=self._dec(r.text_enc),
                    resolved=r.resolved,
                    at=r.at,
                )
                for r in rows
            ]

    def resolve_event(self, bot_id: str, event_id: int) -> None:
        with self._db.session() as session:
            row = session.get(ChatbotEvent, event_id)
            if row is None or row.bot_id != bot_id:
                raise NotFoundError("event not found")
            row.resolved = True

    def stats(self, bot_id: str, *, days: int = 7) -> dict[str, int]:
        since = utcnow() - timedelta(days=days)
        with self._db.session() as session:
            rows = session.execute(
                select(ChatbotEvent.kind, func.count())
                .where(ChatbotEvent.bot_id == bot_id, ChatbotEvent.at >= since)
                .group_by(ChatbotEvent.kind)
            ).all()
            return {str(kind): int(count) for kind, count in rows}
