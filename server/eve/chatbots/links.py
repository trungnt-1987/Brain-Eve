# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The links a chatbot may send to customers (v0.1.35): the list "Tài liệu gửi cho khách".

Only the owner fills the list (the bot page). A link is rebuilt from the document id found in
the address, so a pasted address cannot carry anything else (a tracker, a redirect, another
host). The bot never types a link: it names an ``id`` and Eve puts the link in.

Limits (ISO/IEC 27001:2022 A.8.12, A.5.14): at most 2 links in one answer, no link twice to one
chat within 10 minutes, at most 10 links a day to one chat. Private chats only.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select

from eve.chatbots.models import ChatbotLink, ChatbotLinkSend
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.documents.markdown import plain_text
from eve.documents.models import GoogleDocMade
from eve.providers.base import ToolSpec
from eve.security.audit import AuditLog

MAX_LINKS_PER_BOT = 20
MAX_PER_ANSWER = 2
REPEAT_WAIT = timedelta(minutes=10)
DAY = timedelta(hours=24)
MAX_PER_DAY = 10
#: Rows of what was sent are only needed for the day's count.
KEEP_SENDS = timedelta(days=3)
NAME_MAX = 100
WHEN_MAX = 300

_ID = r"[A-Za-z0-9_-]{10,120}"
_U = r"(?:u/\d{1,2}/)?"
_TAIL = r"(?:[/?#].*)?$"
_ADDRESSES = (
    (re.compile(rf"^https://docs\.google\.com/document/{_U}d/({_ID}){_TAIL}"), "document"),
    (re.compile(rf"^https://docs\.google\.com/spreadsheets/{_U}d/({_ID}){_TAIL}"), "sheet"),
    (re.compile(rf"^https://docs\.google\.com/presentation/{_U}d/({_ID}){_TAIL}"), "slides"),
    (re.compile(rf"^https://drive\.google\.com/file/{_U}d/({_ID}){_TAIL}"), "file"),
    (re.compile(rf"^https://drive\.google\.com/drive/{_U}folders/({_ID}){_TAIL}"), "folder"),
    (re.compile(rf"^https://drive\.google\.com/open\?(?:[^#\s]*&)?id=({_ID})(?:[&#].*)?$"), "file"),
)
_BUILD = {
    "document": "https://docs.google.com/document/d/{id}/edit?usp=sharing",
    "sheet": "https://docs.google.com/spreadsheets/d/{id}/edit?usp=sharing",
    "slides": "https://docs.google.com/presentation/d/{id}/edit?usp=sharing",
    "file": "https://drive.google.com/file/d/{id}/view?usp=sharing",
    "folder": "https://drive.google.com/drive/folders/{id}?usp=sharing",
}
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\u200e\u200f\u2028\u2029]")


#: Channels whose customers get a link as plain text (v0.1.35).
LINK_CHANNELS = frozenset({"messenger", "zalo_personal"})
LINK_TOOL = "gui_link"


def link_tool(ids: list[int]) -> ToolSpec:
    """The one tool of the bot: it names a link by its number, never writes an address."""
    return ToolSpec(
        LINK_TOOL,
        "Gửi cho khách link của một tài liệu trong danh sách. Link được gửi ngay sau câu trả "
        "lời của bạn. Chỉ gọi khi khách cần đúng tài liệu đó. Không tự viết đường link.",
        {
            "type": "object",
            "properties": {"id": {"type": "integer", "enum": ids}},
            "required": ["id"],
        },
    )


# An address of any kind: with a scheme (also ``hxxps``, ``https ://``, ``ftp:``, ``mailto:``),
# ``www.``, or a bare name with a dot and a suffix of letters (``bit.ly/x``, ``t.me/x``).
_SCHEME = re.compile(r"(?i)\b(?:[a-z][a-z0-9+.-]{1,12}\s?:\s?//|mailto:|www\.)\S*")
_BARE = re.compile(
    r"(?i)(?<![\w@.-])(?:[a-z0-9](?:[a-z0-9-]{0,60}[a-z0-9])?\.)+[a-z]{2,24}\b(?:/\S*)?"
)
_MARKDOWN_LINK = re.compile(r"\[([^\]\n]{0,300})\]\(\s*([^)\n]{0,2000})\)")
#: Suffixes that make a name with a dot an address even without a path. A word with a dot and
#: no space after it ("xong.Ok") is a typo, not an address, so other suffixes need a path.
_SUFFIXES = frozenset(
    {
        "com",
        "net",
        "org",
        "vn",
        "me",
        "ly",
        "io",
        "co",
        "info",
        "xyz",
        "app",
        "link",
        "gl",
        "to",
        "cc",
        "tk",
        "ru",
        "cn",
        "edu",
        "gov",
        "biz",
        "site",
        "online",
        "shop",
        "top",
        "store",
        "club",
        "page",
        "dev",
        "ai",
        "fb",
        "be",
        "ms",
        "gd",
        "id",
        "us",
        "uk",
        "eu",
        "in",
        "jp",
        "kr",
        "th",
        "sg",
        "tv",
        "ws",
        "im",
        "sh",
    }
)


