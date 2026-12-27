# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chat REST API (``/api/chat``), provider API (``/api/models``) and the ``/ws/chat`` socket.

WebSocket protocol (JSON text frames, see docs/spec/chat-websocket.md):

* client -> ``{"type": "hello", "csrf": "<token>"}`` must be the first frame (within 10 s);
* client -> ``{"type": "send", "text": "...", "conversation_id"?, "provider"?, "model"?}``;
  ``"tool_mode"?`` (off, readonly, safe, full; default safe); ``"project_id"?`` starts a new
  chat inside a project (EVE-095), an assistant's (``agent:``) chat too (#15);
  ``"replace_from"?`` (id of a question in this chat) deletes that question and everything
  after it first: edit a question (M9 PR4);
  ``"effort"?`` (off, low, medium, high, xhigh, ultra) is the thinking level for this answer,
  used by providers that take one and ignored by the others (M9 PR4); ``"note"?`` (vault path
  of a Second Brain note, ``.md``) attaches that note to this question as fenced data
  (M9 PR5, N7); ``"persona"?`` (``agent:<slug>``, ``workflow:<slug>``, ``core``) starts a
  chat of the Trợ lý page (v0.0.3 A1); ``"plan"?: true`` makes the turn read-only and asks for a
  plan (``/plan``); ``"goal"?: {"text", "round"}`` is one round of ``/goal`` and the ``done``
  event then carries ``goal`` (state, note, next, reason) (v0.1.0, B4);
* client -> ``{"type": "confirm", "id": "...", "approve": bool, "minutes"?: int}`` answers a
  ``tool_confirm`` prompt for a tool that waits for the owner (MCP-03);
* client -> ``{"type": "cancel"}`` stops the running answer; ``{"type": "ping"}`` -> pong;
* server -> ``ready``, ``start``, ``compacting``, ``delta``, ``tool_call``, ``tool_confirm``,
  ``tool_result``, ``sources`` (project documents used), ``context`` (Second Brain notes
  used: kind, path, title), ``memory_saved`` (Eve saved a project memory), ``done``, ``error``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import threading
import time
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from eve.auth.routes import SessionDep, StateDep, session_token
from eve.auth.service import SessionInfo, SessionLockedError
from eve.brain.store import normalize_path
from eve.chat import suggest as suggest_mod
from eve.chat.attachments import AttachmentError
from eve.chat.modes import parse_goal
from eve.chat.service import ConversationView, MessageView, SearchHit
from eve.core import load
from eve.core.config import Settings
from eve.core.errors import ConflictError, EveError, NotFoundError, RateLimitedError
from eve.mcp.types import ConfirmDecision, ConfirmRequest, Mode
from eve.providers.base import EFFORT_LEVELS, CancelToken, ProviderInfo, SteerBox
from eve.security.web import RateLimiter
from eve.state import AppState, brain_state

logger = logging.getLogger("eve.chat.ws")

router = APIRouter(tags=["chat"])

HELLO_TIMEOUT = 10.0
WS_POLICY_VIOLATION = 1008
WS_UNSUPPORTED_DATA = 1003
WS_SESSION_ENDED = 4401
WS_SESSION_LOCKED = 4423
NOTE_PATH_MAX = 512
#: Longest addition to a running answer (5C).
STEER_MAX = 4000


# -- models ----------------------------------------------------------------------------------


class ProviderOut(BaseModel):
    """A provider in the picker. Keys are never included."""

    id: str
    label: str
    default_model: str
    context_window: int
    supports_tools: bool
    offline: bool
    configured: bool
    note: str | None
    #: Model menu under the chat box, fastest first; always holds the default model.
    models: list[str]
    #: Whether the Effort slider applies to this provider.
    effort: bool = False
    #: ``api``, ``plan``, ``local`` or ``gateway`` (EVE-100).
    kind: str = "api"
    #: Effort set on the card on the Models page; None: the provider's own (round 14 C3).
    card_effort: str | None = None
    #: A local card a chat failed on that has not answered again yet (B2).
    down: bool = False

    @classmethod
    def of(cls, info: ProviderInfo) -> ProviderOut:
        """Build from an :class:`ProviderInfo`."""
        data = dict(info.__dict__)
        data["models"] = list(info.models) or [info.default_model]
        return cls(**data)


class ModelsOut(BaseModel):
    """All providers, MAIN (``default``) and the order of use of the Models page."""

    default: str
    providers: list[ProviderOut]
    #: Connected cards, MAIN first, then the fallbacks (EVE-100).
    order: list[str] = Field(default_factory=list)
    #: Whether Eve may call tools in a chat at all (``EVE_CHAT_TOOLS_ENABLED``).
    tools_enabled: bool


