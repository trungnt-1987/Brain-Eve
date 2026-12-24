# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/learning`` endpoints (EVE-045): learned memories, runs, evidence, proposals.

Owner session required everywhere; every change also needs the CSRF token (enforced by
``current_session`` for unsafe methods) and is written to the audit log by the services.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from eve.agents.lessons import PROJECT_SCOPE
from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.service import JobView
from eve.learning import eveone, harness
from eve.learning.service import (
    CONFIDENCE_RANGE,
    IDLE_RANGE,
    PER_RUN_RANGE,
    PreviewGoneError,
)

router = APIRouter(prefix="/api/learning", tags=["learning"])

ProposalId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
#: ``secrets.token_urlsafe(16)``: a "Học thêm" list waiting for the owner's ticks (C1).
PreviewId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{22}$")]


class MemoryEdit(BaseModel):
    """Owner correction of a learned memory."""

    body: str = Field(min_length=1, max_length=4000)
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class SettingsIn(BaseModel):
    """A change in the Hoạt động tab (H6): only the fields it names; a number sent as
    ``null`` goes back to the server default."""

    model_config = ConfigDict(extra="forbid", strict=True)

    paused: bool | None = None
    idle_minutes: int | None = Field(default=None, ge=IDLE_RANGE[0], le=IDLE_RANGE[1])
    min_confidence: float | None = Field(
        default=None, ge=CONFIDENCE_RANGE[0], le=CONFIDENCE_RANGE[1]
    )
    max_per_run: int | None = Field(default=None, ge=PER_RUN_RANGE[0], le=PER_RUN_RANGE[1])
    #: How the loop writes (v0.0.3 Đợt 5, H20 (a)); ``null`` = the default (``auto``).
    mode: Literal["auto", "suggest", "dry_run"] | None = None
    #: Switches per kind learned (H20 (b)); only the kinds named change.
    kinds: dict[Literal["memory", "wiki", "skill", "agent", "workflow", "task"], bool] | None = None
    #: The owner's advice on what to learn (5G, H9): at most 12 lines; "" clears it.
    guidance: str | None = Field(default=None, max_length=4000)
    #: The periodic Curator (5G, H13), off by default.
    curator_on: bool | None = None
    auto_fix: bool | None = None
    #: Pages the owner asks Eve to learn from the web skip the review (v0.1.2).
    wiki_direct: bool | None = None


class KeepIn(BaseModel):
    """The ticked suggestions of one "Học thêm" list, by their number on it (C1). An empty
    list keeps nothing."""

    model_config = ConfigDict(extra="forbid", strict=True)

    chosen: list[Annotated[int, Field(ge=0, lt=PER_RUN_RANGE[1])]] = Field(
        max_length=PER_RUN_RANGE[1]
    )


class ProposalIn(BaseModel):
    """A change to a memory, skill, agent or workflow note."""

    title: str = Field(min_length=1, max_length=200)
    rationale: str = Field(default="", max_length=4000)
    target_path: str = Field(min_length=4, max_length=400)
    action: Literal["write", "delete"] = "write"
    body: str | None = Field(default=None, max_length=60_000)
    frontmatter: dict[str, Any] = Field(default_factory=dict)


@router.get("/status")
def status(state: StateDep, _: SessionDep) -> dict[str, Any]:
    """Switches, counters and the harness2 state."""
    info = state.learning.status()
    h2 = harness.status()
    info["harness2"] = {
        "vendored": h2.vendored,
        "license_present": h2.license_present,
        "note": h2.note,
    }
    return info


@router.get("/settings")
def settings(state: StateDep, _: SessionDep) -> dict[str, Any]:
    """The pause switch and the three numbers this Brain uses, with the server defaults."""
    return asdict(state.learning.prefs())


