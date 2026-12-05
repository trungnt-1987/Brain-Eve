# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tools of an assistant in its own chat (v0.0.3 Q4).

* ``eve_checkback`` (safe): "Sẽ tự kiểm lại": set, list or cancel a moment the assistant wakes to
  check something again (Auto). Only in an assistant's own chat.
* ``eve_goal`` (safe): set a goal for the assistant (Cộng hưởng) or list its goals. A goal set
  here never gets permission to write its note: the owner presses "Cho phép" on the goal (D1).

Both act later, so a chat that read third-party content needs the owner's yes (taint guard).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, tzinfo
from typing import Any

from sqlalchemy import select

from eve.chat.models import Conversation
from eve.core.db import Database
from eve.core.errors import EveError
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.resonance.auto import AutoService, agent_of
from eve.resonance.goals import GoalService


class ResonanceTools:
    def __init__(self, db: Database, auto: AutoService, goals: GoalService) -> None:
        self._db = db
        self.auto = auto
        self.goals = goals
        self.zone: Any = None

    def _agent(self, ctx: ToolContext) -> str:
        with self._db.session() as session:
            persona = session.scalar(
                select(Conversation.persona).where(Conversation.id == ctx.conversation_id)
            )
        agent = agent_of(persona)
        if agent is None:
            raise ToolError("only in an assistant's own chat (Cộng sự)")
        return agent

    def _when(self, value: Any) -> datetime:
        try:
            when = datetime.fromisoformat(str(value or "").strip())
        except ValueError as exc:
            raise ToolError("at must be an ISO date and time, e.g. 2026-12-24T07:00") from exc
        if when.tzinfo is None:
            zone: tzinfo | None = self.zone() if self.zone is not None else None
            if zone is None:
                raise ToolError("give the time with its offset, e.g. +07:00")
            when = when.replace(tzinfo=zone)
        return when

    def checkback(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        agent = self._agent(ctx)
        action = str(args.get("action") or "set").lower()
        try:
            if action == "list":
                rows = self.auto.checkbacks(agent)
                if not rows:
                    return "No check-back is waiting."
                return "\n".join(f"#{c.id} {c.due_at.isoformat()} {c.note}" for c in rows)
            if action == "cancel":
                view = self.auto.cancel_checkback(agent, int(args.get("id") or 0))
                return Receipt(
                    f"Cancelled check-back #{view.id}.", label=f"Đã huỷ mốc kiểm lại «{view.note}»"
                )
            view = self.auto.add_checkback(
                agent,
                self._when(args.get("at")),
                str(args.get("note")),
                untrusted=bool(ctx.untrusted),
            )
        except (EveError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return Receipt(
            f"Check-back #{view.id} set for {view.due_at.isoformat()}.",
            label=f"Sẽ tự kiểm lại: {view.note}",
        )

    def goal(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        agent = self._agent(ctx)
        action = str(args.get("action") or "set").lower()
        try:
            if action == "list":
                rows = self.goals.all(agent)
                if not rows:
                    return "No goal yet."
                return "\n".join(
                    f"#{g.id} [{g.status}] {g.title} ({g.calls_used}/{g.budget} lượt)"
                    for g in rows[:20]
                )
            raw = args.get("criteria") or []
            criteria = [str(x) for x in raw] if isinstance(raw, list) else [str(raw)]
            deadline = self._when(args["deadline"]) if args.get("deadline") else None
            view = self.goals.create(
                agent,
                title=str(args.get("title") or ""),
                criteria=criteria,
                target_path=str(args.get("target_path") or ""),
                deadline=deadline,
                allow_write=False,
                untrusted=ctx.untrusted,
                actor=f"agent:{agent}",
            )
        except EveError as exc:
            raise ToolError(exc.message) from exc
        extra = (
            f" Writing {view.target_path} waits for the owner's 'Cho phép' on the goal."
            if view.target_path
            else ""
        )
        return Receipt(
            f"Goal #{view.id} set; it starts in the background.{extra}",
            label=f"Đã lập mục tiêu «{view.title}»",
        )

    def tools(self) -> list[Tool]:
        async def checkback(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
            return await asyncio.to_thread(self.checkback, args, ctx)

        async def goal(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
            return await asyncio.to_thread(self.goal, args, ctx)

        text = {"type": "string"}
        return [
            Tool(
                name="eve_checkback",
                description=(
                    "In your own chat as an assistant: set a moment to wake and check something "
                    "again (action set, with `at` as ISO date-time and `note` what to check), "
                    "list the waiting ones, or cancel one by id when it no longer matters."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["set", "list", "cancel"]},
                        "at": text,
                        "note": text,
                        "id": {"type": "integer"},
                    },
                },
                level=Level.SAFE,
                source="builtin",
                handler=checkback,
                guard_tainted=True,
            ),
            Tool(
                name="eve_goal",
                description=(
                    "In your own chat as an assistant: set a goal the owner gives you (title, "
                    "criteria = list of checkable conditions, optional target_path = note the "
                    "product goes to, optional deadline ISO), worked on in the background until "
                    "it meets the criteria; or list your goals. Writing the note waits for the "
                    "owner's permission on the goal card."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["set", "list"]},
                        "title": text,
                        "criteria": {"type": "array", "items": text},
                        "target_path": text,
                        "deadline": text,
                    },
                },
                level=Level.SAFE,
                source="builtin",
                handler=goal,
                guard_tainted=True,
            ),
        ]
