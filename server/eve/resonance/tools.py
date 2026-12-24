# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Tools of an assistant in its own chat (v0.0.3 Q4).

* ``eve_checkback`` (safe): "Sẽ tự kiểm lại": set, list or cancel a moment the assistant wakes to
  check something again (Auto). Only in an assistant's own chat.
* ``eve_goal`` (safe): set a goal for the assistant (Cộng hưởng), update its understanding or
  list its goals. The frame must rest on the owner's own words in this chat (``relevant_quote``
  is a piece of his last message); a deadline or a target without such a quote does not become
  one. A goal set here never gets permission to write its note: the owner presses "Cho phép" on
  the goal (D1).
* ``eve_submit_deliverable`` (safe): hand a product version written in this chat to one of the
  assistant's goals; Eve keeps it with its sha256, publishes it when allowed and checks it.

They act later, so a chat that read third-party content needs the owner's yes (taint guard).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, tzinfo
from typing import Any

from sqlalchemy import select

from eve.chat.models import ChatMessage, Conversation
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

    def _place(self, ctx: ToolContext) -> tuple[str, str | None]:
        """(assistant, project) of the chat. A chat inside a project only reaches what was
        given in that project, and what it sets belongs there (H5); a chat outside every
        project reaches everything of the assistant."""
        with self._db.session() as session:
            row = session.execute(
                select(Conversation.persona, Conversation.project_id).where(
                    Conversation.id == ctx.conversation_id
                )
            ).first()
        agent = agent_of(row[0]) if row is not None else None
        if row is None or agent is None:
            raise ToolError("only in an assistant's own chat (Trợ lý)")
        return agent, row[1]

    def _owner_words(self, ctx: ToolContext) -> str:
        """The owner's last message in this chat: what a goal must rest on."""
        with self._db.session() as session:
            text = session.scalar(
                select(ChatMessage.content)
                .where(
                    ChatMessage.conversation_id == ctx.conversation_id,
                    ChatMessage.role == "user",
                )
                .order_by(ChatMessage.id.desc())
                .limit(1)
            )
        return str(text or "")

    @staticmethod
    def _proposal(args: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "relevant_quote",
            "understanding",
            "horizon",
            "stage",
            "mode",
            "assumptions",
            "constraints",
            "targets",
            "open_questions",
            "guards",
            "user_unsure",
            "title",
            "criteria",
        )
        return {k: args[k] for k in keys if args.get(k) is not None}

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
        agent, project = self._place(ctx)
        action = str(args.get("action") or "set").lower()
        try:
            if action == "list":
                rows = self.auto.checkbacks(agent, project_id=project)
                if not rows:
                    return "No check-back is waiting."
                return "\n".join(f"#{c.id} {c.due_at.isoformat()} {c.note}" for c in rows)
            if action == "cancel":
                view = self.auto.cancel_checkback(
                    agent, int(args.get("id") or 0), project_id=project
                )
                return Receipt(
                    f"Cancelled check-back #{view.id}.", label=f"Đã huỷ mốc kiểm lại «{view.note}»"
                )
            view = self.auto.add_checkback(
                agent,
                self._when(args.get("at")),
                str(args.get("note")),
                untrusted=bool(ctx.untrusted),
                project_id=project,
            )
        except (EveError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return Receipt(
            f"Check-back #{view.id} set for {view.due_at.isoformat()}.",
            label=f"Sẽ tự kiểm lại: {view.note}",
        )

    def goal(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        agent, project = self._place(ctx)
        action = str(args.get("action") or "set").lower()
        try:
            if action == "list":
                rows = self.goals.all(agent, project_id=project)
                if not rows:
                    return "No goal yet."
                return "\n".join(
                    f"#{g.id} [{g.status}] {g.title} ({g.calls_used}/{g.budget} lượt)"
                    for g in rows[:20]
                )
            proposal = self._proposal(args)
            horizon = proposal.get("horizon")
            if isinstance(horizon, dict) and horizon.get("at"):
                horizon["at"] = self._when(horizon["at"]).isoformat()
            if action == "update":
                view, notes = self.goals.revise_from_chat(
                    int(args.get("goal_id") or 0),
                    agent,
                    {**proposal, "_untrusted": ctx.untrusted},
                    user_text=self._owner_words(ctx),
                    project_id=project,
                )
                extra = (" Not applied: " + " ".join(notes)) if notes else ""
                return Receipt(
                    f"Goal #{view.id} updated to understanding #{view.revision}.{extra}",
                    label=f"Đã cập nhật mục tiêu «{view.title}»",
                )
            raw = args.get("criteria") or []
            criteria = list(raw) if isinstance(raw, list) else [str(raw)]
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
                proposal=proposal,
                user_text=self._owner_words(ctx),
                project_id=project,
            )
        except (EveError, ValueError) as exc:
            raise ToolError(getattr(exc, "message", str(exc))) from exc
        extra = (
            f" Writing {view.target_path} waits for the owner's 'Cho phép' on the goal."
            if view.target_path
            else ""
        )
        return Receipt(
            f"Goal #{view.id} set; it starts in the background.{extra}",
            label=f"Đã lập mục tiêu «{view.title}»",
        )

    def submit(self, args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        agent, project = self._place(ctx)
        try:
            receipt = self.goals.submit(
                int(args.get("goal_id") or 0),
                agent,
                str(args.get("content") or ""),
                key=str(args.get("submission_key") or ""),
                untrusted=ctx.untrusted,
                project_id=project,
            )
        except (EveError, ValueError) as exc:
            raise ToolError(getattr(exc, "message", str(exc))) from exc
        replay = " (same submission as before)" if receipt["replay"] else ""
        return Receipt(
            f"Submitted {receipt['submission_id']} to goal #{receipt['goal_id']}: "
            f"{receipt['size']} bytes, sha256 {receipt['sha256'][:12]}, status "
            f"{receipt['status']}{replay}. Eve checks it in the background.",
            label="Đã nộp sản phẩm cho mục tiêu",
        )

    def tools(self) -> list[Tool]:
        async def checkback(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
            return await asyncio.to_thread(self.checkback, args, ctx)

        async def goal(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
            return await asyncio.to_thread(self.goal, args, ctx)

        async def submit(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
            return await asyncio.to_thread(self.submit, args, ctx)

        text = {"type": "string"}
        texts = {"type": "array", "items": text}
        criterion = {
            "anyOf": [
                text,
                {
                    "type": "object",
                    "properties": {
                        "description": text,
                        "evaluator": {
                            "type": "string",
                            "enum": ["artifact_contract", "human_confirmation"],
                        },
                        "params": {
                            "type": "object",
                            "properties": {
                                "path": text,
                                "min_chars": {"type": "integer"},
                                "must_contain": texts,
                            },
                        },
                    },
                },
            ]
        }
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
                    "In your own chat as an assistant: set a goal the owner gives you, worked on "
                    "in the background until it meets its criteria; update its understanding "
                    "(action update, goal_id) when the owner says more; or list your goals. "
                    "relevant_quote must copy a piece of the owner's last message (a goal never "
                    "rests on your own idea). criteria: checkable conditions, each a sentence "
                    "(confirmed by the owner) or {description, evaluator: artifact_contract with "
                    "params min_chars / must_contain / path, or human_confirmation}. horizon: "
                    "{kind: deadline|review|event|maintain, at ISO, quote = the owner's words "
                    "for a deadline}. Optional: understanding, stage discovery|delivery, mode "
                    "achieve|maintain, assumptions, constraints, targets [{text, quote}], "
                    "open_questions (max 3), guards [{description, params {path, min_chars, "
                    "must_contain}}], target_path = note the product goes to. Writing the note "
                    "waits for the owner's permission on the goal card."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["set", "update", "list"]},
                        "goal_id": {"type": "integer"},
                        "title": text,
                        "relevant_quote": text,
                        "understanding": text,
                        "criteria": {"type": "array", "items": criterion},
                        "target_path": text,
                        "deadline": text,
                        "horizon": {
                            "type": "object",
                            "properties": {
                                "kind": {
                                    "type": "string",
                                    "enum": ["deadline", "review", "event", "maintain"],
                                },
                                "at": text,
                                "quote": text,
                                "event": text,
                                "reason": text,
                            },
                        },
                        "stage": {"type": "string", "enum": ["discovery", "delivery"]},
                        "mode": {"type": "string", "enum": ["achieve", "maintain"]},
                        "assumptions": texts,
                        "constraints": texts,
                        "targets": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"text": text, "quote": text},
                            },
                        },
                        "open_questions": texts,
                        "guards": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "description": text,
                                    "params": {
                                        "type": "object",
                                        "properties": {
                                            "path": text,
                                            "min_chars": {"type": "integer"},
                                            "must_contain": texts,
                                        },
                                    },
                                },
                            },
                        },
                        "user_unsure": {"type": "boolean"},
                    },
                },
                level=Level.SAFE,
                source="builtin",
                handler=goal,
                guard_tainted=True,
            ),
            Tool(
                name="eve_submit_deliverable",
                description=(
                    "In your own chat as an assistant: hand the full product you wrote here to "
                    "one of your goals (goal_id, content = the whole product in Markdown, "
                    "optional submission_key to make a retry safe). Eve keeps it with its "
                    "sha256, writes the goal's note only if the owner allowed it, and checks it "
                    "against the criteria in the background."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "goal_id": {"type": "integer"},
                        "content": text,
                        "submission_key": text,
                    },
                    "required": ["goal_id", "content"],
                },
                level=Level.SAFE,
                source="builtin",
                handler=submit,
                guard_tainted=True,
            ),
        ]