PERSONA_PATTERN = r"^(core|(agent|workflow):[a-z0-9][a-z0-9-]{0,63})$"


class ConversationOut(BaseModel):
    """A conversation. ``provider`` None: the chat follows the Models page order."""

    id: str
    title: str
    provider: str | None
    model: str | None
    has_summary: bool
    created_at: datetime
    updated_at: datetime
    project_id: str | None = None
    pinned: bool = False
    archived: bool = False
    #: An answer came in that the owner has not had on screen yet.
    unread: bool = False
    #: The local card (Ollama) this chat left after it failed there; offered back (B2).
    left_local: str | None = None
    #: The assistant, workflow or Eve Core this chat belongs to (Trợ lý page).
    persona: str | None = None
    #: The tool mode an assistant's chat keeps (v0.1.16 #14): the page sends it, not the
    #: assistant's current default, for this chat. None: nothing stored.
    tool_mode: str | None = None

    @classmethod
    def of(cls, view: ConversationView) -> ConversationOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class MessageOut(BaseModel):
    """A stored message."""

    id: int
    role: str
    content: str
    provider: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    tokens_estimated: bool
    status: str
    created_at: datetime
    meta: dict[str, Any] | None = None

    @classmethod
    def of(cls, view: MessageView) -> MessageOut:
        """Build from a service view."""
        return cls(**view.__dict__)


class SnippetPart(BaseModel):
    """A piece of a search snippet; ``match`` marks the words that matched."""

    text: str
    match: bool


class SearchHitOut(BaseModel):
    """A search result."""

    message_id: int
    conversation_id: str
    conversation_title: str
    role: str
    snippet: list[SnippetPart]
    created_at: datetime
    project_id: str | None = None

    @classmethod
    def of(cls, hit: SearchHit) -> SearchHitOut:
        """Build from a service hit."""
        return cls(
            message_id=hit.message_id,
            conversation_id=hit.conversation_id,
            conversation_title=hit.conversation_title,
            role=hit.role,
            snippet=[SnippetPart(text=t, match=m) for t, m in hit.snippet],
            created_at=hit.created_at,
            project_id=hit.project_id,
        )


class ConversationCreate(BaseModel):
    """New conversation."""

    provider: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=128)
    title: str = Field(default="", max_length=200)
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    persona: str | None = Field(default=None, pattern=PERSONA_PATTERN)


class ConversationPatch(BaseModel):
    """Rename, pin, archive, mark read or unread, switch provider/model, or move into a project
    (``project_id``; ``null`` moves the chat out of its project)."""

    title: str | None = Field(default=None, max_length=200)
    pinned: bool | None = None
    archived: bool | None = None
    unread: bool | None = None
    provider: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=128)
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


# -- providers ---------------------------------------------------------------------------------


@router.get("/api/models")
async def list_providers(state: StateDep, _: SessionDep) -> ModelsOut:
    """Cards and whether each is connected, MAIN and the order of use. Never a key.

    A connected ChatGPT card reads its account's model list once (kept five minutes), so the
    picker and the default follow the account (M12)."""
    registry = state.chat.registry
    for card_id in await asyncio.to_thread(registry.connected):
        await registry.models.warm(card_id)
    infos = await asyncio.to_thread(registry.available)
    order = registry.order()
    return ModelsOut(
        default=order[0] if order else state.settings.models_default,
        providers=[ProviderOut.of(i) for i in infos],
        order=order,
        tools_enabled=state.settings.chat_tools_enabled,
    )


# -- conversations ---------------------------------------------------------------------------


@router.get("/api/chat/conversations")
def list_conversations(
    state: StateDep,
    info: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    project_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
    outside_projects: bool = False,
    archived: bool = False,
    persona: Annotated[str | None, Query(pattern=PERSONA_PATTERN)] = None,
) -> list[ConversationOut]:
    """The owner's conversations, pinned then newest first; one project's with ``project_id``.
    Archived chats are left out, and only they are listed with ``archived=true``."""
    rows = state.chat.conversations(
        info.user_id,
        limit=limit,
        offset=offset,
        project_id=project_id,
        outside_projects=outside_projects,
        archived=archived,
        persona=persona,
    )
    return [ConversationOut.of(c) for c in rows]


class PersonaProjectOut(BaseModel):
    """One project of an assistant's history: ``project_id`` None is "outside any project";
    ``count`` and ``unread`` are its chats that are not archived, ``archived`` the others."""

    project_id: str | None
    count: int
    unread: int
    archived: int


