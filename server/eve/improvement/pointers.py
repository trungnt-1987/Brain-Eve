# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M2E and M3: apply a skill candidate to one assistant's chats, canary, revert.

Like ma_nguon-mau's improvement_activation and improvement_canary, written for Eve:

* The owner applies the exact bytes of a candidate they approved (exact-diff authority) to
  ONE assistant's own chats. Nothing is written to ``skills/<slug>/SKILL.md``: the pointer is
  a row and the bytes are the candidate's encrypted blob.
* Read time (``eve_use_skill`` in a chat whose persona is that assistant) serves the
  candidate only while all still hold: the target is live, the skill is on, the live file has
  the exact bytes the candidate was built on, the approval is active and no report rejected
  the candidate. Anything else serves the skill file; ``reconcile`` then writes why
  (``canonical_changed``, ``source_unavailable``, ``authority_revoked``, ``target_retired``,
  ``candidate_rejected``). Switching a skill off or deleting it suspends at once, so turning
  it back on never revives the pointer.
* Other places (the main chat, teams, tasks, workflows, chatbots) keep the skill file, as in
  ma_nguon-mau, which serves the overlay only to the assistant's own chat.
* Evidence: ``qualified`` only with a final report that passed the numeric pilot gate;
  otherwise ``manual_trial`` ("Áp dụng thử thủ công, chưa chứng minh tốt hơn").
* M3 canary: with a share of 1-99 %, each chat falls in a bucket (hash of a per-pointer salt
  and the chat id) and stays in it. Each read records an exposure for either arm; the owner
  marks exposures passed or failed. Two different chats of the new arm marked failed suspend
  the pointer (``canary_regression``). Promotion to every chat needs 7 days AND 10 verdicts on
  the new arm, checked again at that moment; time alone never promotes.
* Auto-scoped grants: the owner allows a skill + assistant to open a canary at a share (never
  100 %) when a final report passes the numeric gate.
