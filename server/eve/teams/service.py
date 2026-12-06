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
* ``level``: how far the coordinator decides alone. 1 "Hỏi tôi trước" (proposes jobs, the
  owner clicks), 2 "Tự làm, báo tôi" (opens and orders jobs, adds members, within moderate
  limits), 3 "Tự quản cả team" (also removes members, stops work, lifts any limit).
* ``caps``: limits, none by default; each can be set on the page.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from eve.agents.store import AgentStore
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level
from eve.security.audit import AuditLog
from eve.teams.models import (
    Team,
    TeamApproval,
    TeamDecision,
    TeamJob,
    TeamMember,
    TeamMessage,
    TeamStep,
    TeamTurn,
)

APPROVAL_MODES = ("outside", "plan", "step", "auto")
LEVELS = (1, 2, 3)
#: Limits the owner can set: (lowest, highest). None is "Không giới hạn".
CAP_RANGES: dict[str, tuple[int, int]] = {
    "task_turns": (1, 1000),
    "task_steps": (1, 500),
    "help_depth": (0, 20),
    "mentions": (1, 20),
}
#: New teams have no limit on work (owner 05/12 V1); a message calls at most three assistants.
DEFAULT_CAPS: dict[str, int | None] = {
    "task_turns": None,
    "task_steps": None,
    "help_depth": None,
    "mentions": 3,
}
#: "Tự làm, báo tôi": a job the coordinator opens by itself stays within these (ma_nguon-mau).
LEVEL2_CEILINGS = {"task_turns": 24, "task_steps": 12, "help_depth": 3}
#: "Cho thêm lượt": each click lifts the limit that was hit by this much.
EXTEND_STEP = {"task_turns": 6, "task_steps": 4}
#: From this many teams the page warns that the server may be overloaded (owner 05/12 V2).
OVERLOAD_AT = 5
MAX_TEAMS = 50
MAX_MEMBERS = 12
DECISIONS_MAX = 20
MESSAGE_CHARS = 8000
OWNER = "owner"
SYSTEM = "system"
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
    )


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
        #: Called after anything the runner should look at (a message, a decision).
        self.kick: Callable[[], None] = lambda: None
        # An assistant in a team cannot be deleted from Cộng sự (its turns would break).
        agents.blockers.append(self.teams_of)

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
            approvals=int(approvals or 0),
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
                merged = _caps_of(team.caps)
                for key, value in caps.items():
                    if key not in CAP_RANGES:
                        raise InvalidTeamError(f"unknown limit {key!r}")
                    lo, hi = CAP_RANGES[key]
                    if value is not None and not lo <= int(value) <= hi:
                        raise InvalidTeamError(f"{key} must be between {lo} and {hi}")
                    merged[key] = None if value is None else int(value)
                if key_needed := [k for k in ("mentions",) if merged.get(k) is None]:
                    raise InvalidTeamError(f"{key_needed[0]} needs a number")
                changes["caps"] = merged
            if not changes:
                return self._view(session, team)
            for key, value in changes.items():
                setattr(team, key, value)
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
            for model in (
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
    ) -> PostResult:
        """The owner's message. Without "@", the coordinator answers; with "@", the named
        assistants answer in order (at most ``mentions``). ``as_job`` hands it to the team as
        a job instead ("Giao việc")."""
        text = (text or "").strip()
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
            if as_job:
                row = self._open_job(session, team, text, opened_by=OWNER, source=msg.id)
                msg.job_id = row.id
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
            view = self._message_view(msg)
        self.kick()
        return PostResult(view, job, replies, created=True)

    def stop_replies(self, team_id: str, *, actor: str) -> int:
        """ "Dừng": replies not started yet are dropped (a running one finishes)."""
        with self._db.session() as session:
            self._team(session, team_id)
            n = rows_of(
                session.execute(
                    update(TeamTurn)
                    .where(
                        TeamTurn.team_id == team_id,
                        TeamTurn.status == "queued",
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
                    "name": self._name(r.agent),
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
    def decisions(self, team_id: str) -> list[dict[str, Any]]:
        with self._db.session() as session:
            rows = session.scalars(
                select(TeamDecision)
                .where(TeamDecision.team_id == team_id, TeamDecision.removed_at.is_(None))
                .order_by(TeamDecision.id)
            ).all()
            return [
                {"id": r.id, "text": r.text, "message_id": r.message_id, "created_at": r.created_at}
                for r in rows
            ]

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
            text = _clip(text, 500)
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
        if opened_by != OWNER:
            self.add_message(
                session,
                team.id,
                SYSTEM,
                f"{self.author_name(opened_by)} đã mở việc: {row.title}",
                kind="system",
                job_id=row.id,
            )
        return row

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
            # question or action: the step runs again with the answer.
            if action == "approve" and row.kind == "question":
                step.feedback = f"Trưởng nhóm đã duyệt: {row.title}" + (
                    f". Ghi chú: {note}" if note else ""
                )
            elif action == "changes":
                step.feedback = f"Trưởng nhóm yêu cầu sửa: {note}"
            elif action == "reject":
                step.feedback = (
                    f"Trưởng nhóm từ chối: {row.title}"
                    + (f". Lý do: {note}" if note else "")
                    + ". Không làm phần đó; làm xong phần còn lại trong phạm vi."
                )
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
    "level": {1: "Điều phối hỏi trước", 2: "Điều phối tự làm, báo lại", 3: "Điều phối tự quản"},
}


def _setting_words(changes: dict[str, Any]) -> list[str]:
    out = []
    for key in ("approval", "level"):
        if key in changes:
            out.append(_SETTING_LABEL[key].get(changes[key], str(changes[key])))
    return out
