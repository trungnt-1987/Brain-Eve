# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Chat logic: conversations, history, full-text search and streaming replies.

Message content is never written to the application log (privacy, ISO 27001 A.8.11/A.8.15);
only ids, engine names and token counts are.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from eve.chat.models import ChatMessage, Conversation
from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.engines import compaction
from eve.engines.base import (
    CancelToken,
    Done,
    EngineRequest,
    Message,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
)
from eve.engines.registry import SPECS, EngineRegistry
from eve.mcp.hub import McpHub
from eve.mcp.types import Confirmer, Mode, ToolContext
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.chat")

#: Extra system-prompt text for a user message (the Second Brain plugs in here in M4).
ContextHook = Callable[[str], str]

MARK_START = "\x02"
MARK_END = "\x03"
_TOKEN = re.compile(r"\w+", re.UNICODE)
TITLE_CHARS = 60


class InvalidChatError(EveError):
    """Bad chat input."""

    code = "invalid_chat"


@dataclass(frozen=True)
class ConversationView:
    """A conversation as the API returns it."""

    id: str
    title: str
    engine: str
    model: str | None
    has_summary: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class MessageView:
    """A message as the API returns it."""

    id: int
    role: str
    content: str
    engine: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    tokens_estimated: bool
    status: str
    created_at: datetime


@dataclass(frozen=True)
class SearchHit:
    """One search result. ``snippet`` is a list of (text, is_match) pieces, never HTML."""

    message_id: int
    conversation_id: str
    conversation_title: str
    role: str
    snippet: list[tuple[str, bool]]
    created_at: datetime


