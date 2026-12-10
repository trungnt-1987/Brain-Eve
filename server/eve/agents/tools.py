# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Make assistants and workflows by talking (v0.0.3 A1/A8, as in ma_nguon-mau).

* ``eve_agent_save`` (safe): create an assistant, or change one, from what the owner described;
* ``eve_workflow_save`` (safe): create or change a workflow; a step may only name an assistant
  that exists (create it first).

Both leave a line under the answer with "Hoàn tác" (one commit each). They shape how Eve works
later, so from a chat that read third-party content the owner approves each call (H1).
"""

from __future__ import annotations

import asyncio
from typing import Any

from eve.agents.store import AgentStore
from eve.core.errors import EveError, NotFoundError
from eve.mcp.types import Level, Receipt, Tool, ToolContext, ToolError
from eve.workflows.store import DEFAULT_GROUP, Step, WorkflowStore


def _strings(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [x.strip() for x in raw.split(",")]
    return [str(x).strip() for x in raw or [] if str(x).strip()] if isinstance(raw, list) else []


class AgentTools:
    def __init__(self, agents: AgentStore, workflows: WorkflowStore) -> None:
        self.agents = agents
        self.workflows = workflows

    def save_agent(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        slug = str(args.get("slug") or "").strip()
        name = str(args.get("name") or "").strip()
        try:
            if slug:
                current = self.agents.get(slug)
                sha = self.agents.save(
                    slug,
                    name=name or current.name,
                    role=str(args.get("role") if args.get("role") is not None else current.role),
                    prompt=str(
                        args.get("instructions")
                        if args.get("instructions") is not None
                        else current.prompt
                    ),
                    skills=_strings(args["skills"]) if "skills" in args else list(current.skills),
                    provider=current.provider,
                    model=current.model,
                    actor=ctx.actor or "eve",
                    # Written from a guarded chat: its text is third-party (review 2B, L4).
                    untrusted=True if ctx.untrusted else None,
                )
                return Receipt(
                    f"Updated assistant {slug}.",
                    label=f"Đã sửa Cộng sự «{name or current.name}»",
                    undo={"kind": "commit", "sha": sha} if sha else None,
                )
            if not name:
                raise ToolError("name is required")
            slug = self.agents.free_slug(name)
            sha = self.agents.save(
                slug,
                name=name,
                role=str(args.get("role") or ""),
                prompt=str(args.get("instructions") or ""),
                skills=_strings(args.get("skills")),
                tags=_strings(args.get("tags")),
                actor=ctx.actor or "eve",
                create_only=True,
                untrusted=True if ctx.untrusted else None,
            )
        except NotFoundError as exc:
            raise ToolError(f"no assistant {slug!r}") from exc
        except EveError as exc:
            raise ToolError(exc.message) from exc
        return Receipt(
            f"Created assistant {slug}.",
            label=f"Đã tạo Cộng sự «{name}»",
            undo={"kind": "commit", "sha": sha} if sha else None,
        )

    def save_workflow(self, args: dict[str, Any], ctx: ToolContext) -> Receipt:
        slug = str(args.get("slug") or "").strip()
        name = str(args.get("name") or "").strip()
        raw_steps = args.get("steps")
        try:
            current = self.workflows.get(slug) if slug else None
            if raw_steps is None and current is not None:
                steps = list(current.steps)
            else:
                steps = [
                    Step(
                        agent=str(s.get("agent") or "").strip(),
                        task=str(s.get("task") or ""),
                        verify_agent=str(s.get("verify_agent") or "").strip(),
                        max_retries=int(s.get("max_retries", 1) or 0),
                    )
                    for s in (raw_steps if isinstance(raw_steps, list) else [])
                    if isinstance(s, dict)
                ]
            if current is None:
                if not name:
                    raise ToolError("name is required")
                slug = self.workflows.free_slug(name)
            sha = self.workflows.save(
                slug,
                name=name or (current.name if current else ""),
                description=str(
                    args.get("description")
                    if args.get("description") is not None
                    else (current.description if current else "")
                ),
                group=str(args.get("group") or (current.group if current else DEFAULT_GROUP)),
                steps=steps,
                actor=ctx.actor or "eve",
                agent_exists=self.agents.exists,
                create_only=current is None,
                untrusted=True if ctx.untrusted else None,
            )
        except NotFoundError as exc:
            raise ToolError(f"no workflow {slug!r}") from exc
        except (EveError, ValueError) as exc:
            raise ToolError(getattr(exc, "message", str(exc))) from exc
        verb = "sửa" if current else "tạo"
        return Receipt(
            f"Saved workflow {slug}.",
            label=f"Đã {verb} Quy trình «{name or (current.name if current else slug)}»",
            undo={"kind": "commit", "sha": sha} if sha else None,
        )

    def tools(self) -> list[Tool]:
        async def agent(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await asyncio.to_thread(self.save_agent, args, ctx)

        async def workflow(args: dict[str, Any], ctx: ToolContext) -> Receipt:
            return await asyncio.to_thread(self.save_workflow, args, ctx)

        text = {"type": "string"}
        names = {"type": "array", "items": {"type": "string"}}
        return [
            Tool(
                name="eve_agent_save",
                description=(
                    "Create an assistant (Cộng sự) of this Brain, or change one (pass slug). "
                    "name, role (one line), instructions (how it works, Markdown), skills (skill "
                    "slugs that exist), tags. Undoable."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "slug": text,
                        "name": text,
                        "role": text,
                        "instructions": text,
                        "skills": names,
                        "tags": names,
                    },
                },
                level=Level.SAFE,
                source="builtin",
                handler=agent,
                guard_tainted=True,
            ),
            Tool(
                name="eve_workflow_save",
                description=(
                    "Create a workflow (Quy trình), or change one (pass slug). steps: a list of "
                    "{agent: <assistant slug that exists>, task: <what to do; may use {{input}} "
                    "and {{prev}}>, verify_agent?: <another assistant that checks>, "
                    "max_retries?: 0-5}. Create missing assistants first. Undoable."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "slug": text,
                        "name": text,
                        "description": text,
                        "group": text,
                        "steps": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "agent": text,
                                    "task": text,
                                    "verify_agent": text,
                                    "max_retries": {"type": "integer"},
                                },
                                "required": ["agent", "task"],
                            },
                        },
                    },
                },
                level=Level.SAFE,
                source="builtin",
                handler=workflow,
                guard_tainted=True,
            ),
        ]
