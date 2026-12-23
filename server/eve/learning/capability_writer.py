# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Turns learned skills, assistants, workflows and tasks into proposals and cards (5G, H5).

The learning service only sees :class:`CapabilityWriter`; this module knows where each kind
lives in the Brain and how the sandbox takes a proposal. Nothing here writes a skill, an
assistant or a workflow: every one becomes a proposal (tested at once, then "Chờ duyệt"), and a
task a card assigned to the owner in "Chưa làm".
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from eve.core.errors import EveError
from eve.learning import capabilities as caps
from eve.learning import memory_index
from eve.learning.sandbox import LEARNING_ACTOR

if TYPE_CHECKING:
    from eve.agents.store import AgentStore
    from eve.approvals.service import ApprovalService, ApprovalView
    from eve.jobs.kanban import KanbanService
    from eve.learning.sandbox import ImprovementService
    from eve.skills.store import SkillStore
    from eve.workflows.store import WorkflowStore

logger = logging.getLogger("eve.learning")
TASK_LABEL = "tự học"
#: Learned tasks wait in the shared "Phê duyệt" queue under this source.
APPROVAL_SOURCE = "learning"


class CapabilityWriter:
    def __init__(
        self,
        *,
        skills: SkillStore,
        agents: AgentStore,
        workflows: WorkflowStore,
        proposals: ImprovementService,
        kanban: KanbanService | None,
    ) -> None:
        self.skills = skills
        self.agents = agents
        self.workflows = workflows
        self.proposals = proposals
        self.kanban = kanban
        #: The shared "Phê duyệt" queue and "hand this card to Eve now" (set by the app).
        self.approvals: ApprovalService | None = None
        self.delegate: Callable[[str, str], object] | None = None
        #: An assistant with an owner-applied procedure (5H, M5) gets what it learned as a
        #: draft procedure the owner reviews, not as a change to its file: ``(slug, text)``
        #: -> the draft, or None when the assistant has none in use.
        self.procedure_draft: Callable[[str, str], object] | None = None

    def _drafted(self, slug: str, rules: tuple[str, ...]) -> bool:
        hook = self.procedure_draft
        if hook is None:
            return False
        try:
            return hook(slug, "\n".join(f"- {r}" for r in rules)) is not None
        except Exception:
            return False

    # ------------------------------------------------------------------ what exists
    def existing(self) -> caps.Existing:
        brain = self.skills.brain
        skills: dict[str, dict[str, Any]] = {}
        for skill in self.skills.all():
            locked = False
            if skill.source == "brain":
                try:
                    locked = caps._locked(dict(brain.read(skill.path).frontmatter))
                except (EveError, OSError):
                    locked = False
            skills[skill.slug] = {
                "description": skill.description,
                "system": skill.source == "system",
                "off": not skill.enabled,
                "locked": locked,
                "path": skill.path,
            }
        agents = {
            a.slug: {"role": a.role, "locked": caps._locked(a.frontmatter), "path": a.path}
            for a in self.agents.all()
        }
        workflows = {
            w.slug: {
                "steps_text": " → ".join(s.agent for s in w.steps),
                "locked": False,
                "path": w.path,
                "off": not w.active,
            }
            for w in self.workflows.all()
        }
        for info in workflows.values():
            with contextlib.suppress(EveError, OSError):
                info["locked"] = caps._locked(dict(brain.read(str(info["path"])).frontmatter))
        return caps.Existing(skills, agents, workflows)

    # ------------------------------------------------------------------ proposals
    def _propose(
        self,
        *,
        title: str,
        rationale: str,
        path: str,
        front: dict[str, Any],
        body: str,
    ) -> str | None:
        try:
            view = self.proposals.create(
                title=title,
                rationale=rationale,
                target_path=path,
                action="write",
                body=body,
                frontmatter=front,
                actor=LEARNING_ACTOR,
            )
        except EveError as exc:
            logger.info("learned proposal refused", extra={"path": path, "code": exc.code})
            return None
        try:
            view = self.proposals.test(view.id, actor=LEARNING_ACTOR)
        except EveError:
            logger.warning("learned proposal could not be tested", exc_info=True)
        if self.proposals.on_proposed is not None:
            try:
                self.proposals.on_proposed(view)
            except Exception:
                logger.warning("proposal notice not sent", exc_info=True)
        return view.id

    def propose(self, item: caps.Item, *, conversation_id: str, day: str) -> list[str]:
        """The proposals for one item (an assistant update may need two files)."""
        why = (
            f"Eve rút từ cuộc trò chuyện {conversation_id} ({day}). "
            + (f"Lý do sửa: {item.reason}. " if item.op == "update" else "")
            + "Chỉ dùng sau khi chủ chạy thử và duyệt."
        )
        title = (
            ("Sửa " if item.op == "update" else "Thêm ")
            + {
                "skill": "kỹ năng",
                "agent": "Trợ lý",
                "workflow": "quy trình",
            }[item.kind]
            + f": {item.name}"
        )
        out: list[str | None] = []
        brain = self.skills.brain
        if item.kind == "skill":
            path = f"skills/{item.slug}/SKILL.md"
            if item.op == "update":
                note = brain.read(path)
                front = dict(note.frontmatter)
                front.update(updated=day, learned_updated=day)
                if item.description:
                    front["description"] = item.description
                body = caps.history(item.body, item.reason, day, old_body=note.body)
            else:
                front = {
                    "name": item.name,
                    "description": item.description,
                    "group": item.group,
                    "origin": memory_index.ORIGIN_LEARNED,
                    "created": day,
                    "updated": day,
                }
                body = item.body
            out.append(self._propose(title=title, rationale=why, path=path, front=front, body=body))
        elif item.kind == "agent":
            path = f"agents/{item.slug}.md"
            if item.op == "update":
                from eve.agents.store import OWNER_RULES_HEADER, merge_bullets

                if item.add_rules and self._drafted(item.slug, item.add_rules):
                    pass
                elif item.add_rules:
                    note = brain.read(path)
                    body = merge_bullets(note.body, caps.ADDITIONS_HEADER, list(item.add_rules))
                    body = caps.history(body, item.reason, day, old_body=note.body)
                    front = dict(note.frontmatter)
                    out.append(
                        self._propose(title=title, rationale=why, path=path, front=front, body=body)
                    )
                if item.owner_rules:
                    mem = self.agents.memory_path(item.slug)
                    mem_front: dict[str, Any] = {}
                    mem_body = ""
                    if brain.exists(mem):
                        mem_note = brain.read(mem)
                        mem_front, mem_body = dict(mem_note.frontmatter), mem_note.body
                    mem_body = merge_bullets(mem_body, OWNER_RULES_HEADER, list(item.owner_rules))
                    out.append(
                        self._propose(
                            title=f"Luật chủ dặn cho Trợ lý: {item.name}",
                            rationale=why,
                            path=mem,
                            front=dict(mem_front),
                            body=mem_body,
                        )
                    )
            else:
                front = {
                    "name": item.name,
                    "role": item.role,
                    "tags": [item.group] if item.group else [],
                    "skills": list(item.skills),
                    "origin": memory_index.ORIGIN_LEARNED,
                }
                out.append(
                    self._propose(
                        title=title, rationale=why, path=path, front=front, body=item.body
                    )
                )
        else:
            path = f"workflows/{item.slug}.md"
            steps = [{"agent": a, "task": t} for a, t in item.steps]
            if item.op == "update":
                note = brain.read(path)
                front = dict(note.frontmatter)
                front["steps"] = steps
                # an update never switches a workflow on or off
                front["status"] = "active" if str(front.get("status") or "") == "active" else "off"
                body = caps.history(note.body, item.reason, day, old_body=note.body)
            else:
                front = {
                    "name": item.name,
                    "description": item.description,
                    "group": item.group or "Chung",
                    "status": "off",  # a learned workflow starts switched off (H20 (h))
                    "steps": steps,
                    "origin": memory_index.ORIGIN_LEARNED,
                }
                body = ""
            out.append(self._propose(title=title, rationale=why, path=path, front=front, body=body))
        return [p for p in out if p]

    # ------------------------------------------------------------------ tasks
    def task(
        self, task: caps.Task, *, conversation_id: str, project_id: str | None = None
    ) -> str | None:
        """A card in "Chưa làm" and an item in the shared "Phê duyệt" queue (table 5G, G2):
        approving it hands the card to Eve, who works on it at once; rejecting it removes the
        card. Nothing runs before the owner approves. The card stays in the project of the
        chat it came from, so the work on it sees that project only (H5)."""
        if self.kanban is None:
            return None
        from eve.jobs.kanban import Priority

        priority = {1: Priority.HIGH, 2: Priority.NORMAL, 3: Priority.LOW}[task.priority]
        card = self.kanban.create(
            task.title,
            description=(
                f"{task.intent}\n\n(Eve đề xuất từ cuộc trò chuyện {conversation_id}; "
                "Eve làm khi chủ duyệt ở Phê duyệt.)"
            ),
            priority=priority,
            labels=[TASK_LABEL],
            source="learning",
            project_id=project_id,
        )
        if self.approvals is not None:
            try:
                self.approvals.request(
                    APPROVAL_SOURCE,
                    "plan",
                    f"Việc Eve học được: {task.title}",
                    summary=task.intent,
                    ref=f"card:{card.id}",
                    context={"card": card.id, "conversation": conversation_id},
                    untrusted=True,
                )
            except EveError:
                logger.warning("learned task not queued for approval", exc_info=True)
        return card.id

    def on_task_decided(self, view: ApprovalView) -> None:
        """The owner decided a learned task: approved = Eve works on the card now; rejected =
        the card goes. Expired or revoked: the card stays for the owner."""
        if view.source != APPROVAL_SOURCE or not view.ref.startswith("card:"):
            return
        card_id = view.ref.removeprefix("card:")
        if self.kanban is None:
            return
        try:
            card = self.kanban.get(card_id)
        except EveError:
            return  # the owner removed the card meanwhile
        if view.status == "approved" and self.delegate is not None:
            self.delegate(card.id, view.decided_by or "owner")
        elif view.status == "rejected":
            self.kanban.delete(card.id, card.version)