@router.get("/api/chat/persona-projects")
def persona_projects(
    state: StateDep,
    info: SessionDep,
    persona: Annotated[str, Query(pattern=PERSONA_PATTERN)],
) -> list[PersonaProjectOut]:
    """Per-project chat counts of one assistant over all its chats (#15, QA W4)."""
    rows = state.chat.persona_projects(info.user_id, persona)
    return [PersonaProjectOut(**r) for r in rows]


@router.post("/api/chat/conversations", status_code=201)
def create_conversation(
    body: ConversationCreate, state: StateDep, info: SessionDep
) -> ConversationOut:
    """Start an empty conversation."""
    view = state.chat.create(
        info.user_id,
        provider=body.provider,
        model=body.model,
        title=body.title,
        project_id=body.project_id,
        persona=body.persona,
    )
    return ConversationOut.of(view)


@router.get("/api/chat/conversations/{conversation_id}")
def get_conversation(conversation_id: str, state: StateDep, info: SessionDep) -> ConversationOut:
    """One conversation."""
    return ConversationOut.of(state.chat.get(info.user_id, conversation_id))


@router.patch("/api/chat/conversations/{conversation_id}")
def patch_conversation(
    conversation_id: str, body: ConversationPatch, state: StateDep, info: SessionDep
) -> ConversationOut:
    """Rename, pin, archive, mark read or unread, change provider/model, or move into or out of
    a project."""
    extra: dict[str, Any] = {}
    if "project_id" in body.model_fields_set:
        extra["project_id"] = body.project_id
    view = state.chat.update(
        info.user_id,
        conversation_id,
        title=body.title,
        pinned=body.pinned,
        archived=body.archived,
        unread=body.unread,
        provider=body.provider,
        model=body.model,
        **extra,
    )
    return ConversationOut.of(view)


