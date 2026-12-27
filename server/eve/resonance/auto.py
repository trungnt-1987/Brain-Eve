# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Auto: an assistant that looks around by itself and speaks only when it is worth it, and the
owner's reactions on answers (v0.0.3 Q4, as in ma_nguon-mau).

* Turning Auto on hands the assistant FULL tools in its own chat; the page asks the owner
  every time it is switched on. As in ma_nguon-mau, every call of the wake is allowed, also
  one the taint guard would hold in a chat (2C keep/remove table K1).
* Each wake is a turn in the assistant's own chat with its role, memory and lessons. It ends
  with ``[SILENT]`` or a short message: ``[NHẮC]`` marks a reminder with a time ("Nhắc lịch"),
  anything else is a suggestion ("Gợi ý của trợ lý").
* The assistant can set "Sẽ tự kiểm lại" moments (``eve_checkback``); at that time it wakes,
  checks again and decides whether to speak.
* Its rhythm follows :mod:`eve.resonance.pulse`: ❤️ or 👍 make it look around more often (up to
  hourly), a message ignored for a day or a 😢 / 😡 make it slower. Wakes per day are capped.
* Opportunities (ma_nguon-mau pulse 5.5): a goal of the assistant left waiting, paused or
  blocked for a day is listed once in the next wake (keyed by goal and its last change), and
  while one waits a quiet spell does not slow the rhythm.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any

from sqlalchemy import delete, func, or_, select, update

from eve.agents.persona import PersonaService
from eve.agents.store import Agent, AgentStore
from eve.chat.models import ChatMessage, Conversation
from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.mcp.background import BackgroundTools, unattended_confirm
from eve.mcp.types import Mode, ToolContext
from eve.projects.models import Project
from eve.projects.scope import project_ref
from eve.providers.base import Message, ProviderRequest, Role
from eve.resonance import pulse
from eve.resonance.models import (
    AgentCheckback,
    AgentPulse,
    Goal,
    MessageReaction,
    ProactiveMessage,
    PulseOpportunity,
    PulseSignal,
)
from eve.security.audit import AuditLog

logger = logging.getLogger(__name__)

TICK_SECONDS = 30
#: Wakes per assistant per day (ma_nguon-mau counts them in the assistant's daily self-turns).
DAILY_CAP = 12
CHECKBACKS_MAX = 20
CHECKBACK_MAX_DAYS = 90
IGNORED_AFTER = timedelta(hours=24)
#: A goal of the assistant left waiting this long is an opportunity to raise (pulse 5.5).
OPPORTUNITY_AFTER = timedelta(hours=24)
OPPORTUNITIES_MAX = 5
SILENT = "[SILENT]"
REMIND = "[NHẮC]"
REACTIONS = tuple(pulse.EMOJI)
SPEAK = ("speak", "silent")

AUTO_SYSTEM = (
    "\n\n# Lần tự thức (Auto)\n"
    "Chủ đã bật Auto cho bạn: không ai gõ gì, bạn tự thức để nhìn quanh trong đúng vai của "
    "mình. Dùng các công cụ đã kết nối (ghi chú, email, lịch, web, dữ liệu kinh doanh...) để "
    "xem có gì mới. Được làm việc thật khi việc đó nằm trong vai và chắc chắn chủ muốn; việc "
    "nào đã làm phải nói lại.\n"
    "Chỉ nhắn khi đáng: tin phải MỚI, ĐÚNG LÚC và LÀM ĐƯỢC NGAY. Tối đa hai đoạn ngắn, một lời "
    "khuyên cụ thể, kèm link nguồn thật nếu có. Không lặp lại điều đã nói trong chat.\n"
    f"- Không có gì đáng nói: trả về đúng {SILENT}.\n"
    f"- Lời nhắc có ngày giờ (cuộc hẹn, hạn nộp): mở đầu bằng {REMIND}.\n"
    "- Thấy việc có ngày giờ mà chưa tới lúc nhắc: dùng công cụ eve_checkback để hẹn tự kiểm "
    "lại (ví dụ sáng hôm trước); mốc nào hết ý nghĩa thì huỷ."
)