def _bare(found: re.Match[str]) -> str:
    name = found.group(0)
    suffix = name.split("/", 1)[0].rsplit(".", 1)[-1].lower()
    return "" if "/" in name or suffix in _SUFFIXES else name


def _strip(text: str) -> str:
    text = _MARKDOWN_LINK.sub(lambda m: m.group(1), text)  # keep the label of [label](address)
    text = _SCHEME.sub("", text)
    text = _BARE.sub(_bare, text)
    return re.sub(r"\(\s*\)|\[\s*\]", "", text)


def strip_addresses(text: str) -> str:
    """The text without any web address: a bot with a list of links sends only those of the
    list, so one the Model wrote itself (or was talked into) never reaches a customer.
    Full-width letters count as ordinary ones when looking for an address, but a text without
    an address keeps its own letters (``m²`` stays ``m²``)."""
    plain = unicodedata.normalize("NFKC", text)
    for candidate in (text, plain):
        if (cut := _strip(candidate)) != candidate:
            return re.sub(r"[ \t]{2,}", " ", cut).strip()
    return text


def link_text(view: LinkView) -> str:
    """The message that carries one link."""
    return f"{view.name}: {view.url}"


class InvalidLinkError(EveError):
    """The link or its name is not acceptable (shown to the owner)."""

    status_code = 400
    code = "invalid_link"


def parse_link(address: str) -> tuple[str, str]:
    """``(document id, link as Eve sends it)`` for an address of Google Docs or Drive.

    Anything else (another host, ``http``, a user name in the address, a port) is refused."""
    text = (address or "").strip()
    if len(text) > 600 or _CONTROL.search(text) or " " in text:
        raise InvalidLinkError("Địa chỉ không hợp lệ.")
    for pattern, kind in _ADDRESSES:
        found = pattern.match(text)
        if found:
            file_id = found.group(1)
            return file_id, _BUILD[kind].format(id=file_id)
    raise InvalidLinkError(
        "Chỉ nhận địa chỉ Google Docs, Sheets, Slides hoặc Drive (https://docs.google.com/… "
        "hoặc https://drive.google.com/…). Mở tài liệu, bấm Chia sẻ rồi Sao chép link để lấy "
        "đúng địa chỉ."
    )


def _text(value: str, limit: int, what: str, *, required: bool) -> str:
    text = plain_text(value or "", limit + 1)
    if required and not text:
        raise InvalidLinkError(f"{what} không được để trống.")
    if len(text) > limit:
        raise InvalidLinkError(f"{what} dài tối đa {limit} ký tự.")
    return text


@dataclass(frozen=True)
class LinkView:
    id: int
    bot_id: str
    name: str
    when_text: str
    url: str
    file_id: str
    enabled: bool
    created_at: datetime | None = None

    @classmethod
    def of(cls, row: ChatbotLink) -> LinkView:
        return cls(
            id=row.id,
            bot_id=row.bot_id,
            name=row.name,
            when_text=row.when_text,
            url=row.url,
            file_id=row.file_id,
            enabled=row.enabled,
            created_at=row.created_at,
        )


