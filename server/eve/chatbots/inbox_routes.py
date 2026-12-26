# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/chatbot-inbox``: the Hộp thư, Kênh and Thống kê tabs of the Chatbot page
(v0.0.3 Đợt 3, 3B). Owner only: these are other people's messages.
"""

from __future__ import annotations

import asyncio
import functools
import re
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.channels.base import ascii_int
from eve.channels.zalo_personal import FILE_MAX_BYTES
from eve.chatbots.inbox import strip_hidden, zalo_hex
from eve.chatbots.runtime import SKIP_REASONS
from eve.core.errors import EveError, NotFoundError, PermissionDeniedError
from eve.state import AppState

router = APIRouter(tags=["chatbot-inbox"])

ChatRow = Annotated[int, Path(ge=1)]
AccountPath = Annotated[str, Path(pattern=r"^acc_[0-9a-f]{12}$")]
TagPath = Annotated[int, Path(ge=1)]


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner reads the Hộp thư")


def _csv(value: str, limit: int = 50) -> list[str]:
    return [x for x in (p.strip() for p in value.split(",")) if x][:limit]


# ----------------------------------------------------------------------------------- list
@router.get("/api/chatbot-inbox")
def conversations(
    state: StateDep,
    info: SessionDep,
    # No "owner": the filter "Bạn xử lý" was removed in v0.1.27 (a row still carries that state).
    who: Literal["", "you", "ai", "log"] = "",
    accounts: Annotated[str, Query(max_length=2000)] = "",
    bot_id: Annotated[str, Query(max_length=20)] = "",
    q: Annotated[str, Query(max_length=100)] = "",
    status: Literal["", "unread", "hidden", "pinned", "waiting"] = "",
    chat_type: Literal["", "private", "group", "comment"] = "",
    tags: Annotated[str, Query(max_length=500)] = "",
    has_phone: bool = False,
    sort: Literal["", "waiting"] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> dict[str, Any]:
    _owner(info)
    return state.chatbots.inbox.conversations(
        who=who,
        account_ids=_csv(accounts),
        bot_id=bot_id,
        q=q,
        status=status,
        chat_type=chat_type,
        tags_any=_csv(tags),
        has_phone=has_phone,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/api/chatbot-inbox/needs-you")
def needs_you(state: StateDep, info: SessionDep) -> dict[str, int]:
    _owner(info)
    return {"count": state.chatbots.inbox.needs_you()}


# ----------------------------------------------------------------------------------- tags
class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    color: str = Field(default="gray", max_length=12)


class TagPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = Field(default=None, max_length=12)


@router.get("/api/chatbot-inbox/tags")
def list_tags(state: StateDep, info: SessionDep) -> list[dict[str, Any]]:
    _owner(info)
    return state.chatbots.inbox.tags()


# A tag change also goes to the Zalo accounts added to the Chatbot (v0.1.13, two-way labels), best
# effort: the tag is saved here first and "Đồng bộ với Zalo" catches up when Zalo was unreachable.
@router.post("/api/chatbot-inbox/tags", status_code=201)
async def create_tag(body: TagIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    tag = await asyncio.to_thread(state.chatbots.inbox.create_tag, body.name, body.color)
    await state.chatbots.push_label_ops(
        lambda _a: [{"op": "create", "label": tag["name"], "color": zalo_hex(tag["color"])}]
    )
    return tag


@router.patch("/api/chatbot-inbox/tags/{tag_id}", status_code=204)
async def update_tag(
    tag_id: TagPath, body: TagPatch, state: StateDep, info: SessionDep
) -> Response:
    _owner(info)
    inbox = state.chatbots.inbox
    before = await asyncio.to_thread(inbox.tag_info, tag_id)
    await asyncio.to_thread(
        functools.partial(inbox.update_tag, tag_id, name=body.name, color=body.color)
    )
    after = await asyncio.to_thread(inbox.tag_info, tag_id)
    if before and after:
        op: dict[str, Any] = {"op": "update", "label": before[0], "name": after[0]}
        if after[1] != before[1]:
            op["color"] = zalo_hex(after[1])
        await state.chatbots.push_label_ops(lambda _a: [op])
    return Response(status_code=204)


@router.delete("/api/chatbot-inbox/tags/{tag_id}", status_code=204)
async def delete_tag(tag_id: TagPath, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    before = await asyncio.to_thread(state.chatbots.inbox.tag_info, tag_id)
    await asyncio.to_thread(state.chatbots.inbox.delete_tag, tag_id)
    if before:
        await state.chatbots.push_label_ops(lambda _a: [{"op": "delete", "label": before[0]}])
    return Response(status_code=204)


@router.post("/api/chatbot-inbox/tags/sync-zalo")
async def sync_zalo_labels(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Đồng bộ với Zalo": labels in, then the tags Zalo lacks out."""
    _owner(info)
    return await state.chatbots.sync_zalo_labels(actor=info.username)


