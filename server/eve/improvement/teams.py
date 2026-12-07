# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M7: team pins, team comparisons the owner records, and procedures offered elsewhere (like
ma_nguon-mau's improvement_team).

* A pin is what a team really is now: leader, approval mode, level, roster with roles, and
  per member the hash of its assistant file and owner rules, the procedure served on the
  ``team`` surface, the hash of each granted skill and the Model the team runner would pick.
  With a job id, the job's acceptance criteria are pinned too. The whole prompt is not hashed
  (it carries lessons that grow). The same state gives the same pin.
* A comparison accepts two pins of one team that differ in exactly the declared change: one
  member's ``procedure`` or one ``skill``'s content. Any other difference is named
  (``topology_changed``, ``model_changed``, ``agent_changed``, ``skill_grant_changed``,
  ``unexpected_change``, ``change_not_observed``) and no result is recorded.
* The report is the owner's: it counts for that team and that change only
  (``transfer: untested``). Recording it never accepts a real job or sends anything.
* A transfer offers a procedure to another assistant (a new proposal there, ``untested``), a
  team or a Model; nothing is applied and no result or evidence travels with it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from eve.core.errors import ConflictError, NotFoundError
from eve.improvement.core import (
    Core,
    ImprovementError,
    check_event_key,
    check_slug,
    digest,
    new_id,
    sub_key,
)
from eve.improvement.models import (
    ImprovementProcedure,
    ImprovementTeamPin,
    ImprovementTeamTrial,
    ImprovementTransfer,
)
from eve.improvement.procedures import Procedures

CHANGE_KINDS = ("procedure", "skill")
TARGET_KINDS = ("agent", "team", "model")
RESULTS = ("better", "same", "worse", "unknown")


def pin_manifest(
    team: dict[str, Any], members: list[dict[str, Any]], contract: str
) -> dict[str, Any]:
    return {
        "team_id": team["id"],
        "leader": team["leader"],
        "approval": team["approval"],
        "level": team["level"],
        "members": sorted(members, key=lambda m: m["slug"]),
        "acceptance": contract,
    }


def compare(base: dict[str, Any], cand: dict[str, Any], change: dict[str, str]) -> dict[str, Any]:
    if base.get("team_id") != cand.get("team_id"):
        return {"ok": False, "reason": "different_teams"}

    def roster(m: dict[str, Any]) -> list[tuple[str, str]]:
        return [(x["slug"], x["role"]) for x in m["members"]]

    if (
        roster(base) != roster(cand)
        or base["leader"] != cand["leader"]
        or base["approval"] != cand["approval"]
        or base["level"] != cand["level"]
        or base["acceptance"] != cand["acceptance"]
    ):
        return {"ok": False, "reason": "topology_changed"}
    seen = False
    for b, c in zip(base["members"], cand["members"], strict=True):
        if (b["provider"], b["model"]) != (c["provider"], c["model"]):
            return {"ok": False, "reason": "model_changed"}
        if (b["agent_hash"], b["rules_hash"]) != (c["agent_hash"], c["rules_hash"]):
            return {"ok": False, "reason": "agent_changed"}
        if sorted(b["skills"]) != sorted(c["skills"]):
            return {"ok": False, "reason": "skill_grant_changed"}
        if b["procedure"] != c["procedure"]:
            if change["kind"] != "procedure" or change["ref"] != b["slug"]:
                return {"ok": False, "reason": "unexpected_change"}
            seen = True
        for slug, value in b["skills"].items():
            if c["skills"].get(slug) != value:
                if change["kind"] != "skill" or change["ref"] != slug:
                    return {"ok": False, "reason": "unexpected_change"}
                seen = True
    if not seen:
        return {"ok": False, "reason": "change_not_observed"}
    return {"ok": True, "reason": ""}


