# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tables of the Chatbot page (v0.0.3 Đợt 3, 3A), in the Brain's own database.

A bot belongs to the Brain it was made in and points to one Trợ lý (its slug); it never copies
the Trợ lý's text, so editing the Trợ lý changes the bot at once (as in ma_nguon-mau). Its
channel accounts (a Telegram bot token, a Zalo personal account) are separate rows: a bot may
serve several accounts, an account serves one bot. Tokens live in the secret store.

What outside people write is personal data (Q5 of the Đợt 3 questions; Decree 13/2023/NĐ-CP;
ISO/IEC 27001:2022 A.5.34): message text, customer profiles and the questions a bot could not
answer are encrypted with the Brain's key, kept until the owner deletes them, and can be
exported or erased per customer.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from eve.core.db import Base, utcnow


class Chatbot(Base):
    """One bot of this Brain."""

    __tablename__ = "chatbots"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    #: Folder of the bot's own documents: ``chatbot/<slug>/`` (Đợt 3 Q1).
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    icon: Mapped[str] = mapped_column(String(40), default="headset")
    #: The Trợ lý this bot speaks as.
    agent_slug: Mapped[str] = mapped_column(String(64))
    #: A new bot is always OFF: switching it on is a conscious click (as in ma_nguon-mau).
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Who the bot answers: all (every chat), nhom (anyone in private, chosen groups), chon
    #: (only chosen people and groups).
    audience: Mapped[str] = mapped_column(String(8), default="nhom")
    #: When the bot speaks in a group: mention, always, auto (Tự đánh giá, Bộ phán xử 3C).
    reply_when: Mapped[str] = mapped_column(String(8), default="mention")
    #: suggest (Chỉ đọc), read_docs (Đọc tài liệu), auto (Được ghi), full (Toàn quyền).
    level: Mapped[str] = mapped_column(String(10), default="suggest")
    #: When the owner confirmed the risks of the level and of "every chat" (audit trail).
    risk_ack_at: Mapped[datetime | None] = mapped_column(default=None)
    #: JSON lists of chat ids.
    groups: Mapped[str] = mapped_column(Text, default="[]")
    people: Mapped[str] = mapped_column(Text, default="[]")
    blocked: Mapped[str] = mapped_column(Text, default="[]")
    #: Zalo labels the bot stays out of (family, friends), JSON list.
    skip_labels: Mapped[str] = mapped_column(Text, default="[]")
    #: Giờ trực: JSON {"from": "08:00", "to": "21:00", "days": [0..6]}; "{}" = all day.
    hours: Mapped[str] = mapped_column(Text, default="{}")
    #: Minutes the bot stays out of a chat after the owner wrote there by hand; None = 10 and
    #: groups stay silent meanwhile (the sample's default), 0 = never yields.
    yield_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    #: Seconds a private chat waits for the customer to finish typing.
    quiet_wait_s: Mapped[int] = mapped_column(Integer, default=5)
    #: "Đang soạn tin" in groups once the bot decided to answer.
    group_typing: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    #: Guess how to address a customer from the profile picture (Q6: on by default).
    avatar_hint: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    #: Keep a profile per customer (name, Xưng hô, notes) for the bot's prompt (Q6).
    customer_profile: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    #: Zalo personal: accept incoming friend requests and hand their introduction to the bot
    #: (3B, ma_nguon-mau ``nhan_ket_ban``: off by default).
    accept_friends: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: Bộ phán xử (3C): other names people call the bot by in groups (JSON list, max 10), and
    #: the "chủ bot" ids of people who may teach it there (JSON list, max 20).
    judge_aliases: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    judge_trainers: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    #: May read Eve's own user guide to answer (off by default: only for the bot that supports
    #: Eve's own customers; the guide holds setup and admin text).
    use_guide: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: May send the links of the list "Tài liệu gửi cho khách" (v0.1.35; off by default).
    send_links: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ChatbotAccount(Base):
    """A channel account a bot answers on (the "Kênh" tab)."""

    __tablename__ = "chatbot_accounts"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    #: telegram or zalo_personal.
    channel: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(60))
    #: Telegram: the bot's username; Zalo personal: the sidecar account id.
    external_id: Mapped[str] = mapped_column(String(128), default="")
    #: Telegram: the bot's numeric id (to tell replies to this bot from replies to others).
    external_uid: Mapped[str] = mapped_column(String(64), default="")
    bot_id: Mapped[str | None] = mapped_column(String(16), default=None, index=True)
    #: Telegram getUpdates offset.
    poll_offset: Mapped[int] = mapped_column(Integer, default=0)
    #: Zalo personal: the last entry cursor read from the sidecar.
    cursor: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    last_ok_at: Mapped[datetime | None] = mapped_column(default=None)
    #: "Không cần bot" (3B Kênh tab): the account only logs its chats, on purpose.
    no_bot: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotChat(Base):
    """A conversation of the Hộp thư: one chat of one channel account, with the bot on duty
    there (``bot_id`` "" when the account has no bot: "Chỉ ghi lại")."""

    __tablename__ = "chatbot_chats"
    # AUTOINCREMENT: row ids of deleted conversations are never reused (security review 3B).
    __table_args__ = (
        UniqueConstraint("bot_id", "account_id", "chat_id", name="uq_chatbot_chat"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16), index=True)
    account_id: Mapped[str] = mapped_column(String(16))
    chat_id: Mapped[str] = mapped_column(String(128))
    #: private, group, or comment (a public thread under a Page's post, v0.1.3).
    chat_type: Mapped[str] = mapped_column(String(8), default="private")
    title: Mapped[str] = mapped_column(String(200), default="")
    #: Waiting for the owner's "Cho phép" (a group, or a person when the audience is "chon").
    pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    pending_count: Mapped[int] = mapped_column(Integer, default=0)
    #: "Bỏ qua": off the queue until someone calls the bot there again.
    ignored: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    last_customer_at: Mapped[datetime | None] = mapped_column(default=None)
    last_bot_at: Mapped[datetime | None] = mapped_column(default=None)
    #: The owner wrote here by hand (same Zalo nick): the bot yields for a while.
    last_owner_at: Mapped[datetime | None] = mapped_column(default=None)
    #: Who answers (3B): ai (the bot), draft (the bot writes, the owner approves), human (the
    #: owner took over: the bot stays silent until handed back).
    mode: Mapped[str] = mapped_column(String(8), default="ai", server_default="ai")
    #: A customer waits for an answer (their message was the last, private or bot called).
    waiting: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    unread: Mapped[int] = mapped_column(Integer, default=0)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: "Chặn": the bot never answers, the chat leaves the list (on Zalo also blocked there).
    blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    #: The owner's note about this customer (Thông tin panel), encrypted.
    note_enc: Mapped[str] = mapped_column(Text, default="")
    #: JSON {"text", "instruction", "for_id", "at"} of the reply waiting for approval, encrypted.
    draft_enc: Mapped[str] = mapped_column(Text, default="")
    last_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    #: The last message, shortened, for the list (encrypted).
    last_preview_enc: Mapped[str] = mapped_column(Text, default="")
    #: in, out or owner.
    last_direction: Mapped[str] = mapped_column(String(8), default="")
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    #: The last message id the customer-profile writer has read (private chats only).
    profile_read_id: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotAvatar(Base):
    """The small picture of a conversation (a group's photo or a contact's avatar, v0.1.5), kept
    so the chat list shows it: the browser may not load pictures from other sites (CSP), so Eve
    fetches it once, keeps it encrypted here and serves it itself. One row per conversation; it is
    deleted with the conversation."""

    __tablename__ = "chatbot_avatars"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_row_id: Mapped[int] = mapped_column(Integer, unique=True)
    mime: Mapped[str] = mapped_column(String(40), default="")
    #: The picture, base64, encrypted ("" until one was fetched).
    data_enc: Mapped[str] = mapped_column(Text, default="")
    fetched_at: Mapped[datetime | None] = mapped_column(default=None)
    #: The last failed fetch (the next try waits a few hours).
    failed_at: Mapped[datetime | None] = mapped_column(default=None)


