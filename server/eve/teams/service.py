# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Team (v0.0.3 A4): teams, their settings, the group chat, jobs and approvals.

As in ma_nguon-mau's team store, with Eve's words: the owner is "Trưởng nhóm", the assistant
who coordinates is "Điều phối". What runs the Model turns lives in :mod:`eve.teams.runner`;
this module only stores and checks, so every owner action is one short transaction.

Settings ("Cài đặt Team", owner 05/12 R2-R4, V1):

* ``approval``: what waits for the owner. ``outside`` (default) only actions outside the
  team's scope; ``plan`` also the plan of each job; ``step`` also every step; ``auto`` nothing
  ("Team tự làm, không hỏi", switching it on needs a confirmation).
* ``level``: how far the coordinator decides alone. 1 "Chỉ mở việc bạn nhờ" (opens what the
  owner asks for in the chat, up to ``auto_jobs`` a day, else proposes and the owner clicks),
  2 "Tự làm, báo tôi" (opens and orders jobs, adds members, within moderate limits), 3 "Tự
  quản cả team" (also removes members, stops work, lifts any limit).
* ``caps``: limits, none by default; each can be set on the page.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import threading
import unicodedata
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from eve.agents.store import AgentStore
from eve.approvals.service import ApprovalService
from eve.approvals.service import ApprovalView as QueueItem
from eve.approvals.service import fingerprint as queue_fingerprint
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.security.audit import AuditLog
from eve.teams.acceptance import CHECKING as ACCEPT_CHECKING
from eve.teams.acceptance import REVIEW as ACCEPT_REVIEW
from eve.teams.acceptance import AcceptanceService
from eve.teams.judge import TeamJudge
from eve.teams.models import (
    Team,
    TeamApproval,
    TeamDecision,
    TeamDoc,
    TeamJob,
    TeamMember,
    TeamMessage,
    TeamStep,
    TeamTurn,
)
from eve.teams.peers import PeerNotes
from eve.teams.quality import QualityService

APPROVAL_MODES = ("outside", "plan", "step", "auto")
LEVELS = (1, 2, 3)
#: Limits the owner can set: (lowest, highest). None is "Không giới hạn".
CAP_RANGES: dict[str, tuple[int, int]] = {
    "task_turns": (1, 1000),
    "task_steps": (1, 500),
    "help_depth": (0, 20),
    "mentions": (1, 20),
    "auto_jobs": (0, 50),
    # 4D (M1, like ma_nguon-mau): judge batches a day, who may speak up per message, emoji.
    "judge_daily": (1, 1000),
    "volunteer_k": (0, 5),
    "react_k": (0, 8),
    # 1: an assistant whose Auto is off is still judged by the Model; 0: by code only, so it
    # never speaks up by itself (ma_nguon-mau's judge_off_batch, owner table 6 J2).
    "judge_off_batch": (0, 1),
}
#: New teams have no limit on work (owner 05/12 V1); a message calls at most three assistants.
DEFAULT_CAPS: dict[str, int | None] = {
    "task_turns": None,
    "task_steps": None,
    "help_depth": None,
    "mentions": 3,
    #: Jobs the assistants may open from the chat each day (F7, like ma_nguon-mau); 0 = off.
    "auto_jobs": 5,
    "judge_daily": 40,
    "volunteer_k": 1,
    "react_k": 2,
    "judge_off_batch": 1,
}
#: Limits that always need a number ("Không giới hạn" makes no sense for them).
NUMBER_CAPS = ("mentions", "auto_jobs", "volunteer_k", "react_k", "judge_off_batch")
#: "Tự làm, báo tôi": a job the coordinator opens by itself stays within these (ma_nguon-mau).
LEVEL2_CEILINGS = {"task_turns": 24, "task_steps": 12, "help_depth": 3}
#: "Cho thêm lượt": each click lifts the limit that was hit by this much.
EXTEND_STEP = {"task_turns": 6, "task_steps": 4}
#: From this many teams the page warns that the server may be overloaded (owner 05/12 V2).
OVERLOAD_AT = 5
#: Whether a step may hear about a job: its number and where it was given from (H5).
HearsJob = Callable[[int, Mapping[str, Any] | None], bool]
MAX_TEAMS = 50
MAX_MEMBERS = 12
DECISIONS_MAX = 20
MESSAGE_CHARS = 8000
#: Files sent with one message of the team box (like ma_nguon-mau's MAX_PER_SEND).
ATTACH_PER_MESSAGE = 10
OWNER = "owner"
SYSTEM = "system"
#: The source name of Team items in the shared "Phê duyệt" queue (4B).
QUEUE_SOURCE = "team"
#: A revision above every real one: supersedes every item of a binding (job cancelled).
VOID_ALL = 2**31 - 1
#: Team card kinds as the shared queue names them (a step's result is approved like a plan).
QUEUE_KINDS = {"action": "action", "question": "question", "plan": "plan", "step": "plan"}

logger = logging.getLogger("eve.teams")


#: The shared queue needs an end date: team cards get one far enough to never come.
CARD_TTL_HOURS = 24 * 365 * 50


def card_ref(team_id: str, card_id: int) -> str:
    """The shared queue's ``ref`` of one team card."""
    return f"{team_id}:card:{card_id}"


def binding_of(team_id: str, job_id: int) -> str:
    """What a team card is bound to in the shared queue: a newer revision of the job voids it."""
    return f"team:{team_id}:job:{job_id}"


ALL_WORDS = ("all", "tatca", "moinguoi", "ca team", "canhom")
JOB_OPEN = ("queued", "running", "blocked")
JOB_COMMANDS = (
    "top",
    "up",
    "down",
    "edit",
    "cancel",
    "retry",
    "extend",
)


class InvalidTeamError(EveError):
    code = "invalid_team"
    status_code = 422


class TeamConfirmError(EveError):
    """A change that needs the owner to confirm it on the page first."""

    code = "confirm_required"
    status_code = 409


@dataclass(frozen=True)
class MemberView:
    slug: str
    name: str
    role: str
    leader: bool
    missing: bool = False


@dataclass(frozen=True)
class TeamView:
    id: str
    name: str
    purpose: str
    leader: str
    status: str
    approval: str
    level: int
    caps: dict[str, int | None]
    rev: int
    members: list[MemberView]
    jobs_open: int
    approvals: int
    last_message_id: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class MessageView:
    id: int
    author: str
    author_name: str
    kind: str
    text: str
    meta: dict[str, Any]
    job_id: int | None
    created_at: datetime


@dataclass(frozen=True)
class StepView:
    id: int
    kind: str
    agent: str
    brief: str
    status: str
    output: str
    seq: int
    depth: int
    job_rev: int
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True)
class ApprovalView:
    id: int
    job_id: int
    step_id: int | None
    kind: str
    title: str
    detail: str
    held_ops: list[dict[str, Any]]
    status: str
    note: str
    decided_by: str
    decided_at: datetime | None
    created_at: datetime
    queue_id: str | None = None


@dataclass(frozen=True)
class JobView:
    id: int
    team_id: str
    title: str
    brief: str
    status: str
    blocked: str
    blocked_note: str
    prio: int
    rev: int
    opened_by: str
    result: str
    caps: dict[str, int | None]
    turns: int
    steps: int
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    step_list: list[StepView] = field(default_factory=list)
    approval_list: list[ApprovalView] = field(default_factory=list)


@dataclass(frozen=True)
class PostResult:
    message: MessageView
    job: JobView | None
    replies: list[str]
    created: bool


#: Control characters that show as nothing (line breaks and tabs stay).
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def rows_of(result: Any) -> int:
    """Rows an UPDATE changed (compare-and-set checks)."""
    return int(getattr(result, "rowcount", 0) or 0)


def fold(text: str) -> str:
    """Lower case without accents or spaces, for matching names typed after "@"."""
    s = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[\s_.-]+", "", s.lower())


