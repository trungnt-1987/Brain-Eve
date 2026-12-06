# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/chatbots``: the Chatbot page (v0.0.3 Đợt 3, 3A). Owner only.

Customers' messages and profiles are personal data of other people, so every route here needs
the owner's session; a token is accepted once (add account) and never returned.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.chatbots.store import (
    CHANNEL_NAMES,
    LEVEL_NAMES,
    AccountView,
    BotView,
    ChatView,
    EventView,
)
from eve.core.errors import PermissionDeniedError

if TYPE_CHECKING:
    from eve.state import AppState

router = APIRouter(tags=["chatbots"])

BotPath = Annotated[str, Path(pattern=r"^bot_[0-9a-f]{12}$")]
AccountPath = Annotated[str, Path(pattern=r"^acc_[0-9a-f]{12}$")]
ChatId = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^-?[0-9A-Za-z_.:-]+$")]


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner manages chatbots")


class AccountOut(BaseModel):
    id: str
    channel: str
    channel_name: str
    label: str
    external_id: str
    bot_id: str | None
    last_error: str
    last_ok_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, view: AccountView) -> AccountOut:
        return cls(
            id=view.id,
            channel=view.channel,
            channel_name=CHANNEL_NAMES.get(view.channel, view.channel),
            label=view.label,
            external_id=view.external_id,
            bot_id=view.bot_id,
            last_error=view.last_error,
            last_ok_at=view.last_ok_at,
            created_at=view.created_at,
        )


class BotOut(BaseModel):
    id: str
    slug: str
    folder: str
    name: str
    icon: str
    agent_slug: str
    enabled: bool
    audience: str
    reply_when: str
    level: str
    level_name: str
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
    accept_friends: bool
    account_ids: list[str]
    pending: int = 0
    stuck: int = 0
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def of(cls, view: BotView, *, pending: int = 0, stuck: int = 0) -> BotOut:
        return cls(
            id=view.id,
            slug=view.slug,
            folder=view.folder,
            name=view.name,
            icon=view.icon,
            agent_slug=view.agent_slug,
            enabled=view.enabled,
            audience=view.audience,
            reply_when=view.reply_when,
            level=view.level,
            level_name=LEVEL_NAMES.get(view.level, view.level),
            groups=view.groups,
            people=view.people,
            blocked=view.blocked,
            skip_labels=view.skip_labels,
            hours=view.hours,
            yield_minutes=view.yield_minutes,
            quiet_wait_s=view.quiet_wait_s,
            group_typing=view.group_typing,
            avatar_hint=view.avatar_hint,
            customer_profile=view.customer_profile,
            accept_friends=view.accept_friends,
            account_ids=[a.id for a in view.accounts],
            pending=pending,
            stuck=stuck,
            created_at=view.created_at,
            updated_at=view.updated_at,
        )


class ChatbotList(BaseModel):
    bots: list[BotOut]
    accounts: list[AccountOut]


class BotIn(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    agent_slug: str | None = Field(default=None, max_length=64)
    icon: str | None = Field(default=None, max_length=40)
    audience: Literal["all", "nhom", "chon"] | None = None
    reply_when: Literal["mention", "always", "auto"] | None = None
    level: Literal["suggest", "read_docs", "auto", "full"] | None = None
    risk_ack: bool = False
    groups: list[ChatId] | None = Field(default=None, max_length=500)
    people: list[ChatId] | None = Field(default=None, max_length=2000)
    blocked: list[ChatId] | None = Field(default=None, max_length=2000)
    skip_labels: list[Annotated[str, Field(max_length=100)]] | None = Field(
        default=None, max_length=50
    )
    hours: dict[str, Any] | None = None
    yield_minutes: int | None = Field(default=None, ge=0, le=240)
    clear_yield: bool = False
    quiet_wait_s: int | None = Field(default=None, ge=0, le=60)
    group_typing: bool | None = None
    avatar_hint: bool | None = None
    customer_profile: bool | None = None
    accept_friends: bool | None = None
    account_ids: list[Annotated[str, Field(pattern=r"^acc_[0-9a-f]{12}$")]] | None = Field(
        default=None, max_length=40
    )

    def data(self) -> dict[str, Any]:
        out = self.model_dump(exclude_none=True, exclude={"clear_yield"})
        if self.clear_yield:
            out["yield_minutes"] = None
        return out


class EnabledIn(BaseModel):
    on: bool


class ChatsIn(BaseModel):
    chat_ids: list[ChatId] = Field(min_length=1, max_length=200)
    on: bool = True


class ChatOut(BaseModel):
    account_id: str
    chat_id: str
    chat_type: str
    title: str
    pending: bool
    pending_count: int
    ignored: bool
    allowed: bool
    blocked: bool
    last_customer_at: datetime | None
    last_bot_at: datetime | None

    @classmethod
    def of(cls, view: ChatView, bot: BotView) -> ChatOut:
        allowed_list = bot.groups if view.chat_type == "group" else bot.people
        return cls(
            account_id=view.account_id,
            chat_id=view.chat_id,
            chat_type=view.chat_type,
            title=view.title,
            pending=view.pending,
            pending_count=view.pending_count,
            ignored=view.ignored,
            allowed=view.chat_id in allowed_list,
            blocked=view.chat_id in bot.blocked,
            last_customer_at=view.last_customer_at,
            last_bot_at=view.last_bot_at,
        )


class EventOut(BaseModel):
    id: int
    kind: str
    account_id: str
    chat_id: str
    reason: str
    text: str
    resolved: bool
    at: datetime

    @classmethod
    def of(cls, view: EventView) -> EventOut:
        return cls(
            id=view.id,
            kind=view.kind,
            account_id=view.account_id,
            chat_id=view.chat_id,
            reason=view.reason,
            text=view.text,
            resolved=view.resolved,
            at=view.at,
        )


class TryIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    chat_type: Literal["private", "group"] = "private"
    mentioned: bool = True


class TryOut(BaseModel):
    status: str
    reason: str
    answer: str
    parts: list[str]
    docs: list[str]


class AccountIn(BaseModel):
    channel: Literal["telegram", "zalo_personal"]
    label: str = Field(default="", max_length=60)
    #: Telegram only: the token from @BotFather (write-only, never returned).
    token: str = Field(default="", max_length=200, repr=False)
    #: Zalo personal only: the sidecar account id.
    zalo_account: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_-]*$")


class LabelIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)


class CustomerKey(BaseModel):
    account_id: str = Field(pattern=r"^acc_[0-9a-f]{12}$")
    sender_id: ChatId


class ProfileIn(CustomerKey):
    xung_ho: str = Field(default="", max_length=40)
    notes: str | None = Field(default=None, max_length=1500)


def _bot_out(state: AppState, view: BotView) -> BotOut:
    chats = state.chatbots.store.chats(view.id, pending_only=True, limit=500)
    stuck = state.chatbots.store.events(view.id, kinds=("stuck",), open_only=True, limit=500)
    return BotOut.of(view, pending=len(chats), stuck=len(stuck))


# ----------------------------------------------------------------------------------- bots
@router.get("/api/chatbots")
def list_chatbots(state: StateDep, info: SessionDep, response: Response) -> ChatbotList:
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    store = state.chatbots.store
    return ChatbotList(
        bots=[_bot_out(state, b) for b in store.bots()],
        accounts=[AccountOut.of(a) for a in store.accounts()],
    )


@router.post("/api/chatbots", status_code=201)
def create_chatbot(body: BotIn, state: StateDep, info: SessionDep) -> BotOut:
    _owner(info)
    return _bot_out(state, state.chatbots.store.create(body.data(), actor=info.username))


@router.get("/api/chatbots/{bot_id}")
def get_chatbot(bot_id: BotPath, state: StateDep, info: SessionDep) -> BotOut:
    _owner(info)
    return _bot_out(state, state.chatbots.store.bot(bot_id))


@router.patch("/api/chatbots/{bot_id}")
def update_chatbot(bot_id: BotPath, body: BotIn, state: StateDep, info: SessionDep) -> BotOut:
    _owner(info)
    return _bot_out(state, state.chatbots.store.update(bot_id, body.data(), actor=info.username))


@router.post("/api/chatbots/{bot_id}/enabled")
def enable_chatbot(bot_id: BotPath, body: EnabledIn, state: StateDep, info: SessionDep) -> BotOut:
    _owner(info)
    view = state.chatbots.store.set_enabled(bot_id, body.on, actor=info.username)
    return _bot_out(state, view)


@router.delete("/api/chatbots/{bot_id}", status_code=204)
def delete_chatbot(bot_id: BotPath, state: StateDep, info: SessionDep) -> Response:
    """Deletes the bot and what it kept about people; its documents folder stays."""
    _owner(info)
    state.chatbots.delete_bot(bot_id, actor=info.username)
    return Response(status_code=204)


@router.post("/api/chatbots/{bot_id}/try")
async def try_chatbot(bot_id: BotPath, body: TryIn, state: StateDep, info: SessionDep) -> TryOut:
    """ "Thử": the answer the bot would give, without sending anything."""
    _owner(info)
    result = await state.chatbots.runtime.try_message(
        bot_id, body.text, chat_type=body.chat_type, mentioned=body.mentioned
    )
    return TryOut(
        status=result.status,
        reason=result.reason,
        answer=result.answer,
        parts=result.parts,
        docs=result.docs,
    )


# ----------------------------------------------------------------------------------- chats
@router.get("/api/chatbots/{bot_id}/chats")
def list_chats(
    bot_id: BotPath,
    state: StateDep,
    info: SessionDep,
    response: Response,
    pending: Annotated[bool, Query()] = False,
) -> list[ChatOut]:
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    store = state.chatbots.store
    bot = store.bot(bot_id)
    return [ChatOut.of(c, bot) for c in store.chats(bot_id, pending_only=pending)]


@router.post("/api/chatbots/{bot_id}/allow")
def allow_chats(bot_id: BotPath, body: ChatsIn, state: StateDep, info: SessionDep) -> BotOut:
    """ "Cho phép" (on) or "Tắt ở cuộc chat này" (off)."""
    _owner(info)
    view = state.chatbots.store.allow(bot_id, body.chat_ids, body.on, actor=info.username)
    return _bot_out(state, view)