# ----------------------------------------------------------------------------------- Kênh, Thống kê
class OnIn(BaseModel):
    on: bool


@router.get("/api/chatbot-inbox/channels")
def channels(state: StateDep, info: SessionDep) -> list[dict[str, Any]]:
    _owner(info)
    return state.chatbots.inbox.channels()


@router.post("/api/chatbot-inbox/channels/{account_id}/no-bot", status_code=204)
def no_bot(account_id: AccountPath, body: OnIn, state: StateDep, info: SessionDep) -> Response:
    """ "Không cần bot": the account only logs its chats, on purpose."""
    _owner(info)
    state.chatbots.inbox.set_no_bot(account_id, body.on)
    return Response(status_code=204)


@router.get("/api/chatbot-inbox/insights")
def insights(
    state: StateDep,
    info: SessionDep,
    days: Annotated[int, Query(ge=1, le=30)] = 7,
    account_id: Annotated[str, Query(max_length=20)] = "",
) -> dict[str, Any]:
    _owner(info)
    return state.chatbots.inbox.insights(days=days, account_id=account_id)


# ----------------------------------------------------------------------------------- one chat
def _skip_label(reason: str) -> str:
    return SKIP_REASONS.get(reason, reason) if reason else ""


@router.get("/api/chatbot-inbox/{chat_id}")
def detail(chat_id: ChatRow, state: StateDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return state.chatbots.inbox.detail(chat_id)


@router.get("/api/chatbot-inbox/{chat_id}/avatar")
def avatar(chat_id: ChatRow, state: StateDep, info: SessionDep) -> Response:
    """The picture of a conversation (group photo, contact avatar) that Eve fetched and keeps."""
    _owner(info)
    found = state.chatbots.store.avatar_of(chat_id)
    if found is None:
        raise NotFoundError("no picture")
    mime, data = found
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get("/api/chatbot-inbox/{chat_id}/member-avatar/{member_id}")
def member_avatar(
    chat_id: ChatRow,
    member_id: Annotated[str, Path(min_length=1, max_length=128)],
    state: StateDep,
    info: SessionDep,
) -> Response:
    """The picture of a person who writes in this group chat, fetched and kept by Eve (v0.1.8).
    The channel account comes from the conversation, never from the address."""
    _owner(info)
    chat = state.chatbots.inbox.chat_account(chat_id)
    found = state.chatbots.store.member_avatar_of(chat, member_id)
    if found is None:
        raise NotFoundError("no picture")
    mime, data = found
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get("/api/chatbot-inbox/{chat_id}/messages")
def messages(
    chat_id: ChatRow,
    state: StateDep,
    info: SessionDep,
    before: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    _owner(info)
    rows = state.chatbots.inbox.messages(chat_id, before=before, limit=limit)
    for row in rows:
        row["skip_label"] = _skip_label(row["skip_reason"])
    return rows


class ReadIn(BaseModel):
    read: bool = True


@router.post("/api/chatbot-inbox/{chat_id}/read", status_code=204)
def mark_read(chat_id: ChatRow, body: ReadIn, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    state.chatbots.inbox.mark_read(chat_id, body.read)
    return Response(status_code=204)


class FlagsIn(BaseModel):
    hidden: bool | None = None
    pinned: bool | None = None


@router.post("/api/chatbot-inbox/{chat_id}/flags", status_code=204)
def flags(chat_id: ChatRow, body: FlagsIn, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    state.chatbots.inbox.set_flags(chat_id, hidden=body.hidden, pinned=body.pinned)
    return Response(status_code=204)


class ModeIn(BaseModel):
    mode: Literal["ai", "draft", "human"]


@router.post("/api/chatbot-inbox/{chat_id}/mode")
def set_mode(chat_id: ChatRow, body: ModeIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ai "A.I. tự trả lời", draft "A.I. soạn, tôi duyệt", human "Tôi trả lời"."""
    _owner(info)
    state.chatbots.store.set_mode(chat_id, body.mode)
    return state.chatbots.inbox.detail(chat_id)


@router.post("/api/chatbot-inbox/{chat_id}/ai")
def set_ai(chat_id: ChatRow, body: OnIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Let the bot on duty answer in this chat, or switch it off here (its lists change)."""
    _owner(info)
    chat = state.chatbots.store.chat_by_row(chat_id)
    if not chat.bot_id:
        raise PermissionDeniedError("no bot is on duty in this chat")
    state.chatbots.store.allow(chat.bot_id, [chat.chat_id], body.on, actor=info.username)
    return state.chatbots.inbox.detail(chat_id)


# ------------------------------------------------------------------ pictures and files (v0.1.25)
class BadFileError(EveError):
    """The file the owner chose cannot be sent."""

    status_code = 400
    code = "bad_file"


class PayloadTooLargeError(EveError):
    status_code = 413
    code = "payload_too_large"


class TooManyUploadsError(EveError):
    status_code = 429
    code = "too_many_uploads"


_UPLOADS = asyncio.Semaphore(2)
_FETCHES = asyncio.Semaphore(4)
_FILE_NAME = re.compile(r"^[^.].*\.[A-Za-z0-9]{1,10}$")
_IMAGE_EXT = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
}


#: What Eve itself wrote for a customer's file: nothing a browser would run.
KEPT_TYPES = frozenset(
    {"image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm", "audio/mpeg"}
)


def sniff_image(data: bytes) -> str | None:
    """The type a picture's first bytes show (JPEG, PNG, GIF, WebP), never what a name claims."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def clean_file_name(name: str) -> str:
    """A file name without folders or odd characters, with an extension, at most 120 long."""
    base = name.replace("\\", "/").split("/")[-1]
    base = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "", base)
    base = strip_hidden(base).strip()
    if len(base) > 120 or not _FILE_NAME.match(base):
        raise BadFileError("the file needs a name with an extension (at most 120 characters)")
    return base


async def _kept_file(
    state: AppState, source: dict[str, Any], n: int, *, download: bool
) -> Response | None:
    """The copy Eve keeps of a customer's picture, video or voice message; None when there is
    none. A video in a busy group is fetched only now, when the owner opens it."""
    desk = state.chatbots.runtime.desk
    if desk is None:
        return None
    record = await desk.ready(source["account"], source["chat_id"], source["msg_id"])
    if record is None or n >= len(record.files) or record.files[n].state != "ready":
        return None
    file = record.files[n]
    path = record.path(file.name)
    if file.mime not in KEPT_TYPES or not await asyncio.to_thread(path.is_file):
        return None
    # FileResponse answers byte ranges: a phone plays a video only with them.
    return FileResponse(
        path,
        media_type=file.mime,
        filename=f"khach-gui-{path.name}",
        content_disposition_type="attachment" if download else "inline",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get("/api/chatbot-inbox/{chat_id}/media/{message_id}")
async def media(
    chat_id: ChatRow,
    message_id: Annotated[int, Path(ge=1)],
    state: StateDep,
    info: SessionDep,
    download: bool = False,
    n: Annotated[int, Query(ge=0, le=9)] = 0,
) -> Response:
    """The picture, video, voice message or file of a message: the copy Eve keeps for 24 hours
    (``n``: which file of an album), else fetched again from the channel (Zalo cá nhân). A
    picture shows in the page; anything else, and a picture asked with ``download``, comes as a
    download. The type is read from the bytes and the answer carries no script (nosniff and a
    sandbox policy), so a stranger's file cannot run in the owner's session."""
    _owner(info)
    source = await asyncio.to_thread(state.chatbots.inbox.media_source, chat_id, message_id)
    if source["kept"]:
        kept = await _kept_file(state, source, n, download=download)
        if kept is not None:
            return kept
        if source["media"] is None:
            raise NotFoundError("the file is not kept any more")
    zalo = state.chatbots.zalo
    if zalo is None or not zalo.adapter.available:
        raise NotFoundError("the channel is not connected now")
    async with _FETCHES:
        got = await zalo.media(source["account"], source["chat_id"], source["msg_id"])
    blob: bytes = got["data"]
    shown = sniff_image(blob) if source["media"]["kind"] == "image" else None
    headers = {
        "Cache-Control": "private, max-age=3600",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    if shown is not None and not download:
        return Response(content=blob, media_type=shown, headers=headers)
    wanted = source["media"]["name"] or str(got.get("name") or "")
    ext = re.sub(r"[^a-z0-9]", "", str(got.get("ext") or "").lower())[:10]
    if not wanted:
        wanted = f"zalo.{ext or 'bin'}"
    file_name = ""
    for candidate in (wanted, str(got.get("name") or "")):
        try:
            file_name = clean_file_name(candidate)
            break
        except BadFileError:
            continue
    file_name = file_name or f"zalo.{ext or 'bin'}"
    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", file_name)
    headers["Content-Disposition"] = (
        f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(file_name)}"
    )
    return Response(content=blob, media_type="application/octet-stream", headers=headers)


@router.post("/api/chatbot-inbox/{chat_id}/attachment")
async def attachment(
    chat_id: ChatRow,
    request: Request,
    state: StateDep,
    info: SessionDep,
    name: Annotated[str, Query(min_length=1, max_length=255)],
    caption: Annotated[str, Query(max_length=2000)] = "",
) -> dict[str, Any]:
    """The owner sends a picture or a file: the raw body is the file (the server never parses
    multipart forms), ``name`` its file name, ``caption`` the words that go with it. At most 25 MB
    (Zalo's limit). Like a typed reply it is "Tiếp quản" in a chat the bot answers by itself."""
    _owner(info)
    file_name = clean_file_name(name)
    declared_size = ascii_int(request.headers.get("content-length", ""))
    if declared_size is not None and declared_size > FILE_MAX_BYTES:
        raise PayloadTooLargeError("the file is larger than 25 MB", limit=FILE_MAX_BYTES)
    if _UPLOADS.locked():
        raise TooManyUploadsError("too many files at once; try again shortly")
    async with _UPLOADS:
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > FILE_MAX_BYTES:
                raise PayloadTooLargeError("the file is larger than 25 MB", limit=FILE_MAX_BYTES)
            chunks.append(chunk)
        data = b"".join(chunks)
        if not data:
            raise BadFileError("the file is empty")
        claimed = _IMAGE_EXT.get(file_name.rsplit(".", 1)[-1].lower())
        if claimed is not None and sniff_image(data) is None:
            raise BadFileError("the file is not a picture of the type its name says")
        result = await state.chatbots.runtime.owner_send_file(chat_id, file_name, data, caption)
    state.chatbots.store._audit.record(
        "chatbot.conversation.attachment", "success", actor=info.username, target=str(chat_id)
    )
    return result


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


@router.post("/api/chatbot-inbox/{chat_id}/reply")
async def reply(
    chat_id: ChatRow, body: ReplyIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """The owner answers; in a chat the bot answers by itself this is "Tiếp quản"."""
    _owner(info)
    result = await state.chatbots.runtime.owner_reply(chat_id, body.text)
    state.chatbots.store._audit.record(
        "chatbot.conversation.reply", "success", actor=info.username, target=str(chat_id)
    )
    return result


class AiReplyIn(BaseModel):
    send: bool = False
    instruction: str = Field(default="", max_length=1000)


@router.post("/api/chatbot-inbox/{chat_id}/ai-reply")
async def ai_reply(
    chat_id: ChatRow, body: AiReplyIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """ "Nhờ A.I. trả lời" (send) or "Eve soạn" (a draft; an order always means a draft)."""
    _owner(info)
    return await state.chatbots.runtime.manual_answer(
        chat_id, send=body.send, instruction=body.instruction
    )


@router.post("/api/chatbot-inbox/{chat_id}/messages/{message_id}/resend", status_code=204)
async def resend(
    chat_id: ChatRow,
    message_id: Annotated[int, Path(ge=1)],
    state: StateDep,
    info: SessionDep,
) -> Response:
    """ "Gửi lại" on an answer of the bot that did not go out (its ``error`` is set): the message
    and the parts after it. 409 with a ``reason`` when it fails again, 404 when it went out."""
    _owner(info)
    await state.chatbots.runtime.resend(chat_id, message_id)
    return Response(status_code=204)


class DraftIn(BaseModel):
    action: Literal["send", "discard"]
    text: str = Field(default="", max_length=8000)
    learn: bool = False


@router.post("/api/chatbot-inbox/{chat_id}/draft")
async def draft(
    chat_id: ChatRow, body: DraftIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Send the waiting draft as the bot's reply (maybe rewritten), or drop it. ``learn``:
    "Bot học câu này" keeps the confirmed reply in the bot's folder."""
    _owner(info)
    if body.action == "discard":
        await asyncio.to_thread(state.chatbots.store.clear_draft, chat_id)
        return {"learned": False}
    return await state.chatbots.runtime.send_draft(chat_id, body.text, learn=body.learn)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=4000)


@router.post("/api/chatbot-inbox/{chat_id}/note", status_code=204)
def note(chat_id: ChatRow, body: NoteIn, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    state.chatbots.inbox.set_note(chat_id, body.note)
    return Response(status_code=204)


class ContactIn(BaseModel):
    #: The owner's name for the customer (v0.1.16): "" clears it (the channel's name comes
    #: back). Control characters are dropped; at most 60 characters remain.
    name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    xung_ho: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1500)


@router.post("/api/chatbot-inbox/{chat_id}/contact")
async def contact(
    chat_id: ChatRow, body: ContactIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Thông tin: the profile back, with ``name`` (the one shown), ``name_owner``,
    ``name_platform``, ``name_sync`` (zalo | local | pending | failed), ``name_sync_reason``
    and ``name_saved_at``."""
    _owner(info)
    return await state.chatbots.save_contact(
        chat_id,
        actor=info.username,
        name=body.name,
        phone=body.phone,
        email=body.email,
        xung_ho=body.xung_ho,
        notes=body.notes,
    )


@router.get("/api/chatbot-inbox/{chat_id}/name")
async def contact_name(chat_id: ChatRow, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """The conversation's name and where it stands with Zalo (no Zalo call)."""
    _owner(info)
    return await state.chatbots.contact_name(chat_id)


@router.post("/api/chatbot-inbox/{chat_id}/name/refresh")
async def refresh_contact_name(
    chat_id: ChatRow, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """The page opened a conversation: for a personal Zalo 1:1 chat the person's alias is read
    now (at most once a minute per conversation), then the name as ``GET .../name`` gives it."""
    _owner(info)
    return await state.chatbots.contact_name(chat_id, refresh=True)


class RulesIn(BaseModel):
    rules: list[Annotated[str, Field(max_length=300)]] = Field(default=[], max_length=10)


@router.post("/api/chatbot-inbox/{chat_id}/rules")
def rules(chat_id: ChatRow, body: RulesIn, state: StateDep, info: SessionDep) -> list[str]:
    """ "Bài học chỉ cho khách này" (edit or remove)."""
    _owner(info)
    return state.chatbots.inbox.set_customer_rules(chat_id, body.rules)


class ChatTagIn(BaseModel):
    tag_id: int = Field(ge=1)
    on: bool


@router.post("/api/chatbot-inbox/{chat_id}/tags", status_code=204)
async def chat_tag(
    chat_id: ChatRow, body: ChatTagIn, state: StateDep, info: SessionDep
) -> Response:
    _owner(info)
    inbox = state.chatbots.inbox
    await asyncio.to_thread(inbox.set_tag, chat_id, body.tag_id, body.on)
    found = await asyncio.to_thread(inbox.tag_chat_info, chat_id, body.tag_id)
    if found:
        account_id, thread, kind, name = found

        def ops(account: Any) -> list[dict[str, Any]]:
            if account.id != account_id:
                return []
            return [
                {"op": "create", "label": name},
                {
                    "op": "assign",
                    "label": name,
                    "thread_id": thread,
                    "thread_type": "group" if kind == "group" else "user",
                    "on": body.on,
                },
            ]

        await state.chatbots.push_label_ops(ops)
    return Response(status_code=204)


class PinIn(BaseModel):
    message_id: int = Field(ge=1)
    on: bool


@router.post("/api/chatbot-inbox/{chat_id}/pins", status_code=204)
def pin(chat_id: ChatRow, body: PinIn, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    state.chatbots.inbox.pin_message(chat_id, body.message_id, body.on)
    return Response(status_code=204)


@router.post("/api/chatbot-inbox/{chat_id}/block")
async def block(chat_id: ChatRow, body: OnIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    return await state.chatbots.block(chat_id, body.on, actor=info.username)


@router.post("/api/chatbot-inbox/{chat_id}/leave", status_code=204)
async def leave(chat_id: ChatRow, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    await state.chatbots.leave(chat_id, actor=info.username)
    return Response(status_code=204)


@router.delete("/api/chatbot-inbox/{chat_id}", status_code=204)
def delete_chat(chat_id: ChatRow, state: StateDep, info: SessionDep) -> Response:
    """Delete the conversation from Eve only (the channel keeps it)."""
    _owner(info)
    state.chatbots.inbox.delete(chat_id, actor=info.username)
    return Response(status_code=204)


@router.post("/api/chatbot-inbox/{chat_id}/erase")
def erase(chat_id: ChatRow, state: StateDep, info: SessionDep) -> dict[str, int]:
    """Q5: everything kept about the customer of this private chat."""
    _owner(info)
    return state.chatbots.erase_conversation_customer(chat_id, actor=info.username)


@router.post("/api/chatbot-inbox/{chat_id}/export")
def export(chat_id: ChatRow, state: StateDep, info: SessionDep) -> dict[str, Any]:
    _owner(info)
    state.chatbots.store._audit.record(
        "chatbot.conversation.export", "success", actor=info.username, target=str(chat_id)
    )
    return state.chatbots.inbox.export_rows(chat_id)


# ------------------------------------------------------------------------- Bàn với Trợ lý
class AskIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class LessonIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    scope: Literal["customers", "customer"]


@router.get("/api/chatbot-inbox/{chat_id}/agent")
def agent_notes(chat_id: ChatRow, state: StateDep, info: SessionDep) -> list[dict[str, Any]]:
    _owner(info)
    return state.chatbots.inbox.agent_notes(chat_id)


@router.post("/api/chatbot-inbox/{chat_id}/agent")
async def agent_ask(
    chat_id: ChatRow, body: AskIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    _owner(info)
    return await state.chatbots.agent_chat(chat_id, body.text)


@router.delete("/api/chatbot-inbox/{chat_id}/agent", status_code=204)
def agent_clear(chat_id: ChatRow, state: StateDep, info: SessionDep) -> Response:
    _owner(info)
    state.chatbots.inbox.clear_agent_notes(chat_id)
    return Response(status_code=204)


@router.post("/api/chatbot-inbox/{chat_id}/agent/lesson")
async def agent_lesson(
    chat_id: ChatRow, body: LessonIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Keep a lesson for every customer, or only for this customer."""
    _owner(info)
    return await state.chatbots.save_lesson(chat_id, body.text, body.scope)


__all__ = ["router"]