class TeamTrials:
    def __init__(
        self,
        core: Core,
        procedures: Procedures,
        team: Callable[[str], dict[str, Any] | None],
        member: Callable[[str], dict[str, Any] | None],
        acceptance: Callable[[str, str], Any],
    ) -> None:
        self.core = core
        self.procedures = procedures
        self.team = team
        self.member = member
        self.acceptance = acceptance

    def pin(self, team_id: str, *, task_id: str = "", event_key: str, actor: str) -> dict[str, Any]:
        key = check_event_key(event_key)
        team = self.team(team_id)
        if team is None or team.get("status") != "active":
            raise NotFoundError("team not found")
        contract = ""
        if task_id:
            criteria = self.acceptance(team_id, task_id)
            if criteria is None:
                raise NotFoundError("that job of this team was not found")
            contract = digest(criteria)
        members = []
        for m in team["members"]:
            info = self.member(m["slug"])
            if info is None:
                raise ConflictError(f"assistant {m['slug']} is missing")
            members.append(
                {
                    "slug": m["slug"],
                    "role": m["role"],
                    "procedure": digest(self.procedures.block(m["slug"], "team")),
                    **info,
                }
            )
        manifest = pin_manifest(team, members, contract)
        manifest_hash = digest(manifest)
        payload = {"team_id": team_id, "task_id": task_id}
        with self.core.write() as session:
            again = self.core.replay(session, key, "team_pin", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            row = session.scalars(
                select(ImprovementTeamPin).where(
                    ImprovementTeamPin.team_id == team_id,
                    ImprovementTeamPin.manifest_hash == manifest_hash,
                )
            ).first()
            if row is None:
                row = ImprovementTeamPin(
                    id=new_id("itp"),
                    team_id=team_id,
                    task_id=task_id,
                    manifest_hash=manifest_hash,
                    manifest=manifest,
                )
                session.add(row)
            result = {"pin_id": row.id, "manifest_hash": manifest_hash, "manifest": manifest}
            return self.core.record(session, key, "team_pin", payload, result, actor)

    def pins(self, team_id: str) -> list[dict[str, Any]]:
        with self.core.read() as session:
            return [
                {
                    "pin_id": p.id,
                    "task_id": p.task_id,
                    "manifest_hash": p.manifest_hash,
                    "manifest": p.manifest,
                    "created_at": p.created_at.isoformat(),
                }
                for p in session.scalars(
                    select(ImprovementTeamPin)
                    .where(ImprovementTeamPin.team_id == team_id)
                    .order_by(ImprovementTeamPin.created_at.desc())
                ).all()
            ]

    def trials(self, team_id: str) -> list[dict[str, Any]]:
        with self.core.read() as session:
            return [
                {
                    "trial_id": t.id,
                    "baseline_pin_id": t.baseline_pin_id,
                    "candidate_pin_id": t.candidate_pin_id,
                    "change": t.change,
                    "report": t.report,
                    "created_at": t.created_at.isoformat(),
                }
                for t in session.scalars(
                    select(ImprovementTeamTrial)
                    .where(ImprovementTeamTrial.team_id == team_id)
                    .order_by(ImprovementTeamTrial.created_at.desc())
                ).all()
            ]

    def record(
        self,
        baseline_pin_id: str,
        candidate_pin_id: str,
        change: Any,
        result: str,
        note: str = "",
        *,
        event_key: str,
        actor: str,
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        if (
            not isinstance(change, dict)
            or change.get("kind") not in CHANGE_KINDS
            or not isinstance(change.get("ref"), str)
        ):
            raise ImprovementError("declare the change: kind procedure or skill, and its ref")
        check_slug(change["ref"])
        if result not in RESULTS:
            raise ImprovementError("result must be better, same, worse or unknown")
        clean = {"kind": change["kind"], "ref": change["ref"]}
        payload = {
            "base": baseline_pin_id,
            "cand": candidate_pin_id,
            "change": clean,
            "result": result,
            "note": note[:1000],
        }
        with self.core.write() as session:
            again = self.core.replay(session, key, "team_trial", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            base = session.get(ImprovementTeamPin, baseline_pin_id)
            cand = session.get(ImprovementTeamPin, candidate_pin_id)
            if base is None or cand is None:
                raise NotFoundError("pin not found")
            check = compare(base.manifest, cand.manifest, clean)
            if not check["ok"]:
                raise ConflictError("the two pins cannot be compared: " + check["reason"])
            report = {
                "result": result,
                "note": note[:1000],
                "scope": {"team_id": base.team_id, "change": clean},
                "transfer": "untested",
                "production_effects": [],
                "learning_frozen": False,
            }
            row = ImprovementTeamTrial(
                id=new_id("itt"),
                team_id=base.team_id,
                baseline_pin_id=base.id,
                candidate_pin_id=cand.id,
                change=clean,
                report=report,
            )
            session.add(row)
            out = {"trial_id": row.id, "report": report}
            return self.core.record(session, key, "team_trial", payload, out, actor)


class Transfers:
    def __init__(self, core: Core, procedures: Procedures) -> None:
        self.core = core
        self.procedures = procedures

    def propose(
        self, procedure_id: str, target_kind: str, target_ref: str, *, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        if target_kind not in TARGET_KINDS:
            raise ImprovementError("target must be an agent, a team or a model")
        target_ref = str(target_ref or "").strip()[:120]
        if not target_ref:
            raise ImprovementError("target is required")
        payload = {"procedure_id": procedure_id, "kind": target_kind, "ref": target_ref}
        with self.core.read() as session:
            proc = session.get(ImprovementProcedure, procedure_id)
            if proc is None:
                raise NotFoundError("procedure not found")
            text, origin_agent = proc.text, proc.agent_slug
        staged = None
        if target_kind == "agent":
            check_slug(target_ref)
            if target_ref == origin_agent:
                raise ImprovementError("that is the same assistant")
            staged = self.procedures.stage(
                target_ref,
                text,
                source="import",
                status="untested",
                origin={"transfer_from": procedure_id, "agent": origin_agent},
                event_key=sub_key(key, "stage"),
                actor=actor,
            )
        with self.core.write() as session:
            again = self.core.replay(session, key, "transfer", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            row = ImprovementTransfer(
                id=new_id("itf"),
                procedure_id=procedure_id,
                target_kind=target_kind,
                target_ref=target_ref,
            )
            session.add(row)
            result = {
                "transfer_id": row.id,
                "status": "untested",
                "procedure": staged["procedure_id"] if staged else "",
            }
            return self.core.record(session, key, "transfer", payload, result, actor)

    def for_target(self, target_kind: str, target_ref: str, limit: int = 3) -> list[dict[str, Any]]:
        with self.core.read() as session:
            rows = session.scalars(
                select(ImprovementTransfer)
                .where(
                    ImprovementTransfer.target_kind == target_kind,
                    ImprovementTransfer.target_ref == target_ref,
                )
                .order_by(ImprovementTransfer.created_at.desc())
            ).all()
            out = []
            for r in rows:
                if session.get(ImprovementProcedure, r.procedure_id) is None:
                    continue
                out.append(
                    {
                        "transfer_id": r.id,
                        "procedure_id": r.procedure_id,
                        "status": r.status,
                        "created_at": r.created_at.isoformat(),
                    }
                )
                if len(out) >= limit:
                    break
            return out