"""

from __future__ import annotations

import hashlib
import logging
import math
import secrets
import threading
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from eve.improvement.core import (
    Core,
    ImprovementError,
    check_event_key,
    check_slug,
    generation,
    new_id,
    sub_key,
)
from eve.improvement.experiments import Experiments
from eve.improvement.models import (
    POINTER_MODELS,
    ImprovementActivation,
    ImprovementAutoScope,
    ImprovementBundleActivation,
    ImprovementCandidate,
    ImprovementExperiment,
    ImprovementExposure,
    ImprovementReport,
    ImprovementTarget,
    PointerColumns,
)

logger = logging.getLogger(__name__)

CANARY_DAYS = 7
CANARY_VOTES = 10
CANARY_FAILS = 2
SUSPEND_REASONS = (
    "canonical_changed",
    "source_unavailable",
    "authority_revoked",
    "target_retired",
    "candidate_rejected",
    "canary_regression",
    "owner_pause",
    "member_unavailable",
)


def bucket(salt: str, conversation_id: str) -> int:
    raw = hashlib.sha256(f"{salt}:{conversation_id}".encode()).digest()
    return int.from_bytes(raw[:8], "big") % 100


def arm(allocation_pct: int | None, salt: str, conversation_id: str) -> str:
    if allocation_pct is None:
        return "new"
    return "new" if bucket(salt, conversation_id) < allocation_pct else "base"


def allocation(value: Any) -> int:
    if type(value) is not int or not 1 <= value <= 99:
        raise ImprovementError("the share must be 1 to 99 %")
    return value


def wilson(successes: int, trials: int, z: float = 1.96) -> tuple[float, float] | None:
    if trials <= 0:
        return None
    p = successes / trials
    den = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / den
    half = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / den
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def apply_evidence(reports: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """Pure evidence policy for one candidate: rejected anywhere refuses; a final report
    that passed the numeric gate makes it ``qualified``."""
    level, refs = "manual_trial", []
    for row in reports:
        summary = row["summary"]
        refs.append(
            {
                "report_id": row["report_id"],
                "kind": row["kind"],
                "mechanical_verdict": summary.get("mechanical_verdict"),
                "complete": bool(summary.get("complete")),
            }
        )
        if summary.get("mechanical_verdict") == "rejected":
            raise PermissionDeniedError("a comparison rejected this candidate")
        if (
            row["kind"] == "final"
            and summary.get("mechanical_verdict") == "eligible"
            and (summary.get("pilot") or {}).get("numeric_gate") is True
        ):
            level = "qualified"
    return level, {"reports": refs, "business_eligibility": "unverified"}


def pointer_view(row: PointerColumns) -> dict[str, Any]:
    return {
        "pointer_id": row.id,
        "kind": row.kind,
        "target_id": row.target_id,
        "ref_id": row.ref_id,
        "agent_slug": row.agent_slug,
        "scope": row.scope,
        "base_hash": row.base_hash,
        "content_hash": row.content_hash,
        "evidence_level": row.evidence_level,
        "evidence": row.evidence,
        "bundle_id": row.bundle_id,
        "state": row.state,
        "reason": row.reason,
        "generation": row.generation,
        "allocation_pct": row.allocation_pct,
        "canary_state": row.canary_state,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


class SkillPointers:
    def __init__(self, core: Core, experiments: Experiments, agent_exists: Any) -> None:
        self.core = core
        self.experiments = experiments
        self.agent_exists = agent_exists
        self._cache: list[dict[str, Any]] | None = None
        self._epoch = 0
        self._cache_lock = threading.Lock()
        core.on_change.append(self.drop_cache)

    def drop_cache(self) -> None:
        with self._cache_lock:
            self._cache = None
            self._epoch += 1

    # ---------------------------------------------------------------- checks
    def _problem(self, session: Any, row: ImprovementActivation) -> str:
        """Why an active skill pointer may not be served now, or ""."""
        target = session.get(ImprovementTarget, row.target_id)
        if target is None or target.status != "live":
            return "target_retired"
        live = self.core.current("skill", target.slug)
        if live is None:
            return "source_unavailable"
        if live.content_hash != row.base_hash or live.identity != target.identity:
            return "canonical_changed"  # other bytes, or another file (device + inode)
        cand = session.get(ImprovementCandidate, row.ref_id)
        if cand is None or cand.authority != "active":
            return "authority_revoked"
        exp = session.get(ImprovementExperiment, cand.experiment_id)
        if exp is not None and exp.choice not in ("", cand.id):
            return "choice_changed"
        reports = session.scalars(
            select(ImprovementReport).where(ImprovementReport.candidate_id == cand.id)
        ).all()
        if any(r.summary.get("mechanical_verdict") == "rejected" for r in reports):
            return "candidate_rejected"
        return ""

    def _suspend_id(self, pointer_id: str, reason: str) -> None:
        with self.core.write() as session:
            row = session.get(ImprovementActivation, pointer_id)
            if row is not None and row.state == "active":
                self._suspend(row, reason)

    def suspend_agent(self, agent_slug: str) -> list[str]:
        """The assistant was deleted: every version applied to it stops for good (a new
        assistant of the same name never inherits it)."""
        out = []
        with self.core.write() as session:
            for kind in ("bundle", "skill", "procedure"):
                model = POINTER_MODELS[kind]
                for row in session.scalars(
                    select(model).where(
                        model.agent_slug == agent_slug,
                        model.state.in_(("active", "applying")),
                    )
                ).all():
                    self._suspend(row, "agent_unavailable")
                    out.append(row.id)
        return out

    def _suspend(self, row: PointerColumns, reason: str) -> None:
        row.state, row.reason = "suspended", reason
        row.generation += 1
        row.updated_at = utcnow()
        if row.canary_state == "canary":
            row.canary_state = "ended"

    def reconcile(self) -> list[str]:
        """Write down every active pointer that may no longer be served."""
        changed: list[str] = []
        with self.core.write() as session:
            for row in session.scalars(
                select(ImprovementActivation).where(ImprovementActivation.state == "active")
            ).all():
                problem = self._problem(session, row)
                if problem:
                    self._suspend(row, problem)
                    changed.append(row.id)
        return changed

    def suspend_source(self, slug: str, reason: str = "source_unavailable") -> list[str]:
        """The skill was switched off or deleted: stop at once (never revived)."""
        out = []
        with self.core.write() as session:
            targets = session.scalars(
                select(ImprovementTarget).where(
                    ImprovementTarget.kind == "skill", ImprovementTarget.slug == slug
                )
            ).all()
            ids = {t.id for t in targets}
            for row in session.scalars(
                select(ImprovementActivation).where(ImprovementActivation.state == "active")
            ).all():
                if row.target_id in ids:
                    self._suspend(row, reason)
                    out.append(row.id)
        return out

    # ------------------------------------------------------------- owner API
    def listing(self, target_id: str | None = None) -> list[dict[str, Any]]:
        self.reconcile()
        with self.core.read() as session:
            query = select(ImprovementActivation)
            if target_id:
                query = query.where(ImprovementActivation.target_id == target_id)
            rows = session.scalars(query.order_by(ImprovementActivation.created_at.desc())).all()
            return [pointer_view(r) for r in rows]

    def apply(
        self,
        candidate_id: str,
        agent_slug: str,
        *,
        allocation_pct: int | None = None,
        event_key: str,
        actor: str,
        bundle_id: str = "",
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        check_slug(agent_slug)
        if allocation_pct is not None:
            allocation(allocation_pct)
        payload = {
            "candidate_id": candidate_id,
            "agent": agent_slug,
            "allocation_pct": allocation_pct,
            "bundle": bundle_id,
        }
        if not self.agent_exists(agent_slug):
            raise NotFoundError("assistant not found")
        reports = self.experiments.reports_of(candidate_id)
        level, evidence = apply_evidence(reports)
        with self.core.write() as session:
            again = self.core.replay(session, key, "apply_skill", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            cand = session.get(ImprovementCandidate, candidate_id)
            if cand is None:
                raise NotFoundError("candidate not found")
            if cand.authority != "active":
                raise PermissionDeniedError("approve this exact change first")
            exp = session.get(ImprovementExperiment, cand.experiment_id)
            if exp is not None and exp.choice not in ("", cand.id):
                raise ConflictError("the experiment was settled on another choice")
            target = session.get(ImprovementTarget, cand.target_id)
            if target is None or target.status != "live":
                raise ConflictError("the skill is no longer tracked")
            live = self.core.current("skill", target.slug)
            if live is None or live.content_hash != cand.base_hash:
                raise ConflictError("the skill changed since this candidate was made")
            if live.identity != target.identity:
                raise ConflictError("the skill file was replaced: capture it again")
            busy = session.scalars(
                select(ImprovementActivation).where(
                    ImprovementActivation.target_id == target.id,
                    ImprovementActivation.agent_slug == agent_slug,
                    ImprovementActivation.state == "active",
                )
            ).first()
            if busy is not None:
                raise ConflictError(
                    "this assistant already uses a version of this skill: revert it first"
                )
            row = ImprovementActivation(
                id=new_id("iac"),
                kind="skill",
                target_id=target.id,
                ref_id=cand.id,
                agent_slug=agent_slug,
                base_hash=cand.base_hash,
                content_hash=cand.content_hash,
                evidence_level=level,
                evidence=evidence,
                bundle_id=bundle_id,
                allocation_pct=allocation_pct,
                salt=secrets.token_hex(16) if allocation_pct is not None else "",
                canary_state="canary" if allocation_pct is not None else "",
            )
            session.add(row)
            session.flush()
            result = pointer_view(row)
            return self.core.record(session, key, "apply_skill", payload, result, actor)

    def revert(
        self,
        pointer_id: str,
        *,
        expected_generation: int,
        event_key: str,
        actor: str,
        allow_bundle: bool = False,
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        generation(expected_generation)
        payload = {"pointer_id": pointer_id, "expected_generation": expected_generation}
        with self.core.write() as session:
            again = self.core.replay(session, key, "revert", payload)
            if again is not None:
                return again
            row = session.get(ImprovementActivation, pointer_id)
            if row is None:
                raise NotFoundError("not found")
            if row.bundle_id and not allow_bundle:
                bundle = session.get(ImprovementBundleActivation, row.bundle_id)
                if bundle is not None and bundle.state in ("active", "applying"):
                    raise ConflictError("part of a bundle: revert the bundle")
            if row.state != "active" or row.generation != expected_generation:
                raise ConflictError("it changed in another tab")
            row.state, row.reason = "reverted", "owner"
            row.generation += 1
            row.updated_at = utcnow()
            if row.canary_state == "canary":
                row.canary_state = "ended"
            result = pointer_view(row)
            return self.core.record(session, key, "revert", payload, result, actor)

    # ------------------------------------------------------------- read time
    def _active(self) -> list[dict[str, Any]]:
        with self._cache_lock:
            if self._cache is not None:
                return self._cache
            epoch = self._epoch
        with self.core.read() as session:
            rows = session.scalars(
                select(ImprovementActivation).where(ImprovementActivation.state == "active")
            ).all()
            out = []
            for r in rows:
                target = session.get(ImprovementTarget, r.target_id)
                if target is None:
                    continue
                out.append(
                    {
                        "id": r.id,
                        "slug": target.slug,
                        "agent": r.agent_slug,
                        "candidate": r.ref_id,
                        "base": r.base_hash,
                        "content": r.content_hash,
                        "pct": r.allocation_pct,
                        "salt": r.salt,
                        "bundle": r.bundle_id,
                    }
                )
        with self._cache_lock:
            if self._epoch == epoch:  # no change committed while reading
                self._cache = out
        return out

    def effective(self, slug: str, agent_slug: str, conversation_id: str) -> str | None:
        """The candidate text this assistant's chat should read instead of the skill file,
        or None. Never raises: any doubt serves the file."""
        try:
            for item in self._active():
                if item["slug"] != slug or item["agent"] != agent_slug:
                    continue
                with self.core.read() as session:
                    row = session.get(ImprovementActivation, item["id"])
                    if row is None or row.state != "active":
                        return None
                    problem = self._problem(session, row)
                if problem:
                    # Written down at once: undoing the edit later never revives it.
                    self._suspend_id(item["id"], problem)
                    return None
                with self.core.read() as session:
                    if item["bundle"]:
                        bundle = session.get(ImprovementBundleActivation, item["bundle"])
                        if bundle is None or bundle.state != "active":
                            return None
                chosen = arm(item["pct"], item["salt"], conversation_id)
                if item["pct"] is not None:
                    self._expose(item["id"], conversation_id, chosen)
                if chosen != "new":
                    return None
                return self.core.blobs.text(item["content"])
        except Exception:
            return None
        return None

    def _expose(self, pointer_id: str, conversation_id: str, chosen: str) -> None:
        with self.core.lock, self.core.db.session() as session:
            seen = session.scalars(
                select(ImprovementExposure.id).where(
                    ImprovementExposure.pointer_id == pointer_id,
                    ImprovementExposure.conversation_id == conversation_id[:32],
                )
            ).first()
            if seen is not None:  # one row per conversation: its arm never changes
                return
            session.add(
                ImprovementExposure(
                    pointer_id=pointer_id, conversation_id=conversation_id[:32], arm=chosen
                )
            )

    # ----------------------------------------------------------------- canary
    def exposures(self, pointer_id: str) -> dict[str, Any]:
        with self.core.read() as session:
            row = session.get(ImprovementActivation, pointer_id)
            if row is None or row.kind != "skill":
                raise NotFoundError("not found")
            items = session.scalars(
                select(ImprovementExposure)
                .where(ImprovementExposure.pointer_id == pointer_id)
                .order_by(ImprovementExposure.created_at.desc())
                .limit(300)
            ).all()
            rows = [
                {
                    "exposure_id": e.id,
                    "conversation_id": e.conversation_id,
                    "arm": e.arm,
                    "verdict": e.verdict,
                    "created_at": e.created_at.isoformat(),
                }
                for e in items
            ]
            return {
                "pointer": pointer_view(row),
                "exposures": rows,
                "summary": self._observation(session, row),
            }

    def _observation(self, session: Any, row: ImprovementActivation) -> dict[str, Any]:
        items = session.scalars(
            select(ImprovementExposure).where(ImprovementExposure.pointer_id == row.id)
        ).all()
        out: dict[str, Any] = {}
        for side in ("new", "base"):
            mine = [e for e in items if e.arm == side]
            passed = sum(1 for e in mine if e.verdict == "pass")
            failed = sum(1 for e in mine if e.verdict == "fail")
            out[side] = {
                "exposures": len(mine),
                "passed": passed,
                "failed": failed,
                "wilson": wilson(passed, passed + failed),
            }
        days = (utcnow() - row.created_at).total_seconds() / 86400
        out["days"] = round(days, 2)
        out["can_promote"] = (
            row.canary_state == "canary"
            and days >= CANARY_DAYS
            and out["new"]["passed"] + out["new"]["failed"] >= CANARY_VOTES
        )
        return out

    def verdict(self, exposure_id: int, verdict: str, *, actor: str) -> dict[str, Any]:
        if verdict not in ("pass", "fail"):
            raise ImprovementError("verdict must be pass or fail")
        with self.core.write() as session:
            exp = session.get(ImprovementExposure, exposure_id)
            if exp is None:
                raise NotFoundError("not found")
            row = session.get(ImprovementActivation, exp.pointer_id)
            if row is None or row.state != "active" or row.canary_state != "canary":
                raise ConflictError("this version is no longer being tried")
            exp.verdict = verdict
            suspended = False
            if row is not None and row.state == "active" and exp.arm == "new":
                failed = session.scalars(
                    select(ImprovementExposure.conversation_id).where(
                        ImprovementExposure.pointer_id == row.id,
                        ImprovementExposure.arm == "new",
                        ImprovementExposure.verdict == "fail",
                    )
                ).all()
                if len(set(failed)) >= CANARY_FAILS:
                    self._suspend(row, "canary_regression")
                    suspended = True
            return {
                "exposure_id": exposure_id,
                "verdict": verdict,
                "suspended": suspended,
                "by": actor[:80],
            }

    def promote(
        self, pointer_id: str, *, expected_generation: int, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        generation(expected_generation)
        payload = {"pointer_id": pointer_id, "expected_generation": expected_generation}
        with self.core.write() as session:
            again = self.core.replay(session, key, "promote", payload)
            if again is not None:
                return again
            row = session.get(ImprovementActivation, pointer_id)
            if row is None or row.kind != "skill":
                raise NotFoundError("not found")
            if row.state != "active" or row.generation != expected_generation:
                raise ConflictError("it changed in another tab")
            problem = self._problem(session, row)
            if problem:
                self._suspend(row, problem)
                raise ConflictError("it can no longer be used: " + problem)
            if not self._observation(session, row)["can_promote"]:
                raise ConflictError(
                    f"needs {CANARY_DAYS} days and {CANARY_VOTES} verdicts on the new version"
                )
            row.allocation_pct, row.canary_state = None, "promoted"
            row.generation += 1
            row.updated_at = utcnow()
            result = pointer_view(row)
            return self.core.record(session, key, "promote", payload, result, actor)

    def pilot_report(self, report_id: str) -> dict[str, Any]:
        with self.core.read() as session:
            row = session.get(ImprovementReport, report_id)
            if row is None:
                raise NotFoundError("report not found")
            summary = dict(row.summary)
        outcomes = summary.get("outcomes") or {}
        wins, losses = int(outcomes.get("win", 0)), int(outcomes.get("loss", 0))
        if summary.get("mechanical_verdict") == "rejected":
            conclusion = "worse"
        elif not summary.get("complete") or (wins + losses == 0 and not outcomes.get("tie")):
            conclusion = "insufficient_evidence"
        elif summary.get("mechanical_verdict") == "eligible":
            conclusion = "improved_in_scope"
        elif wins == losses:
            conclusion = "equivalent"
        else:
            conclusion = "insufficient_evidence"
        return {
            "report_id": report_id,
            "conclusion": conclusion,
            "win_rate": wilson(wins, wins + losses),
            "business_eligibility": "unverified",
            "summary": summary,
        }

    # ---------------------------------------------------------- auto scopes
    def grants(self, target_id: str | None = None) -> list[dict[str, Any]]:
        with self.core.read() as session:
            query = select(ImprovementAutoScope)
            if target_id:
                query = query.where(ImprovementAutoScope.target_id == target_id)
            return [
                {
                    "grant_id": g.id,
                    "target_id": g.target_id,
                    "agent_slug": g.agent_slug,
                    "allocation_pct": g.allocation_pct,
                    "status": g.status,
                    "generation": g.generation,
                    "created_at": g.created_at.isoformat(),
                }
                for g in session.scalars(query.order_by(ImprovementAutoScope.created_at)).all()
            ]

    def grant(
        self, target_id: str, agent_slug: str, allocation_pct: int, *, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        check_slug(agent_slug)
        allocation(allocation_pct)
        if not self.agent_exists(agent_slug):
            raise NotFoundError("assistant not found")
        payload = {"target_id": target_id, "agent": agent_slug, "pct": allocation_pct}
        with self.core.write() as session:
            again = self.core.replay(session, key, "grant", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            target = session.get(ImprovementTarget, target_id)
            if target is None or target.status != "live" or target.kind != "skill":
                raise NotFoundError("skill target not found")
            for old in session.scalars(
                select(ImprovementAutoScope).where(
                    ImprovementAutoScope.target_id == target_id,
                    ImprovementAutoScope.agent_slug == agent_slug,
                    ImprovementAutoScope.status == "active",
                )
            ).all():
                old.status, old.generation = "revoked", old.generation + 1
            row = ImprovementAutoScope(
                id=new_id("igr"),
                target_id=target_id,
                agent_slug=agent_slug,
                allocation_pct=allocation_pct,
            )
            session.add(row)
            result = {"grant_id": row.id, "status": "active"}
            return self.core.record(session, key, "grant", payload, result, actor)

    def revoke_grant(
        self, grant_id: str, *, expected_generation: int, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        generation(expected_generation)
        payload = {"grant_id": grant_id, "expected_generation": expected_generation}
        with self.core.write() as session:
            again = self.core.replay(session, key, "revoke_grant", payload)
            if again is not None:
                return again
            row = session.get(ImprovementAutoScope, grant_id)
            if row is None:
                raise NotFoundError("not found")
            if row.status != "active" or row.generation != expected_generation:
                raise ConflictError("it changed in another tab")
            row.status, row.generation = "revoked", row.generation + 1
            result = {"grant_id": row.id, "status": "revoked"}
            return self.core.record(session, key, "revoke_grant", payload, result, actor)

    def auto_apply_for_report(self, report_id: str) -> list[str]:
        """A final report that passed the gate opens a canary for each active grant of its
        skill (never 100 %). Revoking a grant later does not close a canary it opened."""
        with self.core.read() as session:
            report = session.get(ImprovementReport, report_id)
            if report is None or report.kind != "final":
                return []
            summary = report.summary
            if not (
                summary.get("mechanical_verdict") == "eligible"
                and (summary.get("pilot") or {}).get("numeric_gate") is True
            ):
                return []
            cand = session.get(ImprovementCandidate, report.candidate_id)
            if cand is None or cand.authority != "active":
                return []
            grants = [
                (g.agent_slug, g.allocation_pct)
                for g in session.scalars(
                    select(ImprovementAutoScope).where(
                        ImprovementAutoScope.target_id == cand.target_id,
                        ImprovementAutoScope.status == "active",
                    )
                ).all()
            ]
            cand_id = cand.id
        opened = []
        for agent_slug, pct in grants:
            try:
                row = self.apply(
                    cand_id,
                    agent_slug,
                    allocation_pct=min(pct, 99),
                    event_key=sub_key(f"auto:{report_id}", agent_slug),
                    actor="eve:auto_scope",
                )
                opened.append(row["pointer_id"])
            except Exception:  # busy scope, missing assistant: the owner still decides
                logger.info("auto scope not opened for %s", agent_slug, exc_info=True)
                continue
        return opened

    def recent_promotable(self) -> list[str]:
        """Canaries old enough to look at (for a reminder line on the page)."""
        cutoff = utcnow() - timedelta(days=CANARY_DAYS)
        with self.core.read() as session:
            return [
                r.id
                for r in session.scalars(
                    select(ImprovementActivation).where(
                        ImprovementActivation.canary_state == "canary",
                        ImprovementActivation.state == "active",
                        ImprovementActivation.created_at <= cutoff,
                    )
                ).all()
            ]