def _conv_view(c: Conversation) -> ConversationView:
    return ConversationView(
        id=c.id,
        title=c.title,
        engine=c.engine,
        model=c.model,
        has_summary=bool(c.summary),
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _msg_view(m: ChatMessage) -> MessageView:
    return MessageView(
        id=m.id,
        role=m.role,
        content=m.content,
        engine=m.engine,
        model=m.model,
        input_tokens=m.input_tokens,
        output_tokens=m.output_tokens,
        tokens_estimated=m.tokens_estimated,
        status=m.status,
        created_at=m.created_at,
    )


def fts_query(query: str) -> str | None:
    """Turn free text into a safe FTS5 query: each word quoted, prefix-matched, ANDed.

    Quoting every token means FTS5 operators typed by the user (OR, NEAR, ``*``, ``:``) are
    treated as plain words and cannot cause syntax errors or column filters.
    """
    tokens = _TOKEN.findall(query)[:12]
    if not tokens:
        return None
    return " ".join(f'"{token}"*' for token in tokens)


def split_snippet(snippet: str) -> list[tuple[str, bool]]:
    """Split an FTS5 snippet with control-character markers into (text, is_match) pieces."""
    pieces: list[tuple[str, bool]] = []
    for i, part in enumerate(re.split(f"[{MARK_START}{MARK_END}]", snippet)):
        if part:
            pieces.append((part, i % 2 == 1))
    return pieces


class ChatService:
    """Everything the chat API and WebSocket need."""

    def __init__(
        self,
        db: Database,
        registry: EngineRegistry,
        settings: Settings,
        audit: AuditLog,
        context_hook: ContextHook | None = None,
        hub: McpHub | None = None,
    ) -> None:
        self._db = db
        self.registry = registry
        self._settings = settings
        self._audit = audit
        self.context_hook = context_hook
        self.hub = hub

    # -- conversations -----------------------------------------------------------------------

    def _check_engine(self, engine: str) -> None:
        if engine not in SPECS and engine not in {e.id for e in self.registry.available()}:
            raise InvalidChatError(f"unknown engine {engine!r}")

    def _owned(self, session: Session, user_id: int, conversation_id: str) -> Conversation:
        conv = session.get(Conversation, conversation_id)
        if conv is None or conv.user_id != user_id:
            raise NotFoundError("conversation not found")
        return conv

    def create(
        self, user_id: int, *, engine: str | None = None, model: str | None = None, title: str = ""
    ) -> ConversationView:
        """Start an empty conversation."""
        engine = engine or self._settings.engine_default
        self._check_engine(engine)
        conv = Conversation(
            id=uuid.uuid4().hex, user_id=user_id, title=title[:200], engine=engine, model=model
        )
        with self._db.session() as session:
            session.add(conv)
        return _conv_view(conv)

    def conversations(
        self, user_id: int, *, limit: int = 50, offset: int = 0
    ) -> list[ConversationView]:
        """Newest first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(Conversation)
                .where(Conversation.user_id == user_id)
                .order_by(Conversation.updated_at.desc(), Conversation.id)
                .limit(limit)
                .offset(offset)
            )
            return [_conv_view(c) for c in rows]

    def get(self, user_id: int, conversation_id: str) -> ConversationView:
        """One conversation, or 404 (also for someone else's)."""
        with self._db.session() as session:
            return _conv_view(self._owned(session, user_id, conversation_id))

    def update(
        self,
        user_id: int,
        conversation_id: str,
        *,
        title: str | None = None,
        engine: str | None = None,
        model: str | None = None,
    ) -> ConversationView:
        """Rename or switch engine/model. An empty ``model`` string resets to the default."""
        if engine is not None:
            self._check_engine(engine)
        with self._db.session() as session:
            conv = self._owned(session, user_id, conversation_id)
            if title is not None:
                conv.title = title.strip()[:200]
            if engine is not None and engine != conv.engine:
                conv.engine = engine
                conv.model = None
            if model is not None:
                conv.model = model or None
            return _conv_view(conv)

    def delete(self, user_id: int, conversation_id: str, *, actor: str) -> None:
        """Delete a conversation and its messages (the FTS index follows by trigger)."""
        with self._db.session() as session:
            conv = self._owned(session, user_id, conversation_id)
            session.execute(delete(ChatMessage).where(ChatMessage.conversation_id == conv.id))
            session.delete(conv)
        self._audit.record("chat.delete", "success", actor=actor, target=conversation_id)

    def messages(
        self, user_id: int, conversation_id: str, *, limit: int = 200, before_id: int | None = None
    ) -> list[MessageView]:
        """Messages in time order; page backwards with ``before_id``."""
        with self._db.session() as session:
            self._owned(session, user_id, conversation_id)
            stmt = select(ChatMessage).where(ChatMessage.conversation_id == conversation_id)
            if before_id is not None:
                stmt = stmt.where(ChatMessage.id < before_id)
            rows = list(session.scalars(stmt.order_by(ChatMessage.id.desc()).limit(limit)))
            return [_msg_view(m) for m in reversed(rows)]

    # -- search ------------------------------------------------------------------------------

    def search(self, user_id: int, query: str, *, limit: int = 20) -> list[SearchHit]:
        """Full-text search over all of the owner's messages, best match first."""
        if self._db.engine.dialect.name != "sqlite":
            return self._search_like(user_id, query, limit)
        match = fts_query(query)
        if match is None:
            return []
        sql = text(
            "SELECT m.id AS id, snippet(chat_messages_fts, 0, :a, :b, '…', 16) AS snip "
            "FROM chat_messages_fts "
            "JOIN chat_messages m ON m.id = chat_messages_fts.rowid "
            "JOIN conversations c ON c.id = m.conversation_id "
            "WHERE chat_messages_fts MATCH :q AND c.user_id = :uid "
            "ORDER BY bm25(chat_messages_fts) LIMIT :limit"
        )
        with self._db.session() as session:
            rows = session.execute(
                sql,
                {"a": MARK_START, "b": MARK_END, "q": match, "uid": user_id, "limit": limit},
            ).all()
            return self._hits(session, [(int(r.id), str(r.snip)) for r in rows])

    def _search_like(self, user_id: int, query: str, limit: int) -> list[SearchHit]:
        words = _TOKEN.findall(query)[:12]
        if not words:
            return []
        with self._db.session() as session:
            stmt = (
                select(ChatMessage.id, ChatMessage.content)
                .join(Conversation, Conversation.id == ChatMessage.conversation_id)
                .where(Conversation.user_id == user_id)
            )
            for word in words:
                escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                stmt = stmt.where(ChatMessage.content.ilike(f"%{escaped}%", escape="\\"))
            rows = session.execute(stmt.order_by(ChatMessage.id.desc()).limit(limit)).all()
            return self._hits(session, [(int(r[0]), str(r[1])[:200]) for r in rows])

    def _hits(self, session: Session, rows: list[tuple[int, str]]) -> list[SearchHit]:
        if not rows:
            return []
        found = {
            m.id: (m, c)
            for m, c in session.execute(
                select(ChatMessage, Conversation)
                .join(Conversation, Conversation.id == ChatMessage.conversation_id)
                .where(ChatMessage.id.in_([r[0] for r in rows]))
            )
        }
        hits = []
        for message_id, snip in rows:
            message, conv = found[message_id]
            hits.append(
                SearchHit(
                    message_id=message_id,
                    conversation_id=conv.id,
                    conversation_title=conv.title,
                    role=message.role,
                    snippet=split_snippet(snip),
                    created_at=message.created_at,
                )
            )
        return hits

    # -- replies -----------------------------------------------------------------------------

    def _begin_turn(
        self,
        user_id: int,
        conversation_id: str | None,
        content: str,
        engine: str | None,
        model: str | None,
    ) -> tuple[Conversation, int, list[tuple[int, Message]]]:
        """Store the user message and load the history the model will see."""
        with self._db.session() as session:
            if conversation_id:
                conv = self._owned(session, user_id, conversation_id)
                if engine and engine != conv.engine:
                    self._check_engine(engine)
                    conv.engine = engine
                    conv.model = None
                if model is not None:
                    conv.model = model or None
            else:
                chosen = engine or self._settings.engine_default
                self._check_engine(chosen)
                conv = Conversation(
                    id=uuid.uuid4().hex, user_id=user_id, title="", engine=chosen, model=model
                )
                session.add(conv)
                session.flush()  # the conversation row must exist before its messages
            if not conv.title:
                conv.title = " ".join(content.split())[:TITLE_CHARS]
            conv.updated_at = utcnow()
            user_message = ChatMessage(conversation_id=conv.id, role="user", content=content)
            session.add(user_message)
            session.flush()
            stmt = select(ChatMessage).where(
                ChatMessage.conversation_id == conv.id,
                ChatMessage.status != "error",
                ChatMessage.role.in_(["user", "assistant"]),
            )
            if conv.summary_through_id is not None:
                stmt = stmt.where(ChatMessage.id > conv.summary_through_id)
            history = [
                (m.id, Message(Role(m.role), m.content))
                for m in session.scalars(stmt.order_by(ChatMessage.id))
                if m.content
            ]
            return conv, user_message.id, history

    def _save_summary(self, conversation_id: str, summary: str, through_id: int) -> None:
        with self._db.session() as session:
            session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(summary=summary, summary_through_id=through_id)
            )

    def _finish_turn(self, conversation_id: str, message: ChatMessage) -> int:
        with self._db.session() as session:
            session.add(message)
            session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=utcnow())
            )
            session.flush()
            return message.id

    def message_count(self, conversation_id: str) -> int:
        """Number of stored messages (used by tests and the UI)."""
        with self._db.session() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(ChatMessage)
                    .where(ChatMessage.conversation_id == conversation_id)
                )
                or 0
            )

    def _mark_untrusted(self, conversation_id: str) -> None:
        with self._db.session() as session:
            session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(untrusted=True)
            )

    async def reply(
        self,
        user_id: int,
        content: str,
        *,
        conversation_id: str | None = None,
        engine: str | None = None,
        model: str | None = None,
        cancel: CancelToken | None = None,
        actor: str | None = None,
        tool_mode: Mode | None = None,
        confirm: Confirmer | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Store the user message, stream the answer, store it. Yields protocol events.

        When the model asks for tools, the MCP Hub runs them (EVE-025) and the model is called
        again with the results, up to ``tool_max_rounds`` times. Tool exchanges stay inside
        the turn: only the final text is stored as the assistant message; every call is in
        the audit log.
        """
        content = content.strip()
        if not content:
            raise InvalidChatError("message is empty")
        if len(content) > self._settings.chat_max_message_chars:
            raise InvalidChatError(
                "message is too long", limit=self._settings.chat_max_message_chars
            )
        cancel = cancel or CancelToken()
        conv, user_message_id, history = await asyncio.to_thread(
            self._begin_turn, user_id, conversation_id, content, engine, model
        )
        if (actor or "").startswith("channel:"):
            # Text from a messaging channel may be forwarded third-party content: mark the
            # chat at once, so it stays guarded if the owner continues it on the web (SR-01).
            await asyncio.to_thread(self._mark_untrusted, conv.id)
        yield {
            "type": "start",
            "conversation_id": conv.id,
            "title": conv.title,
            "user_message_id": user_message_id,
            "engine": conv.engine,
            "model": conv.model,
        }
        parts: list[str] = []
        engine_obj = None
        try:
            engine_obj = await asyncio.to_thread(self.registry.get, conv.engine)
            system = self._settings.chat_system_prompt
            if self.context_hook is not None:
                system += await asyncio.to_thread(self.context_hook, content)
            summary = conv.summary
            messages = [m for _, m in history]
            budget = compaction.make_budget(
                engine_obj.context_window,
                self._settings.chat_max_output_tokens,
                self._settings.chat_context_budget_tokens,
                self._settings.chat_compaction_ratio,
            )
            if compaction.needs_compaction(messages, system, summary, budget):
                split = compaction.split_recent(messages, budget)
                if split > 0:
                    yield {"type": "compacting"}
                    summary = await compaction.summarize(engine_obj, summary, messages[:split])
                    await asyncio.to_thread(
                        self._save_summary, conv.id, summary, history[split - 1][0]
                    )
                    messages = messages[split:]
                    logger.info(
                        "chat compacted",
                        extra={"conversation": conv.id, "summarized": split},
                    )
            if summary:
                system += compaction.summary_preamble(summary)
            mode = tool_mode or Mode(self._settings.tools_default_mode)
            tools = (
                tuple(await asyncio.to_thread(self.hub.specs, mode))
                if self.hub is not None and engine_obj.supports_tools and mode is not Mode.OFF
                else ()
            )
            ctx = ToolContext(actor=actor, user_id=user_id, conversation_id=conv.id)
            convo = list(messages)
            usage_in = usage_out = 0
            estimated = False
            done: Done | None = None
            max_rounds = self._settings.tool_max_rounds
            for round_no in range(max_rounds + 1):
                request = EngineRequest(
                    messages=convo,
                    system=system,
                    model=conv.model,
                    tools=tools if round_no < max_rounds else (),
                    max_tokens=self._settings.chat_max_output_tokens,
                )
                calls: list[ToolCall] = []
                round_text: list[str] = []
                if round_no > 0 and parts and not parts[-1].endswith("\n"):
                    parts.append("\n\n")
                    yield {"type": "delta", "text": "\n\n"}
                async for event in engine_obj.run(request, cancel):
                    if isinstance(event, TextDelta):
                        parts.append(event.text)
                        round_text.append(event.text)
                        yield {"type": "delta", "text": event.text}
                    elif isinstance(event, ToolCallEvent):
                        calls.append(event.call)
                    elif isinstance(event, Done):
                        done = event
                        usage_in += event.usage.input_tokens
                        usage_out += event.usage.output_tokens
                        estimated = estimated or event.usage.estimated
                if done is None or done.stop_reason == "cancelled" or not calls:
                    break
                if self.hub is None or not tools:
                    for call in calls:  # engine asked for tools we did not offer
                        yield {"type": "tool_call", "id": call.id, "name": call.name}
                    break
                convo.append(Message(Role.ASSISTANT, "".join(round_text), tool_calls=tuple(calls)))
                for call in calls:
                    tool = await asyncio.to_thread(self.hub.find, call.name)
                    yield {
                        "type": "tool_call",
                        "id": call.id,
                        "name": call.name,
                        "level": tool.level.value if tool else None,
                        "source": tool.source if tool else None,
                    }
                    if cancel.cancelled:
                        outcome_text, status = "Cancelled by the owner.", "cancelled"
                    else:
                        outcome = await self.hub.call(call, ctx, mode, confirm)
                        outcome_text, status = outcome.text, outcome.status
                    yield {
                        "type": "tool_result",
                        "id": call.id,
                        "name": call.name,
                        "status": status,
                        "preview": outcome_text[:300],
                    }
                    convo.append(
                        Message(Role.TOOL, outcome_text, tool_call_id=call.id, name=call.name)
                    )
                if cancel.cancelled:
                    done = Done("cancelled", done.usage, done.model)
                    break
            if done is None:  # Engine.run always ends with Done
                raise RuntimeError("engine stream ended without Done")
            usage = Usage(usage_in, usage_out, estimated)
            status = "cancelled" if done.stop_reason == "cancelled" else "complete"
            message = ChatMessage(
                conversation_id=conv.id,
                role="assistant",
                content="".join(parts),
                engine=engine_obj.id,
                model=done.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                tokens_estimated=usage.estimated,
                status=status,
            )
            message_id = await asyncio.to_thread(self._finish_turn, conv.id, message)
            logger.info(
                "chat reply",
                extra={
                    "conversation": conv.id,
                    "engine": engine_obj.id,
                    "model": done.model,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "status": status,
                },
            )
            yield {
                "type": "done",
                "conversation_id": conv.id,
                "message_id": message_id,
                "status": status,
                "stop_reason": done.stop_reason,
                "model": done.model,
                "usage": {
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "estimated": usage.estimated,
                },
            }
        except EveError as exc:
            failed = ChatMessage(
                conversation_id=conv.id,
                role="assistant",
                content="".join(parts),
                engine=engine_obj.id if engine_obj else conv.engine,
                model=conv.model,
                status="error",
            )
            await asyncio.to_thread(self._finish_turn, conv.id, failed)
            self._audit.record(
                "chat.engine_error",
                "failure",
                actor=actor,
                target=conv.engine,
                details={"code": exc.code, "conversation": conv.id},
            )
            yield {"type": "error", "code": exc.code, "message": exc.message}
