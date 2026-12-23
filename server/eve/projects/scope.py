# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Which project folders a tool call may see (v0.1.29, H5).

Projects exist so that an assistant working on one project never uses the data of another one.
The rule the owner chose (23/12):

* a chat inside a project (Eve's or an assistant's) sees the common notes and the folder of its
  own project, nothing of the other projects;
* a chat outside every project may read all projects;
* background work follows the place it was given from: a job its project, a Team the chat that
  handed it the work; loops and workflow runs belong to the whole Brain;
* a customer chatbot sees no project at all.

A caller Eve cannot place sees no project either, but keeps the common notes. The check runs on
the server for every call; the Model never picks the project. A hidden note answers exactly like
a note that does not exist.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from eve.chat.models import Conversation
from eve.core.db import Database
from eve.jobs.models import KanbanCard, ScheduledJob
from eve.mcp.types import ToolContext
from eve.projects.models import Project

PROJECTS_DIR = "projects"
#: The daily log holds every chat of the Brain, those of all projects included.
CHAT_LOG = ("memory", "conversations")
#: Work of the whole Brain: loops, their check, workflow runs outside a chat.
WHOLE_BRAIN = ("loop:", "loop-check:", "run:")


@dataclass(frozen=True)
class ProjectView:
    """What one call may see. ``folder`` is its own project's folder under ``projects/``."""

    folder: str | None = None
    everything: bool = False

    def hides(self, path: str) -> bool:
        """Whether the vault-relative ``path`` (a note, a file or a folder) must stay unseen."""
        if self.everything:
            return False
        parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
        # Compared without case: a disk that ignores case would open "Projects/x" too.
        low = [p.casefold() for p in parts]
        if tuple(low[:2]) == CHAT_LOG:
            return True
        if len(parts) < 2 or low[0] != PROJECTS_DIR:
            return False
        return self.folder is None or parts[1] != self.folder


#: Every project: a chat outside projects, work of the whole Brain.
ALL_PROJECTS = ProjectView(everything=True)
#: No project: a customer chatbot, or a caller that cannot be placed.
NO_PROJECT = ProjectView()

#: How a tool asks what its caller may see.
ScopeOf = Callable[[ToolContext], ProjectView]


def no_project(ctx: ToolContext) -> ProjectView:
    """The answer of a tool nobody wired: common notes only."""
    return NO_PROJECT


class ProjectScope:
    """Finds the project a tool call belongs to, in the database of one Brain."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def view(self, ctx: ToolContext) -> ProjectView:
        actor = ctx.actor or ""
        ref = ctx.scope_ref or ctx.conversation_id or ""
        if actor.startswith("chatbot:") or ref.startswith("chatbot"):
            return NO_PROJECT
        if actor.startswith("team:") and not ctx.scope_ref:
            return ALL_PROJECTS  # work the owner gave on the Team's own page
        if ref.startswith(WHOLE_BRAIN):
            return ALL_PROJECTS
        with self._db.session() as session:
            found, project = self._project_of(session, ref)
            if not found:
                return NO_PROJECT
            if project is None:
                return ALL_PROJECTS
            folder = session.scalar(select(Project.folder).where(Project.id == project))
        return ProjectView(folder=folder) if folder else NO_PROJECT

    @staticmethod
    def _project_of(session: Any, ref: str) -> tuple[bool, str | None]:
        """``(known, project id)`` of a chat id or of a job's ``job:<id>:<run>``."""
        if ref.startswith("job:"):
            job = session.get(ScheduledJob, ref.split(":")[1])
            if job is None:
                return False, None
            card = session.get(KanbanCard, job.card_id) if job.card_id else None
            return True, job.project_id or (card.project_id if card is not None else None)
        row = session.execute(select(Conversation.project_id).where(Conversation.id == ref)).first()
        return (False, None) if row is None else (True, row[0])

    def hides_file(self, ctx: ToolContext, root: Path) -> Callable[[Path], bool]:
        """For tools that take a path of the server: which files under the Brain folder
        ``root`` stay unseen. Paths outside the Brain are not this rule's business."""
        view = self.view(ctx)
        base = root.resolve()

        def hidden(path: Path) -> bool:
            try:
                rel = path.relative_to(base)
            except ValueError:
                return False
            return view.hides(rel.as_posix())

        return hidden


def scope_ref(ctx: ToolContext) -> str:
    """What work handed on from this call keeps, so that it sees no more than its giver."""
    if ctx.scope_ref:
        return ctx.scope_ref
    return "" if (ctx.actor or "").startswith("team:") else (ctx.conversation_id or "")
