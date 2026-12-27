# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/chatbots``: the Chatbot page (v0.0.3 Đợt 3, 3A). Owner only.

Customers' messages and profiles are personal data of other people, so every route here needs
the owner's session; a token is accepted once (add account) and never returned.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.channels.routes import _read_limited
from eve.channels.service import GENERIC_ERROR, PAUSE_RETRY
from eve.chatbots.judge.review import ChangeRefusedError, JudgeReviewer
from eve.chatbots.links import LinkView
from eve.chatbots.store import (
    CHANNEL_NAMES,
    LEVEL_NAMES,
    AccountView,
    BotView,
    ChatView,
    EventView,
    InvalidChatbotError,
)
from eve.core.errors import (
    AuthenticationError,
    BrainPausedError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
)
from eve.security.web import client_ip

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
    #: A note that is not an error of the channel (Messenger: why customer pictures are missing).
    note: str = ""
    last_ok_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, view: AccountView, note: str = "") -> AccountOut:
        return cls(
            note=note,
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
    judge_aliases: list[str] = []
    judge_trainers: list[str] = []
    use_guide: bool = False
    send_links: bool = False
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
            judge_aliases=view.judge_aliases,
            judge_trainers=view.judge_trainers,
            use_guide=view.use_guide,
            send_links=view.send_links,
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
    use_guide: bool | None = None
    send_links: bool | None = None
    judge_aliases: list[Annotated[str, Field(max_length=40)]] | None = Field(
        default=None, max_length=10
    )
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
    channel: Literal["telegram", "zalo_personal", "messenger"]
    label: str = Field(default="", max_length=60)
    #: Telegram only: the token from @BotFather (write-only, never returned).
    token: str = Field(default="", max_length=200, repr=False)
    #: Messenger only: the Page access token and the Meta app secret (write-only).
    page_token: str = Field(default="", max_length=600, repr=False)
    app_secret: str = Field(default="", max_length=128, repr=False)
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
        accounts=[
            AccountOut.of(
                a,
                state.chatbots.messenger.picture_note(a.id) if a.channel == "messenger" else "",
            )
            for a in store.accounts()
        ],
    )


@router.post("/api/chatbots", status_code=201)
def create_chatbot(body: BotIn, state: StateDep, info: SessionDep) -> BotOut:
    _owner(info)
    bot = state.chatbots.store.create(body.data(), actor=info.username)
    # A copy of what a bot of this name learned (another machine, a restored Brain) comes in
    # before it learns anything of its own (bảng 3C, C8).
    state.chatbots.runtime.mirror_now([bot.id])
    return _bot_out(state, state.chatbots.store.bot(bot.id))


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


# ----------------------------------------------------------------------------------- links
class LinkIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    when_text: str = Field(default="", max_length=300)
    url: str = Field(min_length=1, max_length=600)


class LinkPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    when_text: str | None = Field(default=None, max_length=300)
    enabled: bool | None = None


class LinkOut(BaseModel):
    id: int
    name: str
    when_text: str
    url: str
    enabled: bool

    @classmethod
    def of(cls, view: LinkView) -> LinkOut:
        return cls(
            id=view.id,
            name=view.name,
            when_text=view.when_text,
            url=view.url,
            enabled=view.enabled,
        )


class LinksOut(BaseModel):
    links: list[LinkOut]
    #: Google Docs Eve made that the owner may add.
    docs: list[dict[str, str]]


@router.get("/api/chatbots/{bot_id}/links")
def list_links(bot_id: BotPath, state: StateDep, info: SessionDep, response: Response) -> LinksOut:
    """ "Tài liệu gửi cho khách": the owner's list of links this bot may send."""
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    store = state.chatbots.store
    store.bot(bot_id)
    return LinksOut(
        links=[LinkOut.of(v) for v in store.links.all(bot_id)], docs=store.links.made_docs()
    )


@router.post("/api/chatbots/{bot_id}/links", status_code=201)
def add_link(bot_id: BotPath, body: LinkIn, state: StateDep, info: SessionDep) -> LinkOut:
    _owner(info)
    store = state.chatbots.store
    store.bot(bot_id)
    view = store.links.add(bot_id, body.name, body.when_text, body.url, actor=info.username)
    return LinkOut.of(view)


@router.patch("/api/chatbots/{bot_id}/links/{link_id}")
def update_link(
    bot_id: BotPath,
    link_id: Annotated[int, Path(ge=1)],
    body: LinkPatch,
    state: StateDep,
    info: SessionDep,
) -> LinkOut:
    _owner(info)
    view = state.chatbots.store.links.update(
        bot_id,
        link_id,
        name=body.name,
        when_text=body.when_text,
        enabled=body.enabled,
        actor=info.username,
    )
    return LinkOut.of(view)