class InvalidInputError(EveError):
    """A value the owner or the assistant gave cannot be used."""

    code = "invalid_input"
    status_code = 422


@dataclass(frozen=True)
class CheckbackView:
    id: int
    agent: str
    due_at: datetime
    note: str
    status: str
    untrusted: bool = False
    project_id: str | None = None


@dataclass(frozen=True)
class AutoView:
    agent: str
    auto: bool
    tier: int
    interval_minutes: int | None
    next_wake_at: datetime | None
    last_wake_at: datetime | None
    last_result: str
    turns_today: int
    daily_cap: int
    score: float
    checkbacks: list[CheckbackView]


def _cb_view(row: AgentCheckback) -> CheckbackView:
    return CheckbackView(
        row.id, row.agent, row.due_at, row.note, row.status, bool(row.untrusted), row.project_id
    )


def live_project(column: Any) -> Any:
    """Work outside every project, or of a project that is not in the trash (a restored
    project takes its work up again)."""
    alive = select(Project.id).where(Project.deleted_at.is_(None))
    return or_(column.is_(None), column.in_(alive))


def agent_of(persona: str | None) -> str | None:
    if persona and persona.startswith("agent:"):
        return persona.partition(":")[2] or None
    return None


class AutoService:
    """Auto and reactions of one Brain."""

    def __init__(
        self,
        db: Database,
        inbox: InboxService,
        audit: AuditLog,
        agents: AgentStore,
        *,
        brain_id: str,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._inbox = inbox
        self._audit = audit
        self.agents = agents
        self.brain_id = brain_id
        self._clock = clock
        #: Wired by the app.
        self.providers: Any = None
        self.tools: BackgroundTools | None = None
        self.persona: PersonaService | None = None
        self.owner_id: Callable[[], int | None] = lambda: None
        #: (agent, scope, ref, emoji, answer text, untrusted): the owner's emoji as a lesson (B6).
        self.on_owner_emoji: Callable[[str, str, str, str | None, str, bool], None] | None = None
        self.zone: Callable[[], tzinfo] | None = None
        self.paused: Callable[[], bool] = lambda: False
        self.enabled: Callable[[], bool] = lambda: True
        self.max_tokens: Callable[[], int] = lambda: 2048
        self._busy = False

    # ------------------------------------------------------------------ state
    def _row(self, session: Any, agent: str) -> AgentPulse:
        row: AgentPulse | None = session.get(AgentPulse, agent)
        if row is None:
            now = self._clock()
            row = AgentPulse(
                agent=agent,
                tier=pulse.START_TIER,
                last_change_at=now,
                resumed_at=now,
                last_decision="hold",
                last_reason="",
                last_result="",
                day="",
                turns_today=0,
            )
            session.add(row)
            session.flush()
        return row

    def _today(self) -> str:
        now = self._clock()
        zone = self.zone() if self.zone is not None else None
        return (now.astimezone(zone) if zone else now).strftime("%Y-%m-%d")

    def _signals(self, session: Any, agent: str) -> list[pulse.Signal]:
        rows = session.scalars(select(PulseSignal).where(PulseSignal.agent == agent))
        return [
            pulse.Signal(r.value, r.weight, _aware(r.created_at), r.kind == "ignored") for r in rows
        ]

    def view(self, agent: str) -> AutoView:
        self.agents.get(agent)
        with self._db.session() as session:
            row = session.get(AgentPulse, agent)
            signals = self._signals(session, agent)
            cbs = session.scalars(
                select(AgentCheckback)
                .where(AgentCheckback.agent == agent, AgentCheckback.status == "waiting")
                .order_by(AgentCheckback.due_at)
            ).all()
            tier = row.tier if row else pulse.START_TIER
            span = pulse.interval(tier)
            today = self._today()
            since = _aware(row.last_change_at) if row else self._clock()
            return AutoView(
                agent=agent,
                auto=bool(row and row.auto),
                tier=tier,
                interval_minutes=int(span.total_seconds() // 60) if span else None,
                next_wake_at=_maybe(row.next_wake_at) if row and row.auto else None,
                last_wake_at=_maybe(row.last_wake_at) if row else None,
                last_result=row.last_result if row else "",
                turns_today=row.turns_today if row and row.day == today else 0,
                daily_cap=DAILY_CAP,
                score=round(pulse.score(signals, self._clock(), since).u, 4),
                checkbacks=[_cb_view(c) for c in cbs],
            )

    def set_auto(self, agent: str, on: bool, *, confirmed: bool, actor: str) -> AutoView:
        """Switch Auto. Turning it on hands FULL tools to the assistant: the owner confirms."""
        self.agents.get(agent)  # 404 for an assistant that does not exist
        if on and not confirmed:
            raise AutoConfirmError("confirm Auto first")
        now = self._clock()
        with self._db.session() as session:
            row = self._row(session, agent)
            row.auto = on
            if on:
                row.auto_confirmed_at = now
                if row.tier >= pulse.HIBERNATE:
                    row.tier = pulse.START_TIER
                row.last_change_at = row.resumed_at = now
                row.last_decision = "hold"
                # The first look comes soon, then the rhythm takes over.
                row.next_wake_at = now + timedelta(minutes=2)
            else:
                row.next_wake_at = None
        self._audit.record("agent.auto", "success", actor=actor, target=agent, details={"on": on})
        return self.view(agent)

    def forget(self, agent: str) -> None:
        """An assistant was deleted: its rhythm and check-backs go."""
        with self._db.session() as session:
            session.execute(delete(AgentPulse).where(AgentPulse.agent == agent))
            session.execute(delete(PulseSignal).where(PulseSignal.agent == agent))
            session.execute(delete(AgentCheckback).where(AgentCheckback.agent == agent))
            session.execute(delete(PulseOpportunity).where(PulseOpportunity.agent == agent))

    # ------------------------------------------------------------------ check-backs
    def add_checkback(
        self,
        agent: str,
        due_at: datetime,
        note: str,
        *,
        untrusted: bool = False,
        project_id: str | None = None,
    ) -> CheckbackView:
        """``project_id``: the project of the chat it is set in; the wake happens there."""
        now = self._clock()
        if due_at.tzinfo is None:
            raise InvalidInputError("the time needs a time zone")
        if due_at <= now:
            raise InvalidInputError("the moment must be in the future")
        if due_at > now + timedelta(days=CHECKBACK_MAX_DAYS):
            raise InvalidInputError(f"at most {CHECKBACK_MAX_DAYS} days ahead")
        note = " ".join((note or "").split())[:300]
        if not note:
            raise InvalidInputError("say what to check")
        with self._db.session() as session:
            waiting = session.scalar(
                select(func.count(AgentCheckback.id)).where(
                    AgentCheckback.agent == agent, AgentCheckback.status == "waiting"
                )
            )
            if (waiting or 0) >= CHECKBACKS_MAX:
                raise InvalidInputError(f"at most {CHECKBACKS_MAX} waiting check-backs")
            row = AgentCheckback(
                agent=agent,
                due_at=due_at,
                note=note,
                status="waiting",
                untrusted=untrusted,
                project_id=project_id,
            )
            session.add(row)
            session.flush()
            return _cb_view(row)

    def cancel_checkback(
        self, agent: str | None, checkback_id: int, *, project_id: str | None = None
    ) -> CheckbackView:
        """``project_id``: only one of this project (a chat inside it asks)."""
        with self._db.session() as session:
            row = session.get(AgentCheckback, checkback_id)
            if (
                row is None
                or (agent is not None and row.agent != agent)
                or (project_id is not None and row.project_id != project_id)
            ):
                raise NotFoundError("check-back not found")
            if row.status == "waiting":
                row.status, row.done_at = "cancelled", self._clock()
            return _cb_view(row)

    def checkbacks(self, agent: str, *, project_id: str | None = None) -> list[CheckbackView]:
        """The waiting ones; ``project_id``: of this project only (a chat inside it asks)."""
        query = select(AgentCheckback).where(
            AgentCheckback.agent == agent, AgentCheckback.status == "waiting"
        )
        if project_id is not None:
            query = query.where(AgentCheckback.project_id == project_id)
        with self._db.session() as session:
            rows = session.scalars(query.order_by(AgentCheckback.due_at)).all()
            return [_cb_view(r) for r in rows]

    # ------------------------------------------------------------------ reactions
    def react(
        self, user_id: int, message_id: int, emoji: str | None, speak: str | None
    ) -> dict[str, Any]:
        """The owner's emoji on an answer (None takes it away), and on an Auto message whether
        it should have spoken. A reaction on an assistant's answer is a rhythm signal."""
        if emoji is not None and emoji not in REACTIONS:
            raise InvalidInputError("unknown reaction")
        if speak is not None and speak not in SPEAK:
            raise InvalidInputError("unknown choice")
        with self._db.session() as session:
            msg = session.get(ChatMessage, message_id)
            conv = session.get(Conversation, msg.conversation_id) if msg else None
            if msg is None or conv is None or conv.user_id != user_id or msg.role != "assistant":
                raise NotFoundError("message not found")
            proactive = session.get(ProactiveMessage, message_id)
            if speak is not None and proactive is None:
                raise InvalidInputError("only on a message the assistant sent by itself")
            row = session.get(MessageReaction, message_id)
            if row is None:
                row = MessageReaction(
                    message_id=message_id, conversation_id=conv.id, persona=conv.persona
                )
                session.add(row)
            row.emoji = emoji
            if speak is not None or emoji is None:
                row.speak = speak
            row.updated_at = self._clock()
            agent = agent_of(conv.persona)
            answer, risky = msg.content or "", bool(conv.untrusted)
            # An answer in a chat of a project teaches inside that project only (H5).
            scope = project_ref(conv.project_id) if conv.project_id else f"dm:{agent}"
            ref = f"msg:{message_id}"
            if agent is not None:
                session.execute(
                    delete(PulseSignal).where(
                        PulseSignal.source_ref == ref, PulseSignal.agent == agent
                    )
                )
                if emoji is not None:
                    value, weight = pulse.EMOJI[emoji]
                    session.add(
                        PulseSignal(
                            agent=agent,
                            source_ref=ref,
                            kind="reaction",
                            value=value,
                            weight=weight,
                            created_at=self._clock(),
                        )
                    )
                if proactive is not None:
                    proactive.settled = True
            if row.emoji is None and row.speak is None:
                session.delete(row)
            out = {"message_id": message_id, "emoji": emoji, "speak": row.speak}
        if agent is not None and self.on_owner_emoji is not None:
            self.on_owner_emoji(agent, scope, f"msg:{message_id}", emoji, answer, risky)
        return out

    def reactions(self, conversation_id: str) -> dict[int, dict[str, Any]]:
        with self._db.session() as session:
            rows = session.scalars(
                select(MessageReaction).where(MessageReaction.conversation_id == conversation_id)
            ).all()
            auto = set(
                session.scalars(
                    select(ProactiveMessage.message_id)
                    .join(ChatMessage, ChatMessage.id == ProactiveMessage.message_id)
                    .where(ChatMessage.conversation_id == conversation_id)
                )
            )
            out: dict[int, dict[str, Any]] = {
                r.message_id: {"emoji": r.emoji, "speak": r.speak} for r in rows
            }
            for mid in auto:
                out.setdefault(mid, {"emoji": None, "speak": None})["auto"] = True
            return out

    # ------------------------------------------------------------------ scheduler
    def _settle_ignored(self) -> int:
        """Auto messages left a day without a reaction become small negative signals."""
        cutoff = self._clock() - IGNORED_AFTER
        with self._db.session() as session:
            rows = session.scalars(
                select(ProactiveMessage).where(
                    ProactiveMessage.settled.is_(False), ProactiveMessage.created_at < cutoff
                )
            ).all()
            for row in rows:
                value, weight = pulse.IGNORED
                ref = f"msg:{row.message_id}"
                exists = session.scalar(
                    select(PulseSignal.id).where(
                        PulseSignal.source_ref == ref, PulseSignal.agent == row.agent
                    )
                )
                if exists is None:
                    session.add(
                        PulseSignal(
                            agent=row.agent,
                            source_ref=ref,
                            kind="ignored",
                            value=value,
                            weight=weight,
                            created_at=self._clock(),
                        )
                    )
                row.settled = True
            return len(rows)

    def _wake_hibernating(self) -> None:
        """Talking to a hibernating assistant brings it back to one day."""
        with self._db.session() as session:
            rows = session.scalars(
                select(AgentPulse).where(
                    AgentPulse.auto.is_(True), AgentPulse.tier >= pulse.HIBERNATE
                )
            ).all()
            for row in rows:
                spoke = session.scalar(
                    select(func.max(ChatMessage.created_at))
                    .join(Conversation, Conversation.id == ChatMessage.conversation_id)
                    .where(Conversation.persona == f"agent:{row.agent}", ChatMessage.role == "user")
                )
                if spoke is not None and _aware(spoke) > _aware(row.last_change_at):
                    now = self._clock()
                    row.tier, row.last_change_at, row.resumed_at = pulse.START_TIER, now, now
                    row.last_decision, row.last_reason = "hold", "direct"
                    row.next_wake_at = now + (pulse.interval(row.tier) or timedelta(days=1))

    def due(self) -> tuple[str, str, list[CheckbackView]] | None:
        """(assistant, reason, check-backs due) of the most overdue wake, or None. The
        check-backs of one wake all belong to one project (or to none): the wake reads that
        project only, the others come next (H5)."""
        now = self._clock()
        today = self._today()
        with self._db.session() as session:
            rows = session.scalars(select(AgentPulse).where(AgentPulse.auto.is_(True))).all()
            best: tuple[datetime, str, str, list[CheckbackView]] | None = None
            for row in rows:
                if row.day == today and row.turns_today >= DAILY_CAP:
                    continue
                late = session.scalars(
                    select(AgentCheckback)
                    .where(
                        AgentCheckback.agent == row.agent,
                        AgentCheckback.status == "waiting",
                        AgentCheckback.due_at <= now,
                        live_project(AgentCheckback.project_id),
                    )
                    .order_by(AgentCheckback.due_at)
                ).all()
                cbs = [c for c in late if c.project_id == late[0].project_id]
                if cbs:
                    at = _aware(cbs[0].due_at)
                    reason = "checkback"
                elif row.next_wake_at is not None and _aware(row.next_wake_at) <= now:
                    at, reason = _aware(row.next_wake_at), "rhythm"
                else:
                    continue
                if best is None or at < best[0]:
                    best = (at, row.agent, reason, [_cb_view(c) for c in cbs])
            return (best[1], best[2], best[3]) if best else None

    async def tick(self) -> bool:
        if self._busy or self.paused() or not self.enabled():
            return False
        await asyncio.to_thread(self._settle_ignored)
        await asyncio.to_thread(self._wake_hibernating)
        found = await asyncio.to_thread(self.due)
        if found is None or self.providers is None or self.tools is None:
            return False
        agent, reason, cbs = found
        self._busy = True
        try:
            await self.wake(agent, reason, cbs)
        finally:
            self._busy = False
        return True

    async def loop_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("auto tick failed", extra={"brain": self.brain_id})
            await asyncio.sleep(TICK_SECONDS)

    # ------------------------------------------------------------------ one wake
    def own_chat(self, agent: Agent, project_id: str | None = None) -> str:
        """The assistant's own chat (the newest one), made when there is none: a chat outside
        every project, or a chat of ``project_id`` for work given in that project. Work and
        reports of one project never go into a chat of another one (H5)."""
        persona = f"agent:{agent.slug}"
        user_id = self.owner_id()
        if user_id is None:
            raise EveError("no owner account")
        with self._db.session() as session:
            found = session.scalar(
                select(Conversation.id)
                .where(
                    Conversation.user_id == user_id,
                    Conversation.persona == persona,
                    Conversation.archived.is_(False),
                    Conversation.project_id.is_(None)
                    if project_id is None
                    else Conversation.project_id == project_id,
                )
                .order_by(Conversation.updated_at.desc())
                .limit(1)
            )
            if found:
                return str(found)
            conv = Conversation(
                id=uuid.uuid4().hex,
                user_id=user_id,
                title=agent.name[:200],
                persona=persona,
                project_id=project_id,
            )
            session.add(conv)
            return conv.id

    def _recent(self, conversation_id: str, limit: int = 8) -> str:
        with self._db.session() as session:
            # A chat that took messages over a messaging channel may hold forwarded third-party
            # text: none of it goes into a wake, which runs full tools with nobody asked.
            asked = session.scalars(
                select(ChatMessage.meta).where(
                    ChatMessage.conversation_id == conversation_id, ChatMessage.role == "user"
                )
            )
            if any(m and m.get("channel") for m in asked):
                return ""
            rows = session.scalars(
                select(ChatMessage)
                .where(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.status == "complete",
                )
                .order_by(ChatMessage.id.desc())
                .limit(limit)
            ).all()
        lines = [
            f"{'Chủ' if r.role == 'user' else 'Bạn'}: {r.content[:400]}" for r in reversed(rows)
        ]
        return "\n".join(lines)

    def post(
        self,
        conversation_id: str,
        text: str,
        meta: dict[str, Any],
        *,
        proactive: tuple[str, str] | None = None,
    ) -> int:
        """An assistant's message in its chat, without a question before it. ``proactive``:
        (assistant, kind) of a message it sent by itself (Auto)."""
        with self._db.session() as session:
            message = ChatMessage(
                conversation_id=conversation_id,
                role="assistant",
                content=text,
                status="complete",
                meta=meta,
            )
            session.add(message)
            session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=self._clock(), unread=True)
            )
            session.flush()
            if proactive is not None:
                session.add(
                    ProactiveMessage(
                        message_id=message.id,
                        agent=proactive[0],
                        kind=proactive[1],
                        created_at=self._clock(),
                    )
                )
            return int(message.id)

    async def wake(self, slug: str, reason: str, checkbacks: list[CheckbackView]) -> str:
        """One wake of an assistant. Returns what happened (silent, said, error, ...)."""
        try:
            agent = await asyncio.to_thread(self.agents.get, slug)
        except NotFoundError:
            await asyncio.to_thread(self.forget, slug)
            return "gone"
        if not await asyncio.to_thread(self._is_on, agent.slug):
            return "off"
        project_id = checkbacks[0].project_id if checkbacks else None
        conversation_id = await asyncio.to_thread(self.own_chat, agent, project_id)
        now = self._clock()
        zone = self.zone() if self.zone is not None else None
        local = now.astimezone(zone) if zone else now
        lines = [f"[Lần tự thức của Auto lúc {local:%H:%M %d/%m/%Y}]"]
        if checkbacks:
            lines.append("Tới giờ tự kiểm lại các mốc bạn đã hẹn:")
            lines += [f"- #{c.id}: {c.note}" for c in checkbacks]
            lines.append("Kiểm lại nguồn rồi mới quyết có nhắn không.")
        else:
            lines.append("Nhìn quanh trong vai của bạn xem có gì mới đáng báo.")
        # What waits for the owner elsewhere is raised by a wake outside every project.
        opportunities = (
            [] if project_id else await asyncio.to_thread(self.opportunities, agent.slug)
        )
        if opportunities:
            lines.append("\nViệc của bạn đang chờ chủ từ lâu (nhắc khi đáng, một lần):")
            lines += [f"- {o['summary']}" for o in opportunities]
        recent = await asyncio.to_thread(self._recent, conversation_id)
        if recent:
            lines.append(f"\n# Chat gần đây với chủ\n{recent}")
        persona = self.persona
        if persona is None:
            raise EveError("assistants are not available")
        system, untrusted = await asyncio.to_thread(
            persona.agent_system,
            agent,
            f"dm:{agent.slug}",
            learn=False,
            project_id=project_id,
        )
        request = ProviderRequest(
            messages=[Message(Role.USER, "\n".join(lines))],
            system=system + AUTO_SYSTEM,
            max_tokens=self.max_tokens(),
        )
        # A check-back set from a chat that held third-party text carries it into this wake.
        untrusted = untrusted or any(c.untrusted for c in checkbacks)
        ctx = ToolContext(
            actor="eve",
            conversation_id=conversation_id,
            untrusted=untrusted,
            scope_ref=project_ref(project_id) if project_id else None,
        )

        result_text, status, refused = "", "silent", ""
        tools = self.tools
        try:
            if tools is None:
                raise EveError("tools are not available")
            steps = await asyncio.to_thread(
                self.providers.background,
                "mid",
                pin=agent.provider or None,
                model=agent.model or None,
            )
            result = await tools.complete(
                self.providers,
                steps,
                request,
                ctx,
                mode=Mode.FULL,
                confirm=unattended_confirm(tools.hub, ctx),
                must_answer=False,  # nothing to say is a quiet wake
            )
            result_text = (result.text or "").strip()
            refused = ", ".join(sorted(set(result.refused)))
        except EveError as exc:
            status, result_text = "error", exc.message
        except Exception as exc:
            logger.warning("auto wake failed", exc_info=True)
            status, result_text = "error", str(exc) or type(exc).__name__
        if status != "error":
            tainted = await asyncio.to_thread(tools.hub.tainted, ctx) if tools else 0
            spoken = _speech(result_text)
            if spoken is not None:
                kind, text = spoken
                status = "said"
                await asyncio.to_thread(
                    self._say, agent, conversation_id, text, kind, bool(tainted or untrusted)
                )
            if refused:
                await asyncio.to_thread(
                    self._inbox.add,
                    InboxKind.JOB,
                    f"Lời gọi bị từ chối: {agent.name} (Auto)",
                    f"Lần tự thức không chạy được {refused}. Hãy làm phần đó trong chat với "
                    "trợ lý.",
                    level=Level.WARNING,
                    source_ref=f"persona:agent:{agent.slug}",
                )
        await asyncio.to_thread(
            self._after_wake, slug, status, result_text, checkbacks, opportunities
        )
        self._audit.record(
            "agent.auto_wake",
            "success" if status != "error" else "failure",
            actor="scheduler",
            target=slug,
            details={"reason": reason, "status": status},
        )
        return status

    def _is_on(self, slug: str) -> bool:
        """Auto is still on. Once the owner confirmed it, it keeps running whatever the
        assistant says later, as in ma_nguon-mau (2C keep/remove table K9, 05/12)."""
        with self._db.session() as session:
            row = session.get(AgentPulse, slug)
            return row is not None and row.auto

    def _say(self, agent: Agent, conversation_id: str, text: str, kind: str, tainted: bool) -> None:
        self.post(conversation_id, text, {"auto": {"kind": kind}}, proactive=(agent.slug, kind))
        muted = self.persona is not None and self.persona.muted(f"agent:{agent.slug}")
        if muted:
            return
        title = f"Nhắc lịch từ {agent.name}" if kind == "remind" else f"Gợi ý từ {agent.name}"
        self._inbox.add(
            InboxKind.REMINDER if kind == "remind" else InboxKind.JOB,
            title,
            text[:1200],
            source_ref=f"persona:agent:{agent.slug}",
            untrusted=tainted,
            # Its own group in the bell's filter (2E), as ma_nguon-mau's "Gợi ý của trợ lý".
            group="reminder" if kind == "remind" else "suggest",
        )

    def opportunities(self, agent: str) -> list[dict[str, str]]:
        """Goals of ``agent`` left waiting, paused or blocked for a day that no wake raised
        yet in their current state, built by code (ma_nguon-mau ``_pulse_opportunities``)."""
        now = self._clock()
        out: list[dict[str, str]] = []
        with self._db.session() as session:
            goals = session.scalars(
                select(Goal)
                .where(
                    Goal.agent == agent,
                    Goal.status.in_(("waiting", "paused", "blocked")),
                    Goal.updated_at < now - OPPORTUNITY_AFTER,
                )
                .order_by(Goal.updated_at)
                .limit(OPPORTUNITIES_MAX * 2)
            ).all()
            live = {(f"goal:{g.id}", str(int(_aware(g.updated_at).timestamp()))) for g in goals}
            for old in session.scalars(
                select(PulseOpportunity).where(
                    PulseOpportunity.agent == agent, PulseOpportunity.consumed_at.is_(None)
                )
            ):
                if (old.source_ref, old.version) not in live:
                    old.consumed_at = now  # the goal moved on: nothing to raise any more
            for g in goals:
                ref, version = f"goal:{g.id}", str(int(_aware(g.updated_at).timestamp()))
                seen = session.scalar(
                    select(PulseOpportunity).where(
                        PulseOpportunity.agent == agent,
                        PulseOpportunity.source_ref == ref,
                        PulseOpportunity.version == version,
                    )
                )
                if seen is not None and seen.consumed_at is not None:
                    continue
                summary = f"Mục tiêu «{g.title}» đang {g.status}"
                if g.block_reason:
                    summary += f" ({g.block_reason})"
                if seen is None:
                    session.add(
                        PulseOpportunity(
                            agent=agent,
                            source_ref=ref,
                            version=version,
                            kind="goal_waiting",
                            summary=summary[:300],
                            first_seen_at=now,
                        )
                    )
                out.append({"source_ref": ref, "version": version, "summary": summary[:300]})
                if len(out) >= OPPORTUNITIES_MAX:
                    break
        return out

    def _after_wake(
        self,
        slug: str,
        status: str,
        text: str,
        checkbacks: list[CheckbackView],
        opportunities: list[dict[str, str]] | None = None,
    ) -> None:
        now = self._clock()
        today = self._today()
        with self._db.session() as session:
            row = self._row(session, slug)
            if row.day != today:
                row.day, row.turns_today = today, 0
            row.turns_today += 1
            row.last_wake_at = now
            row.last_result = (f"{status}: {text}" if text else status)[:300]
            for cb in checkbacks:
                found = session.get(AgentCheckback, cb.id)
                if found is not None and found.status == "waiting":
                    found.status, found.done_at = "done", now
            if status != "error":
                for o in opportunities or []:
                    found_opp = session.scalar(
                        select(PulseOpportunity).where(
                            PulseOpportunity.agent == slug,
                            PulseOpportunity.source_ref == o["source_ref"],
                            PulseOpportunity.version == o["version"],
                        )
                    )
                    if found_opp is not None and found_opp.consumed_at is None:
                        found_opp.consumed_at = now
            waiting = bool(
                session.scalar(
                    select(func.count(AgentCheckback.id)).where(
                        AgentCheckback.agent == slug, AgentCheckback.status == "waiting"
                    )
                )
            ) or bool(
                session.scalar(
                    select(func.count(PulseOpportunity.id)).where(
                        PulseOpportunity.agent == slug, PulseOpportunity.consumed_at.is_(None)
                    )
                )
            )
            decision = pulse.decide(
                row.tier,
                _aware(max(row.last_change_at, row.resumed_at)),
                row.last_decision,
                self._signals(session, slug),
                now,
                waiting=waiting,
            )
            if decision.direction != "hold":
                row.tier, row.last_change_at = decision.tier, now
            row.last_decision, row.last_reason = decision.direction, decision.reason
            span = pulse.interval(row.tier)
            row.next_wake_at = now + span if (span and row.auto) else None


class AutoConfirmError(EveError):
    """Auto turned on without the owner's confirmation in the dialog."""

    code = "auto_unconfirmed"
    status_code = 409


def _speech(text: str) -> tuple[str, str] | None:
    """(kind, text) of what the wake says, or None for silence."""
    clean = (text or "").strip()
    if not clean or clean.startswith(SILENT) or clean == SILENT.strip("[]"):
        return None
    if SILENT in clean and len(re.sub(re.escape(SILENT), "", clean).strip()) < 3:
        return None
    if clean.startswith(REMIND):
        return "remind", clean[len(REMIND) :].strip()
    return "suggest", clean


def _maybe(value: datetime | None) -> datetime | None:
    return _aware(value) if value is not None else None


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=utcnow().tzinfo)
