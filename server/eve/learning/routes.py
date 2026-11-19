# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""``/api/learning`` endpoints (EVE-045): learned memories, runs, evidence, proposals.

Owner session required everywhere; every change also needs the CSRF token (enforced by
``current_session`` for unsafe methods) and is written to the audit log by the services.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.learning import harness

router = APIRouter(prefix="/api/learning", tags=["learning"])

ProposalId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class MemoryEdit(BaseModel):
    """Owner correction of a learned memory."""

    body: str = Field(min_length=1, max_length=4000)
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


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


@router.get("/memories")
def memories(state: StateDep, _: SessionDep, include_removed: bool = False) -> list[dict[str, Any]]:
    """Memories Eve extracted, newest first."""
    return [asdict(m) for m in state.learning.memories(include_removed=include_removed)]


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