class LinkStore:
    def __init__(self, db: Database, audit: AuditLog) -> None:
        self._lock = threading.Lock()
        self._db = db
        self._audit = audit

    def all(self, bot_id: str, *, enabled_only: bool = False) -> list[LinkView]:
        query = select(ChatbotLink).where(ChatbotLink.bot_id == bot_id).order_by(ChatbotLink.id)
        if enabled_only:
            query = query.where(ChatbotLink.enabled.is_(True))
        with self._db.session() as session:
            return [LinkView.of(r) for r in session.scalars(query)]

    def made_docs(self, limit: int = 50) -> list[dict[str, str]]:
        """The Google Docs Eve made, newest first: what the owner picks from."""
        with self._db.session() as session:
            rows = session.scalars(
                select(GoogleDocMade)
                .where(GoogleDocMade.shared.is_(True))
                .order_by(GoogleDocMade.id.desc())
                .limit(limit)
            )
            return [{"title": r.title, "url": r.url} for r in rows]

    def add(self, bot_id: str, name: str, when_text: str, address: str, *, actor: str) -> LinkView:
        file_id, url = parse_link(address)
        row = ChatbotLink(
            bot_id=bot_id,
            name=_text(name, NAME_MAX, "Tên tài liệu", required=True),
            when_text=_text(when_text, WHEN_MAX, "Gửi khi nào", required=False),
            url=url,
            file_id=file_id,
        )
        with self._db.session() as session:
            count = session.scalar(
                select(func.count()).select_from(ChatbotLink).where(ChatbotLink.bot_id == bot_id)
            )
            if (count or 0) >= MAX_LINKS_PER_BOT:
                raise InvalidLinkError(f"Mỗi bot chỉ có tối đa {MAX_LINKS_PER_BOT} tài liệu.")
            taken = session.scalar(
                select(ChatbotLink.id).where(
                    ChatbotLink.bot_id == bot_id, ChatbotLink.file_id == file_id
                )
            )
            if taken is not None:
                raise ConflictError("Tài liệu này đã có trong danh sách của bot.")
            session.add(row)
            session.flush()
            view = LinkView.of(row)
        self._audit.record(
            "chatbot.link.add", "success", actor=actor, target=bot_id, details={"file": file_id}
        )
        return view

    def update(
        self,
        bot_id: str,
        link_id: int,
        *,
        name: str | None = None,
        when_text: str | None = None,
        enabled: bool | None = None,
        actor: str,
    ) -> LinkView:
        with self._db.session() as session:
            row = session.get(ChatbotLink, link_id)
            if row is None or row.bot_id != bot_id:
                raise NotFoundError("Không thấy tài liệu này.")
            if name is not None:
                row.name = _text(name, NAME_MAX, "Tên tài liệu", required=True)
            if when_text is not None:
                row.when_text = _text(when_text, WHEN_MAX, "Gửi khi nào", required=False)
            if enabled is not None:
                row.enabled = enabled
            session.flush()
            view = LinkView.of(row)
        self._audit.record(
            "chatbot.link.update", "success", actor=actor, target=bot_id, details={"id": link_id}
        )
        return view

    def remove(self, bot_id: str, link_id: int, *, actor: str) -> None:
        with self._db.session() as session:
            row = session.get(ChatbotLink, link_id)
            if row is None or row.bot_id != bot_id:
                raise NotFoundError("Không thấy tài liệu này.")
            session.delete(row)
        self._audit.record(
            "chatbot.link.remove", "success", actor=actor, target=bot_id, details={"id": link_id}
        )

    # ------------------------------------------------------------------ limits
    def claim(
        self, bot_id: str, account_id: str, chat_id: str, link_id: int, *, accepted: int
    ) -> tuple[str, int]:
        """Reserve one send of a link to a chat: ``("", row id)`` when it may go, or ``(why not,
        0)``. Checking and writing happen together under one lock, so two answers at the same
        time cannot both pass. ``accepted``: links already chosen for the same answer. The row
        counts at once; ``release`` takes it back when the answer never reaches the customer."""
        if accepted >= MAX_PER_ANSWER:
            return f"Mỗi câu trả lời chỉ gửi tối đa {MAX_PER_ANSWER} link.", 0
        with self._lock:
            now = utcnow()
            with self._db.session() as session:
                session.execute(
                    delete(ChatbotLinkSend).where(ChatbotLinkSend.at < now - KEEP_SENDS)
                )
                rows = session.execute(
                    select(ChatbotLinkSend.link_id, ChatbotLinkSend.at).where(
                        ChatbotLinkSend.bot_id == bot_id,
                        ChatbotLinkSend.account_id == account_id,
                        ChatbotLinkSend.chat_id == chat_id,
                        ChatbotLinkSend.at >= now - DAY,
                    )
                ).all()
                if any(lid == link_id and now - at < REPEAT_WAIT for lid, at in rows):
                    return "Link này vừa gửi cho khách trong 10 phút qua, không gửi lại.", 0
                if len(rows) >= MAX_PER_DAY:
                    return (
                        f"Đã gửi {MAX_PER_DAY} link cho khách này trong 24 giờ, không gửi thêm.",
                        0,
                    )
                row = ChatbotLinkSend(
                    bot_id=bot_id, account_id=account_id, chat_id=chat_id, link_id=link_id, at=now
                )
                session.add(row)
                session.flush()
                return "", row.id

    def release(self, row_ids: Iterable[int]) -> None:
        """The answer did not reach the customer: those sends do not count."""
        ids = list(row_ids)
        if ids:
            with self._db.session() as session:
                session.execute(delete(ChatbotLinkSend).where(ChatbotLinkSend.id.in_(ids)))

    def erase_chat(self, bot_id: str, account_id: str, chat_id: str) -> int:
        with self._db.session() as session:
            result = session.execute(
                delete(ChatbotLinkSend).where(
                    ChatbotLinkSend.bot_id == bot_id,
                    ChatbotLinkSend.account_id == account_id,
                    ChatbotLinkSend.chat_id == chat_id,
                )
            )
            return int(getattr(result, "rowcount", 0) or 0)