@router.patch("/settings")
def update_settings(body: SettingsIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Pause or resume learning, or change a number (audited as ``learning.settings``)."""
    change = {name: getattr(body, name) for name in body.model_fields_set}
    for switch in ("paused", "kinds", "curator_on", "auto_fix", "wiki_direct", "guidance"):
        if change.get(switch) is None:
            change.pop(switch, None)  # switches have no default to go back to
    return asdict(state.learning.update_prefs(change, actor=info.username))


@router.get("/curator")
def curator(state: StateDep, _: SessionDep) -> dict[str, Any]:
    """The Curator (5G, H13): on or off, when it last ran on schedule, its newest runs."""
    prefs = state.learning.prefs()
    return {
        "on": prefs.curator_on,
        "last": prefs.curator_at.isoformat() if prefs.curator_at else None,
        "runs": state.learning.curator.recent(),
    }


@router.post("/curator/run")
async def curator_run(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Chạy ngay": one Curator run now, even when it is off (audited)."""
    report = await state.learning.curator.run(reason="manual", actor=info.username)
    if report.status == "busy":
        raise ConflictError("the Curator is running already")
    return asdict(report)


@router.get("/lessons")
def lessons(
    state: StateDep,
    _: SessionDep,
    agent: Annotated[str | None, Query(max_length=80)] = None,
    where: Annotated[str | None, Query(pattern="^(all|dm|project|team|customers)$")] = None,
) -> list[dict[str, Any]]:
    """The "Bài học" table (K5): every assistant's lessons in use, in DMs, projects, teams and
    with customers, with the assistant's, the project's and the team's names. Revoke goes
    through the assistant's own lesson routes."""
    names = {a.slug: a.name for a in state.agents.all()}
    teams: dict[str, str] = {}
    projects = state.projects.names()
    out = []
    for view in state.lessons.overview(agent=agent, where=where):
        team = ""
        if view.scope.startswith("team:"):
            tid = view.scope[len("team:") :]
            if tid not in teams:
                try:
                    teams[tid] = state.teams.get(tid).name
                except EveError:
                    teams[tid] = ""
            team = teams[tid]
        out.append(
            {
                "id": view.id,
                "agent": view.agent,
                "agent_name": names.get(view.agent, view.agent),
                "scope": view.scope,
                "where": view.where,
                "team_name": team,
                "project_name": projects.get(view.scope.removeprefix(PROJECT_SCOPE), "")
                if view.where == "project"
                else "",
                "kind": view.kind,
                "text": view.text,
                "source": view.source,
                "created_at": view.created_at.isoformat(),
            }
        )
    return out


@router.get("/memories")
def memories(
    state: StateDep,
    info: SessionDep,
    include_removed: bool = False,
    conversation_id: Annotated[str | None, Query(max_length=32)] = None,
) -> list[dict[str, Any]]:
    """Memories Eve extracted, newest first; ``conversation_id`` keeps one chat's (H7)."""
    if conversation_id is not None:
        state.chat.get(info.user_id, conversation_id)  # 404 unless it is the caller's
    return [
        asdict(m)
        for m in state.learning.memories(
            include_removed=include_removed, conversation_id=conversation_id
        )
    ]


@router.get("/memories/{memory_id}")
def memory(memory_id: int, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """One learned memory with its current text."""
    return asdict(state.learning.memory(memory_id))


@router.put("/memories/{memory_id}")
def edit_memory(
    memory_id: int, body: MemoryEdit, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Correct the text (409 if it changed elsewhere since it was read)."""
    view = state.learning.edit(memory_id, body.body, body.base_hash, actor=info.username)
    return asdict(view)


@router.delete("/memories/{memory_id}", status_code=204)
def delete_memory(memory_id: int, state: StateDep, info: SessionDep) -> None:
    """Delete the note; git history keeps it."""
    state.learning.delete(memory_id, actor=info.username)


@router.post("/memories/{memory_id}/undo")
def undo_memory(memory_id: int, state: StateDep, info: SessionDep) -> dict[str, str]:
    """Revert the commit that created the memory."""
    return {"commit": state.learning.undo(memory_id, actor=info.username)}


@router.get("/migration")
def migration(state: StateDep, _: SessionDep) -> dict[str, Any] | None:
    """The move of Eve's memories to the new kinds (v0.0.3 Đợt 5, N4), if it happened."""
    return state.learning.migration()


@router.post("/migration/undo", status_code=204)
def undo_migration(state: StateDep, info: SessionDep) -> None:
    """Put Eve's memories back as they were before the move (one commit, N4)."""
    state.learning.undo_migration(actor=info.username)


@router.post("/stop")
def stop(state: StateDep, info: SessionDep) -> dict[str, bool]:
    """ "Dừng" (v0.0.3 Đợt 5, H20 (j)): stop the batch running now."""
    return {"stopped": state.learning.stop(actor=info.username)}


@router.post("/runs/last/undo")
def undo_last_run(state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Hoàn tác lần học gần nhất" (H20 (j)): take back what the newest run wrote."""
    return state.learning.undo_last_run(actor=info.username)


@router.get("/metrics")
def metrics(state: StateDep, _: SessionDep) -> dict[str, int]:
    """The figures line of the Hoạt động tab (H20 (j))."""
    return state.learning.metrics()


@router.get("/commits")
def commits(
    state: StateDep, _: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> list[dict[str, Any]]:
    """Learning commits, newest first (H20 (j))."""
    return state.learning.commits(limit)


@router.get("/log")
def log(
    state: StateDep, _: SessionDep, days: Annotated[int, Query(ge=1, le=90)] = 14
) -> list[dict[str, Any]]:
    """The learning diary by day, with what was refused ("Bị chặn") (H20 (j))."""
    return state.learning.log(days)


@router.get("/runs")
def runs(
    state: StateDep, _: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[dict[str, Any]]:
    """Recent extraction runs."""
    return [asdict(r) for r in state.learning.runs(limit)]


@router.post("/extract/{conversation_id}")
async def extract_now(conversation_id: str, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Learn from one of the owner's conversations now, without waiting for it to go idle."""
    state.chat.get(info.user_id, conversation_id)  # 404 unless it is the caller's
    result = await state.learning.extract(conversation_id, actor=info.username)
    return asdict(result)


@router.post("/extract/{conversation_id}/preview")
async def preview_now(conversation_id: str, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Học thêm" with ticks (PR8b table, C1): Eve's suggestions from one of the owner's
    chats, with nothing written until the owner chooses."""
    state.chat.get(info.user_id, conversation_id)  # 404 unless it is the caller's
    return asdict(await state.learning.preview(conversation_id, actor=info.username))


@router.post("/previews/{preview_id}")
async def keep_preview(
    preview_id: PreviewId, body: KeepIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Write what the owner ticked; what was not ticked is not learned."""
    conversation_id = state.learning.preview_conversation(preview_id)
    if conversation_id is None:
        raise PreviewGoneError("this list has expired; press Học thêm again")
    state.chat.get(info.user_id, conversation_id)  # still the caller's chat
    result = await state.learning.keep(preview_id, body.chosen, actor=info.username)
    return asdict(result)


@router.delete("/previews/{preview_id}", status_code=204)
def cancel_preview(preview_id: PreviewId, state: StateDep, info: SessionDep) -> None:
    """The owner closed the list: nothing is written, the chat is left as it was. Closing
    a list that is gone, or not the caller's, does nothing (security review F14)."""
    conversation_id = state.learning.preview_conversation(preview_id)
    if conversation_id is None:
        return
    try:
        state.chat.get(info.user_id, conversation_id)
    except NotFoundError:
        return
    state.learning.cancel_preview(preview_id, actor=info.username)


@router.get("/evidence")
def evidence(
    state: StateDep,
    _: SessionDep,
    subject: Annotated[str | None, Query(max_length=400)] = None,
    kind: Annotated[str | None, Query(max_length=48)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, Any]]:
    """Evidence rows, newest first."""
    return [
        asdict(e) for e in state.learning.evidence.list(subject=subject, kind=kind, limit=limit)
    ]


@router.get("/proposals")
def proposals(
    state: StateDep,
    _: SessionDep,
    status: Annotated[str | None, Query(max_length=16)] = None,
) -> list[dict[str, Any]]:
    """Improvement proposals, newest first."""
    return [asdict(p) for p in state.improvements.list(status=status)]


@router.post("/proposals", status_code=201)
def create_proposal(body: ProposalIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Record a draft; test it before approving."""
    view = state.improvements.create(
        title=body.title,
        rationale=body.rationale,
        target_path=body.target_path,
        action=body.action,
        body=body.body,
        frontmatter=body.frontmatter,
        actor=info.username,
    )
    return asdict(view)


@router.get("/proposals/{proposal_id}")
def proposal(proposal_id: ProposalId, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """One proposal with its diff and last report."""
    return asdict(state.improvements.get(proposal_id))


@router.post("/proposals/{proposal_id}/{action}")
def decide(
    proposal_id: ProposalId,
    action: Literal["test", "approve", "reject", "rollback"],
    state: StateDep,
    info: SessionDep,
) -> dict[str, Any]:
    """Run the sandbox, or approve, reject or roll back."""
    service = state.improvements
    handler = {
        "test": service.test,
        "approve": service.approve,
        "reject": service.reject,
        "rollback": service.rollback,
    }[action]
    return asdict(handler(proposal_id, actor=info.username))


# ---------------------------------------------------------------- "Cải tiến" a skill (H7)
SkillSlug = Annotated[str, Path(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]
RunId = Annotated[str, Path(pattern=r"^ilr_[0-9a-f]{24}$")]


class ExamplesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[Any] = Field(max_length=40)


class SkillRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    k: int = Field(default=1, ge=1, le=3)


@router.get("/skill-runs/{slug}")
def skill_run_status(slug: SkillSlug, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """The skill's examples (how many tuning and sealed cases) and its last runs."""
    return state.skill_runs.status(slug)


@router.put("/skill-runs/{slug}/examples")
def save_examples(
    slug: SkillSlug, body: ExamplesIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    commit = state.skill_runs.save_examples(slug, body.items, actor=info.username)
    state.audit.record("learning.skill_examples", "success", actor=info.username, target=slug)
    return {"commit": commit}


@router.post("/skill-runs/{slug}", status_code=202)
async def start_skill_run(
    slug: SkillSlug, body: SkillRunIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Start "Cải tiến": text only, nothing changes until "Áp dụng" (audited)."""
    run = state.skill_runs.start(slug, actor=info.username, k=body.k)
    state.audit.record("learning.skill_run", "success", actor=info.username, target=slug)
    return run


@router.post("/skill-runs/run/{run_id}/{action}")
def skill_run_action(
    run_id: RunId,
    action: Literal["cancel", "apply", "undo"],
    state: StateDep,
    info: SessionDep,
) -> dict[str, Any]:
    runs = state.skill_runs
    if action == "cancel":
        out = runs.cancel(run_id)
    elif action == "apply":
        out = runs.apply(run_id, actor=info.username)
    else:
        out = runs.undo(run_id, actor=info.username)
    state.audit.record(
        f"learning.skill_run_{action}", "success", actor=info.username, target=run_id
    )
    return out


@router.get("/auto")
def auto_status(state: StateDep, _: SessionDep) -> dict[str, Any]:
    """Learning from mistakes (H8): on/off, what waits to be judged, open mistakes per
    target, today's counts against the caps and the last runs."""
    auto = state.learning.auto
    if auto is None:
        raise NotFoundError("learning from mistakes is not available")
    return auto.stats()


class EveOneIn(BaseModel):
    """The "Cập nhật dự án EveOne" switch."""

    model_config = ConfigDict(extra="forbid", strict=True)

    on: bool


def _eveone(job: JobView | None) -> dict[str, Any]:
    return {
        "on": bool(job and job.enabled),
        "job_id": job.id if job else None,
        "next_run_at": job.next_run_at if job else None,
        "last_run_at": job.last_run_at if job else None,
        "last_status": job.last_status if job else None,
        "last_error": job.last_error if job else None,
    }


@router.get("/eveone")
def eveone_status(state: StateDep, _: SessionDep) -> dict[str, Any]:
    """The daily copy of eveone.vn: on or off and how its last run went."""
    return _eveone(eveone.job_of(state.jobs.jobs))


@router.put("/eveone")
def eveone_switch(body: EveOneIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Turn the daily copy on or off (audited as a job change). Turning it on writes the
    starting page when there is none."""
    job = eveone.set_on(
        state.jobs.jobs, body.on, zone_name=state.jobs.tasks.zone_name, actor=info.username
    )
    if body.on:
        state.eveone.seed()
    return _eveone(job)