class ChatbotMemberAvatar(Base):
    """The small picture of a person who writes in a group chat (v0.1.8), kept like the picture of a
    conversation (ChatbotAvatar): fetched once, encrypted, served by Eve. One row per channel
    account and member; deleted with the account or when the owner erases that person's data."""

    __tablename__ = "chatbot_member_avatars"
    __table_args__ = (UniqueConstraint("account_id", "member_id", name="uq_chatbot_member_avatar"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(16))
    member_id: Mapped[str] = mapped_column(String(128))
    mime: Mapped[str] = mapped_column(String(40), default="")
    #: The picture, base64, encrypted ("" until one was fetched).
    data_enc: Mapped[str] = mapped_column(Text, default="")
    fetched_at: Mapped[datetime | None] = mapped_column(default=None)
    #: The last failed fetch (the next try waits a few hours).
    failed_at: Mapped[datetime | None] = mapped_column(default=None)


class ChatbotMessage(Base):
    """One message of a bot's chat (customer, bot or owner), text encrypted."""

    __tablename__ = "chatbot_messages"
    __table_args__ = (
        Index("ix_chatbot_messages_chat", "bot_id", "account_id", "chat_id", "at"),
        Index("ix_chatbot_messages_msg", "account_id", "msg_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16))
    account_id: Mapped[str] = mapped_column(String(16))
    chat_id: Mapped[str] = mapped_column(String(128))
    #: in (customer), out (bot), owner (the owner by hand).
    direction: Mapped[str] = mapped_column(String(8))
    sender_id: Mapped[str] = mapped_column(String(128), default="")
    sender_name: Mapped[str] = mapped_column(String(100), default="")
    text_enc: Mapped[str] = mapped_column(Text, default="")
    #: text, image, file... as the channel says.
    kind: Mapped[str] = mapped_column(String(16), default="text")
    msg_id: Mapped[str] = mapped_column(String(128), default="")
    error: Mapped[str] = mapped_column(String(300), default="")
    #: Why the bot stayed silent after this customer message (3B "Bot im: lý do").
    skip_reason: Mapped[str] = mapped_column(String(40), default="")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotCustomer(Base):
    """What a bot knows about one outside person (Q6): name, Xưng hô and notes, encrypted."""

    __tablename__ = "chatbot_customers"
    __table_args__ = (UniqueConstraint("account_id", "sender_id", name="uq_chatbot_customer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16), index=True)
    account_id: Mapped[str] = mapped_column(String(16))
    sender_id: Mapped[str] = mapped_column(String(128))
    #: JSON {"name", "xung_ho", "xung_ho_from", "notes"}, encrypted.
    profile_enc: Mapped[str] = mapped_column(Text, default="")
    avatar_checked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class ChatbotEvent(Base):
    """The bot's log: answered, stayed silent (and why), failed, stuck ("Bot bí")."""

    __tablename__ = "chatbot_events"
    __table_args__ = (Index("ix_chatbot_events_bot_at", "bot_id", "at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16))
    #: answer, skip, error, stuck, approval, pending.
    kind: Mapped[str] = mapped_column(String(12))
    account_id: Mapped[str] = mapped_column(String(16), default="")
    chat_id: Mapped[str] = mapped_column(String(128), default="")
    reason: Mapped[str] = mapped_column(String(200), default="")
    #: The customer's question (for "Bot bí"), encrypted; "" for other kinds.
    text_enc: Mapped[str] = mapped_column(Text, default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotTag(Base):
    """A tag of the Hộp thư (the owner's own words and colour)."""

    __tablename__ = "chatbot_tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(12), default="gray")
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotChatTag(Base):
    """A tag on one conversation."""

    __tablename__ = "chatbot_chat_tags"

    chat_row_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tag_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotAgentNote(Base):
    """One line of "Bàn với Trợ lý" about a customer: what the owner asked and what the
    Trợ lý answered, encrypted (only the owner sees it)."""

    __tablename__ = "chatbot_agent_notes"
    __table_args__ = (Index("ix_chatbot_agent_notes_chat", "chat_row_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_row_id: Mapped[int] = mapped_column(Integer)
    #: owner or agent.
    role: Mapped[str] = mapped_column(String(8))
    text_enc: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotLink(Base):
    """A Google Doc link the owner allowed one bot to send to customers (v0.1.35).

    Only the owner writes it (the bot page). The bot never types a link: it names an ``id`` and
    Eve puts the link in. ``url`` always points to the latest saved version of the document."""

    __tablename__ = "chatbot_links"
    __table_args__ = (
        UniqueConstraint("bot_id", "file_id", name="uq_chatbot_link"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(ForeignKey("chatbots.id", ondelete="CASCADE"), index=True)
    #: What the owner calls it (the bot sees it too).
    name: Mapped[str] = mapped_column(String(100))
    #: When the bot should send it: "khi ứng viên xin mô tả công việc".
    when_text: Mapped[str] = mapped_column(String(300), default="")
    #: The link as Eve sends it (docs.google.com or drive.google.com only).
    url: Mapped[str] = mapped_column(String(400))
    #: The id inside the link: one document is listed once per bot.
    file_id: Mapped[str] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChatbotLinkSend(Base):
    """One link sent in one chat: the limits (no repeat in 10 minutes, 10 a day) read it."""

    __tablename__ = "chatbot_link_sends"
    __table_args__ = (
        Index("ix_chatbot_link_sends_chat", "bot_id", "account_id", "chat_id", "at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[str] = mapped_column(String(16))
    account_id: Mapped[str] = mapped_column(String(16))
    chat_id: Mapped[str] = mapped_column(String(128))
    #: Kept when the owner removes the link from the list, so the day's count stays true.
    link_id: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(default=utcnow)
