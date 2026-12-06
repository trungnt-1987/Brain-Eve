# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Manage teams and give them jobs by talking (v0.0.3 Đợt 4, 4B; F2 and F3 of the Đợt 4
questions), as the ``javis_team`` tool and ``team_dispatch`` of ma_nguon-mau.

``eve_team`` (safe) lets the owner, in the main chat or a paired channel (Telegram, Zalo):

* list teams and assistants, create a team (with new assistants if needed), rename it, change its
  coordinator, add members, archive or restore it;
* remove a member, or delete an archived team, only with ``confirm`` once the owner said so
  (owner 05/12, F3);
* give a team ONE job (``dispatch``) and read how it is going (``job``). The job goes the same
  way as "Giao việc" on the team page: the team's approval gate still holds every outside action
  on the "Phê duyệt" button; Eve never approves for the owner. The chat to report back to is taken
  from the turn, never from the model; the same correlation id never gives a second job.

Rules (ISO/IEC 27001:2022 A.5.15, A.8.2):

* only the owner's turns (web chat, a paired channel) and the owner's scheduled work may use it;
  a team step or a chatbot never can (a team giving itself work, a customer driving teams);
* a chat that read third-party content (every channel counts as one, SR-01) may only read and
  give jobs; the job is then tainted, so the team's gate holds every outside action and every
  write for the owner, and the channel hears only the job's state, never its text. At most
  ``FROM_CHAT_OPEN`` jobs from one chat are open at once.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

from sqlalchemy import update

from eve.agents.store import AgentStore
from eve.chat.models import ChatMessage, Conversation
from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.mcp.types import Level, Tool, ToolContext, ToolError
from eve.teams.service import TeamService, TeamView

logger = logging.getLogger(__name__)

OPS = (
    "list",
    "get",
    "list_agents",
    "create",
    "create_agent",
    "update",
    "set_leader",
    "add_member",
    "remove_member",
    "archive",
    "unarchive",
    "delete",
    "dispatch",
    "job",
)
LIST_MAX = 30
#: A channel turn has no message id: the same goal again within 30 minutes is the same job.
BUCKET_SECONDS = 1800
#: Jobs one chat may have open at once (a forwarded message in a channel cannot flood teams).
FROM_CHAT_OPEN = 3
#: What a chat that read third-party content may still do: read, and give a job (the job is
#: tainted, so the team's gate holds every outside action and every write for the owner).
TAINTED_OPS = frozenset({"list", "get", "list_agents", "job", "dispatch"})
#: Callers that may never use the tool: a team step, a chatbot.
REFUSED_ACTORS = ("team:", "chatbot:")


def _s(value: Any, limit: int = 4000) -> str:
    return str(value or "").strip()[:limit]


def check_caller(ctx: ToolContext) -> None:
    """Only the owner's turns and the owner's scheduled work manage or use teams."""
    actor = ctx.actor or ""
    if actor.startswith(REFUSED_ACTORS):
        raise ToolError("a team step or a chatbot cannot manage teams or give them jobs")
    if ctx.user_id is None and actor != "eve":
        raise ToolError("only the owner manages teams")


