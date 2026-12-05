# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cộng hưởng: a goal handed to an assistant, worked on in the background until it meets its
criteria (v0.0.3 Q4, as in ma_nguon-mau's resonance A2 to A4).

* A goal has a title, criteria and, optionally, the note the product goes to. Eve writes that
  note only after the owner pressed "Cho phép" on the goal (never from a chat line, D1); until
  then the product is kept as a draft.
* The assistant wakes only for a reason that needs the model: a new goal or a new
  understanding, the owner's note, or a retry still inside the budget (default 6 turns; an
  automatic retry keeps the last turn for the owner). Periodic reviews (6 hours, growing to a
  week) only run code: the deadline, and whether the owner edited the product by hand.
* After each turn a read-only check scores the product against the criteria (fail closed).
  Two turns in a row without progress stop the work ("bế tắc"), three errors block it; both
  tell the owner. An edited product is never overwritten.
* Reports go to the assistant's chat with "Tin này thế nào?". Two different reports with the
  same complaint propose a presentation lesson (compact reports, or no bell for updates) that
  the owner applies or dismisses; a proposal expires after 14 days. Warnings and questions to
  the owner are always full and always ring.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any

from sqlalchemy import func, select

from eve.agents.persona import PersonaService
from eve.agents.store import AgentStore
from eve.brain.store import BrainStore, normalize_path
from eve.chat.models import ChatMessage, Conversation
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.mcp.background import BackgroundTools
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import Message, ProviderRequest, Role
from eve.resonance.auto import AutoService, InvalidInputError
from eve.resonance.models import Goal, GoalEvent, MessageFeedback, PresentationLesson
from eve.security.audit import AuditLog
from eve.tools.brain import CLOSED_FOLDERS

logger = logging.getLogger(__name__)

TICK_SECONDS = 30
DEFAULT_BUDGET = 6
MAX_BUDGET = 30
OPEN_MAX = 10
CRITERIA_MAX = 8
RETRY_AFTER = timedelta(minutes=15)
REVIEW_FIRST_HOURS = 6
REVIEW_MAX_HOURS = 7 * 24
STUCK_AFTER = 2
ERRORS_MAX = 3
PRODUCT_MAX = 20000
LESSON_EXPIRES = timedelta(days=14)
OPEN_STATES = ("open", "waiting", "paused")
#: Reports a reaction may change; the rest are warnings or questions and stay full.
SOFT_REPORTS = ("succeeded", "update")
REASONS = ("too_long", "too_many", "unclear")
RULE_OF = {"too_long": "compact", "unclear": "compact", "too_many": "quiet"}
RULE_TEXT = {
    "compact": "Báo gọn tin đã đạt và tin cập nhật",
    "quiet": "Không rung chuông cho tin cập nhật",
}

WORK_SYSTEM = (
    "\n\n# Mục tiêu đang giao cho bạn (Cộng hưởng)\n"
    "Bạn làm một mục tiêu chủ giao, chạy nền, không ai ngồi cạnh. Dùng công cụ chỉ đọc để tra "
    "cứu nếu cần. Trả về ĐÚNG bản sản phẩm hoàn chỉnh (không lời dẫn, không giải thích), viết "
    "để đạt mọi tiêu chí. Nếu có góp ý của chủ, làm theo góp ý trước."
)
CHECK_SYSTEM = (
    "Bạn chấm một sản phẩm theo tiêu chí. Giả định sản phẩm CHƯA ĐẠT cho tới khi kiểm được từng "
    "tiêu chí. Chỉ trả về JSON: "
    '{"met": true|false, "score": số từ 0 tới 1 (tỉ lệ tiêu chí đạt), "reason": "lý do ngắn"}.'
)


@dataclass(frozen=True)
class GoalEventView:
    kind: str
    detail: str
    model_called: bool
    revision: int
    created_at: datetime


@dataclass(frozen=True)
class GoalView:
    id: int
    agent: str
    title: str
    criteria: list[str]
    target_path: str
    revision: int
    status: str
    scope: str
    budget: int
    calls_used: int
    attempts: int
    last_score: float
    last_reason: str
    deadline: datetime | None
    next_wake_at: datetime | None
    wake_reason: str
    has_draft: bool
    untrusted: bool
    created_at: datetime
    events: list[GoalEventView]


