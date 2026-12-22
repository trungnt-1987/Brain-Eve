# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/improvement`` endpoints: "Cải tiến có kiểm chứng" (v0.0.3 Đợt 5, part 5H, M0-M8).

Owner session everywhere; every change also needs the CSRF token (``current_session`` for
unsafe methods), carries an ``event_key`` (a retried click returns the first result) and is
written to the audit log as ``improvement.<action>``. Reads never start a Model call.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError, NotFoundError
from eve.improvement.models import ImprovementExperiment
from eve.state import AppState

#: What this server can do (like ma_nguon-mau's improvement_api.CAPABILITIES; table 5H I1).
CAPABILITIES = {"capture": True, "trial": False, "activation": False, "manual_apply": True}

router = APIRouter(prefix="/api/improvement", tags=["improvement"])

Id = Annotated[str, Path(pattern=r"^i[a-z]{2}_[0-9a-f]{24}$")]
EventKey = Annotated[str, Field(pattern=r"^[A-Za-z0-9._:-]{8,100}$")]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PolicyIn(Strict):
    mode: Literal["off", "suggest"]
    expected_version: int = Field(ge=0)
    event_key: EventKey


class CaptureIn(Strict):
    kind: Literal["skill", "agent"]
    slug: Slug
    expected_generation: int | None = Field(default=None, ge=1)
    event_key: EventKey


class GenIn(Strict):
    expected_generation: int = Field(ge=1)
    event_key: EventKey


class CaseIn(Strict):
    input: str = Field(min_length=1, max_length=8000)
    contract: list[dict[str, Any]] = Field(min_length=1, max_length=12)
    split: Literal["tuning", "qualification", "regression"]
    family: str = Field(min_length=1, max_length=500)
    title: str = Field(default="", max_length=200)
    synthetic: bool = False
    event_key: EventKey


class KeyIn(Strict):
    event_key: EventKey


class ExperimentIn(Strict):
    target_id: str = Field(pattern=r"^imt_[0-9a-f]{24}$")
    title: str = Field(default="", max_length=200)
    failure: str = Field(default="", max_length=4000)
    event_key: EventKey


class RegionIn(GenIn):
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class CandidateIn(Strict):
    text: str = Field(min_length=1, max_length=1_000_000)
    hypothesis: str = Field(default="", max_length=2000)
    event_key: EventKey


class AuthorityIn(Strict):
    grant: bool
    before_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    after_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    event_key: EventKey


class ChooseIn(GenIn):
    choice: str = Field(pattern=r"^(keep_base|imk_[0-9a-f]{24})$")


class ApplySkillIn(Strict):
    candidate_id: str = Field(pattern=r"^imk_[0-9a-f]{24}$")
    agent: Slug
    allocation_pct: int | None = Field(default=None, ge=1, le=99)
    event_key: EventKey


class VerdictIn(Strict):
    verdict: Literal["pass", "fail"]


class GrantIn(Strict):
    target_id: str = Field(pattern=r"^imt_[0-9a-f]{24}$")
    agent: Slug
    allocation_pct: int = Field(ge=1, le=99)
    event_key: EventKey


class RoutingIn(Strict):
    target_id: str = Field(pattern=r"^imt_[0-9a-f]{24}$")
    description: str = Field(min_length=1, max_length=1024)
    cases: list[dict[str, Any]] = Field(min_length=1, max_length=60)
    event_key: EventKey


class ProcedureIn(Strict):
    agent: Slug
    text: str = Field(min_length=1, max_length=2000)
    event_key: EventKey


class ApplyProcedureIn(Strict):
    surfaces: list[Literal["dm", "team", "workflow"]] = Field(min_length=1, max_length=3)
    owner_confirmed: bool
    event_key: EventKey


class BundleIn(Strict):
    agent: Slug
    candidate_id: str = Field(pattern=r"^imk_[0-9a-f]{24}$")
    procedure_id: str = Field(pattern=r"^ipr_[0-9a-f]{24}$")
    owner_confirmed: bool
    event_key: EventKey


class PinIn(Strict):
    team_id: str = Field(min_length=1, max_length=32)
    task_id: str = Field(default="", max_length=40)
    event_key: EventKey


class TeamTrialIn(Strict):
    baseline_pin_id: str = Field(pattern=r"^itp_[0-9a-f]{24}$")
    candidate_pin_id: str = Field(pattern=r"^itp_[0-9a-f]{24}$")
    change: dict[str, str]
    result: Literal["better", "same", "worse", "unknown"]
    note: str = Field(default="", max_length=1000)
    event_key: EventKey