def correlation(ctx: ToolContext, team_id: str, objective: str, given: str = "") -> str:
    """The id that ties a job to the call that gave it: the same call again (a retry after a
    network error) gets the same id, so no second job."""
    given = re.sub(r"[^A-Za-z0-9_.:-]", "", given or "")[:50]
    if given:
        return given
    digest = hashlib.sha256(f"{team_id}\n{objective.strip()}".encode()).hexdigest()[:10]
    chat = hashlib.sha256((ctx.conversation_id or ctx.actor or "").encode()).hexdigest()[:8]
    bucket = int(time.time() // BUCKET_SECONDS)
    return f"c-{chat}-{bucket}-{digest}"


class TeamTools:
    def __init__(self, teams: TeamService, agents: AgentStore, db: Database) -> None:
        self.teams = teams
        self.agents = agents
        self._db = db

    # ------------------------------------------------------------------ helpers
    def _line(self, team: TeamView) -> str:
        names = ", ".join(
            f"{m.name} ({m.slug})" + (" [Điều phối]" if m.leader else "") for m in team.members
        )
        state = "đang dùng" if team.status == "active" else "đã lưu trữ"
        return f"- {team.name} | id {team.id} | {state} | {names or 'chưa có trợ lý'}"

    def _slug(self, ref: Any) -> str:
        """An assistant by slug or name (exactly one)."""
        text = _s(ref, 120).lstrip("@")
        if not text:
            raise ToolError("name the assistant (slug or name)")
        if self.agents.exists(text):
            return text
        key = text.casefold()
        hits = [a.slug for a in self.agents.all() if a.name.casefold() == key]
        if len(hits) == 1:
            return hits[0]
        raise ToolError(f"no single assistant {text!r}: use op=list_agents")

    def _new_agent(self, spec: dict[str, Any], ctx: ToolContext) -> str:
        name = _s(spec.get("name"), 80)
        if not name:
            raise ToolError("a new assistant needs a name")
        slug = self.agents.free_slug(name)
        self.agents.save(
            slug,
            name=name,
            role=_s(spec.get("role"), 200) or name,
            prompt=_s(spec.get("instructions") or spec.get("prompt"), 20000),
            skills=[],
            provider=_s(spec.get("provider"), 40),
            model=_s(spec.get("model"), 120),
            actor=ctx.actor or "eve",
            create_only=True,
            untrusted=True if ctx.untrusted else None,
        )
        return slug

    def _report_to(self, ctx: ToolContext) -> str:
        """The chat that asked, when it is a real chat of the owner; else only the bell."""
        if not ctx.conversation_id:
            return ""
        with self._db.session() as session:
            found = session.get(Conversation, ctx.conversation_id)
        return f"conv:{ctx.conversation_id}" if found is not None else ""

    def _known(self, team_id: str, cid: str) -> Any:
        """The job given before with this correlation id (a retry), if any."""
        try:
            return self.teams.job_by_ref(team_id, cid)
        except EveError:
            return None

    # ------------------------------------------------------------------ ops
    def run(self, op: str, args: dict[str, Any], ctx: ToolContext) -> str:
        actor = ctx.actor or "eve"
        if ctx.untrusted and op not in TAINTED_OPS:
            # Channels always count as third-party text in Eve (SR-01): from there, and from a
            # web chat that read outside content, only reading and giving jobs.
            raise ToolError(
                "this chat holds third-party content, so it can only list teams and give "
                "them jobs; to create, change or delete a team, use the Team page or a new "
                "chat in the Eve web app"
            )
        if op == "list":
            teams = self.teams.all() + (
                self.teams.all(archived=True) if args.get("archived") else []
            )
            if not teams:
                return "This Brain has no team yet (op=create makes one)."
            return "Teams of this Brain:\n" + "\n".join(self._line(t) for t in teams[:LIST_MAX])
        if op == "list_agents":
            rows = self.agents.all()
            if not rows:
                return "No assistant yet (op=create_agent makes one)."
            return "Assistants (slug | name | role):\n" + "\n".join(
                f"- {a.slug} | {a.name} | {a.role}" for a in rows[:80]
            )
        if op == "create":
            members = [self._slug(m) for m in (args.get("members") or [])][:12]
            created = [
                self._new_agent(spec, ctx)
                for spec in (args.get("new_agents") or [])[:6]
                if isinstance(spec, dict)
            ]
            members = list(dict.fromkeys(members + created))
            leader = self._slug(args["leader"]) if _s(args.get("leader")) else ""
            team = self.teams.create(
                _s(args.get("name"), 120),
                purpose=_s(args.get("purpose") or args.get("description"), 2000),
                members=members,
                leader=leader,
                actor=actor,
            )
            extra = f" New assistants: {', '.join(created)}." if created else ""
            return f"Created the team.{extra}\n{self._line(team)}"
        if op == "create_agent":
            slug = self._new_agent(args, ctx)
            text = f"Created the assistant {slug}."
            if _s(args.get("team")):
                team = self.teams.find(_s(args.get("team"), 120))
                self.teams.add_member(team.id, slug, actor=actor)
                text += f" Added to the team {team.name}."
            return text
        team = self.teams.find(_s(args.get("team"), 120))
        if op == "get":
            detail = self.teams.get(team.id)
            return self._line(detail) + (f"\nPurpose: {detail.purpose}" if detail.purpose else "")
        if op == "dispatch":
            objective = _s(args.get("objective") or args.get("description"), 8000)
            cid = correlation(ctx, team.id, objective, _s(args.get("request_id"), 80))
            report_to = self._report_to(ctx)
            if report_to and self.teams.open_from(report_to) >= FROM_CHAT_OPEN:
                existing = self._known(team.id, cid)
                if existing is None:
                    raise ToolError(
                        f"this chat already has {FROM_CHAT_OPEN} team jobs in progress; "
                        "wait for one to finish or cancel one on the Team page"
                    )
            job, fresh = self.teams.dispatch(
                team.id,
                objective,
                correlation=cid,
                origin={
                    "report_to": report_to,
                    "channel": actor[8:] if actor.startswith("channel:") else "",
                    "via": actor,
                },
                actor=actor,
                assignee=_s(args.get("assignee"), 120),
                untrusted=bool(ctx.untrusted),
            )
            head = (
                f"Gave the job to the team {team.name}."
                if fresh
                else "This job was given before (same correlation id): no second job."
            )
            return (
                f"{head}\nJob: #{job.id} {job.title}\nCorrelation id: {cid}\n"
                "When the team is done, stops, or needs the owner's decision, Eve reports it "
                "in this chat by itself (and on the bell); no need to promise a follow-up. "
                "Outside actions still wait on the Phê duyệt button: never say they are approved."
            )
        if op == "job":
            job = self.teams.job_by_ref(team.id, _s(args.get("job") or args.get("request_id"), 80))
            lines = [
                f"Job #{job.id} of {team.name}: {job.title}",
                f"Status: {job.status}"
                + (f" ({job.blocked}: {job.blocked_note})" if job.blocked else ""),
            ]
            if job.step_list:
                lines.append(
                    "Steps: "
                    + "; ".join(f"{s.agent} {s.kind} {s.status}" for s in job.step_list[:20])
                )
            if job.result:
                lines.append("Result:\n" + job.result[:4000])
            return "\n".join(lines)
        if op == "update":
            name = _s(args.get("name"), 120) if args.get("name") is not None else None
            purpose = _s(args.get("purpose"), 2000) if args.get("purpose") is not None else None
            if name is None and purpose is None:
                raise ToolError("op=update needs a new name or purpose")
            changed = self.teams.update(team.id, team.rev, actor=actor, name=name, purpose=purpose)
            return "Changed the team.\n" + self._line(changed)
        if op == "set_leader":
            changed = self.teams.update(
                team.id, team.rev, actor=actor, leader=self._slug(args.get("member"))
            )
            return "Changed the coordinator.\n" + self._line(changed)
        if op == "add_member":
            return "Added.\n" + self._line(
                self.teams.add_member(team.id, self._slug(args.get("member")), actor=actor)
            )
        if op == "remove_member":
            slug = self._slug(args.get("member"))
            if args.get("confirm") is not True:
                return (
                    f"Not done: removing {slug} from {team.name} needs the owner's clear yes. "
                    "Ask, then call again with confirm=true."
                )
            return "Removed.\n" + self._line(self.teams.remove_member(team.id, slug, actor=actor))
        if op == "archive":
            self.teams.archive(team.id, True, actor=actor)
            return (
                f"Archived the team {team.name}: its open jobs were cancelled "
                "(op=unarchive restores it)."
            )
        if op == "unarchive":
            self.teams.archive(team.id, False, actor=actor)
            return f"Restored the team {team.name}."
        if op == "delete":
            if args.get("confirm") is not True:
                return (
                    f"Not done: deleting {team.name} removes its chat and jobs for good. Ask the "
                    "owner, then call again with confirm=true."
                )
            if team.status != "archived":
                return f"Not done: archive the team {team.name} first (op=archive), then delete it."
            self.teams.delete(team.id, confirm=True, actor=actor)
            return f"Deleted the team {team.name} and its history."
        raise ToolError("unknown op")

    def tools(self) -> list[Tool]:
        async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
            op = _s(args.get("op"), 20).lower()
            if op not in OPS:
                raise ToolError("op must be one of: " + ", ".join(OPS))
            check_caller(ctx)
            try:
                return await asyncio.to_thread(self.run, op, args, ctx)
            except ToolError:
                raise
            except NotFoundError as exc:
                raise ToolError(exc.message) from exc
            except EveError as exc:
                raise ToolError(exc.message) from exc

        text = {"type": "string"}
        return [
            Tool(
                name="eve_team",
                description=(
                    "Teams (Team) of this Brain: groups of assistants that work together. Use only "
                    "when the owner asks for a team or to give a team a job. "
                    "op=list, list_agents, get (team). "
                    "op=create: name, members (assistant slugs or names), new_agents ([{name, "
                    "role, instructions, provider, model}] made first), leader, purpose. "
                    "op=create_agent: name, role, instructions, provider, model; team to add it. "
                    "op=update: team + name/purpose. op=set_leader / add_member: team + member. "
                    "op=remove_member: team + member, confirm=true ONLY after the owner said yes. "
                    "op=archive / unarchive: team. op=delete: only an archived team, confirm=true "
                    "ONLY after the owner clearly said to delete (cannot be undone). "
                    "op=dispatch: GIVE ONE JOB to a team: team + objective (what to do, complete), "
                    "assignee (optional member), request_id (optional; the same id never gives a "
                    "second job). The result comes back to this chat by itself. "
                    "op=job: team + job (number or request_id) -> status and result. "
                    "team takes the team's name or id."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "op": {"type": "string", "enum": list(OPS)},
                        "team": text,
                        "name": text,
                        "purpose": text,
                        "members": {"type": "array", "items": text},
                        "new_agents": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": text,
                                    "role": text,
                                    "instructions": text,
                                    "provider": text,
                                    "model": text,
                                },
                            },
                        },
                        "leader": text,
                        "member": text,
                        "role": text,
                        "instructions": text,
                        "provider": text,
                        "model": text,
                        "archived": {"type": "boolean"},
                        "confirm": {"type": "boolean"},
                        "objective": text,
                        "assignee": text,
                        "request_id": text,
                        "job": text,
                    },
                    "required": ["op"],
                },
                level=Level.SAFE,
                source="builtin",
                handler=handler,
                # Not the hub's guard: from a tainted chat (every channel) reading and
                # dispatch stay allowed, the rest is refused in :meth:`run`.
                guard_tainted=False,
            )
        ]