@dataclass(frozen=True)
class LessonView:
    id: int
    agent: str
    rule: str
    text: str
    status: str
    evidence: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class _Report:
    goal_id: int
    agent: str
    title: str
    revision: int
    untrusted: bool
    kind: str
    text: str


class GoalBusyError(ConflictError):
    code = "goal_busy"


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=utcnow().tzinfo)


def _verdict(text: str) -> tuple[bool, float, str]:
    """(met, score, reason) from the check's answer; anything unreadable is "not met"."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return False, -1.0, "Không đọc được kết quả kiểm"
    try:
        data = json.loads(match.group(0))
    except (ValueError, TypeError):
        return False, -1.0, "Không đọc được kết quả kiểm"
    if not isinstance(data, dict):
        return False, -1.0, "Không đọc được kết quả kiểm"
    met = data.get("met") is True
    try:
        score = max(0.0, min(1.0, float(data.get("score", 0))))
    except (TypeError, ValueError):
        score = 0.0
    reason = str(data.get("reason") or "")[:300]
    return met, (1.0 if met else score), reason


def compact(text: str, limit: int = 240) -> str:
    """A short form of a report: its first lines up to ``limit`` characters."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    out = ""
    for ln in lines:
        if len(out) + len(ln) > limit:
            break
        out += ("\n" if out else "") + ln
    return out or (text or "")[:limit]