class TransferIn(Strict):
    procedure_id: str = Field(pattern=r"^ipr_[0-9a-f]{24}$")
    target_kind: Literal["agent", "team", "model"]
    target_ref: str = Field(min_length=1, max_length=120)
    event_key: EventKey


class ExportIn(Strict):
    procedure_ids: list[str] = Field(min_length=1, max_length=20)
    event_key: EventKey


class ImportIn(Strict):
    package: dict[str, Any]
    event_key: EventKey


def _audit(state: Any, action: str, actor: str, target: str = "") -> None:
    state.audit.record(f"improvement.{action}", "success", actor=actor, target=target or None)


# ------------------------------------------------------------------ M0 policy, targets
@router.get("/policy")
def policy(state: StateDep, _: SessionDep) -> dict[str, Any]:
    # Like ma_nguon-mau: no trial runner and no automatic activation on this server.
    return {**state.improvement.core.policy(), "capabilities": dict(CAPABILITIES)}


@router.put("/policy")
def set_policy(body: PolicyIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.core.set_policy(
        body.mode,
        expected_version=body.expected_version,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "policy", info.username, body.mode)
    return out


@router.get("/targets")
def targets(
    state: StateDep,
    _: SessionDep,
    kind: Annotated[str | None, Query(pattern="^(skill|agent)$")] = None,
) -> list[dict[str, Any]]:
    return state.improvement.targets.listing(kind)


@router.post("/targets/capture")
def capture(body: CaptureIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.targets.capture(
        body.kind,
        body.slug,
        event_key=body.event_key,
        actor=info.username,
        expected_generation=body.expected_generation,
    )
    _audit(state, "capture", info.username, f"{body.kind}:{body.slug}")
    return out


@router.get("/targets/{target_id}/revisions")
def revisions(target_id: Id, state: StateDep, _: SessionDep) -> list[dict[str, Any]]:
    return state.improvement.targets.revisions(target_id)


@router.post("/targets/{target_id}/retire")
def retire(target_id: Id, body: GenIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.targets.retire(
        target_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "retire", info.username, target_id)
    return out


# ------------------------------------------------------------------------- M1 cases
@router.get("/targets/{target_id}/cases")
def cases(target_id: Id, state: StateDep, _: SessionDep) -> list[dict[str, Any]]:
    return state.improvement.cases.listing(target_id)


@router.post("/targets/{target_id}/cases")
def add_case(target_id: Id, body: CaseIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.cases.add(
        target_id,
        input_text=body.input,
        contract=body.contract,
        split=body.split,
        family=body.family,
        title=body.title,
        synthetic=body.synthetic,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "case", info.username, target_id)
    return out


@router.post("/cases/{case_id}/retire")
def retire_case(case_id: Id, body: KeyIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.cases.retire(case_id, event_key=body.event_key, actor=info.username)
    _audit(state, "case_retire", info.username, case_id)
    return out


# ------------------------------------------------------------------- M2 experiments
@router.get("/experiments")
def experiments(
    state: StateDep,
    _: SessionDep,
    target_id: Annotated[str | None, Query(pattern=r"^imt_[0-9a-f]{24}$")] = None,
) -> list[dict[str, Any]]:
    return state.improvement.experiments.listing(target_id)


@router.post("/experiments")
def create_experiment(body: ExperimentIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.experiments.create(
        body.target_id,
        title=body.title,
        failure=body.failure,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "experiment", info.username, out["experiment_id"])
    return out


@router.get("/experiments/{experiment_id}")
def experiment(experiment_id: Id, state: StateDep, _: SessionDep) -> dict[str, Any]:
    view = state.improvement.experiments.get(experiment_id)
    view["base_text"] = state.improvement.experiments.base_text(experiment_id)
    for cand in view["candidates"]:
        cand["text"] = state.improvement.experiments.candidate_text(cand["candidate_id"])
    return view


@router.get("/experiments/{experiment_id}/trials")
def trials(experiment_id: Id, state: StateDep, _: SessionDep) -> list[dict[str, Any]]:
    return state.improvement.experiments.trials(experiment_id)


@router.post("/experiments/{experiment_id}/region")
def region(experiment_id: Id, body: RegionIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.experiments.set_region(
        experiment_id,
        body.start,
        body.end,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "region", info.username, experiment_id)
    return out


@router.post("/experiments/{experiment_id}/candidates")
def stage(
    experiment_id: Id, body: CandidateIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    out = state.improvement.experiments.stage(
        experiment_id,
        body.text,
        hypothesis=body.hypothesis,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "candidate", info.username, experiment_id)
    return out


@router.post("/experiments/{experiment_id}/write")
async def write(experiment_id: Id, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """ "Eve viết giúp": up to the free candidate slots (Model calls on the owner's click)."""
    with state.improvement.core.read() as session:
        state.improvement.core.require_on(session)
    out = await state.improvement.experiments.write(experiment_id, actor=info.username)
    _audit(state, "write", info.username, experiment_id)
    return {"items": out}


@router.post("/experiments/{experiment_id}/choose")
def choose(experiment_id: Id, body: ChooseIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.experiments.choose(
        experiment_id,
        body.choice,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "choose", info.username, experiment_id)
    return out


@router.post("/candidates/{candidate_id}/authority")
def authority(
    candidate_id: Id, body: AuthorityIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    out = state.improvement.experiments.authorize(
        candidate_id,
        grant=body.grant,
        before_hash=body.before_hash,
        after_hash=body.after_hash,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "authority" if body.grant else "authority_revoke", info.username, candidate_id)
    return out


# ------------------------------------------------------- M2E/M3 apply, canary, grants
@router.get("/skill-pointers")
def skill_pointers(
    state: StateDep,
    _: SessionDep,
    target_id: Annotated[str | None, Query(pattern=r"^imt_[0-9a-f]{24}$")] = None,
) -> list[dict[str, Any]]:
    return state.improvement.skills.listing(target_id)


@router.post("/skill-pointers")
def apply_skill(body: ApplySkillIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.skills.apply(
        body.candidate_id,
        body.agent,
        allocation_pct=body.allocation_pct,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "apply_skill", info.username, out["pointer_id"])
    return out


@router.post("/skill-pointers/{pointer_id}/revert")
def revert_skill(pointer_id: Id, body: GenIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.skills.revert(
        pointer_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "revert_skill", info.username, pointer_id)
    return out


@router.get("/skill-pointers/{pointer_id}/canary")
def canary(pointer_id: Id, state: StateDep, _: SessionDep) -> dict[str, Any]:
    return state.improvement.skills.exposures(pointer_id)


@router.post("/exposures/{exposure_id}/verdict")
def exposure_verdict(
    exposure_id: Annotated[int, Path(ge=1)], body: VerdictIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    out = state.improvement.skills.verdict(exposure_id, body.verdict, actor=info.username)
    _audit(state, "canary_verdict", info.username, str(exposure_id))
    return out


@router.post("/skill-pointers/{pointer_id}/promote")
def promote(pointer_id: Id, body: GenIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.skills.promote(
        pointer_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "promote", info.username, pointer_id)
    return out


@router.get("/reports/{report_id}/pilot")
def pilot(report_id: Id, state: StateDep, _: SessionDep) -> dict[str, Any]:
    return state.improvement.skills.pilot_report(report_id)


@router.get("/grants")
def grants(
    state: StateDep,
    _: SessionDep,
    target_id: Annotated[str | None, Query(pattern=r"^imt_[0-9a-f]{24}$")] = None,
) -> list[dict[str, Any]]:
    return state.improvement.skills.grants(target_id)


@router.post("/grants")
def grant(body: GrantIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.skills.grant(
        body.target_id,
        body.agent,
        body.allocation_pct,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "grant", info.username, body.target_id)
    return out


@router.post("/grants/{grant_id}/revoke")
def revoke_grant(grant_id: Id, body: GenIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.skills.revoke_grant(
        grant_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "grant_revoke", info.username, grant_id)
    return out


# --------------------------------------------------------------------- M4 routing
@router.get("/routing")
def routing(
    state: StateDep,
    _: SessionDep,
    target_id: Annotated[str, Query(pattern=r"^imt_[0-9a-f]{24}$")],
) -> dict[str, Any]:
    return {
        "candidates": state.improvement.routing.candidates(target_id),
        "overlays": state.improvement.routing.overlays(target_id),
    }


@router.post("/routing/evaluate")
def routing_evaluate(body: RoutingIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.routing.evaluate(
        body.target_id,
        body.description,
        body.cases,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "routing", info.username, body.target_id)
    return out


@router.post("/routing/{routing_id}/apply")
def routing_apply(routing_id: Id, body: KeyIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.routing.apply(routing_id, event_key=body.event_key, actor=info.username)
    _audit(state, "apply_routing", info.username, routing_id)
    return out


@router.post("/routing-pointers/{pointer_id}/revert")
def routing_revert(
    pointer_id: Id, body: GenIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    out = state.improvement.routing.revert(
        pointer_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "revert_routing", info.username, pointer_id)
    return out


# ------------------------------------------------------------ M5 procedures, M6 bundles
@router.get("/procedures")
def procedures(
    state: StateDep,
    _: SessionDep,
    agent: Annotated[str | None, Query(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")] = None,
) -> dict[str, Any]:
    out = state.improvement.procedures.listing(agent)
    out["bundles"] = state.improvement.bundles.listing(agent)
    return out


@router.post("/procedures")
def stage_procedure(body: ProcedureIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.procedures.stage(
        body.agent, body.text, event_key=body.event_key, actor=info.username
    )
    _audit(state, "procedure", info.username, body.agent)
    return out


@router.post("/procedures/{procedure_id}/apply")
def apply_procedure(
    procedure_id: Id, body: ApplyProcedureIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    out = state.improvement.procedures.apply(
        procedure_id,
        list(body.surfaces),
        owner_confirmed=body.owner_confirmed,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "apply_procedure", info.username, procedure_id)
    return out


@router.post("/procedure-pointers/{pointer_id}/revert")
def revert_procedure(
    pointer_id: Id, body: GenIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    out = state.improvement.procedures.revert(
        pointer_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "revert_procedure", info.username, pointer_id)
    return out


@router.post("/bundles")
def apply_bundle(body: BundleIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.bundles.apply(
        body.agent,
        body.candidate_id,
        body.procedure_id,
        owner_confirmed=body.owner_confirmed,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "bundle", info.username, out["pointer_id"])
    return out


@router.post("/bundles/{bundle_id}/revert")
def revert_bundle(bundle_id: Id, body: GenIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.bundles.revert(
        bundle_id,
        expected_generation=body.expected_generation,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "revert_bundle", info.username, bundle_id)
    return out


# ---------------------------------------------------------------------- M7 teams
@router.get("/teams/{team_id}")
def team_view(
    team_id: Annotated[str, Path(min_length=1, max_length=32)], state: StateDep, _: SessionDep
) -> dict[str, Any]:
    return {
        "pins": state.improvement.teams.pins(team_id),
        "trials": state.improvement.teams.trials(team_id),
        "transfers": state.improvement.transfers.for_target("team", team_id),
    }


@router.post("/team-pins")
def team_pin(body: PinIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.teams.pin(
        body.team_id, task_id=body.task_id, event_key=body.event_key, actor=info.username
    )
    _audit(state, "team_pin", info.username, body.team_id)
    return out


@router.post("/team-trials")
def team_trial(body: TeamTrialIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.teams.record(
        body.baseline_pin_id,
        body.candidate_pin_id,
        body.change,
        body.result,
        body.note,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "team_trial", info.username, body.baseline_pin_id)
    return out


@router.post("/transfers")
def transfer(body: TransferIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.transfers.propose(
        body.procedure_id,
        body.target_kind,
        body.target_ref,
        event_key=body.event_key,
        actor=info.username,
    )
    _audit(state, "transfer", info.username, body.procedure_id)
    return out


# --------------------------------------------------------------------- M8 library
def _need_label(state: AppState, family: str) -> str:
    """The name the owner knows a need by (QA4-011): the title of an experiment, the name of
    a skill, an assistant or a workflow. "" when there is none: the page shows the code."""
    kind, _, key = family.partition(":")
    try:
        if kind == "experiment":
            with state.improvement.core.read() as session:
                row = session.get(ImprovementExperiment, key)
                return str(row.title or "") if row is not None else ""
        if kind == "skill":
            return state.skills.get(key).name
        if kind == "agent":
            return state.agents.get(key).name
        if kind == "workflow":
            return state.workflows.get(key).name
    except EveError:
        return ""
    return ""


@router.get("/needs")
def needs(state: StateDep, _: SessionDep) -> list[dict[str, Any]]:
    return [
        {**need, "label": _need_label(state, need["family"])}
        for need in state.improvement.library.needs()
    ]


@router.get("/governance")
def governance(state: StateDep, _: SessionDep) -> dict[str, Any]:
    return state.improvement.library.live()


@router.post("/governance/suspend-all")
def suspend_all(body: KeyIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.library.suspend_all(event_key=body.event_key, actor=info.username)
    _audit(state, "suspend_all", info.username)
    return out


@router.post("/export")
def export(body: ExportIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.library.export(
        body.procedure_ids, event_key=body.event_key, actor=info.username
    )
    _audit(state, "export", info.username)
    return out


@router.get("/imports")
def imports(state: StateDep, _: SessionDep) -> list[dict[str, Any]]:
    return state.improvement.library.imports()


@router.post("/imports")
def import_(body: ImportIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    out = state.improvement.library.import_(
        body.package, event_key=body.event_key, actor=info.username
    )
    _audit(state, "import", info.username)
    return out


__all__ = ["NotFoundError", "router"]