@router.delete("/api/chatbots/{bot_id}/links/{link_id}", status_code=204)
def remove_link(
    bot_id: BotPath, link_id: Annotated[int, Path(ge=1)], state: StateDep, info: SessionDep
) -> Response:
    _owner(info)
    state.chatbots.store.links.remove(bot_id, link_id, actor=info.username)
    return Response(status_code=204)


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
    out = state.chatbots.store.export_customer(bot_id, body.account_id, body.sender_id)
    judge = state.chatbots.runtime.judge
    if judge is not None:
        out["bo_phan_xu"] = judge.store.export_sender(body.account_id, body.sender_id)
    desk = state.chatbots.runtime.desk
    if desk is not None:
        out["anh_video"] = desk.notes.of_person(body.account_id, body.sender_id)
    return out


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


@router.get("/api/chatbots-accounts/zalo-labels")
async def zalo_label_names(state: StateDep, info: SessionDep) -> list[str]:
    """Label names to tick in "Nhãn Zalo bot không tham gia": Zalo's own plus the tags."""
    _owner(info)
    return await state.chatbots.zalo_label_names()


@router.get("/api/chatbots-accounts/messenger/webhook")
async def messenger_webhook_info(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """What the owner pastes into the Meta app: the address and the verify token."""
    _owner(info)
    messenger = state.chatbots.messenger
    path = f"/webhooks{state.channels.path_prefix}/chatbot/messenger/{messenger.hook_token()}"
    base = state.channels.public_url()
    return {
        "url": f"{base}{path}" if base else None,
        "verify_token": messenger.verify_token(),
        "events": ["messages", "messaging_postbacks", "message_echoes", "feed"],
    }


@router.post("/api/chatbots-accounts", status_code=201)
async def add_account(body: AccountIn, state: StateDep, info: SessionDep) -> AccountOut:
    _owner(info)
    if body.channel == "telegram":
        view = await state.chatbots.add_telegram(body.token, body.label, actor=info.username)
    elif body.channel == "messenger":
        view = await state.chatbots.add_messenger(
            body.page_token, body.app_secret, body.label, actor=info.username
        )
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


# -------------------------------------------------------------------- Messenger public webhook
def _messenger_limit(request: Request, state: AppState) -> str:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.channels.webhook_limiter.hit(f"{ip}:chatbot-messenger")
    if wait:
        raise RateLimitedError("too many webhook calls", retry_after=wait)
    return ip


@router.get("/webhooks/chatbot/messenger/{token}", tags=["webhooks"])
def messenger_handshake(token: str, request: Request, state: StateDep) -> PlainTextResponse:
    """Meta's subscription check: the challenge comes back only when both secrets match."""
    _messenger_limit(request, state)
    answer = state.chatbots.messenger.handshake(token, dict(request.query_params))
    if answer is None:
        raise AuthenticationError(GENERIC_ERROR)
    return PlainTextResponse(answer)


@router.post("/webhooks/chatbot/messenger/{token}", tags=["webhooks"])
async def messenger_webhook(token: str, request: Request, state: StateDep) -> dict[str, str]:
    """Meta posts a Page's events here. Nothing is read before the signature is checked."""
    _messenger_limit(request, state)
    body = await _read_limited(request, state.settings.channel_max_body_bytes)
    headers = {k.lower(): v for k, v in request.headers.items()}
    messenger = state.chatbots.messenger
    signed_for = await asyncio.to_thread(messenger.authentic, token, body, headers)
    if not signed_for:
        raise AuthenticationError(GENERIC_ERROR)
    if state.paused:
        raise BrainPausedError("Brain is paused; try again later", retry_after=PAUSE_RETRY)
    await messenger.handle(body, only=signed_for.__contains__)
    return {"status": "ok"}


# ----------------------------------------------------------------------------------- Bộ phán xử
class ThumbIn(BaseModel):
    decision_id: int = Field(ge=1)
    thumb: Literal["up", "down"]


class TrainerIn(BaseModel):
    sender_id: ChatId
    on: bool


class ForgetIn(BaseModel):
    account_id: Annotated[str, Field(pattern=r"^acc_[0-9a-f]{12}$")] | None = None
    chat_id: ChatId | None = None


class RevertIn(BaseModel):
    change_id: int = Field(default=0, ge=0)
    review_id: str = Field(default="", max_length=16, pattern=r"^[0-9a-z]*$")


class ProfileTextIn(BaseModel):
    text: str = Field(min_length=20, max_length=3000)


def _judge(state: AppState) -> JudgeReviewer:
    reviewer = state.chatbots.runtime.reviewer
    if reviewer is None:
        raise PermissionDeniedError("the Bộ phán xử is not available")
    return reviewer


@router.get("/api/chatbots/{bot_id}/judge")
def judge_panel(
    bot_id: BotPath,
    state: StateDep,
    info: SessionDep,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    only_silent: bool = False,
) -> dict[str, Any]:
    """The "Bộ phán xử" panel of one bot: numbers, decisions, owners, lessons, cases, profile."""
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    bot = state.chatbots.store.bot(bot_id)
    store = _judge(state).store
    decisions = store.decisions(bot_id, limit=limit, only_silent=only_silent)
    counts = store.counts(bot_id)
    names = {d.sender_id: d.sender for d in decisions if d.sender_id}
    profile, _hash, by_owner = store.profile(bot_id)
    return {
        "active": bot.reply_when == "auto",
        "stats": {
            "decisions": counts["total"],
            "silent": counts["verdict"].get("silent", 0),
            "labeled": sum(counts["label"].values()),
            "cases": sum(store.case_counts(bot_id).values()),
            "lessons": len(store.lessons(bot_id)),
        },
        "decisions": [d.public() for d in decisions],
        "trainers": [{"id": t, "name": names.get(t, "")} for t in bot.judge_trainers],
        "aliases": bot.judge_aliases,
        "lessons": store.lessons(bot_id),
        "cases": store.case_list(bot_id, 100),
        "offsets": store.offsets(bot_id),
        "tuning": store.tuning(bot_id),
        "profile": {"text": profile, "by_owner": by_owner},
        "changes": [
            {**c, "at": c["at"].isoformat() if isinstance(c["at"], datetime) else c["at"]}
            for c in store.changes(bot_id, limit=20)
        ],
        "last_review": (lr.isoformat() if (lr := store.last_review(bot_id)) else None),
    }


@router.post("/api/chatbots/{bot_id}/judge/label")
def judge_label(
    bot_id: BotPath, body: ThumbIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Đúng / Sai on one weighed decision (the strongest label)."""
    _owner(info)
    state.chatbots.store.bot(bot_id)
    judge = state.chatbots.runtime.judge
    if judge is None:
        raise PermissionDeniedError("the Bộ phán xử is not available")
    try:
        view = judge.owner_label(bot_id, body.decision_id, body.thumb)
    except LookupError as exc:
        raise NotFoundError("decision not found") from exc
    except ValueError as exc:
        raise InvalidChatbotError(str(exc)) from exc
    state.audit.record(
        "chatbot.judge.label", "success", actor=info.username, target=bot_id,
        details={"decision": body.decision_id, "thumb": body.thumb},
    )  # fmt: skip
    return view.public()


@router.delete("/api/chatbots/{bot_id}/judge/cases/{case_id}", status_code=204)
def judge_delete_case(
    bot_id: BotPath,
    case_id: Annotated[int, Path(ge=1)],
    state: StateDep,
    info: SessionDep,
) -> Response:
    _owner(info)
    state.chatbots.store.bot(bot_id)
    if not _judge(state).store.delete_case(bot_id, case_id):
        raise NotFoundError("case not found")
    return Response(status_code=204)


@router.post("/api/chatbots/{bot_id}/judge/forget")
def judge_forget(
    bot_id: BotPath, body: ForgetIn, state: StateDep, info: SessionDep
) -> dict[str, int]:
    """ "Quên hết": what the judge learned and its decision log (the role profile and the
    starting cases stay). With a chat, only that chat."""
    _owner(info)
    state.chatbots.store.bot(bot_id)
    if bool(body.account_id) != bool(body.chat_id):
        raise InvalidChatbotError("give both account_id and chat_id, or neither")
    judge = _judge(state)
    counts = judge.store.forget(bot_id, body.account_id or "", body.chat_id or "")
    judge.judge.drop_bot(bot_id, body.account_id or "", body.chat_id or "")
    state.chatbots.runtime.mirror_now([bot_id], force=True)
    state.audit.record(
        "chatbot.judge.forget", "success", actor=info.username, target=bot_id,
        details={"chat": bool(body.chat_id)},
    )  # fmt: skip
    return counts


@router.post("/api/chatbots/{bot_id}/judge/trainers")
def judge_trainer(bot_id: BotPath, body: TrainerIn, state: StateDep, info: SessionDep) -> BotOut:
    """ "Đặt làm chủ bot" / "Bỏ": who may teach the bot in a group (max 20)."""
    _owner(info)
    store = state.chatbots.store
    bot = store.bot(bot_id)
    trainers = [t for t in bot.judge_trainers if t != body.sender_id]
    if body.on:
        trainers.append(body.sender_id)
    view = store.update(bot_id, {"judge_trainers": trainers}, actor=info.username)
    return BotOut.of(view)


@router.post("/api/chatbots/{bot_id}/judge/revert")
def judge_revert(
    bot_id: BotPath, body: RevertIn, state: StateDep, info: SessionDep
) -> dict[str, int]:
    """Undo one change or a whole review of the judge."""
    _owner(info)
    state.chatbots.store.bot(bot_id)
    if not body.change_id and not body.review_id:
        raise InvalidChatbotError("give change_id or review_id")
    undone = _judge(state).revert(bot_id, change_id=body.change_id, review_id=body.review_id)
    state.audit.record(
        "chatbot.judge.revert", "success", actor=info.username, target=bot_id,
        details={"n": len(undone)},
    )  # fmt: skip
    return {"undone": len(undone)}


@router.put("/api/chatbots/{bot_id}/judge/profile")
def judge_profile(
    bot_id: BotPath, body: ProfileTextIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """The owner writes the role profile (kept when the Trợ lý changes; undoable)."""
    _owner(info)
    state.chatbots.store.bot(bot_id)
    try:
        change = _judge(state).apply_change(
            bot_id, {"op": "role_profile_set", "text": body.text}, actor="owner"
        )
    except ChangeRefusedError as exc:
        raise InvalidChatbotError(str(exc)) from exc
    return {"id": change["id"]}
