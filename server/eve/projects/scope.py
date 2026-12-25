# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Which project folders a tool call may see (v0.1.29, H5).

Projects exist so that an assistant working on one project never uses the data of another one.
The rule the owner chose (23/12):

* a chat inside a project (Eve's or an assistant's) sees the common notes and the folder of its
  own project, nothing of the other projects;
* a chat outside every project may read all projects, except those in the trash: their notes come
  back with the project (v0.1.31, QA2-09);
* background work follows the place it was given from: a job its project, a Team the chat that
  handed it the work; loops and workflow runs belong to the whole Brain;
* a customer chatbot sees no project at all.

A caller Eve cannot place sees no project either, but keeps the common notes. The check runs on
the server for every call; the Model never picks the project. A hidden note answers exactly like
a note that does not exist.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from eve.brain.logs import is_log
from eve.chat.models import Conversation
from eve.core.db import Database
from eve.jobs.models import KanbanCard, ScheduledJob
from eve.mcp.types import ToolContext
from eve.projects.models import Project

PROJECTS_DIR = "projects"
#: Work of the whole Brain: loops, their check, workflow runs outside a chat.
WHOLE_BRAIN = ("loop:", "loop-check:", "run:")
#: Work that keeps its project by itself: a goal, a check-back.
PROJECT_REF = "project:"


@dataclass(frozen=True)
class ProjectView:
    """What one call may see. ``folder`` is its own project's folder under ``projects/``."""

    folder: str | None = None
    everything: bool = False
    #: The project itself, for rows that carry a project id (goals, check-backs, Team jobs).
    project_id: str | None = None
    #: Folders of the projects in the trash (casefolded): not even a chat that reads every
    #: project reads them.
    trashed: frozenset[str] = frozenset()

    def shares(self, project_id: str | None) -> bool:
        """Whether a row made for ``project_id`` (None: outside every project) is this call's
        business. Work of the whole Brain may rest on any project, so a chat inside a project
        does not see it either."""
        if self.everything:
            return True
        return self.project_id is not None and self.project_id == project_id

    def hides(self, path: str) -> bool:
        """Whether the vault-relative ``path`` (a note, a file or a folder) must stay unseen."""
        if self.everything and not self.trashed:
            return False
        parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
        # Compared without case: a disk that ignores case would open "Projects/x" too.
        low = [p.casefold() for p in parts]
        in_project = len(parts) > 1 and low[0] == PROJECTS_DIR
        if self.everything:
            return in_project and low[1] in self.trashed
        if is_log(path):
            return True
        if not in_project:
            return False
        return self.folder is None or parts[1] != self.folder


#: Every project, whatever the trash holds: for the owner's own screens. What a chat outside
#: projects and work of the whole Brain may see is :meth:`ProjectScope.every_project`.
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
        if actor.startswith("chatbot:"):
            return NO_PROJECT
        if actor.startswith("team:") and not ctx.scope_ref:
            return self.every_project()  # work the owner gave on the Team's own page
        return self.of(ref)

    def of(self, ref: str) -> ProjectView:
        """The view of a chat id, a job's ``job:<id>:<run>`` or :func:`project_ref`."""
        if ref.startswith("chatbot"):
            return NO_PROJECT
        if ref.startswith(WHOLE_BRAIN):
            return self.every_project()
        with self._db.session() as session:
            found, project = self._project_of(session, ref)
            if not found:
                return NO_PROJECT
            if project is None:
                return self._every_project(session)
            folder = session.scalar(select(Project.folder).where(Project.id == project))
        return ProjectView(folder=folder, project_id=project) if folder else NO_PROJECT

    def of_project(self, project_id: str | None) -> ProjectView:
        """The view of work that keeps its project: a goal, a check-back."""
        return self.every_project() if project_id is None else self.of(project_ref(project_id))

    def of_work(self, origin: Mapping[str, Any] | None) -> ProjectView:
        """The view of a Team job, by the ``origin`` the job keeps."""
        ref = work_ref(origin)
        return self.every_project() if ref is None else self.of(ref)

    def every_project(self) -> ProjectView:
        """The view of a chat outside projects: every project that is not in the trash."""
        with self._db.session() as session:
            return self._every_project(session)

    @staticmethod
    def _every_project(session: Any) -> ProjectView:
        gone = session.scalars(select(Project.folder).where(Project.deleted_at.is_not(None)))
        return ProjectView(everything=True, trashed=frozenset(f.casefold() for f in gone))

    @staticmethod
    def _project_of(session: Any, ref: str) -> tuple[bool, str | None]:
        """``(known, project id)`` of a chat id, a job's ``job:<id>:<run>`` or a project."""
        if ref.startswith(PROJECT_REF):
            return True, ref[len(PROJECT_REF) :]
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


def project_ref(project_id: str) -> str:
    """The ``scope_ref`` of work that belongs to one project, whatever chat it runs in."""
    return f"{PROJECT_REF}{project_id}"


def work_ref(origin: Mapping[str, Any] | None) -> str | None:
    """What a Team job may see, for :meth:`ProjectScope.of`; None for work that may rest on
    every project. A job keeps the project it was given in, wherever its chat goes later; one
    given before v0.1.29 follows the chat it reports to."""
    if origin is not None and "project" in origin:
        return project_ref(str(origin["project"])) if origin["project"] else None
    return given_from(origin)


def given_from(origin: Mapping[str, Any] | None) -> str | None:
    """The chat or job a Team job was given from; None: on the Team's own page. A job given
    before v0.1.29 by something that is no chat (a schedule, a loop, a workflow) does not say
    where it came from: like the goals and check-backs of that time it stays as it was."""
    if origin is None:
        return None
    if "scope" in origin:
        return str(origin["scope"]) or None
    return str(origin.get("report_to") or "").removeprefix("conv:") or None


def origin_of(view: ProjectView, ctx: ToolContext) -> dict[str, Any]:
    """The part of a Team job's ``origin`` that says where it was given from. A caller Eve
    cannot place leaves its project out, and is asked for again each time."""
    # An empty scope means "given on the Team's own page": a caller with no place is not that.
    out: dict[str, Any] = {"scope": scope_ref(ctx) or ("" if view.everything else "unknown")}
    if view.everything or view.project_id:
        out["project"] = view.project_id or ""
    return out


def scope_ref(ctx: ToolContext) -> str:
    """What work handed on from this call keeps, so that it sees no more than its giver."""
    if ctx.scope_ref:
        return ctx.scope_ref
    return "" if (ctx.actor or "").startswith("team:") else (ctx.conversation_id or "")