class GoalService:
    """Goals of one Brain."""

    def __init__(
        self,
        db: Database,
        inbox: InboxService,
        audit: AuditLog,
        agents: AgentStore,
        brain: BrainStore,
        auto: AutoService,
        *,
        brain_id: str,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self._inbox = inbox
        self._audit = audit
        self.agents = agents
        self.brain = brain
        self.auto = auto
        self.brain_id = brain_id
        self._clock = clock
        self.providers: Any = None
        self.tools: BackgroundTools | None = None
        self.persona: PersonaService | None = None
        self.zone: Callable[[], tzinfo] | None = None
        self.paused: Callable[[], bool] = lambda: False
        self.max_tokens: Callable[[], int] = lambda: 4096
        self._running: set[int] = set()

    # ------------------------------------------------------------------ views
    def _view(self, session: Any, row: Goal) -> GoalView:
        events = session.scalars(
            select(GoalEvent)
            .where(GoalEvent.goal_id == row.id)
            .order_by(GoalEvent.id.desc())
            .limit(20)
        ).all()
        return GoalView(
            id=row.id,
            agent=row.agent,
            title=row.title,
            criteria=list(row.criteria or []),
            target_path=row.target_path,
            revision=row.revision,
            status=row.status,
            scope=row.scope,
            budget=row.budget,
            calls_used=row.calls_used,
            attempts=row.attempts,
            last_score=row.last_score,
            last_reason=row.last_reason,
            deadline=_aware(row.deadline),
            next_wake_at=_aware(row.next_wake_at),
            wake_reason=row.wake_reason,
            has_draft=bool(row.draft),
            untrusted=row.untrusted,
            created_at=_aware(row.created_at) or self._clock(),
            events=[
                GoalEventView(e.kind, e.detail, e.model_called, e.revision, e.created_at)
                for e in events
            ],
        )

    def get(self, goal_id: int) -> GoalView:
        with self._db.session() as session:
            row = session.get(Goal, goal_id)
            if row is None:
                raise NotFoundError("goal not found")
            return self._view(session, row)

    def all(self, agent: str | None = None) -> list[GoalView]:
        with self._db.session() as session:
            stmt = select(Goal)
            if agent:
                stmt = stmt.where(Goal.agent == agent)
            rows = session.scalars(stmt.order_by(Goal.id.desc()).limit(200)).all()
            return [self._view(session, r) for r in rows]

    def _event(
        self, session: Any, row: Goal, kind: str, detail: str = "", model: bool = False
    ) -> None:
        session.add(
            GoalEvent(
                goal_id=row.id,
                revision=row.revision,
                kind=kind,
                detail=detail[:600],
                model_called=model,
                created_at=self._clock(),
            )
        )

    # ------------------------------------------------------------------ owner actions
    def _check_target(self, path: str) -> str:
        if not path:
            return ""
        rel = normalize_path(path)
        if not rel.endswith(".md"):
            raise InvalidInputError("the product goes to a note (.md)")
        top = rel.split("/", 1)[0] if "/" in rel else ""
        if not top or top in CLOSED_FOLDERS or top.startswith("."):
            raise InvalidInputError("pick a note inside a folder the assistant may write")
        return rel

    @staticmethod
    def _criteria(items: list[str]) -> list[str]:
        clean = [" ".join(str(x).split())[:300] for x in items if str(x).strip()]
        if not clean:
            raise InvalidInputError("add at least one criterion")
        if len(clean) > CRITERIA_MAX:
            raise InvalidInputError(f"at most {CRITERIA_MAX} criteria")
        return clean

    def create(
        self,
        agent: str,
        *,
        title: str,
        criteria: list[str],
        target_path: str = "",
        deadline: datetime | None = None,
        budget: int = DEFAULT_BUDGET,
        allow_write: bool = False,
        untrusted: bool = False,
        actor: str,
    ) -> GoalView:
        """A new goal. ``allow_write`` only from the owner's form; a goal set from a chat
        waits for "Cho phép" before Eve writes its note (D1)."""
        self.agents.get(agent)
        title = " ".join((title or "").split())[:200]
        if not title:
            raise InvalidInputError("name the goal")
        criteria = self._criteria(criteria)
        target = self._check_target(target_path)
        if deadline is not None and deadline.tzinfo is None:
            raise InvalidInputError("the deadline needs a time zone")
        budget = max(1, min(MAX_BUDGET, int(budget)))
        now = self._clock()
        with self._db.session() as session:
            open_count = session.scalar(
                select(func.count(Goal.id)).where(Goal.agent == agent, Goal.status.in_(OPEN_STATES))
            )
            if (open_count or 0) >= OPEN_MAX:
                raise InvalidInputError(f"at most {OPEN_MAX} open goals per assistant")
            row = Goal(
                agent=agent,
                title=title,
                criteria=criteria,
                target_path=target,
                revision=1,
                status="open",
                scope=("granted" if allow_write and not untrusted else "pending")
                if target
                else "none",
                budget=budget,
                calls_used=0,
                attempts=0,
                no_progress=0,
                errors=0,
                last_score=0.0,
                last_reason="",
                deadline=deadline,
                next_wake_at=now,
                wake_reason="new",
                review_hours=REVIEW_FIRST_HOURS,
                feedback="",
                draft="",
                written_hash="",
                outside_told_hash="",
                untrusted=untrusted,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            self._event(session, row, "created", f"{title} ({len(criteria)} tiêu chí)")
            if row.scope == "pending":
                self._event(session, row, "scope_pending", target)
            view = self._view(session, row)
        self._audit.record("goal.create", "success", actor=actor, target=str(view.id))
        return view

    def command(
        self,
        goal_id: int,
        action: str,
        *,
        actor: str,
        note: str = "",
        title: str | None = None,
        criteria: list[str] | None = None,
        target_path: str | None = None,
    ) -> GoalView:
        """The owner's buttons on a goal (owner session only, never a chat line)."""
        now = self._clock()
        out: list[_Report] = []
        with self._db.session() as session:
            row = session.get(Goal, goal_id)
            if row is None:
                raise NotFoundError("goal not found")
            if goal_id in self._running and action in ("revise", "approve_scope"):
                raise GoalBusyError("the assistant is working on it; try again shortly")
            closed = row.status in ("succeeded", "cancelled")
            if action == "approve_scope":
                if not row.target_path:
                    raise ConflictError("nothing to allow")
                if row.scope == "granted":
                    # "Ghi bản nháp": the owner chose to write the kept draft over the note.
                    if not row.draft:
                        raise ConflictError("nothing to allow")
                    self._publish(session, row, row.draft, out, force=True)
                else:
                    row.scope = "granted"
                    self._event(session, row, "scope_granted", row.target_path)
                    if row.draft:
                        self._publish(session, row, row.draft, out)
                if row.status == "waiting" and not closed:
                    row.status = "open"
            elif action == "deny_scope":
                if row.scope != "pending":
                    raise ConflictError("nothing waits for permission")
                row.scope = "denied"
                self._event(session, row, "scope_denied")
            elif action == "revoke":
                if row.scope != "granted":
                    raise ConflictError("no permission to take back")
                row.scope = "revoked"
                self._event(session, row, "scope_revoked")
            elif action == "pause":
                if row.status not in ("open", "waiting"):
                    raise ConflictError("the goal is not running")
                row.status = "paused"
                self._event(session, row, "paused")
            elif action == "resume":
                if row.status not in ("paused", "waiting", "blocked"):
                    raise ConflictError("the goal is not stopped")
                row.status, row.errors, row.no_progress = "open", 0, 0
                # A revoked permission stays revoked: "Cho phép ghi" gives it back (2C L3).
                row.next_wake_at, row.wake_reason = now, "feedback" if row.feedback else "retry"
                self._event(session, row, "resumed")
            elif action == "cancel":
                if closed:
                    raise ConflictError("the goal is closed")
                row.status, row.next_wake_at = "cancelled", None
                self._event(session, row, "cancelled")
            elif action == "feedback":
                text = (note or "").strip()[:2000]
                if not text or closed:
                    raise InvalidInputError("write the note")
                row.feedback = text
                if row.status in ("waiting", "blocked"):
                    row.status, row.no_progress, row.errors = "open", 0, 0
                if row.status == "open":
                    row.next_wake_at, row.wake_reason = now, "feedback"
                self._event(session, row, "feedback", text[:200])
            elif action == "revise":
                if closed:
                    raise ConflictError("the goal is closed")
                if title is not None:
                    row.title = " ".join(title.split())[:200] or row.title
                if criteria is not None:
                    row.criteria = self._criteria(criteria)
                if target_path is not None:
                    new_target = self._check_target(target_path)
                    if new_target != row.target_path:
                        row.target_path = new_target
                        row.scope = "pending" if new_target else "none"
                        row.written_hash = row.outside_told_hash = ""
                row.revision += 1
                row.calls_used = row.attempts = row.no_progress = row.errors = 0
                row.last_score, row.draft = 0.0, ""
                row.status, row.next_wake_at, row.wake_reason = "open", now, "new"
                self._event(session, row, "revised", f"cách hiểu #{row.revision}")
            elif action == "add_budget":
                row.budget = min(MAX_BUDGET, row.budget + 3)
                if row.status == "waiting":
                    row.status, row.next_wake_at = "open", now
                self._event(session, row, "budget", str(row.budget))
            else:
                raise InvalidInputError("unknown action")
            row.updated_at = now
            view = self._view(session, row)
        self._deliver(out)
        self._audit.record(f"goal.{action}", "success", actor=actor, target=str(goal_id))
        return view

    # ------------------------------------------------------------------ scheduler
    def due(self) -> int | None:
        now = self._clock()
        with self._db.session() as session:
            found = session.scalar(
                select(Goal.id)
                .where(
                    Goal.status == "open",
                    Goal.next_wake_at.is_not(None),
                    Goal.next_wake_at <= now,
                    Goal.id.not_in(self._running or {0}),
                )
                .order_by(Goal.next_wake_at)
                .limit(1)
            )
            return int(found) if found is not None else None

    def expire_lessons(self) -> int:
        cutoff = self._clock() - LESSON_EXPIRES
        with self._db.session() as session:
            rows = session.scalars(
                select(PresentationLesson).where(
                    PresentationLesson.status == "proposed",
                    PresentationLesson.created_at < cutoff,
                )
            ).all()
            for row in rows:
                row.status, row.decided_at = "expired", self._clock()
            return len(rows)

    async def tick(self) -> bool:
        if self.paused() or self._running:
            return False
        await asyncio.to_thread(self.expire_lessons)
        goal_id = await asyncio.to_thread(self.due)
        if goal_id is None:
            return False
        await self.wake(goal_id)
        return True

    async def loop_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("goal tick failed", extra={"brain": self.brain_id})
            await asyncio.sleep(TICK_SECONDS)

    # ------------------------------------------------------------------ one wake
    async def wake(self, goal_id: int) -> str:
        if goal_id in self._running:
            raise GoalBusyError("the goal is running")
        self._running.add(goal_id)
        try:
            return await self._wake(goal_id)
        finally:
            self._running.discard(goal_id)

    def _plan(self, goal_id: int) -> tuple[str, GoalView, str, str]:
        """What this wake does: (work|review|stop, goal, current product, feedback)."""
        now = self._clock()
        out: list[_Report] = []
        try:
            return self._plan_in(goal_id, now, out)
        finally:
            self._deliver(out)

    def _plan_in(
        self, goal_id: int, now: datetime, out: list[_Report]
    ) -> tuple[str, GoalView, str, str]:
        with self._db.session() as session:
            row = session.get(Goal, goal_id)
            if row is None or row.status != "open":
                return "stop", self.get(goal_id), "", ""
            if row.target_path and row.scope in ("denied", "revoked"):
                row.status, row.next_wake_at = "waiting", None
                self._event(session, row, "blocked", f"không có quyền ghi ({row.scope})")
                self._report(out, row, "scope", self._scope_text(row))
                return "stop", self._view(session, row), "", ""
            reason = row.wake_reason
            if reason == "review":
                self._review(session, row, now, out)
                return "stop", self._view(session, row), "", ""
            needed = row.budget - (1 if reason == "retry" else 0)
            if row.calls_used >= needed:
                row.status, row.next_wake_at = "waiting", None
                self._event(session, row, "budget_out", f"{row.calls_used}/{row.budget}")
                self._report(
                    out,
                    row,
                    "budget",
                    f"Mục tiêu «{row.title}» đã dùng {row.calls_used}/{row.budget} lượt mà chưa "
                    f"đạt. Lần kiểm cuối: {row.last_reason or 'chưa rõ'}. Góp ý, nói rõ hơn "
                    "hoặc nới hạn mức để làm tiếp.",
                )
                return "stop", self._view(session, row), "", ""
            product = row.draft
            if row.target_path and row.scope == "granted" and self.brain.exists(row.target_path):
                product = self.brain.read(row.target_path).body
            feedback = row.feedback
            row.calls_used += 1
            row.attempts += 1
            return "work", self._view(session, row), product, feedback

    def _scope_text(self, row: Goal) -> str:
        return (
            f"Mục tiêu «{row.title}» cần ghi vào {row.target_path} nhưng chưa được phép "
            f"({row.scope}). Bấm Cho phép trên thẻ mục tiêu để Eve ghi, hoặc đổi nơi ghi."
        )

    def _review(self, session: Any, row: Goal, now: datetime, out: list[_Report]) -> None:
        """A periodic look that runs only code (no model)."""
        deadline = _aware(row.deadline)
        if deadline is not None and now > deadline and not row.deadline_told:
            row.deadline_told = True
            self._report(
                out,
                row,
                "deadline",
                f"Mục tiêu «{row.title}» đã qua hạn chót mà chưa đạt. Eve không tự gia hạn; "
                "góp ý, nới hạn hoặc huỷ trên thẻ mục tiêu.",
            )
        if row.target_path and row.written_hash and self.brain.exists(row.target_path):
            current = self.brain.read(row.target_path).content_hash
            if current not in (row.written_hash, row.outside_told_hash):
                row.outside_told_hash = current
                self._report(
                    out,
                    row,
                    "outside_edit",
                    f"{row.target_path} đã được sửa ngoài Eve. Eve không ghi đè; góp ý nếu muốn "
                    "trợ lý làm tiếp trên bản đã sửa.",
                )
        self._event(session, row, "review")
        row.review_hours = min(REVIEW_MAX_HOURS, max(REVIEW_FIRST_HOURS, row.review_hours * 2))
        span = timedelta(hours=row.review_hours)
        if deadline is not None and deadline > now:
            span = min(span, max(timedelta(hours=1), (deadline - now) / 2))
        row.next_wake_at = now + span

    async def _wake(self, goal_id: int) -> str:
        step, goal, product, feedback = await asyncio.to_thread(self._plan, goal_id)
        if step == "stop":
            return goal.status
        try:
            agent = await asyncio.to_thread(self.agents.get, goal.agent)
            persona = self.persona
            tools = self.tools
            if persona is None or tools is None or self.providers is None:
                raise EveError("assistants are not available")
            system, untrusted = await asyncio.to_thread(
                persona.agent_system, agent, f"dm:{agent.slug}", learn=False
            )
            conversation_id = await asyncio.to_thread(self.auto.own_chat, agent)
            ctx = ToolContext(
                actor="eve",
                conversation_id=conversation_id,
                untrusted=untrusted or goal.untrusted,
            )
            steps = await asyncio.to_thread(
                self.providers.background,
                "mid",
                pin=agent.provider or None,
                model=agent.model or None,
            )
            prompt = [f"# Mục tiêu: {goal.title}", "## Tiêu chí"]
            prompt += [f"- {c}" for c in goal.criteria]
            if product:
                prompt.append(f"\n## Bản hiện tại\n{product[:PRODUCT_MAX]}")
            if goal.last_reason:
                prompt.append(f"\n## Lần kiểm trước\n{goal.last_reason}")
            if feedback:
                prompt.append(f"\n## Góp ý của chủ\n{feedback}")
            work = await tools.complete(
                self.providers,
                steps,
                ProviderRequest(
                    messages=[Message(Role.USER, "\n".join(prompt))],
                    system=system + WORK_SYSTEM,
                    max_tokens=self.max_tokens(),
                ),
                ctx,
                mode=Mode.READONLY,
            )
            output = (work.text or "").strip()[:PRODUCT_MAX]
            if not output:
                raise EveError("the assistant returned nothing")
            check_prompt = (
                "# Tiêu chí\n"
                + "\n".join(f"- {c}" for c in goal.criteria)
                + f"\n\n# Sản phẩm\n{output}"
            )
            completion, _ = await self.providers.complete(
                ProviderRequest(
                    messages=[Message(Role.USER, check_prompt)],
                    system=CHECK_SYSTEM,
                    max_tokens=600,
                ),
                steps,
            )
            met, score, reason = _verdict(completion.text)
        except EveError as exc:
            return await asyncio.to_thread(self._failed, goal_id, exc.message)
        except Exception as exc:
            logger.warning("goal turn failed", exc_info=True)
            return await asyncio.to_thread(self._failed, goal_id, str(exc) or type(exc).__name__)
        return await asyncio.to_thread(
            self._settle, goal_id, output, met, score, reason, conversation_id
        )

    def _failed(self, goal_id: int, error: str) -> str:
        out: list[_Report] = []
        try:
            return self._failed_in(goal_id, error, out)
        finally:
            self._deliver(out)

    def _failed_in(self, goal_id: int, error: str, out: list[_Report]) -> str:
        now = self._clock()
        with self._db.session() as session:
            row = session.get(Goal, goal_id)
            if row is None:
                return "gone"
            row.errors += 1
            self._event(session, row, "error", error[:300], model=True)
            if row.errors >= ERRORS_MAX:
                row.status, row.next_wake_at = "blocked", None
                self._report(
                    out,
                    row,
                    "blocked",
                    f"Mục tiêu «{row.title}» lỗi {ERRORS_MAX} lần liên tiếp nên dừng lại. Lỗi "
                    f"cuối: {error[:300]}. Bấm Làm tiếp sau khi sửa (Model, kết nối...).",
                )
            else:
                row.next_wake_at, row.wake_reason = now + RETRY_AFTER, "retry"
            row.updated_at = now
            return row.status

    def _publish(
        self, session: Any, row: Goal, text: str, out: list[_Report], *, force: bool = False
    ) -> bool:
        """Write the product to the target note; never over a note Eve did not write last
        (the owner's edit, or a note that was there before the goal, 2C review L2) unless the
        owner presses "Ghi bản nháp" (``force``)."""
        path = row.target_path
        if self.brain.exists(path):
            current = self.brain.read(path)
            if not force and current.content_hash != row.written_hash:
                if current.content_hash != row.outside_told_hash:
                    row.outside_told_hash = current.content_hash
                    why = (
                        "đã được sửa ngoài Eve"
                        if row.written_hash
                        else "đã có sẵn và không phải do mục tiêu này viết"
                    )
                    self._report(
                        out,
                        row,
                        "outside_edit",
                        f"{path} {why} nên Eve không ghi đè. Bản mới của trợ lý được giữ làm "
                        "nháp; góp ý, hoặc bấm Ghi bản nháp ở trang Cộng sự để ghi đè.",
                    )
                row.draft = text
                return False
            result = self.brain.write(
                path,
                text + "\n",
                dict(current.frontmatter),
                actor=f"eve:goal:{row.id}",
                base_hash=current.content_hash,
                message=f"eve: goal #{row.id} product",
            )
        else:
            result = self.brain.write(
                path,
                text + "\n",
                {"title": row.title},
                actor=f"eve:goal:{row.id}",
                message=f"eve: goal #{row.id} product",
                create_only=True,
            )
        row.written_hash, row.draft = result.note.content_hash, ""
        self._event(session, row, "published", path)
        return True

    def _settle(
        self,
        goal_id: int,
        output: str,
        met: bool,
        score: float,
        reason: str,
        conversation_id: str,
    ) -> str:
        out: list[_Report] = []
        try:
            return self._settle_in(goal_id, output, met, score, reason, conversation_id, out)
        finally:
            self._deliver(out)

    def _settle_in(
        self,
        goal_id: int,
        output: str,
        met: bool,
        score: float,
        reason: str,
        conversation_id: str,
        out: list[_Report],
    ) -> str:
        now = self._clock()
        with self._db.session() as session:
            row = session.get(Goal, goal_id)
            if row is None:
                return "gone"
            if row.status != "open":
                return row.status  # paused or cancelled meanwhile: nothing is written
            row.conversation_id = conversation_id
            row.feedback = ""
            row.errors = 0
            progress = score > row.last_score + 0.01
            self._event(
                session,
                row,
                "met" if met else "not_met",
                f"{score:.2f} {reason}",
                model=True,
            )
            row.last_reason = reason
            where = ""
            if row.target_path:
                if row.scope == "granted":
                    written = self._publish(session, row, output, out)
                    where = f"Đã ghi vào {row.target_path}." if written else ""
                else:
                    row.draft = output
                    where = "Bản nháp đang chờ Cho phép ghi."
            if met:
                row.last_score = 1.0
                row.status, row.next_wake_at = "succeeded", None
                body = output if not row.target_path else where
                self._report(
                    out,
                    row,
                    "succeeded",
                    f"✅ Mục tiêu «{row.title}» đã đạt. {reason}\n\n{body}".strip(),
                )
                if row.target_path and row.scope == "pending":
                    self._report(out, row, "scope", self._scope_text(row))
            else:
                row.no_progress = 0 if progress else row.no_progress + 1
                row.last_score = max(row.last_score, score)
                if row.no_progress >= STUCK_AFTER:
                    row.status, row.next_wake_at = "waiting", None
                    self._report(
                        out,
                        row,
                        "stuck",
                        f"Mục tiêu «{row.title}» không tiến thêm sau {STUCK_AFTER} lượt. Lần "
                        f"kiểm cuối: {reason}. Góp ý hoặc nói rõ hơn để trợ lý làm tiếp.",
                    )
                else:
                    row.next_wake_at, row.wake_reason = now + RETRY_AFTER, "retry"
                    self._report(
                        out,
                        row,
                        "update",
                        f"Mục tiêu «{row.title}»: lượt {row.attempts} chưa đạt "
                        f"({score:.0%}). {reason} {where}".strip(),
                    )
            row.updated_at = now
            return row.status

    # ------------------------------------------------------------------ reports and feedback
    def _rules(self, agent: str) -> set[str]:
        with self._db.session() as session:
            return set(
                session.scalars(
                    select(PresentationLesson.rule).where(
                        PresentationLesson.agent == agent, PresentationLesson.status == "applied"
                    )
                )
            )

    @staticmethod
    def _report(out: list[_Report], row: Goal, kind: str, text: str) -> None:
        """Queue a report; it is delivered after the goal's transaction (SQLite has one
        writer at a time)."""
        out.append(_Report(row.id, row.agent, row.title, row.revision, row.untrusted, kind, text))

    def _deliver(self, reports: list[_Report]) -> None:
        """Reports in the assistant's chat, and the bell unless a lesson keeps it quiet."""
        for rep in reports:
            rules = self._rules(rep.agent)
            soft = rep.kind in SOFT_REPORTS
            text = compact(rep.text) if soft and "compact" in rules else rep.text
            name = rep.agent
            try:
                agent = self.agents.get(rep.agent)
                name = agent.name
                conversation_id = self.auto.own_chat(agent)
                self.auto.post(
                    conversation_id,
                    text,
                    {"goal": {"id": rep.goal_id, "revision": rep.revision, "report": rep.kind}},
                )
                with self._db.session() as session:
                    row = session.get(Goal, rep.goal_id)
                    if row is not None and not row.conversation_id:
                        row.conversation_id = conversation_id
            except EveError:
                logger.warning("goal report could not reach the chat", exc_info=True)
            if soft and rep.kind == "update" and "quiet" in rules:
                continue
            muted = self.persona is not None and self.persona.muted(f"agent:{rep.agent}")
            if muted and soft:
                continue
            self._inbox.add(
                InboxKind.JOB,
                f"{name}: {rep.title}"[:200],
                text[:1200],
                level=Level.INFO if soft else Level.WARNING,
                source_ref=f"persona:agent:{rep.agent}",
                untrusted=rep.untrusted,
            )

    def feedback(
        self, user_id: int, message_id: int, verdict: str | None, reason: str | None
    ) -> dict[str, Any]:
        """ "Tin này thế nào?" under a goal report. Pressing the lit button again (``verdict``
        None) takes it back. Never changes the goal itself."""
        if verdict not in (None, "useful", "not_ok"):
            raise InvalidInputError("unknown verdict")
        if verdict == "not_ok" and reason not in REASONS:
            raise InvalidInputError("pick a reason")
        with self._db.session() as session:
            msg = session.get(ChatMessage, message_id)
            conv = session.get(Conversation, msg.conversation_id) if msg else None
            meta = (msg.meta or {}).get("goal") if msg else None
            if msg is None or conv is None or conv.user_id != user_id or not meta:
                raise NotFoundError("report not found")
            if meta.get("report") not in SOFT_REPORTS:
                raise InvalidInputError("only reports of results take feedback")
            goal = session.get(Goal, int(meta["id"]))
            if goal is None:
                raise NotFoundError("goal not found")
            row = session.get(MessageFeedback, message_id)
            if verdict is None:
                if row is not None:
                    session.delete(row)
                return {"message_id": message_id, "verdict": None, "reason": None}
            if row is None:
                row = MessageFeedback(message_id=message_id, goal_id=goal.id, agent=goal.agent)
                session.add(row)
            row.verdict, row.reason = verdict, (reason if verdict == "not_ok" else None)
            row.report, row.created_at = str(meta.get("report")), self._clock()
            session.flush()
            if verdict == "not_ok" and reason:
                self._maybe_propose(session, goal.agent, reason, msg)
            return {"message_id": message_id, "verdict": verdict, "reason": row.reason}

    def _maybe_propose(self, session: Any, agent: str, reason: str, msg: ChatMessage) -> None:
        rule = RULE_OF[reason]
        same = session.scalar(
            select(func.count(MessageFeedback.message_id)).where(
                MessageFeedback.agent == agent,
                MessageFeedback.verdict == "not_ok",
                MessageFeedback.reason.in_([r for r, x in RULE_OF.items() if x == rule]),
            )
        )
        if (same or 0) < 2:
            return
        exists = session.scalar(
            select(PresentationLesson.id).where(
                PresentationLesson.agent == agent,
                PresentationLesson.rule == rule,
                PresentationLesson.status.in_(("proposed", "applied")),
            )
        )
        if exists is not None:
            return
        old = msg.content[:1200]
        new = compact(old) if rule == "compact" else old
        session.add(
            PresentationLesson(
                agent=agent,
                rule=rule,
                status="proposed",
                evidence={"old": old, "new": new, "reason": reason},
                created_at=self._clock(),
            )
        )

    def feedback_of(self, conversation_id: str) -> dict[int, dict[str, Any]]:
        with self._db.session() as session:
            rows = session.execute(
                select(MessageFeedback.message_id, MessageFeedback.verdict, MessageFeedback.reason)
                .join(ChatMessage, ChatMessage.id == MessageFeedback.message_id)
                .where(ChatMessage.conversation_id == conversation_id)
            ).all()
            return {int(m): {"verdict": v, "reason": r} for m, v, r in rows}

    def lessons(self, agent: str) -> list[LessonView]:
        with self._db.session() as session:
            rows = session.scalars(
                select(PresentationLesson)
                .where(PresentationLesson.agent == agent)
                .order_by(PresentationLesson.id.desc())
                .limit(50)
            ).all()
            return [
                LessonView(
                    r.id,
                    r.agent,
                    r.rule,
                    RULE_TEXT[r.rule],
                    r.status,
                    dict(r.evidence or {}),
                    _aware(r.created_at) or self._clock(),
                )
                for r in rows
            ]

    def decide_lesson(self, lesson_id: int, action: str, *, actor: str) -> None:
        """Áp dụng, Bỏ qua (a proposal) or Thu hồi (an applied lesson)."""
        moves = {"apply": ("proposed", "applied"), "dismiss": ("proposed", "dismissed")}
        moves["revoke"] = ("applied", "revoked")
        if action not in moves:
            raise InvalidInputError("unknown action")
        with self._db.session() as session:
            row = session.get(PresentationLesson, lesson_id)
            if row is None:
                raise NotFoundError("lesson not found")
            want, to = moves[action]
            if row.status != want:
                raise ConflictError("the lesson is not in that state")
            row.status, row.decided_at = to, self._clock()
        self._audit.record(f"lesson.{action}", "success", actor=actor, target=str(lesson_id))