@router.delete("/api/chat/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, state: StateDep, info: SessionDep) -> None:
    """Delete a conversation and all its messages."""
    state.chat.delete(info.user_id, conversation_id, actor=info.username)


@router.post("/api/chat/conversations/{conversation_id}/compact")
async def compact_conversation(
    conversation_id: str, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """``/compact``: summarise the chat now; the newest two messages stay as they are."""
    result = await state.chat.compact(info.user_id, conversation_id)
    state.audit.record(
        "chat.compact",
        "success",
        actor=info.username,
        target=conversation_id,
        details={"summarized": result["summarized"]},
    )
    return result


#: "Gợi ý câu tiếp theo" is a Model call the owner did not type: a few a minute at most.
SUGGEST_LIMIT = RateLimiter(limit=10)


class SuggestIn(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=64)
    #: The last message the browser shows; an answer for an older one is dropped.
    last_message_id: int | None = Field(default=None, ge=1)


@router.get("/api/chat/suggest")
def suggest_status(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Whether a light Model is picked (suggestions never use the main Model)."""
    return {"available": suggest_mod.available(state.chat)}


@router.post("/api/chat/suggest")
async def suggest_next(body: SuggestIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """A guess of the owner's next message, read from the stored chat (never from the browser)."""
    wait = SUGGEST_LIMIT.hit(f"suggest:{info.user_id}")
    if wait:
        raise RateLimitedError("too many suggestions", retry_after=wait)
    return await suggest_mod.suggest_next(
        state.chat, info.user_id, body.conversation_id, body.last_message_id
    )


class PlanSwitchIn(BaseModel):
    enabled: bool


def _plan_enabled(state: AppState) -> bool:
    hub = state.chat.hub
    return hub is not None and any(on for tool, _, on in hub.catalog() if tool.name == "eve_plan")


@router.get("/api/chat/plan")
def plan_status(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Kế hoạch việc dài": whether the Model may keep a checklist (the tool eve_plan)."""
    return {"enabled": _plan_enabled(state)}


@router.put("/api/chat/plan")
def plan_switch(body: PlanSwitchIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    if state.chat.hub is None:
        raise NotFoundError("tools are not available")
    state.chat.hub.configure("eve_plan", enabled=body.enabled, actor=info.username)
    return {"enabled": _plan_enabled(state)}


class WorkFolderIn(BaseModel):
    """A folder to pin: the root's position and the path inside it."""

    root: int = Field(default=0, ge=0, le=50)
    path: str = Field(default="", max_length=400)


def _work(state: AppState) -> Any:
    work = state.chat.work
    if work is None:
        raise NotFoundError("working folders are not available")
    return work


@router.get("/api/chat/work-folders")
def work_folders(
    state: StateDep,
    info: SessionDep,
    root: Annotated[int, Query(ge=0, le=50)] = 0,
    path: Annotated[str, Query(max_length=400)] = "",
) -> dict[str, Any]:
    """Subfolders of an allowed folder, for "Ghim thư mục làm việc" (no files, no hidden)."""
    return dict(_work(state).browse(root, path))


class NewFolderIn(WorkFolderIn):
    name: str = Field(min_length=1, max_length=80)


@router.post("/api/chat/work-folders", status_code=201)
def make_work_folder(body: NewFolderIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """A new empty folder inside an allowed folder ("Tạo thư mục mới" in the picker)."""
    made = _work(state).make_folder(body.root, body.path, body.name, actor=info.username)
    return {"path": made}


@router.get("/api/chat/conversations/{conversation_id}/work-folder")
def get_work_folder(conversation_id: str, state: StateDep, info: SessionDep) -> dict[str, Any]:
    state.chat.get(info.user_id, conversation_id)
    return {"folder": _work(state).info(conversation_id), "enabled": _work(state).enabled()}


@router.put("/api/chat/conversations/{conversation_id}/work-folder")
def pin_work_folder(
    conversation_id: str, body: WorkFolderIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    state.chat.get(info.user_id, conversation_id)
    folder = _work(state).pin(conversation_id, body.root, body.path, actor=info.username)
    return {"folder": folder, "enabled": True}


@router.delete("/api/chat/conversations/{conversation_id}/work-folder", status_code=204)
def unpin_work_folder(conversation_id: str, state: StateDep, info: SessionDep) -> None:
    state.chat.get(info.user_id, conversation_id)
    _work(state).unpin(conversation_id, actor=info.username)


@router.get("/api/chat/conversations/{conversation_id}/changes")
def work_changes(conversation_id: str, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Hoàn tác thay đổi của Eve": the files Eve changed in this chat, newest first."""
    state.chat.get(info.user_id, conversation_id)
    return {"changes": _work(state).changes(conversation_id)}


@router.post("/api/chat/conversations/{conversation_id}/changes/{change_id}/undo", status_code=204)
def undo_work_change(
    conversation_id: str,
    change_id: Annotated[int, Path(ge=1)],
    state: StateDep,
    info: SessionDep,
) -> None:
    state.chat.get(info.user_id, conversation_id)
    with _UNDO_LOCK:
        _work(state).undo(conversation_id, change_id, actor=info.username)


@router.get("/api/chat/usage")
def chat_usage(state: StateDep, info: SessionDep, since: datetime | None = None) -> dict[str, Any]:
    """``/usage``: tokens used since ``since`` (the start of the caller's day) and in all."""
    if since is not None:
        since = since.replace(tzinfo=UTC) if since.tzinfo is None else since.astimezone(UTC)
    return state.chat.usage(info.user_id, since)


@router.get("/api/chat/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: str,
    state: StateDep,
    info: SessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[MessageOut]:
    """Messages in time order."""
    rows = state.chat.messages(info.user_id, conversation_id, limit=limit, before_id=before_id)
    return [MessageOut.of(m) for m in rows]


@router.post(
    "/api/chat/conversations/{conversation_id}/messages/{message_id}/receipts/{index}/undo",
    status_code=204,
)
def undo_receipt(
    conversation_id: str,
    message_id: int,
    index: int,
    state: StateDep,
    info: SessionDep,
) -> None:
    """ "Hoàn tác" under an answer: take back a change a tool made in this chat (v0.0.3 B3).

    Only what the server recorded for that message can be undone, never an id sent by the page.
    One undo at a time, so two clicks cannot both take the change back (review 2A, L2).
    """
    with _UNDO_LOCK:
        _undo(conversation_id, message_id, index, state, info)


_UNDO_LOCK = threading.Lock()


def _undo(
    conversation_id: str, message_id: int, index: int, state: AppState, info: SessionInfo
) -> None:
    item = state.chat.receipt(info.user_id, conversation_id, message_id, index)
    if item.get("undone"):
        raise ConflictError("already undone")
    undo = item.get("undo") or {}
    kind = undo.get("kind")
    target = str(undo.get("sha") or undo.get("id") or "")
    if kind == "commit":
        try:
            state.brain.revert(target)
        except EveError as exc:
            raise ConflictError(
                "the note changed after this; open its history to restore it"
            ) from exc
    elif kind == "card":
        try:
            card = state.jobs.kanban.get(target)
            state.jobs.tasks.delete(target, card.version, actor=info.username)
        except NotFoundError:
            pass  # already gone
    elif kind == "reminder":
        with contextlib.suppress(NotFoundError):
            state.jobs.jobs.delete(target, actor=info.username)
    elif kind == "memory":
        # eve_memory (v0.0.3 Đợt 5, H1): remembered, changed or forgotten from this chat
        try:
            state.learning.undo_chat(target, actor=info.username)
        except EveError as exc:
            raise ConflictError(
                "the memory changed after this; open it on the Tự học page to change it"
            ) from exc
    elif kind == "improve":
        # eve_improve (v0.0.3 Đợt 5, H18): a change #N made on the owner's word.
        try:
            state.improve.undo(target, actor=info.username)
        except EveError as exc:
            raise ConflictError(exc.message) from exc
    elif kind == "lesson":
        # A lesson an assistant just learned (v0.0.3 A1): revoked, so it is not learned again.
        with contextlib.suppress(NotFoundError):
            state.lessons.revoke(str(undo.get("agent") or ""), int(target or 0), by=info.username)
    elif kind == "folder":
        # A file Eve wrote or edited in the chat's working folder (v0.1.0).
        work = state.chat.work
        if work is None:
            raise ConflictError("working folders are not available")
        work.undo(conversation_id, int(target or 0), actor=info.username)
    elif kind == "notify":
        # A change to the notification filter (2E, eve_notify).
        if state.core.notify_policy.undo(target) is None:
            raise ConflictError("this change was undone already or something changed after it")
    else:
        raise ConflictError("this change cannot be undone here")
    state.chat.mark_undone(info.user_id, conversation_id, message_id, index)
    state.audit.record(
        "chat.undo", "success", actor=info.username, target=f"{conversation_id}:{message_id}"
    )


# How much of an oversize upload is read and dropped before answering (the proxy stops a
# body at 101 MB, so behind it the whole upload is always read).
_DRAIN_BYTES = 128 * 1024 * 1024


@router.post("/api/chat/attachments", status_code=201)
async def upload_attachment(
    request: Request,
    state: StateDep,
    info: SessionDep,
    name: Annotated[str, Query(min_length=1, max_length=200)],
) -> Any:
    """Stage a file for the next message ("+" > Đính kèm tệp, v0.0.3 Wiki). The body is the
    raw file; it is streamed to disk and cut off at the size limit (as project uploads)."""
    store = state.chat.attachments
    if store is None:
        raise ConflictError("attachments are not available")
    upload = await asyncio.to_thread(store.new_upload)
    size = 0
    try:
        with upload.open("wb") as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size <= store.max_bytes:
                    handle.write(chunk)
                elif size > store.max_bytes + _DRAIN_BYTES:
                    break
                # Past the limit nothing more is kept, but the rest is still read: an answer
                # sent while the proxy is mid-upload gets lost and the browser sees 502
                # instead of the reason (QA2-007).
        if size > store.max_bytes:
            raise AttachmentError("tệp quá lớn", reason="too_large")
        item = await asyncio.to_thread(store.add, upload, name)
    except ClientDisconnect:
        # The browser went away mid-upload (tab closed, upload cancelled): nothing is kept and
        # nobody waits for an answer, so this is not an error to log (R2-N04).
        return Response(status_code=499)
    finally:
        upload.unlink(missing_ok=True)
    state.audit.record("chat.attach", "success", actor=info.username, target=item.id)
    return item.public()


@router.get("/api/chat/conversations/{conversation_id}/images/{image_id}")
def chat_image(
    state: StateDep,
    info: SessionDep,
    conversation_id: str,
    image_id: Annotated[str, Path(pattern=r"^[0-9a-z-]{8,64}$")],
) -> FileResponse:
    """A picture of one of the owner's chats (5D), served sandboxed and never cached."""
    path, mime = state.chat.image_file(info.user_id, conversation_id, image_id)
    return FileResponse(
        path,
        media_type=mime,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.get("/api/chat/search")
def search(
    state: StateDep,
    info: SessionDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    persona: Annotated[str | None, Query(pattern=PERSONA_PATTERN)] = None,
) -> list[SearchHitOut]:
    """Full-text search across all conversations; with ``persona`` only that assistant's
    chats, by title (``role`` "title") and by message (#15)."""
    hits = state.chat.search(info.user_id, q, limit=limit, persona=persona)
    return [SearchHitOut.of(h) for h in hits]


# -- WebSocket -------------------------------------------------------------------------------


#: "Eve đã trả lời xong" notices being filed (2E N4); kept so they are not collected mid-way.
_ANSWER_TASKS: set[asyncio.Task[None]] = set()
#: Workflow runs whose page went away (QA5-002, v0.1.28): kept here so they run to their end.
_DETACHED_RUNS: set[asyncio.Task[None]] = set()


def max_frame(settings: Settings) -> int:
    """Most characters of one frame a browser sends. A character is at most 4 bytes on the wire:
    ``eve serve`` refuses anything longer before it is read into memory."""
    return settings.chat_max_message_chars * 4 + 4096


class _Socket:
    """One chat connection: authentication, one running answer at a time, cancellation."""

    def __init__(self, ws: WebSocket, state: AppState, token: str, info: SessionInfo) -> None:
        self.ws = ws
        self.state = state
        self.token = token
        self.info = info
        self.task: asyncio.Task[None] | None = None
        self.cancel: CancelToken | None = None
        self.steer: SteerBox | None = None
        #: The chat the running answer belongs to (set by its ``start`` event).
        self.steer_conv = ""
        self.max_frame = max_frame(state.settings)
        self.pending: dict[str, asyncio.Future[ConfirmDecision]] = {}
        #: The running turn is a workflow run: background work that outlives this socket.
        self.workflow_run = False
        #: The browser is gone; a run that goes on sends nothing and asks nothing.
        self.closed = False

    async def send(self, payload: dict[str, Any]) -> None:
        if self.closed:
            return
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await self.ws.send_text(json.dumps(payload, ensure_ascii=False))

    async def error(self, code: str, message: str) -> None:
        await self.send({"type": "error", "code": code, "message": message})

    async def confirm(self, request: ConfirmRequest) -> ConfirmDecision:
        """Ask the browser to approve a ``full`` tool call and wait for the answer."""
        if self.closed:
            # Nobody is there to answer (a workflow run going on after its page closed).
            return ConfirmDecision(approved=False)
        future: asyncio.Future[ConfirmDecision] = asyncio.get_running_loop().create_future()
        self.pending[request.id] = future
        try:
            await self.send(
                {
                    "type": "tool_confirm",
                    "id": request.id,
                    "tool": request.tool,
                    "description": request.description,
                    "level": request.level.value,
                    "source": request.source,
                    "arguments": request.arguments,
                    "max_minutes": request.max_grant_minutes,
                    "service": request.service,
                    "untrusted": request.untrusted,
                }
            )
            return await future
        finally:
            self.pending.pop(request.id, None)

    def deny_pending(self) -> None:
        for future in self.pending.values():
            if not future.done():
                future.set_result(ConfirmDecision(approved=False))

    def answer(self, frame: dict[str, Any]) -> None:
        future = self.pending.get(str(frame.get("id", "")))
        if future is None or future.done():
            return
        try:
            minutes = max(0, int(frame.get("minutes") or 0))
        except (TypeError, ValueError):
            minutes = 0
        future.set_result(
            ConfirmDecision(approved=frame.get("approve") is True, minutes=minutes, by_owner=True)
        )

    async def run_reply(self, frame: dict[str, Any], cancel: CancelToken) -> None:
        mode_raw = frame.get("tool_mode")
        try:
            mode = Mode(str(mode_raw)) if mode_raw else None
        except ValueError:
            await self.error("bad_frame", "tool_mode must be off, readonly, safe or full")
            return
        effort = frame.get("effort")
        if effort is not None and effort not in EFFORT_LEVELS:
            await self.error("bad_frame", "effort must be one of " + ", ".join(EFFORT_LEVELS))
            return
        note = frame.get("note")
        if note is not None and _note_path(note) is None:
            await self.error("bad_frame", "note must be the path of a .md note")
            return
        if frame.get("goal") is not None and parse_goal(frame.get("goal")) is None:
            await self.error("bad_frame", "goal must be {text, round 1..5}")
            return
        started = time.monotonic()
        parts: list[str] = []
        done: dict[str, Any] | None = None
        try:
            async for event in self.state.chat.reply(
                self.info.user_id,
                str(frame.get("text", "")),
                conversation_id=_opt_str(frame.get("conversation_id")),
                # "" unpins the chat: it follows the order of the Models page (D2)
                provider=_opt_str(frame.get("provider"), allow_empty=True),
                model=_opt_str(frame.get("model"), allow_empty=True),
                cancel=cancel,
                actor=self.info.username,
                tool_mode=mode,
                confirm=self.confirm,
                project_id=_project_id(frame.get("project_id")),
                replace_from=_message_id(frame.get("replace_from")),
                effort=effort,
                note=_note_path(note),
                attachments=_attachment_ids(frame.get("attachments")),
                persona=_persona(frame.get("persona")),
                steer=self.steer,
                plan=frame.get("plan") is True,
                goal=parse_goal(frame.get("goal")),
            ):
                if event.get("type") == "start":
                    # Words added mid-answer must name this chat (the page may show another).
                    self.steer_conv = str(event.get("conversation_id") or "")
                if event.get("type") == "workflow":
                    self.workflow_run = True
                if event.get("type") == "delta":
                    parts.append(str(event.get("text") or ""))
                elif event.get("type") == "done":
                    done = event
                await self.send(event)
            if done is not None and done.get("status") == "complete":
                # In the background: the socket takes the next message at once.
                task = asyncio.create_task(
                    asyncio.to_thread(
                        self._answered, done, "".join(parts), time.monotonic() - started
                    )
                )
                _ANSWER_TASKS.add(task)
                task.add_done_callback(_ANSWER_TASKS.discard)
        except EveError as exc:
            await self.error(exc.code, exc.message)
        except Exception:
            logger.exception("chat reply failed")
            await self.error("internal_error", "internal server error")

    def _answered(self, done: dict[str, Any], answer: str, seconds: float) -> None:
        """Tell the owner an answer is ready when they are not reading this chat (2E N4)."""
        conv_id = str(done.get("conversation_id") or "")
        if not conv_id:
            return
        try:
            conv = self.state.chat.get(self.info.user_id, conv_id)
            untrusted = self.state.chat._is_untrusted(conv_id)
        except Exception:
            logger.warning("answered notice skipped", exc_info=True)
            return
        if conv.persona:
            path = f"/partners?p={quote(conv.persona, safe=':')}&c={conv_id}"
        else:
            path = f"/chat?c={conv_id}"
        self.state.jobs.chat_answered(
            conv_id,
            title=conv.title,
            answer=answer,
            seconds=seconds,
            untrusted=untrusted,
            path=path,
        )

    async def handle(self, raw: str) -> bool:
        """Process one frame. Returns False when the socket must close."""
        if len(raw) > self.max_frame:
            await self.error("frame_too_large", "message too large")
            return True
        try:
            frame = json.loads(raw)
        except (ValueError, RecursionError):  # not JSON, or nested past any reading
            await self.error("bad_frame", "frames must be JSON objects")
            return True
        if not isinstance(frame, dict):
            await self.error("bad_frame", "frames must be JSON objects")
            return True
        kind = frame.get("type")
        if kind == "ping":
            if not await self._check_session(touch=False):
                return False
            await self.send({"type": "pong"})
        elif kind == "cancel":
            if self.cancel is not None:
                self.cancel.cancel()
            self.deny_pending()
        elif kind == "confirm":
            # A tool call must not be approved from a session that has locked meanwhile.
            if not await self._check_session(touch=True):
                return False
            self.answer(frame)
        elif kind == "send":
            return await self._send(frame)
        elif kind == "steer":
            return await self._steer(frame)
        else:
            await self.error("bad_frame", "unknown frame type")
        return True

    async def _check_session(self, *, touch: bool) -> bool:
        """Re-check the session; on lock or sign-out stop any reply and close the socket."""
        try:
            self.info = await asyncio.to_thread(self.state.auth.validate, self.token, touch=touch)
            return True
        except SessionLockedError:
            code, message, close = (
                "session_locked",
                "session locked; unlock it first",
                WS_SESSION_LOCKED,
            )
        except EveError:
            code, message, close = (
                "unauthenticated",
                "session ended; sign in again",
                WS_SESSION_ENDED,
            )
        if self.cancel is not None:
            self.cancel.cancel()
        self.deny_pending()
        await self.error(code, message)
        await self.ws.close(code=close)
        return False

    async def _send(self, frame: dict[str, Any]) -> bool:
        if self.task is not None and not self.task.done():
            await self.error("busy", "an answer is still running; cancel it first")
            return True
        if not await self._check_session(touch=True):
            return False
        wait = self.state.chat_limiter.hit(f"chat:{self.info.user_id}")
        if wait:
            err = RateLimitedError("too many messages", retry_after=wait)
            await self.error(err.code, err.message)
            return True
        self.cancel = CancelToken()
        self.steer = SteerBox()
        self.steer_conv = ""
        self.workflow_run = False
        self.task = asyncio.create_task(self.run_reply(frame, self.cancel), name=load.ANSWER_TASK)
        return True

    async def _steer(self, frame: dict[str, Any]) -> bool:
        """Words added while an answer runs (5C). Only a card that takes them mid-answer
        accepts them; otherwise ``steer_refused`` hands them back for the page to send as the
        next message (never an ``error``: the answer itself goes on)."""
        text = str(frame.get("text") or "").strip()
        if not text or len(text) > STEER_MAX:
            await self.send(
                {"type": "steer_refused", "reason": "bad_text", "text": text[:STEER_MAX]}
            )
            return True
        if not await self._check_session(touch=True):
            return False
        running = self.task is not None and not self.task.done()
        if running and self.state.chat_limiter.hit(f"chat:{self.info.user_id}"):
            await self.send({"type": "steer_refused", "reason": "rate_limited", "text": text})
            return True
        same_chat = bool(self.steer_conv) and frame.get("conversation_id") == self.steer_conv
        if not running or not same_chat or self.steer is None or not self.steer.put(text):
            await self.send({"type": "steer_refused", "reason": "not_now", "text": text})
        return True

    async def shutdown(self) -> None:
        """The socket closed. A chat answer stops with it (ADR-0005: the answer belongs to
        the connection). A workflow run does not (QA5-002, v0.1.28): it is background work
        with its own history, so closing the tab, leaving the page or reloading lets it run
        to its end; "Dừng" (the ``cancel`` frame, or the run's stop call) still stops it. A
        tool call waiting for the owner's answer is refused: nobody is there to give it."""
        self.closed = True
        self.deny_pending()
        if self.task is not None and not self.task.done():
            if self.workflow_run:
                _DETACHED_RUNS.add(self.task)
                self.task.add_done_callback(_DETACHED_RUNS.discard)
                return
            if self.cancel is not None:
                self.cancel.cancel()
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await asyncio.wait_for(self.task, timeout=5)


def _project_id(value: object) -> str | None:
    """A project id from a frame (32 hex characters) or None; the service checks ownership."""
    text = str(value) if isinstance(value, str) else ""
    return text if re.fullmatch(r"[0-9a-f]{32}", text) else None


def _persona(value: object) -> str | None:
    """``agent:<slug>``, ``workflow:<slug>`` or ``core`` from a frame, else None."""
    text = str(value) if isinstance(value, str) else ""
    return text if re.fullmatch(PERSONA_PATTERN, text) else None


def _attachment_ids(raw: Any) -> list[str] | None:
    """Ids of staged files sent with a message (strings only, at most 10 looked at)."""
    if not isinstance(raw, list):
        return None
    return [str(x)[:32] for x in raw[:10] if isinstance(x, str)]


def _note_path(value: object) -> str | None:
    """A note path from a frame (vault-relative ``.md``) or None; the store checks the rest."""
    if not isinstance(value, str) or not value or len(value) > NOTE_PATH_MAX:
        return None
    try:
        path = normalize_path(value)
    except EveError:
        return None
    return path if path.lower().endswith(".md") else None


def _message_id(value: object) -> int | None:
    """A positive message id from a frame, or None; the service checks it belongs to the chat."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _opt_str(value: object, *, allow_empty: bool = False) -> str | None:
    if value is None:
        return None
    text = str(value)[:128]
    if not text and not allow_empty:
        return None
    return text


@router.websocket("/ws/chat")
async def chat_socket(ws: WebSocket) -> None:
    """Streaming chat. Host and Origin are checked by the outer middleware."""
    try:
        state = brain_state(ws)
    except EveError:
        await ws.close(code=WS_POLICY_VIOLATION)
        return
    token = session_token(ws, state.settings)
    try:
        info = await asyncio.to_thread(state.auth.validate, token)
    except SessionLockedError:
        await ws.accept()
        await ws.close(code=WS_SESSION_LOCKED)
        return
    except EveError:
        await ws.close(code=WS_POLICY_VIOLATION)
        return
    await ws.accept()
    try:
        hello = json.loads(await asyncio.wait_for(ws.receive_text(), HELLO_TIMEOUT))
    except WebSocketDisconnect:
        return  # the tab closed right after it opened: nobody to close it for (SEC1-01)
    except (TimeoutError, ValueError, KeyError, RecursionError):
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await ws.close(code=WS_POLICY_VIOLATION)
        return
    if (
        not isinstance(hello, dict)
        or hello.get("type") != "hello"
        or not info.csrf_matches(str(hello.get("csrf", "")))
    ):
        await ws.close(code=WS_POLICY_VIOLATION)
        return
    socket = _Socket(ws, state, token or "", info)
    main = await asyncio.to_thread(state.chat.registry.main)
    await socket.send({"type": "ready", "default_provider": main or state.settings.models_default})
    try:
        while True:
            raw = await ws.receive_text()
            if not await socket.handle(raw):
                break
    except WebSocketDisconnect:
        pass
    except KeyError:  # a binary frame: the page only ever sends text (DEV1-05)
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await ws.close(code=WS_UNSUPPORTED_DATA)
    finally:
        await socket.shutdown()
