# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The job list of one assistant, gathered from where its work lives (v0.1.4).

The "Công việc" tab of the Trợ lý page shows, for one assistant, the jobs of every place that
gives it work: a Team job it has a step in, one of its goals (Mục tiêu, the Auto pulse) and a
run of a Quy trình it takes part in. Nothing is stored here; each source keeps its own rows and
this only reads them. A job is in one of four buckets, the ones ma_nguon-mau's list uses:
``needs_you`` (waits for the owner), ``running``, ``waiting`` (queued or paused) and ``done``.
A job that ended without its result is ``done`` too; its ``outcome`` says how (QA3-17).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select

from eve.agents.models import WorkflowRun
from eve.core.db import Database
from eve.resonance.models import Goal
from eve.teams.models import TeamJob, TeamStep

PER_SOURCE = 30
BUCKETS = ("needs_you", "running", "waiting", "done")

_TEAM = {
    "queued": "waiting",
    "running": "running",
    "blocked": "needs_you",
    "failed": "needs_you",
    "done": "done",
    "cancelled": "done",
}
_GOAL = {
    "open": "running",
    "waiting": "needs_you",
    "blocked": "needs_you",
    "paused": "waiting",
    "succeeded": "done",
    "cancelled": "done",
}
_RUN = {"running": "running", "error": "needs_you", "done": "done", "stopped": "done"}


def _item(
    ident: str,
    source: str,
    bucket: str,
    title: str,
    detail: str,
    when: datetime | None,
    href: str,
    status: str,
) -> dict[str, Any]:
    return {
        "id": ident,
        "source": source,
        "bucket": bucket,
        "outcome": status if status in ("cancelled", "stopped") else "",
        "title": title[:200] or "-",
        "detail": detail[:300],
        "updated_at": when.isoformat() if when else None,
        "href": href,
    }


def agent_jobs(db: Database, slug: str) -> list[dict[str, Any]]:
    """Jobs of the assistant ``slug``, the ones that need the owner first, then the newest."""
    items: list[dict[str, Any]] = []
    with db.session() as session:
        mine = select(TeamStep.job_id).where(TeamStep.agent == slug)
        for job in session.scalars(
            select(TeamJob)
            .where(TeamJob.id.in_(mine))
            .order_by(TeamJob.updated_at.desc())
            .limit(PER_SOURCE)
        ):
            note = job.blocked_note or (f"Đang chờ: {job.blocked}" if job.blocked else "")
            items.append(
                _item(
                    f"team:{job.id}",
                    "team",
                    _TEAM.get(job.status, "waiting"),
                    job.title,
                    note,
                    job.updated_at,
                    f"/teams?team={job.team_id}",
                    job.status,
                )
            )
        for goal in session.scalars(
            select(Goal)
            .where(Goal.agent == slug)
            .order_by(Goal.updated_at.desc())
            .limit(PER_SOURCE)
        ):
            items.append(
                _item(
                    f"goal:{goal.id}",
                    "goal",
                    _GOAL.get(goal.status, "waiting"),
                    goal.title,
                    goal.last_reason,
                    goal.updated_at,
                    "",
                    goal.status,
                )
            )
        runs = session.scalars(
            select(WorkflowRun).order_by(WorkflowRun.started_at.desc()).limit(PER_SOURCE * 4)
        )
        for run in runs:
            steps = run.steps if isinstance(run.steps, list) else []
            if not any(isinstance(s, dict) and s.get("agent") == slug for s in steps):
                continue
            items.append(
                _item(
                    f"run:{run.id}",
                    "workflow",
                    _RUN.get(run.status, "waiting"),
                    f"{run.name} (lần chạy #{run.number})"
                    if run.name
                    else f"Lần chạy #{run.number}",
                    run.error or "",
                    run.finished_at or run.started_at,
                    f"/partners?p=workflow:{run.slug}",
                    run.status,
                )
            )
    order = {b: i for i, b in enumerate(BUCKETS)}
    items.sort(key=lambda x: str(x["updated_at"] or ""), reverse=True)
    items.sort(key=lambda x: order[x["bucket"]])
    return items