def fingerprint(tool: str, arguments: dict[str, Any]) -> str:
    """The exact call: a different argument is a different action."""
    raw = json.dumps({"tool": tool, "arguments": arguments}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _caps_of(raw: dict[str, Any] | None) -> dict[str, int | None]:
    caps = dict(DEFAULT_CAPS)
    for key, value in (raw or {}).items():
        if key in CAP_RANGES:
            caps[key] = None if value is None else int(value)
    return caps


def _job_view(row: TeamJob) -> JobView:
    return JobView(
        id=row.id,
        team_id=row.team_id,
        title=row.title,
        brief=row.brief,
        status=row.status,
        blocked=row.blocked,
        blocked_note=row.blocked_note,
        prio=row.prio,
        rev=row.rev,
        opened_by=row.opened_by,
        result=row.result,
        caps={k: v for k, v in (row.caps or {}).items() if k in CAP_RANGES},
        turns=row.turns,
        steps=row.steps,
        created_at=row.created_at,
        updated_at=row.updated_at,
        finished_at=row.finished_at,
    )


def _step_view(row: TeamStep) -> StepView:
    return StepView(
        id=row.id,
        kind=row.kind,
        agent=row.agent,
        brief=row.brief,
        status=row.status,
        output=row.output,
        seq=row.seq,
        depth=row.depth,
        job_rev=row.job_rev,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _approval_view(row: TeamApproval) -> ApprovalView:
    return ApprovalView(
        id=row.id,
        job_id=row.job_id,
        step_id=row.step_id,
        kind=row.kind,
        title=row.title,
        detail=row.detail,
        held_ops=[
            {"tool": op.get("tool", ""), "arguments": op.get("arguments", {})}
            for op in (row.held_ops or [])
        ],
        status=row.status,
        note=row.note,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        created_at=row.created_at,
        queue_id=row.queue_id,
    )


REPORT_RESULT = 1500


def _phase(job: TeamJob) -> tuple[str, str, bool]:
    """(code, the line a chat reads, whether the job is over) of a job given from a chat."""
    if job.status == "done":
        return "done", "Team báo đã XONG.", True
    if job.status == "cancelled":
        return "cancelled", f"Đã huỷ: {job.blocked_note or '-'}", True
    if job.status == "failed":
        return "failed", f"Việc lỗi: {job.blocked_note or '-'}", True
    if job.blocked in ("approval", "approval_expired"):
        return (
            "needs_owner",
            "Đang chờ Trưởng nhóm quyết ở nút Phê duyệt (Eve không tự duyệt thay): "
            f"{job.blocked_note or '-'}",
            False,
        )
    if job.blocked == ACCEPT_REVIEW:
        return (
            "needs_acceptance",
            "Đang chờ Trưởng nhóm nghiệm thu sản phẩm trong trang Team (Eve không tự nghiệm thu "
            "thay).",
            False,
        )
    return "blocked", f"Việc đang dừng ({job.blocked or '-'}): {job.blocked_note or '-'}", False


#: The line a channel (Telegram, Zalo) gets for a job that read third-party content: no job text
#: leaves the web app (SR-01), only the state.
SHORT_PHASE = {
    "done": "đã xong",
    "cancelled": "đã huỷ",
    "failed": "bị lỗi",
    "needs_owner": "đang chờ quyết ở nút Phê duyệt",
    "needs_acceptance": "đang chờ nghiệm thu",
    "blocked": "đang dừng",
}


def _report_short(team: str, job_id: int, phase: str) -> str:
    state = SHORT_PHASE.get(phase, "đổi trạng thái")
    return f"Team {team}: việc #{job_id} {state}. Xem ở trang Team."


def _report_text(team: str, job: TeamJob, line: str) -> str:
    head = f'Team {team} báo về việc "{job.title}" (mã #{job.id}):'
    parts = [head, line]
    result = (job.result or "").strip()
    if job.status == "done" and result:
        parts += ["", result[:REPORT_RESULT] + ("…" if len(result) > REPORT_RESULT else "")]
    parts += ["", f"Xem đủ ở trang Team, team {team}, tab Việc."]
    return "\n".join(parts)


class TeamService:
    """Teams of one Brain."""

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
        #: The Brain's time zone (wired by the app): "a day" of auto jobs starts at its midnight,
        #: like ma_nguon-mau's server-local day.
        self.zone: Callable[[], tzinfo] = lambda: UTC
        #: Called after anything the runner should look at (a message, a decision).
        self.kick: Callable[[], None] = lambda: None
        #: Turns an assistant is writing now (the runner says); None: not known.
        self.answering: Callable[[], set[int]] | None = None
        #: The shared "Phê duyệt" queue (Đợt 3, 3A), wired by the app: every team card is
        #: mirrored there and the owner decides there or on the team's tab, once (4B).
        self.queue: ApprovalService | None = None
        #: Bindings whose queue items are void (job edited or stopped), handed to the queue
        #: after the team's own transaction is committed (two writers on one SQLite file).
        self._void: list[tuple[str, int]] = []
        self._void_lock = threading.Lock()
        #: One job per owner message even when two assistants answer it at once (F7).
        self._chat_job_lock = threading.RLock()
        # An assistant in a team cannot be deleted from Trợ lý (its turns would break).
        agents.blockers.append(self.teams_of)
        #: Who speaks up by themselves, and the assistants' emoji (4D).
        self.judge = TeamJudge(db, clock=clock)
        #: Acceptance of jobs (4E): criteria, check rounds, the owner's decisions.
        self.acceptance = AcceptanceService(db, self, clock=clock)
        self.quality = QualityService(db, self, self.acceptance, clock=clock)
        self.acceptance.quality = self.quality
        #: Department goals (4D), wired by the app; deleting a team forgets its goal.
        self.on_delete: list[Callable[[Any, str], None]] = []

    # ------------------------------------------------------------------ helpers
    def _team(self, session: Any, team_id: str) -> Team:
        row: Team | None = session.get(Team, team_id)
        if row is None:
            raise NotFoundError("team not found")
        return row

    def _members(self, session: Any, team_id: str) -> list[str]:
        return list(
            session.scalars(
                select(TeamMember.agent)
                .where(TeamMember.team_id == team_id, TeamMember.removed_at.is_(None))
                .order_by(TeamMember.id)
            )
        )

    def _name(self, slug: str) -> str:
        try:
            return self.agents.get(slug).name
        except (NotFoundError, EveError):
            return slug

    def author_name(self, author: str) -> str:
        if author == OWNER:
            return "Trưởng nhóm"
        if author == SYSTEM:
            return "Hệ thống"
        return self._name(author.partition(":")[2])

    def _view(self, session: Any, row: Team) -> TeamView:
        members = []
        for slug in self._members(session, row.id):
            try:
                agent = self.agents.get(slug)
                members.append(MemberView(slug, agent.name, agent.role, slug == row.leader))
            except NotFoundError:
                members.append(MemberView(slug, slug, "", slug == row.leader, missing=True))
        jobs_open = session.scalar(
            select(func.count())
            .select_from(TeamJob)
            .where(TeamJob.team_id == row.id, TeamJob.status.in_(JOB_OPEN))
        )
        approvals = session.scalar(
            select(func.count())
            .select_from(TeamApproval)
            .where(TeamApproval.team_id == row.id, TeamApproval.status == "pending")
        )
        # A product waiting for "Đạt" is a card of the same tab (QA3-11).
        reviews = session.scalar(
            select(func.count())
            .select_from(TeamJob)
            .where(
                TeamJob.team_id == row.id,
                TeamJob.status == "blocked",
                TeamJob.blocked == ACCEPT_REVIEW,
            )
        )
        last = session.scalar(select(func.max(TeamMessage.id)).where(TeamMessage.team_id == row.id))
        return TeamView(
            id=row.id,
            name=row.name,
            purpose=row.purpose,
            leader=row.leader,
            status=row.status,
            approval=row.approval,
            level=row.level,
            caps=_caps_of(row.caps),
            rev=row.rev,
            members=members,
            jobs_open=int(jobs_open or 0),
            approvals=int(approvals or 0) + int(reviews or 0),
            last_message_id=int(last or 0),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _message_view(self, row: TeamMessage) -> MessageView:
        return MessageView(
            id=row.id,
            author=row.author,
            author_name=self.author_name(row.author),
            kind=row.kind,
            text=row.text,
            meta=dict(row.meta or {}),
            job_id=row.job_id,
            created_at=row.created_at,
        )

    def _check_agents(self, slugs: list[str]) -> list[str]:
        out: list[str] = []
        for slug in slugs:
            if slug in out:
                continue
            if not self.agents.exists(slug):
                raise InvalidTeamError(f"assistant {slug!r} does not exist")
            out.append(slug)
        if len(out) > MAX_MEMBERS:
            raise InvalidTeamError(f"a team has at most {MAX_MEMBERS} members")
        return out

    def add_message(
        self,
        session: Any,
        team_id: str,
        author: str,
        text: str,
        *,
        kind: str = "chat",
        meta: dict[str, Any] | None = None,
        job_id: int | None = None,
        client_msg_id: str | None = None,
    ) -> TeamMessage:
        row = TeamMessage(
            team_id=team_id,
            author=author,
            kind=kind,
            text=_clip(text, MESSAGE_CHARS * 2),
            meta=meta or {},
            job_id=job_id,
            client_msg_id=client_msg_id,
            created_at=self._clock(),
        )
        session.add(row)
        session.flush()
        team = session.get(Team, team_id)
        if team is not None:
            team.updated_at = self._clock()
        return row

    def system(self, team_id: str, text: str, *, job_id: int | None = None, **meta: Any) -> int:
        with self._db.session() as session:
            return int(
                self.add_message(
                    session, team_id, SYSTEM, text, kind="system", job_id=job_id, meta=meta
                ).id
            )

    def notify(
        self,
        team_id: str,
        title: str,
        body: str = "",
        *,
        warn: bool = False,
        untrusted: bool = False,
    ) -> None:
        """A bell item. ``untrusted``: the text may carry third-party instructions, so the
        phone and paired channels get a fixed notice instead of it (G8)."""
        with self._db.session() as session:
            team = session.get(Team, team_id)
            name = team.name if team else team_id
        self._inbox.add(
            InboxKind.JOB,
            f"Team {name}: {title}",
            body[:1200],
            level=Level.WARNING if warn else Level.INFO,
            source_ref=f"team:{team_id}",
            untrusted=untrusted,
        )

    # ------------------------------------------------------------------ teams
    def teams_of(self, slug: str) -> list[str]:
        """Names of the active teams an assistant belongs to (blocks deleting it)."""
        with self._db.session() as session:
            rows = session.execute(
                select(Team.name)
                .join(TeamMember, TeamMember.team_id == Team.id)
                .where(
                    TeamMember.agent == slug,
                    TeamMember.removed_at.is_(None),
                    Team.status == "active",
                )
            ).all()
        return [f"Team {r[0]}" for r in rows]

    def count(self) -> int:
        with self._db.session() as session:
            return int(
                session.scalar(
                    select(func.count()).select_from(Team).where(Team.status == "active")
                )
                or 0
            )

    def all(self, *, archived: bool = False) -> list[TeamView]:
        with self._db.session() as session:
            rows = session.scalars(
                select(Team)
                .where(Team.status == ("archived" if archived else "active"))
                .order_by(Team.updated_at.desc())
            ).all()
            return [self._view(session, r) for r in rows]

    def get(self, team_id: str) -> TeamView:
        with self._db.session() as session:
            return self._view(session, self._team(session, team_id))

    def create(
        self,
        name: str,
        *,
        purpose: str = "",
        members: list[str],
        leader: str = "",
        actor: str,
    ) -> TeamView:
        name = _clip(name, 120)
        if not name:
            raise InvalidTeamError("a team needs a name")
        slugs = self._check_agents(members)
        if not slugs:
            raise InvalidTeamError("a team needs at least one assistant")
        if leader and leader not in slugs:
            raise InvalidTeamError("the coordinator must be a member")
        if self.count() >= MAX_TEAMS:
            raise InvalidTeamError(f"at most {MAX_TEAMS} active teams")
        now = self._clock()
        team_id = uuid.uuid4().hex
        with self._db.session() as session:
            session.add(
                Team(
                    id=team_id,
                    name=name,
                    purpose=_clip(purpose, 2000),
                    leader=leader or slugs[0],
                    status="active",
                    approval="outside",
                    level=1,
                    caps=dict(DEFAULT_CAPS),
                    rev=1,
                    created_by=actor,
                    created_at=now,
                    updated_at=now,
                )
            )
            for slug in slugs:
                session.add(TeamMember(team_id=team_id, agent=slug, joined_at=now))
            session.flush()
            self.add_message(
                session,
                team_id,
                SYSTEM,
                'Đã tạo team. Nhắn để trò chuyện; bật "Giao việc" để giao một việc cho team.',
                kind="system",
            )
        self._audit.record(
            "team.create", "success", actor=actor, target=team_id, details={"members": slugs}
        )
        return self.get(team_id)

    def update(
        self,
        team_id: str,
        rev: int,
        *,
        actor: str,
        name: str | None = None,
        purpose: str | None = None,
        leader: str | None = None,
        approval: str | None = None,
        level: int | None = None,
        caps: dict[str, int | None] | None = None,
        confirm: bool = False,
    ) -> TeamView:
        """Change the team or its settings (compare-and-set on ``rev``)."""
        changes: dict[str, Any] = {}
        with self._db.session() as session:
            team = self._team(session, team_id)
            if team.rev != rev:
                raise ConflictError("the team was changed meanwhile, reload", rev=team.rev)
            if name is not None:
                name = _clip(name, 120)
                if not name:
                    raise InvalidTeamError("a team needs a name")
                changes["name"] = name
            if purpose is not None:
                changes["purpose"] = _clip(purpose, 2000)
            if leader is not None:
                if leader and leader not in self._members(session, team_id):
                    raise InvalidTeamError("the coordinator must be a member")
                changes["leader"] = leader
            if approval is not None and approval != team.approval:
                if approval not in APPROVAL_MODES:
                    raise InvalidTeamError("unknown approval mode")
                if approval == "auto" and not confirm:
                    raise TeamConfirmError("the team will act without asking: confirm first")
                changes["approval"] = approval
            if level is not None and level != team.level:
                if level not in LEVELS:
                    raise InvalidTeamError("unknown level")
                if level == 3 and not confirm:
                    raise TeamConfirmError("the coordinator will manage the team: confirm first")
                changes["level"] = level
            if caps is not None:
                before = _caps_of(team.caps)
                merged = _caps_of(team.caps)
                for key, value in caps.items():
                    if key not in CAP_RANGES:
                        raise InvalidTeamError(f"unknown limit {key!r}")
                    lo, hi = CAP_RANGES[key]
                    if value is not None and not lo <= int(value) <= hi:
                        raise InvalidTeamError(f"{key} must be between {lo} and {hi}")
                    merged[key] = None if value is None else int(value)
                if key_needed := [k for k in NUMBER_CAPS if merged.get(k) is None]:
                    raise InvalidTeamError(f"{key_needed[0]} needs a number")
                changes["caps"] = merged
            if not changes:
                return self._view(session, team)
            for key, value in changes.items():
                setattr(team, key, value)
            if "caps" in changes and not actor.startswith(("agent:", "team:")):
                # Only a limit the owner really changed counts as saved again (review M1:
                # the settings dialog always sends every limit).
                saved = [k for k, v in changes["caps"].items() if before.get(k) != v]
                self.quality.caps_saved(session, team_id, saved)
            team.rev += 1
            team.updated_at = self._clock()
            if "approval" in changes or "level" in changes:
                self.add_message(
                    session,
                    team_id,
                    SYSTEM,
                    "Đã đổi cài đặt team: " + ", ".join(_setting_words(changes)) + ".",
                    kind="system",
                )
            view = self._view(session, team)
        self._audit.record(
            "team.update",
            "success",
            actor=actor,
            target=team_id,
            details={k: v for k, v in changes.items() if k != "purpose"},
        )
        return view

    def add_member(self, team_id: str, slug: str, *, actor: str) -> TeamView:
        self._check_agents([slug])
        with self._db.session() as session:
            team = self._team(session, team_id)
            members = self._members(session, team_id)
            if slug in members:
                return self._view(session, team)
            if len(members) >= MAX_MEMBERS:
                raise InvalidTeamError(f"a team has at most {MAX_MEMBERS} members")
            session.add(TeamMember(team_id=team_id, agent=slug, joined_at=self._clock()))
            if not team.leader:
                team.leader = slug
            team.rev += 1
            self.add_message(
                session, team_id, SYSTEM, f"{self._name(slug)} đã vào team.", kind="system"
            )
            view = self._view(session, team)
        self._audit.record(
            "team.member_add", "success", actor=actor, target=team_id, details={"agent": slug}
        )
        return view

    def remove_member(self, team_id: str, slug: str, *, actor: str) -> TeamView:
        with self._db.session() as session:
            team = self._team(session, team_id)
            row = session.scalar(
                select(TeamMember).where(
                    TeamMember.team_id == team_id,
                    TeamMember.agent == slug,
                    TeamMember.removed_at.is_(None),
                )
            )
            if row is None:
                raise NotFoundError("not a member")
            if len(self._members(session, team_id)) <= 1:
                raise InvalidTeamError("a team keeps at least one assistant")
            row.removed_at = self._clock()
            if team.leader == slug:
                team.leader = next(m for m in self._members(session, team_id) if m != slug)
            team.rev += 1
            # Replies the removed assistant had not started are dropped.
            session.execute(
                update(TeamTurn)
                .where(
                    TeamTurn.team_id == team_id,
                    TeamTurn.agent == slug,
                    TeamTurn.status == "queued",
                )
                .values(status="cancelled", finished_at=self._clock())
            )
            self.judge.forget_member(session, team_id, slug)
            self.add_message(
                session, team_id, SYSTEM, f"{self._name(slug)} đã rời team.", kind="system"
            )
            view = self._view(session, team)
        self._audit.record(
            "team.member_remove", "success", actor=actor, target=team_id, details={"agent": slug}
        )
        return view

    def archive(self, team_id: str, on: bool, *, actor: str) -> TeamView:
        with self._db.session() as session:
            team = self._team(session, team_id)
            team.status = "archived" if on else "active"
            team.rev += 1
            if on:
                self._stop_all(session, team_id, "Team đã được lưu trữ.")
            view = self._view(session, team)
        self.flush_queue()
        self._audit.record(
            "team.archive" if on else "team.restore", "success", actor=actor, target=team_id
        )
        return view

    def delete(self, team_id: str, *, confirm: bool, actor: str) -> None:
        """Delete a team and its whole history; the page asks first (owner 05/12 F3)."""
        if not confirm:
            raise TeamConfirmError("deleting a team removes its chat and jobs: confirm first")
        with self._db.session() as session:
            self._team(session, team_id)
            cards = list(
                session.scalars(
                    select(TeamApproval.id).where(
                        TeamApproval.team_id == team_id, TeamApproval.queue_id.is_not(None)
                    )
                ).all()
            )
            self.judge.forget_team(session, team_id)
            self.acceptance.forget_team(session, team_id)
            self.quality.forget_team(session, team_id)
            PeerNotes.forget_team(session, team_id)
            for hook in self.on_delete:
                hook(session, team_id)
            for model in (
                TeamDoc,
                TeamDecision,
                TeamApproval,
                TeamStep,
                TeamJob,
                TeamTurn,
                TeamMessage,
                TeamMember,
            ):
                session.execute(delete(model).where(model.team_id == team_id))
            session.execute(delete(Team).where(Team.id == team_id))
        with self._void_lock:
            self._void = [v for v in self._void if not v[0].startswith(f"team:{team_id}:")]
        if self.queue is not None:
            # The team's history is gone: so are its items in the shared queue.
            for card in cards:
                self.queue.cancel(QUEUE_SOURCE, card_ref(team_id, card))
                self.queue.forget(QUEUE_SOURCE, card_ref(team_id, card))
        self._audit.record("team.delete", "success", actor=actor, target=team_id)

    def _stop_all(self, session: Any, team_id: str, why: str) -> None:
        now = self._clock()
        session.execute(
            update(TeamTurn)
            .where(TeamTurn.team_id == team_id, TeamTurn.status == "queued")
            .values(status="cancelled", finished_at=now)
        )
        for job in session.scalars(
            select(TeamJob).where(TeamJob.team_id == team_id, TeamJob.status.in_(JOB_OPEN))
        ):
            self._cancel_job(session, job, why)

    # ------------------------------------------------------------------ chat
    def messages(self, team_id: str, *, after: int = 0, limit: int = 100) -> list[MessageView]:
        limit = max(1, min(limit, 200))
        with self._db.session() as session:
            self._team(session, team_id)
            query = select(TeamMessage).where(TeamMessage.team_id == team_id)
            if after:
                query = query.where(TeamMessage.id > after).order_by(TeamMessage.id).limit(limit)
                rows = list(session.scalars(query))
            else:
                rows = list(
                    reversed(
                        session.scalars(query.order_by(TeamMessage.id.desc()).limit(limit)).all()
                    )
                )
            return [self._message_view(r) for r in rows]

    def mentions(self, team: Team, members: list[str], text: str) -> list[str]:
        """Who a message calls by "@Tên", in the order they appear; "@all" calls everyone."""
        found: list[tuple[int, str]] = []
        lowered = fold(text)
        for word in ALL_WORDS:
            if "@" + fold(word) in lowered:
                return list(members)
        for slug in members:
            name = self._name(slug)
            positions = [lowered.find("@" + key) for key in {fold(name), fold(slug)} if key]
            hits = [p for p in positions if p >= 0]
            if hits:
                found.append((min(hits), slug))
        return [slug for _, slug in sorted(found)]

    def post(
        self,
        team_id: str,
        text: str,
        *,
        client_msg_id: str | None,
        as_job: bool = False,
        actor: str,
        origin: dict[str, Any] | None = None,
        untrusted: bool = False,
        attachments: list[dict[str, Any]] | None = None,
    ) -> PostResult:
        """The owner's message. Without "@", the coordinator answers; with "@", the named
        assistants answer in order (at most ``mentions``). ``as_job`` hands it to the team as
        a job instead ("Giao việc"). ``attachments``: files sent with it (already team
        documents), like ma_nguon-mau's clip in the team box (owner, table 5 F3)."""
        text = (text or "").strip()
        files = list(attachments or [])[:ATTACH_PER_MESSAGE]
        if not text and files:
            text = "Tệp đính kèm: " + ", ".join(str(f.get("name") or "") for f in files)
        if not text:
            raise InvalidTeamError("empty message")
        if len(text) > MESSAGE_CHARS:
            raise InvalidTeamError(f"a message has at most {MESSAGE_CHARS} characters")
        with self._db.session() as session:
            team = self._team(session, team_id)
            if team.status != "active":
                raise ConflictError("the team is archived")
            if client_msg_id:
                old = session.scalar(
                    select(TeamMessage).where(
                        TeamMessage.team_id == team_id,
                        TeamMessage.client_msg_id == client_msg_id,
                    )
                )
                if old is not None:
                    return PostResult(self._message_view(old), None, [], created=False)
            members = self._members(session, team_id)
            try:
                with session.begin_nested():
                    msg = self.add_message(
                        session,
                        team_id,
                        OWNER,
                        text,
                        kind="job" if as_job else "chat",
                        client_msg_id=client_msg_id or None,
                    )
            except IntegrityError:
                raise ConflictError("this message was already sent") from None
            job: JobView | None = None
            replies: list[str] = []
            if files:
                msg.meta = {**(msg.meta or {}), "attachments": files}
            if untrusted:
                # Given from a chat that read third-party content (a channel, a tainted web
                # chat): the team sees it marked, and the job is tainted before it can run.
                msg.meta = {**(msg.meta or {}), "untrusted": True}
            if as_job:
                row = self._open_job(session, team, text, opened_by=OWNER, source=msg.id)
                msg.job_id = row.id
                if origin is not None:
                    row.origin = origin
                if untrusted:
                    row.untrusted = True
                job = _job_view(row)
            else:
                called = self.mentions(team, members, text)
                if not called:
                    called = [team.leader] if team.leader in members else members[:1]
                cap = _caps_of(team.caps).get("mentions") or 3
                dropped = called[cap:]
                called = called[:cap]
                for slug in called:
                    session.add(
                        TeamTurn(
                            team_id=team_id,
                            agent=slug,
                            role="leader_reply" if slug == team.leader else "member_reply",
                            status="queued",
                            message_id=msg.id,
                            created_at=self._clock(),
                        )
                    )
                replies = called
                if dropped:
                    msg.meta = {
                        **(msg.meta or {}),
                        "notes": [f"Mỗi tin gọi tối đa {cap} trợ lý, đã bỏ qua phần còn lại."],
                    }
                self._judge_after_owner(session, team, members, msg, called)
            view = self._message_view(msg)
        self.kick()
        return PostResult(view, job, replies, created=True)

    def _judge_after_owner(
        self, session: Any, team: Team, members: list[str], msg: TeamMessage, called: list[str]
    ) -> None:
        """4D: waits this message unblocks are judged again; the members it did not call are
        judged once, after the direct answers (the judge turn queues after them); a message
        like "sao không trả lời?" points to the last silent decision."""
        self.judge.release(session, team.id, "owner_message", at=msg.created_at)
        others = [m for m in members if m not in called]
        if others:  # like ma_nguon-mau, also when both numbers are 0 (owner, table 6 J3)
            session.add(
                TeamTurn(
                    team_id=team.id,
                    agent="",
                    role="judge",
                    status="queued",
                    message_id=msg.id,
                    created_at=self._clock(),
                )
            )
        hint = self.judge.hint(team.id, msg.text, called)
        if hint is not None:
            msg.meta = {
                **(msg.meta or {}),
                "judge_hint": {
                    "decision": hint.id,
                    "agent": hint.agent,
                    "name": self._name(hint.agent),
                    "code": hint.code,
                },
            }

    def stop_replies(self, team_id: str, *, actor: str) -> int:
        """ "Dừng": replies not started yet are dropped. A running one finishes; one that is
        "running" while nobody writes it (its end was never stored, RQA3-01) is closed."""
        waiting = TeamTurn.status == "queued"
        if self.answering is not None:
            live = self.answering()
            waiting |= (TeamTurn.status == "running") & TeamTurn.id.not_in(live)
        with self._db.session() as session:
            self._team(session, team_id)
            n = rows_of(
                session.execute(
                    update(TeamTurn)
                    .where(
                        TeamTurn.team_id == team_id,
                        waiting,
                        TeamTurn.job_id.is_(None),
                    )
                    .values(status="cancelled", finished_at=self._clock())
                )
            )
        return int(n or 0)

    def pending_replies(self, team_id: str) -> list[dict[str, Any]]:
        with self._db.session() as session:
            rows = session.scalars(
                select(TeamTurn)
                .where(
                    TeamTurn.team_id == team_id,
                    TeamTurn.status.in_(("queued", "running")),
                )
                .order_by(TeamTurn.id)
            ).all()
            return [
                {
                    "agent": r.agent,
                    "name": self._name(r.agent) if r.agent else "",
                    "role": r.role,
                    "status": r.status,
                    "job_id": r.job_id,
                }
                for r in rows
            ]

    # ------------------------------------------------------------------ proposals (level 1)
    def proposal(self, team_id: str, message_id: int, accept: bool, *, actor: str) -> MessageView:
        """ "Tạo việc" / "Bỏ qua" on a job the coordinator proposed."""
        with self._db.session() as session:
            team = self._team(session, team_id)
            row = session.get(TeamMessage, message_id)
            if row is None or row.team_id != team_id or row.kind != "proposal":
                raise NotFoundError("proposal not found")
            meta = dict(row.meta or {})
            if meta.get("status") != "open":
                return self._message_view(row)
            if accept:
                job = self._open_job(
                    session,
                    team,
                    f"{meta.get('title', '')}\n{meta.get('brief', '')}".strip(),
                    opened_by=OWNER,
                    source=row.id,
                    title=str(meta.get("title") or ""),
                    untrusted=bool(meta.get("untrusted")),
                )
                meta["job_id"] = job.id
                row.job_id = job.id
            meta["status"] = "accepted" if accept else "dismissed"
            row.meta = meta
            view = self._message_view(row)
        self.kick()
        self._audit.record(
            "team.proposal",
            "success",
            actor=actor,
            target=team_id,
            details={"message": message_id, "accept": accept},
        )
        return view

    # ------------------------------------------------------------------ decisions
    def decisions(self, team_id: str, hears: HearsJob | None = None) -> list[dict[str, Any]]:
        """The pinned decisions. ``hears``: a step of a project reads those the owner wrote and
        those pinned from the messages of jobs it may hear about (H5)."""
        with self._db.session() as session:
            rows = session.scalars(
                select(TeamDecision)
                .where(TeamDecision.team_id == team_id, TeamDecision.removed_at.is_(None))
                .order_by(TeamDecision.id)
            ).all()
            jobs = {r.id: self._job_of(session, r.message_id) for r in rows} if hears else {}
            ids = {j for j in jobs.values() if j is not None}
            origins = {
                int(job): origin
                for job, origin in session.execute(
                    select(TeamJob.id, TeamJob.origin).where(TeamJob.id.in_(ids))
                )
            }
            pins = [
                (
                    jobs.get(r.id),
                    {
                        "id": r.id,
                        "text": r.text,
                        "message_id": r.message_id,
                        "created_at": r.created_at,
                    },
                )
                for r in rows
            ]
        heard = {j for j in origins if hears is None or hears(j, origins[j])}
        return [pin for job, pin in pins if job is None or job in heard]

    @staticmethod
    def _job_of(session: Any, message_id: int | None) -> int | None:
        """The job a message is about: its own, or that of the message it answers (a member who
        speaks up about a job answers in a message with no job)."""
        seen: set[int] = set()
        while message_id is not None and message_id not in seen:
            seen.add(message_id)
            row = session.get(TeamMessage, message_id)
            if row is None or row.job_id is not None:
                return None if row is None else row.job_id
            to = (row.meta or {}).get("reply_to")
            message_id = to if isinstance(to, int) else None
        return None

    def pin(
        self, team_id: str, *, actor: str, text: str = "", message_id: int | None = None
    ) -> dict[str, Any]:
        """ "Ghim quyết định": every turn of the team reads it (at most 20)."""
        with self._db.session() as session:
            self._team(session, team_id)
            if message_id is not None:
                msg = session.get(TeamMessage, message_id)
                if msg is None or msg.team_id != team_id:
                    raise NotFoundError("message not found")
                text = text or msg.text
            text = _clip(_CONTROL.sub(" ", text), 500)
            if not text:
                raise InvalidTeamError("empty decision")
            n = session.scalar(
                select(func.count())
                .select_from(TeamDecision)
                .where(TeamDecision.team_id == team_id, TeamDecision.removed_at.is_(None))
            )
            if int(n or 0) >= DECISIONS_MAX:
                raise InvalidTeamError(f"at most {DECISIONS_MAX} pinned decisions")
            row = TeamDecision(
                team_id=team_id,
                text=text,
                message_id=message_id,
                by=actor,
                created_at=self._clock(),
            )
            session.add(row)
            session.flush()
            return {
                "id": row.id,
                "text": row.text,
                "message_id": message_id,
                "created_at": row.created_at,
            }

    def unpin(self, team_id: str, decision_id: int, *, actor: str) -> None:
        with self._db.session() as session:
            row = session.get(TeamDecision, decision_id)
            if row is None or row.team_id != team_id:
                raise NotFoundError("decision not found")
            row.removed_at = self._clock()

    # ------------------------------------------------------------------ jobs
    def _open_job(
        self,
        session: Any,
        team: Team,
        text: str,
        *,
        opened_by: str,
        source: int | None,
        title: str = "",
        caps: dict[str, int | None] | None = None,
        untrusted: bool = False,
    ) -> TeamJob:
        first = text.strip().splitlines()[0] if text.strip() else "Việc mới"
        now = self._clock()
        row = TeamJob(
            team_id=team.id,
            title=_clip(title or first, 120),
            brief=_clip(text, MESSAGE_CHARS),
            status="queued",
            blocked="",
            blocked_note="",
            prio=0,
            rev=1,
            source_message_id=source,
            opened_by=opened_by,
            result="",
            caps=caps or {},
            turns=0,
            steps=0,
            untrusted=untrusted,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.flush()
        # The team's quality policy (E4): every job has an acceptance contract.
        self.quality.ensure(session, row)
        if opened_by != OWNER:
            self.add_message(
                session,
                team.id,
                SYSTEM,
                f"{self.author_name(opened_by)} đã mở việc: {row.title}",
                kind="system",
                meta={"untrusted": True} if untrusted else None,
                job_id=row.id,
            )
        return row

    def _day_start(self) -> datetime:
        try:
            zone = self.zone()
        except Exception:  # an unknown zone name: count the day in UTC
            zone = UTC
        local = self._clock().astimezone(zone)
        return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)

    def auto_jobs_left(self, team_id: str) -> int:
        """Jobs the assistants may still open from the chat today (F7): the team's
        ``auto_jobs`` minus the ones opened from the chat since the Brain's midnight."""
        with self._db.session() as session:
            team = self._team(session, team_id)
            cap = _caps_of(team.caps).get("auto_jobs")
            cap = DEFAULT_CAPS["auto_jobs"] if cap is None else cap
            if not cap:
                return 0
            used = session.scalar(
                select(func.count(TeamJob.id)).where(
                    TeamJob.team_id == team_id,
                    TeamJob.opened_by.like("chat:%"),
                    TeamJob.created_at >= self._day_start(),
                )
            )
        return max(0, int(cap) - int(used or 0))

    def open_chat_job(
        self,
        team_id: str,
        agent: str,
        title: str,
        brief: str,
        *,
        owner_message: int,
        untrusted: bool = False,
    ) -> tuple[JobView | None, str]:
        """An assistant answering the owner opens the job asked for (F7, like ma_nguon-mau
        0.452): one job per owner message (the coordinator and a member answering the same
        message open it once), at most ``auto_jobs`` a day. Returns (job, why not)."""
        with self._chat_job_lock:
            with self._db.session() as session:
                team = self._team(session, team_id)
                if team.status != "active":
                    return None, "team đã lưu trữ"
                owner_msg = session.get(TeamMessage, owner_message)
                if owner_msg is None or owner_msg.team_id != team_id or owner_msg.author != OWNER:
                    return None, "chỉ mở việc khi trả lời tin của Trưởng nhóm"
                same = session.scalar(
                    select(TeamJob).where(
                        TeamJob.team_id == team_id,
                        TeamJob.source_message_id == owner_message,
                        TeamJob.opened_by.like("chat:%"),
                    )
                )
                if same is not None:
                    return _job_view(same), ""
            if self.auto_jobs_left(team_id) <= 0:
                return None, (
                    "hôm nay team đã tự mở đủ số việc cho phép (Cài đặt Team > Giới hạn); "
                    "Trưởng nhóm giao việc để chạy tiếp"
                )
            with self._db.session() as session:
                team = self._team(session, team_id)
                row = self._open_job(
                    session,
                    team,
                    f"{title}\n{brief}".strip() if title else brief,
                    opened_by=f"chat:{agent}",
                    source=owner_message,
                    title=title,
                    untrusted=untrusted,
                )
                view = _job_view(row)
            self.kick()
            return view, ""

    def open_mandate_job(
        self, session: Any, team: Team, title: str, brief: str, opp_id: str, *, ask: bool
    ) -> tuple[int, int | None]:
        """A job the department goal opens (4D). ``ask``: created stopped, with its approval
        card, in the caller's transaction; the caller mirrors the card once committed. Like
        ma_nguon-mau the job follows the team's gate as an ordinary job (owner, table 6 J1);
        the observed data in its brief stays fenced."""
        row = self._open_job(
            session, team, brief, opened_by=f"mandate:{opp_id}", source=None, title=title
        )
        if not ask:
            return int(row.id), None
        row.status, row.blocked = "blocked", "approval"
        row.blocked_note = f"Mục tiêu phòng ban xin mở việc: {title}"
        card = TeamApproval(
            team_id=team.id,
            job_id=row.id,
            step_id=None,
            kind="plan",
            title=_clip(f"Mục tiêu phòng ban xin mở việc: {title}", 300),
            detail=_clip(brief, 4000),
            held_ops=[],
            job_rev=row.rev,
            status="pending",
            note="",
            decided_by="",
            results=[],
            created_at=self._clock(),
        )
        session.add(card)
        session.flush()
        return int(row.id), int(card.id)

    def open_job(
        self,
        team_id: str,
        text: str,
        *,
        opened_by: str,
        source: int | None = None,
        title: str = "",
        caps: dict[str, int | None] | None = None,
        untrusted: bool = False,
    ) -> JobView:
        with self._db.session() as session:
            team = self._team(session, team_id)
            row = self._open_job(
                session,
                team,
                text,
                opened_by=opened_by,
                source=source,
                title=title,
                caps=caps,
                untrusted=untrusted,
            )
            view = _job_view(row)
        self.kick()
        return view

    def jobs(self, team_id: str, *, include_done: bool = True, limit: int = 50) -> list[JobView]:
        with self._db.session() as session:
            self._team(session, team_id)
            query = select(TeamJob).where(TeamJob.team_id == team_id)
            if not include_done:
                query = query.where(TeamJob.status.in_(JOB_OPEN))
            rows = session.scalars(
                query.order_by(TeamJob.id.desc()).limit(max(1, min(limit, 200)))
            ).all()
            return [_job_view(r) for r in rows]

    def job(self, team_id: str, job_id: int) -> JobView:
        with self._db.session() as session:
            row = session.get(TeamJob, job_id)
            if row is None or row.team_id != team_id:
                raise NotFoundError("job not found")
            steps = session.scalars(
                select(TeamStep)
                .where(TeamStep.job_id == job_id)
                .order_by(TeamStep.seq, TeamStep.id)
            ).all()
            approvals = session.scalars(
                select(TeamApproval).where(TeamApproval.job_id == job_id).order_by(TeamApproval.id)
            ).all()
            base = _job_view(row)
            return JobView(
                **{
                    **base.__dict__,
                    "step_list": [_step_view(s) for s in steps],
                    "approval_list": [_approval_view(a) for a in approvals],
                }
            )

    def _cancel_job(self, session: Any, job: TeamJob, why: str) -> None:
        now = self._clock()
        self.acceptance.void_card(session, job.id)
        job.status = "cancelled"
        job.blocked = ""
        job.blocked_note = _clip(why, 1000)
        job.finished_at = job.updated_at = now
        session.execute(
            update(TeamStep)
            .where(TeamStep.job_id == job.id, TeamStep.status.in_(("pending", "blocked")))
            .values(status="cancelled", finished_at=now)
        )
        session.execute(
            update(TeamApproval)
            .where(TeamApproval.job_id == job.id, TeamApproval.status.in_(("pending", "approved")))
            .values(status="cancelled")
        )
        session.execute(
            update(TeamTurn)
            .where(TeamTurn.job_id == job.id, TeamTurn.status == "queued")
            .values(status="cancelled", finished_at=now)
        )
        self._void_later(binding_of(job.team_id, job.id), VOID_ALL)

    def command(
        self,
        team_id: str,
        job_id: int,
        action: str,
        *,
        actor: str,
        brief: str | None = None,
    ) -> JobView:
        """Ưu tiên (top/up/down), Sửa yêu cầu (edit), Huỷ (cancel), Thử lại (retry) and
        Cho thêm lượt (extend)."""
        if action not in JOB_COMMANDS:
            raise InvalidTeamError("unknown command")
        now = self._clock()
        with self._db.session() as session:
            job = session.get(TeamJob, job_id)
            if job is None or job.team_id != team_id:
                raise NotFoundError("job not found")
            team = self._team(session, team_id)
            if action in ("top", "up", "down"):
                if job.status not in JOB_OPEN:
                    raise ConflictError("the job is finished")
                if action == "top":
                    top = session.scalar(
                        select(func.max(TeamJob.prio)).where(
                            TeamJob.team_id == team_id, TeamJob.status.in_(JOB_OPEN)
                        )
                    )
                    job.prio = int(top or 0) + 1
                else:
                    job.prio += 1 if action == "up" else -1
            elif action == "edit":
                text = (brief or "").strip()
                if not text:
                    raise InvalidTeamError("the request is empty")
                if job.status not in JOB_OPEN:
                    raise ConflictError("the job is finished")
                # The title was taken from the request when the job was made: it follows the
                # new request too, so the job list shows what is asked now (QA5-013). A title
                # the job was given by name (a mandate, a proposal) stays.
                old_first = job.brief.strip().splitlines()[0] if job.brief.strip() else ""
                if job.title == _clip(old_first, 120):
                    job.title = _clip(text.splitlines()[0], 120)
                job.brief = _clip(text, MESSAGE_CHARS)
                job.rev += 1
                self._void_rev(session, job, "Yêu cầu đã được sửa")
                job.status, job.blocked, job.blocked_note = "queued", "", ""
                self.add_message(
                    session,
                    team_id,
                    SYSTEM,
                    f'Trưởng nhóm đã sửa yêu cầu của việc "{job.title}"; team '
                    "làm lại theo yêu cầu mới.",
                    kind="system",
                    job_id=job.id,
                )
            elif action == "cancel":
                if job.status not in JOB_OPEN:
                    raise ConflictError("the job is finished")
                self._cancel_job(session, job, "Trưởng nhóm đã huỷ.")
                self.add_message(
                    session,
                    team_id,
                    SYSTEM,
                    f'Đã huỷ việc "{job.title}".',
                    kind="system",
                    job_id=job.id,
                )
            elif action == "retry":
                if job.status not in ("blocked", "failed"):
                    raise ConflictError("only a stopped job can be tried again")
                if job.blocked == "approval":
                    raise ConflictError("the job waits for a decision")
                if job.blocked in (ACCEPT_CHECKING, ACCEPT_REVIEW):
                    raise ConflictError("the product is being checked or waits for acceptance")
                session.execute(
                    update(TeamStep)
                    .where(TeamStep.job_id == job.id, TeamStep.status.in_(("error", "blocked")))
                    .values(status="pending", resumes=0)
                )
                job.status, job.blocked, job.blocked_note = "queued", "", ""
                job.finished_at = None
            elif action == "extend":
                if job.status != "blocked" or job.blocked != "limit":
                    raise ConflictError("the job did not hit a limit")
                caps = dict(job.caps or {})
                team_caps = _caps_of(team.caps)
                for key, more in EXTEND_STEP.items():
                    current = caps.get(key, team_caps.get(key))
                    if current is not None:
                        used = job.turns if key == "task_turns" else job.steps
                        caps[key] = max(int(current), used) + more
                job.caps = caps
                job.status, job.blocked, job.blocked_note = "queued", "", ""
            job.updated_at = now
            view = _job_view(job)
        self.flush_queue()
        self.kick()
        self._audit.record(
            "team.job",
            "success",
            actor=actor,
            target=team_id,
            details={"job": job_id, "action": action},
        )
        return view

    def _void_rev(self, session: Any, job: TeamJob, why: str) -> None:
        """Steps and approvals of an older revision of the request are void."""
        now = self._clock()
        self.acceptance.void_card(session, job.id)
        session.execute(
            update(TeamStep)
            .where(
                TeamStep.job_id == job.id,
                TeamStep.status.in_(("pending", "blocked", "error")),
            )
            .values(status="cancelled", finished_at=now)
        )
        session.execute(
            update(TeamApproval)
            .where(TeamApproval.job_id == job.id, TeamApproval.status.in_(("pending", "approved")))
            .values(status="superseded", note=why)
        )
        self._void_later(binding_of(job.team_id, job.id), job.rev)

    # ------------------------------------------------------------------ shared queue
    def _void_later(self, binding: str, rev: int) -> None:
        with self._void_lock:
            self._void.append((binding, rev))

    def flush_queue(self) -> int:
        """Hand void bindings to the shared queue (after the team's transaction)."""
        with self._void_lock:
            todo, self._void = self._void, []
        if self.queue is None:
            return 0
        count = 0
        for binding, rev in todo:
            try:
                count += self.queue.supersede(QUEUE_SOURCE, binding, rev)
            except EveError:
                logger.warning("team queue items not voided", exc_info=True)
        return count

    def mirror(self, approval_ids: list[int]) -> list[int]:
        """Put new team cards in the shared "Phê duyệt" queue (one item per card; a held
        action is exactly one tool call). The queue rings the bell for each. Returns the cards
        the queue did not take: they stay on the team's tab only (the caller rings the bell)."""
        failed: list[int] = []
        if self.queue is None:
            return list(approval_ids)
        for approval_id in approval_ids:
            with self._db.session() as session:
                row = session.get(TeamApproval, approval_id)
                job = session.get(TeamJob, row.job_id) if row is not None else None
                team = session.get(Team, row.team_id) if row is not None else None
                if row is None or job is None or team is None or row.status != "pending":
                    continue
                ops = list(row.held_ops or [])
                op = ops[0] if row.kind == "action" and ops else None
                kind = QUEUE_KINDS.get(row.kind, "question")
                title = f"Team {team.name}: {row.title}"
                summary = row.detail
                tool = str(op.get("tool")) if op else None
                arguments = dict(op.get("arguments") or {}) if op else None
                context: dict[str, Any] = {
                    "team_id": team.id,
                    "team": team.name,
                    "job_id": job.id,
                    "job": job.title,
                    "card": row.id,
                    "card_kind": row.kind,
                }
                binding, rev, untrusted = binding_of(team.id, job.id), row.job_rev, job.untrusted
            try:
                item = self.queue.request(
                    QUEUE_SOURCE,
                    kind,  # type: ignore[arg-type]
                    title,
                    summary=summary,
                    # One item per card: the queue never merges two cards that hold the same
                    # call (security review 4B, 5).
                    ref=card_ref(str(context["team_id"]), approval_id),
                    tool=tool,
                    arguments=arguments,
                    context=context,
                    binding=binding,
                    rev=rev,
                    untrusted=bool(untrusted),
                    # Team cards do not expire, like ma_nguon-mau (owner, table 4 P7, 07/12).
                    ttl_hours=CARD_TTL_HOURS,
                )
            except Exception:  # too long, vault error: the card stays on the team's tab
                logger.warning("team card not put in the shared queue", exc_info=True)
                failed.append(approval_id)
                continue
            with self._db.session() as session:
                session.execute(
                    update(TeamApproval)
                    .where(TeamApproval.id == approval_id)
                    .values(queue_id=item.id)
                )
        return failed

    def on_queue_decided(self, item: QueueItem) -> None:
        """The owner decided a team card in the shared queue (or on the team's tab, which
        goes through the queue): the team moves on as for its own decision."""
        action = {
            "approved": "approve",
            "changes_requested": "changes",
            "rejected": "reject",
            "revoked": "revoke",
        }.get(item.status)
        if action is None:
            return
        now = self._clock()
        used = False
        with self._db.session() as session:
            rows = session.scalars(
                select(TeamApproval).where(TeamApproval.queue_id == item.id)
            ).all()
            for row in rows:
                job = session.get(TeamJob, row.job_id)
                if job is None:
                    continue
                if action == "revoke":
                    # Taken back before it ran: the call is never run.
                    done = rows_of(
                        session.execute(
                            update(TeamApproval)
                            .where(
                                TeamApproval.id == row.id,
                                TeamApproval.status.in_(("approved", "pending")),
                            )
                            .values(status="rejected", note="Trưởng nhóm đã thu hồi duyệt")
                        )
                    )
                    if done:
                        self._after_decision(
                            session, job, row, "reject", "Trưởng nhóm đã thu hồi duyệt"
                        )
                    continue
                status = {"approve": "approved", "changes": "changes", "reject": "rejected"}[action]
                if action == "approve" and row.kind != "action":
                    status = "consumed"
                    used = True
                done = rows_of(
                    session.execute(
                        update(TeamApproval)
                        .where(
                            TeamApproval.id == row.id,
                            TeamApproval.status == "pending",
                            TeamApproval.job_rev == job.rev,
                        )
                        .values(
                            status=status,
                            note=_clip(item.note, 1000),
                            decided_by=_clip(item.decided_by or "", 40),
                            decided_at=item.decided_at or now,
                        )
                    )
                )
                if done:
                    self._after_decision(session, job, row, action, item.note)
            team_id = rows[0].team_id if rows else ""
        if used and self.queue is not None:
            # A plan, a result or an answer has nothing to run: it is used at once.
            self.queue.consume(item.id, item.fingerprint)
        self.flush_queue()
        self.kick()
        if team_id:
            self._audit.record(
                "team.approval",
                "success",
                actor=item.decided_by or "owner",
                target=team_id,
                details={"queue": item.id, "action": action},
            )

    def take_approved(self, queue_id: str, tool: str, arguments: dict[str, Any]) -> bool:
        """Consume the shared item of an approved held call, once, for exactly that call."""
        if self.queue is None:
            return True
        return self.queue.consume(queue_id, queue_fingerprint(tool, arguments))

    def sync_queue(self) -> int:
        """Team cards whose shared item stopped waiting without a decision (expired after the
        queue's time limit): the job stops and says so; "Thử lại" asks again."""
        if self.queue is None:
            return 0
        with self._db.session() as session:
            rows = session.execute(
                select(TeamApproval.id, TeamApproval.queue_id).where(
                    TeamApproval.status == "pending", TeamApproval.queue_id.is_not(None)
                )
            ).all()
        gone: list[int] = []
        decided: list[QueueItem] = []
        for approval_id, queue_id in rows:
            try:
                item = self.queue.get(str(queue_id))
                status = item.status
            except NotFoundError:
                status = "cancelled"
            if status in ("expired", "cancelled", "superseded"):
                gone.append(int(approval_id))
            elif status in ("approved", "changes_requested", "rejected", "revoked"):
                # Decided in the queue but the team missed it (an error in the callback):
                # apply it now instead of leaving the job blocked (security review 4B, 6).
                decided.append(item)
        for item in decided:
            try:
                self.on_queue_decided(item)
            except Exception:
                logger.warning("team card decision not applied", exc_info=True)
        for approval_id in gone:
            with self._db.session() as session:
                row = session.get(TeamApproval, approval_id)
                job = session.get(TeamJob, row.job_id) if row is not None else None
                if row is None or job is None:
                    continue
                done = rows_of(
                    session.execute(
                        update(TeamApproval)
                        .where(TeamApproval.id == approval_id, TeamApproval.status == "pending")
                        .values(status="cancelled", note="Hết hạn chờ duyệt")
                    )
                )
                if done and job.status == "blocked":
                    job.blocked = "approval_expired"
                    job.blocked_note = _clip(f"Thẻ duyệt đã hết hạn: {row.title}", 1000)
                    job.updated_at = self._clock()
                    self.add_message(
                        session,
                        job.team_id,
                        SYSTEM,
                        f'Việc "{job.title}" dừng: thẻ duyệt "{row.title}" đã hết hạn. '
                        "Bấm Thử lại để team xin duyệt lại.",
                        kind="system",
                        job_id=job.id,
                    )
        return len(gone)

    async def decide_card(
        self,
        team_id: str,
        approval_id: int,
        action: str,
        *,
        actor: str,
        key: str,
        note: str = "",
    ) -> ApprovalView:
        """A decision from the team's own tab: through the shared queue when the card is
        there (one decision, one place), else the team's own (cards from before 4B)."""
        if action not in ("approve", "changes", "reject"):
            raise InvalidTeamError("unknown decision")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", key or ""):
            raise InvalidTeamError("a decision needs its click key")
        with self._db.session() as session:
            row = session.get(TeamApproval, approval_id)
            if row is None or row.team_id != team_id:
                raise NotFoundError("approval not found")
            queue_id = row.queue_id
        if queue_id is None or self.queue is None:
            return await asyncio.to_thread(
                self.decide, team_id, approval_id, action, actor=actor, key=key, note=note
            )
        if action == "changes" and not (note or "").strip():
            raise InvalidTeamError("say what to change")
        decision = {"approve": "approve", "changes": "request_changes", "reject": "reject"}[action]
        await self.queue.decide(queue_id, decision, actor=actor, note=note, idempotency_key=key)
        with self._db.session() as session:
            row = session.get(TeamApproval, approval_id)
            if row is None:
                raise NotFoundError("approval not found")
            return _approval_view(row)

    # ------------------------------------------------------------------ from a chat (4B)
    def find(self, ref: str) -> TeamView:
        """A team by its id or its name (case and accents ignored), archived ones too."""
        ref = (ref or "").strip()
        if not ref:
            raise InvalidTeamError("name the team (its name or id)")
        with self._db.session() as session:
            row = session.get(Team, ref) if re.fullmatch(r"[0-9a-f]{32}", ref) else None
            if row is not None:
                return self._view(session, row)
            key = fold(ref)
            hits = [t for t in session.scalars(select(Team)).all() if fold(t.name) == key]
            if len(hits) == 1:
                return self._view(session, hits[0])
        if hits:
            raise InvalidTeamError(
                f"{len(hits)} teams are called {ref!r}: use the id ("
                + ", ".join(h.id for h in hits)
                + ")"
            )
        raise NotFoundError(f"no team {ref!r} in this Brain")

    def dispatch(
        self,
        team_id: str,
        objective: str,
        *,
        correlation: str,
        origin: dict[str, Any],
        actor: str,
        assignee: str = "",
        untrusted: bool = False,
    ) -> tuple[JobView, bool]:
        """Give ONE job to a team from the main chat or a channel (as in ma_nguon-mau
        ``team_dispatch``): the same path as "Giao việc" on the team page. The same
        ``correlation`` again returns the job given before, never a second one."""
        objective = (objective or "").strip()
        if not objective:
            raise InvalidTeamError("say what the team should do")
        if len(objective) > MESSAGE_CHARS - 200:
            raise InvalidTeamError("the job is too long: summarise it, details go in a note")
        team = self.get(team_id)
        if team.status != "active":
            raise ConflictError(f"the team {team.name!r} is archived")
        text = objective
        if assignee:
            slug = next(
                (
                    m.slug
                    for m in team.members
                    if fold(assignee.lstrip("@")) in (fold(m.slug), fold(m.name))
                ),
                None,
            )
            if slug is None:
                raise InvalidTeamError(f"{assignee!r} is not in the team {team.name!r}")
            text = f"Giao cho @{self._name(slug)}: {objective}"
        key = re.sub(r"[^A-Za-z0-9_.:-]", "", correlation)[:59]
        result = self.post(
            team_id,
            text,
            client_msg_id=f"core:{key}",
            as_job=True,
            actor=actor,
            origin={**origin, "correlation": key, "said": ""},
            untrusted=untrusted,
        )
        with self._db.session() as session:
            message = session.get(TeamMessage, result.message.id)
            job = session.get(TeamJob, message.job_id) if message and message.job_id else None
            if job is None:
                raise ConflictError("the team did not take the job")
            view = _job_view(job)
        return view, result.created

    def job_by_ref(self, team_id: str, ref: str) -> JobView:
        """A job of the team by its number or the correlation id it was given with."""
        ref = (ref or "").strip().lstrip("#")
        if ref.isdigit() and len(ref) < 10:
            return self.job(team_id, int(ref))
        key = re.sub(r"[^A-Za-z0-9_.:-]", "", ref)[:59]
        with self._db.session() as session:
            message = session.scalar(
                select(TeamMessage).where(
                    TeamMessage.team_id == team_id, TeamMessage.client_msg_id == f"core:{key}"
                )
            )
            job_id = message.job_id if message is not None else None
        if not job_id:
            raise NotFoundError(f"no job {ref!r} in this team")
        return self.job(team_id, job_id)

    def due_reports(self) -> list[dict[str, Any]]:
        """Jobs given from a chat whose state is worth telling that chat and was not told
        yet: done, cancelled, waiting for the owner, or stopped (one message each)."""
        out: list[dict[str, Any]] = []
        with self._db.session() as session:
            rows = session.scalars(
                select(TeamJob).where(
                    TeamJob.origin.is_not(None),
                    TeamJob.status.in_(("done", "cancelled", "blocked", "failed")),
                )
            ).all()
            for job in rows:
                origin = dict(job.origin or {})
                if origin.get("closed"):
                    continue
                phase, line, final = _phase(job)
                key = f"{phase}:{job.blocked}:{job.rev}"
                if origin.get("said") == key:
                    continue
                team = session.get(Team, job.team_id)
                name = team.name if team else ""
                out.append(
                    {
                        "job_id": job.id,
                        "key": key,
                        "final": final,
                        "report_to": str(origin.get("report_to") or ""),
                        "channel": str(origin.get("channel") or ""),
                        "untrusted": bool(job.untrusted),
                        "text": _report_text(name, job, line),
                        "short": _report_short(name, job.id, phase),
                    }
                )
        return out

    def mark_said(self, job_id: int, key: str, *, final: bool) -> None:
        with self._db.session() as session:
            job = session.get(TeamJob, job_id)
            if job is not None and job.origin is not None:
                job.origin = {**job.origin, "said": key, "closed": final}

    # ------------------------------------------------------------------ approvals
    def approvals(self, team_id: str | None = None, *, pending: bool = True) -> list[ApprovalView]:
        with self._db.session() as session:
            query = select(TeamApproval)
            if team_id is not None:
                query = query.where(TeamApproval.team_id == team_id)
            if pending:
                query = query.where(TeamApproval.status == "pending")
            rows = session.scalars(query.order_by(TeamApproval.id.desc()).limit(100)).all()
            return [_approval_view(r) for r in rows]

    def decide(
        self,
        team_id: str,
        approval_id: int,
        action: str,
        *,
        actor: str,
        key: str,
        note: str = "",
    ) -> ApprovalView:
        """ "Duyệt", "Yêu cầu sửa" or "Từ chối", once. The same click (``key``) again returns
        the same answer; a second, different click on a decided card is refused."""
        if action not in ("approve", "changes", "reject"):
            raise InvalidTeamError("unknown decision")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", key or ""):
            raise InvalidTeamError("a decision needs its click key")
        note = _clip(note, 1000)
        if action == "changes" and not note:
            raise InvalidTeamError("say what to change")
        now = self._clock()
        with self._db.session() as session:
            same = session.scalar(select(TeamApproval).where(TeamApproval.decision_key == key))
            if same is not None:
                if same.team_id != team_id:
                    raise NotFoundError("approval not found")
                if same.id != approval_id:
                    raise ConflictError("this click key belongs to another decision")
                return _approval_view(same)
            row = session.get(TeamApproval, approval_id)
            if row is None or row.team_id != team_id:
                raise NotFoundError("approval not found")
            if row.queue_id is not None and self.queue is not None:
                raise ConflictError("this card is decided in Phê duyệt")
            job = session.get(TeamJob, row.job_id)
            if job is None:
                raise NotFoundError("job not found")
            status = {"approve": "approved", "changes": "changes", "reject": "rejected"}[action]
            if action == "approve" and row.kind != "action":
                # Nothing held to run: an approved plan, step or answer is used at once.
                status = "consumed"
            try:
                done = rows_of(
                    session.execute(
                        update(TeamApproval)
                        .where(
                            TeamApproval.id == approval_id,
                            TeamApproval.status == "pending",
                            TeamApproval.job_rev == job.rev,
                        )
                        .values(
                            status=status,
                            note=note,
                            decided_by=actor,
                            decided_at=now,
                            decision_key=key,
                        )
                    )
                )
            except IntegrityError as exc:  # the same click sent twice at once
                raise ConflictError("this click is already being handled") from exc
            if not done:
                raise ConflictError("this card was already decided or replaced")
            self._after_decision(session, job, row, action, note)
            session.flush()
            session.refresh(row)
            view = _approval_view(row)
        self.kick()
        self._audit.record(
            "team.approval",
            "success",
            actor=actor,
            target=team_id,
            details={"approval": approval_id, "kind": row.kind, "action": action},
        )
        return view

    def _after_decision(
        self, session: Any, job: TeamJob, row: TeamApproval, action: str, note: str
    ) -> None:
        step = session.get(TeamStep, row.step_id) if row.step_id else None
        words = {"approve": "duyệt", "changes": "yêu cầu sửa", "reject": "từ chối"}[action]
        self.add_message(
            session,
            job.team_id,
            SYSTEM,
            f"Trưởng nhóm đã {words}: {row.title}" + (f"\nGhi chú: {note}" if note else ""),
            kind="system",
            job_id=job.id,
        )
        reopen = True
        if row.kind == "plan" and step is None and action == "changes":
            # A job the department goal asked to open: it runs with the owner's note.
            job.brief = _clip(f"{job.brief}\n\nTrưởng nhóm dặn thêm: {note}", MESSAGE_CHARS)
        if row.kind == "plan":
            if action == "reject":
                self._cancel_job(session, job, "Trưởng nhóm từ chối kế hoạch.")
                reopen = False
            elif action == "changes" and step is not None:
                # The plan is made again with the owner's note; its assignments are void.
                session.execute(
                    update(TeamStep)
                    .where(
                        TeamStep.job_id == job.id,
                        TeamStep.status == "pending",
                        TeamStep.kind != "plan",
                    )
                    .values(status="cancelled")
                )
                step.status = "pending"
                step.feedback = f"Trưởng nhóm yêu cầu sửa kế hoạch: {note}"
        elif row.kind == "step":
            if action == "reject":
                self._cancel_job(session, job, "Trưởng nhóm từ chối kết quả một bước.")
                reopen = False
            elif action == "changes" and step is not None:
                step.status = "pending"
                step.feedback = f"Trưởng nhóm yêu cầu sửa kết quả: {note}"
        elif step is not None:
            # question or action: the step runs again with every answer it got (a step can
            # hold several calls, one card each).
            line = ""
            if action == "approve" and row.kind == "question":
                line = f"Trưởng nhóm đã duyệt: {row.title}" + (f". Ghi chú: {note}" if note else "")
            elif action == "changes":
                line = f"Trưởng nhóm yêu cầu sửa ({row.title}): {note}"
            elif action == "reject":
                line = (
                    f"Trưởng nhóm từ chối: {row.title}"
                    + (f". Lý do: {note}" if note else "")
                    + ". Không làm phần đó; làm xong phần còn lại trong phạm vi."
                )
            if line:
                step.feedback = _clip(f"{step.feedback}\n{line}".strip(), 8000)
            step.status = "pending"
        if reopen and job.status == "blocked":
            still = session.scalar(
                select(func.count())
                .select_from(TeamApproval)
                .where(TeamApproval.job_id == job.id, TeamApproval.status == "pending")
            )
            if not still:
                job.status, job.blocked, job.blocked_note = "queued", "", ""
        job.updated_at = self._clock()


_SETTING_LABEL: dict[str, dict[Any, str]] = {
    "approval": {
        "outside": "chỉ duyệt hành động ra ngoài",
        "plan": "duyệt cả kế hoạch",
        "step": "duyệt mọi bước",
        "auto": "team tự làm, không hỏi",
    },
    "level": {
        1: "Điều phối chỉ mở việc được nhờ",
        2: "Điều phối tự làm, báo lại",
        3: "Điều phối tự quản",
    },
}


def _setting_words(changes: dict[str, Any]) -> list[str]:
    out = []
    for key in ("approval", "level"):
        if key in changes:
            out.append(_SETTING_LABEL[key].get(changes[key], str(changes[key])))
    return out