@router.post("/api/chatbots/{bot_id}/ignore")
def ignore_chats(
    bot_id: BotPath, body: ChatsIn, state: StateDep, info: SessionDep
) -> dict[str, int]:
    _owner(info)
    return {"ignored": state.chatbots.store.ignore(bot_id, body.chat_ids, actor=info.username)}


# ----------------------------------------------------------------------------------- log
@router.get("/api/chatbots/{bot_id}/events")
def list_events(
    bot_id: BotPath,
    state: StateDep,
    info: SessionDep,
    response: Response,
    kind: Annotated[Literal["all", "stuck", "error", "skip", "answer"], Query()] = "all",
    open_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[EventOut]:
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    store = state.chatbots.store
    store.bot(bot_id)
    kinds = () if kind == "all" else (kind,)
    return [
        EventOut.of(e) for e in store.events(bot_id, kinds=kinds, open_only=open_only, limit=limit)
    ]


@router.post("/api/chatbots/{bot_id}/events/{event_id}/resolve", status_code=204)
def resolve_event(
    bot_id: BotPath, event_id: Annotated[int, Path(ge=1)], state: StateDep, info: SessionDep
) -> Response:
    _owner(info)
    state.chatbots.store.resolve_event(bot_id, event_id)
    return Response(status_code=204)


@router.get("/api/chatbots/{bot_id}/stats")
def chatbot_stats(
    bot_id: BotPath,
    state: StateDep,
    info: SessionDep,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> dict[str, int]:
    _owner(info)
    state.chatbots.store.bot(bot_id)
    return state.chatbots.store.stats(bot_id, days=days)


# ----------------------------------------------------------------------------------- customers
@router.get("/api/chatbots/{bot_id}/customers")
def list_customers(
    bot_id: BotPath, state: StateDep, info: SessionDep, response: Response
) -> list[dict[str, Any]]:
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    state.chatbots.store.bot(bot_id)
    return state.chatbots.store.customers(bot_id)


@router.post("/api/chatbots/{bot_id}/customers/profile")
def save_customer_profile(
    bot_id: BotPath, body: ProfileIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """The owner sets how the bot addresses someone (never overwritten by the model)."""
    _owner(info)
    store = state.chatbots.store
    store.bot(bot_id)
    changes: dict[str, Any] = {"xung_ho": body.xung_ho.strip(), "xung_ho_from": "owner"}
    if body.notes is not None:
        changes["notes"] = body.notes
    store.save_profile(bot_id, body.account_id, body.sender_id, changes)
    return store.profile(body.account_id, body.sender_id)


@router.post("/api/chatbots/{bot_id}/customers/export")
def export_customer(
    bot_id: BotPath, body: CustomerKey, state: StateDep, info: SessionDep, response: Response
) -> dict[str, Any]:
    """Everything kept about one person, as JSON (Q5)."""
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    state.chatbots.store.bot(bot_id)
    return state.chatbots.store.export_customer(bot_id, body.account_id, body.sender_id)


@router.post("/api/chatbots/{bot_id}/customers/erase")
def erase_customer(
    bot_id: BotPath, body: CustomerKey, state: StateDep, info: SessionDep
) -> dict[str, int]:
    """Delete one person's profile, private chat and messages (Q5)."""
    _owner(info)
    state.chatbots.store.bot(bot_id)
    return state.chatbots.erase_customer(
        bot_id, body.account_id, body.sender_id, actor=info.username
    )


# ----------------------------------------------------------------------------------- accounts
@router.get("/api/chatbots-accounts/zalo")
async def zalo_choices(state: StateDep, info: SessionDep) -> list[dict[str, Any]]:
    """Zalo accounts signed in on this server (Settings > Kênh > Zalo cá nhân)."""
    _owner(info)
    return await state.chatbots.zalo_accounts()


@router.post("/api/chatbots-accounts", status_code=201)
async def add_account(body: AccountIn, state: StateDep, info: SessionDep) -> AccountOut:
    _owner(info)
    if body.channel == "telegram":
        view = await state.chatbots.add_telegram(body.token, body.label, actor=info.username)
    else:
        view = await state.chatbots.add_zalo(body.zalo_account, body.label, actor=info.username)
    return AccountOut.of(view)


@router.patch("/api/chatbots-accounts/{account_id}")
def rename_account(
    account_id: AccountPath, body: LabelIn, state: StateDep, info: SessionDep
) -> AccountOut:
    _owner(info)
    view = state.chatbots.store.rename_account(account_id, body.label, actor=info.username)
    return AccountOut.of(view)


@router.post("/api/chatbots-accounts/{account_id}/check")
async def check_account(account_id: AccountPath, state: StateDep, info: SessionDep) -> AccountOut:
    _owner(info)
    return AccountOut.of(await state.chatbots.check_account(account_id))


@router.delete("/api/chatbots-accounts/{account_id}", status_code=204)
async def remove_account(account_id: AccountPath, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    await state.chatbots.remove_account(account_id, actor=info.username)
    return Response(status_code=204)