def chat_reporter(
    teams: TeamService,
    db: Database,
    send_owner: Callable[[str, str], Awaitable[bool]] | None = None,
) -> Callable[[], Coroutine[Any, Any, int]]:
    """Tell the chat that gave a job how it went (done, stopped, waiting for the owner), once
    per state, like ``team_dispatch`` of ma_nguon-mau. The report goes into the web chat; a job
    given from a channel (Telegram, Zalo) also goes back to that channel, to the paired owner
    only. A job that read third-party text marks that chat as having seen it and sends the
    channel only its state, never its text (SR-01)."""

    def _post(item: dict[str, Any]) -> bool:
        target = item["report_to"]
        if not target.startswith("conv:"):
            return False
        conversation_id = target[5:]
        with db.session() as session:
            if session.get(Conversation, conversation_id) is None:
                return False
            session.add(
                ChatMessage(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=item["text"],
                    status="complete",
                    meta={"team_report": {"job": item["job_id"]}},
                )
            )
            values: dict[str, Any] = {"updated_at": utcnow(), "unread": True}
            if item["untrusted"]:
                values["untrusted"] = True
            session.execute(
                update(Conversation).where(Conversation.id == conversation_id).values(**values)
            )
        return True

    async def report() -> int:
        sent = 0
        for item in await asyncio.to_thread(teams.due_reports):
            # Marked first: a failing channel or a crash never sends the same state twice.
            await asyncio.to_thread(
                teams.mark_said, item["job_id"], item["key"], final=item["final"]
            )
            if await asyncio.to_thread(_post, item):
                sent += 1
            channel = item["channel"]
            if channel and send_owner is not None:
                text = item["short"] if item["untrusted"] else item["text"]
                try:
                    await send_owner(channel, text)
                except Exception:  # a channel error never stops the team loop
                    logger.warning("team report to channel failed", exc_info=True)
        return sent

    return report


__all__ = ["OPS", "TeamTools", "chat_reporter", "check_caller", "correlation"]
