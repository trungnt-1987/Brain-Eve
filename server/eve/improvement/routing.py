# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M4: a new description for a skill, judged by Eve's own skill selector (like ma_nguon-mau's
improvement_routing).

The description decides which skill the main chat suggests or loads. The owner writes a new
one with test questions: ``positive`` (this skill should be picked), ``negative`` (no skill
should) and ``competing`` (another skill should). Both arms run through the real
:class:`~eve.skills.finder.SkillFinder` over the Brain's switched-on skills, once with the
current description and once with the new one; only the target skill's description changes.

* A negative or competing question that was right and turns into a wrong or needless pick
  rejects the candidate; at least one such question is required.
* ``eligible`` needs more wins than losses at p < 0.05 (exact sign test); else inconclusive.
* Applying makes a pointer for the main chat only; the skill file is never written. A
  changed, switched-off or deleted skill gets its own description back at once.
"""

from __future__ import annotations

import hashlib
import threading
from typing import Any

from sqlalchemy import select

from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError
from eve.improvement.core import (
    Core,
    ImprovementError,
    check_event_key,
    frontmatter,
    generation,
    new_id,
)
from eve.improvement.models import ImprovementPointer, ImprovementRouting, ImprovementTarget
from eve.improvement.pointers import pointer_view
from eve.learning.loop import sign_test
from eve.skills.finder import SkillFinder
from eve.skills.store import check_description

KINDS = ("positive", "negative", "competing")
LABELS = ("correct", "deferred", "missed", "wrong_skill", "unnecessary")
MAX_CASES = 60


def decision(finder: SkillFinder, query: str, descriptions: dict[str, str]) -> dict[str, Any]:
    matches, load = finder.suggest(query, descriptions=descriptions)
    slugs = [m.skill.slug for m in matches]
    if not slugs:
        return {"action": "none", "slug": "", "suggested": []}
    return {"action": "load" if load else "suggest", "slug": slugs[0], "suggested": slugs}


def label(case: dict[str, Any], decided: dict[str, Any]) -> str:
    """Like ma_nguon-mau: the first in line is the pick; an expected skill further down the
    suggestions is ``deferred`` unless another skill was loaded."""
    expected = case.get("expected") or ""
    chosen = decided.get("slug") or ""
    offered = decided.get("suggested") or []
    if not expected:
        return "unnecessary" if chosen else "correct"
    if chosen == expected:
        return "correct"
    if expected in offered and decided.get("action") != "load":
        return "deferred"
    return "wrong_skill" if chosen else "missed"


def validate_cases(raw: Any, slugs: set[str], target: str) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CASES:
        raise ImprovementError(f"1 to {MAX_CASES} test questions are needed")
    clean: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ImprovementError("invalid test question")
        query = str(item.get("query") or "").strip()
        kind = item.get("kind")
        expected = str(item.get("expected") or "")
        if kind == "positive" and not expected:
            expected = target
        if not 1 <= len(query) <= 500 or kind not in KINDS:
            raise ImprovementError("each question needs text (1-500) and a kind")
        if (kind == "negative") != (expected == "") or (expected and expected not in slugs):
            raise ImprovementError("the expected skill does not match the kind of question")
        key = " ".join(query.casefold().split())
        if key in seen:
            raise ImprovementError("the same question twice")
        seen.add(key)
        clean.append({"query": query, "expected": expected, "kind": kind})
    if not any(c["kind"] in ("negative", "competing") for c in clean):
        raise ImprovementError("add at least one negative or competing question")
    return clean


def _without_questions(report: dict[str, Any]) -> dict[str, Any]:
    """The report as stored: question texts replaced by a short hash (the owner's test
    questions may hold private details and this table is not encrypted)."""
    rows = []
    for row in report.get("cases") or []:
        query = str(row.get("query") or "")
        rows.append({**row, "query": "#" + hashlib.sha256(query.encode()).hexdigest()[:10]})
    return {**report, "cases": rows}


def evaluate(
    finder: SkillFinder, cases: list[dict[str, Any]], target: str, description: str
) -> dict[str, Any]:
    outcomes = {"win": 0, "loss": 0, "tie": 0}
    counts = {"baseline": dict.fromkeys(LABELS, 0), "candidate": dict.fromkeys(LABELS, 0)}
    rows: list[dict[str, Any]] = []
    required_losses = 0
    for case in cases:
        before = decision(finder, case["query"], {})
        after = decision(finder, case["query"], {target: description})
        b, c = label(case, before), label(case, after)
        counts["baseline"][b] += 1
        counts["candidate"][c] += 1
        if b == c or (b != "correct" and c != "correct"):
            outcome = "tie"
        else:
            outcome = "win" if c == "correct" else "loss"
        outcomes[outcome] += 1
        if (
            case["kind"] in ("negative", "competing")
            and b == "correct"
            and c in ("wrong_skill", "unnecessary")
        ):
            required_losses += 1
        rows.append(
            {
                **case,
                "baseline": {**before, "label": b},
                "candidate": {**after, "label": c},
                "outcome": outcome,
            }
        )
    p = sign_test(outcomes["win"], outcomes["loss"])
    if required_losses:
        verdict = "rejected"
    elif outcomes["win"] > outcomes["loss"] and p < 0.05:
        verdict = "eligible"
    else:
        verdict = "inconclusive"
    return {
        "target": target,
        "description": description,
        "cases": rows,
        "counts": counts,
        "outcomes": outcomes,
        "p_value": round(p, 4),
        "required_loss_count": required_losses,
        "mechanical_verdict": verdict,
        "measured_router": "eve_skill_finder",
        "business_eligibility": "unverified",
    }


class Routing:
    def __init__(self, core: Core, finder: SkillFinder) -> None:
        self.core = core
        self.finder = finder
        self._cache: dict[str, str] | None = None
        self._epoch = 0
        self._lock = threading.Lock()
        core.on_change.append(self.drop_cache)

    def drop_cache(self) -> None:
        with self._lock:
            self._cache = None
            self._epoch += 1

    def _target(self, session: Any, target_id: str) -> ImprovementTarget:
        row: ImprovementTarget | None = session.get(ImprovementTarget, target_id)
        if row is None or row.status != "live" or row.kind != "skill":
            raise NotFoundError("skill target not found")
        return row

    def evaluate(
        self, target_id: str, description: str, cases: Any, *, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        description = " ".join(str(description or "").split())
        if not description:
            raise ImprovementError("the description is empty")
        problem = check_description(description)
        if problem:
            raise ImprovementError(problem)
        with self.core.read() as session:
            target = self._target(session, target_id)
            slug = target.slug
            base_hash = target.source_hash
        text = self.core.source("skill", slug).content.decode("utf-8")
        if self.core.current_hash("skill", slug) != base_hash:
            raise ConflictError("the skill changed since it was captured: capture it again")
        meta, _, _ = frontmatter(text)
        if " ".join(str(meta.get("description") or "").split()) == description:
            raise ImprovementError("the same description as now")
        slugs = {s.slug for s in self.finder.store.enabled()}
        clean = validate_cases(cases, slugs, slug)
        report = _without_questions(evaluate(self.finder, clean, slug, description))
        payload = {"target_id": target_id, "description": description, "cases": clean}
        with self.core.write() as session:
            again = self.core.replay(session, key, "routing", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            row = ImprovementRouting(
                id=new_id("irt"),
                target_id=target_id,
                base_hash=base_hash,
                description=description,
                verdict=report["mechanical_verdict"],
                report=report,
            )
            session.add(row)
            result = {"routing_id": row.id, "verdict": row.verdict, "report": report}
            return self.core.record(session, key, "routing", payload, result, actor)

    def candidates(self, target_id: str) -> list[dict[str, Any]]:
        with self.core.read() as session:
            return [
                {
                    "routing_id": r.id,
                    "description": r.description,
                    "verdict": r.verdict,
                    "report": r.report,
                    "base_hash": r.base_hash,
                    "created_at": r.created_at.isoformat(),
                }
                for r in session.scalars(
                    select(ImprovementRouting)
                    .where(ImprovementRouting.target_id == target_id)
                    .order_by(ImprovementRouting.created_at.desc())
                ).all()
            ]

    def _problem(self, session: Any, row: ImprovementPointer) -> str:
        target = session.get(ImprovementTarget, row.target_id)
        if target is None or target.status != "live":
            return "target_retired"
        live = self.core.current_hash("skill", target.slug)
        if live is None:
            return "source_unavailable"
        return "canonical_changed" if live != row.base_hash else ""

    def reconcile(self) -> list[str]:
        out = []
        with self.core.write() as session:
            for row in session.scalars(
                select(ImprovementPointer).where(
                    ImprovementPointer.kind == "routing", ImprovementPointer.state == "active"
                )
            ).all():
                problem = self._problem(session, row)
                if problem:
                    row.state, row.reason = "suspended", problem
                    row.generation += 1
                    row.updated_at = utcnow()
                    out.append(row.id)
        return out

    def overlays(self, target_id: str | None = None) -> list[dict[str, Any]]:
        self.reconcile()
        with self.core.read() as session:
            query = select(ImprovementPointer).where(ImprovementPointer.kind == "routing")
            if target_id:
                query = query.where(ImprovementPointer.target_id == target_id)
            return [
                pointer_view(r)
                for r in session.scalars(query.order_by(ImprovementPointer.created_at.desc())).all()
            ]

    def apply(self, routing_id: str, *, event_key: str, actor: str) -> dict[str, Any]:
        key = check_event_key(event_key)
        payload = {"routing_id": routing_id}
        with self.core.write() as session:
            again = self.core.replay(session, key, "apply_routing", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            cand = session.get(ImprovementRouting, routing_id)
            if cand is None:
                raise NotFoundError("not found")
            if cand.verdict == "rejected":
                raise ConflictError("the test questions rejected this description")
            target = self._target(session, cand.target_id)
            if self.core.current_hash("skill", target.slug) != cand.base_hash:
                raise ConflictError("the skill changed since this description was tested")
            if (
                session.scalars(
                    select(ImprovementPointer).where(
                        ImprovementPointer.kind == "routing",
                        ImprovementPointer.target_id == target.id,
                        ImprovementPointer.state == "active",
                    )
                ).first()
                is not None
            ):
                raise ConflictError(
                    "this skill already uses an applied description: revert it first"
                )
            row = ImprovementPointer(
                id=new_id("iro"),
                kind="routing",
                target_id=target.id,
                ref_id=cand.id,
                base_hash=cand.base_hash,
                evidence_level="qualified" if cand.verdict == "eligible" else "manual_trial",
                evidence={"verdict": cand.verdict, "business_eligibility": "unverified"},
                scope={"context": "main"},
            )
            session.add(row)
            session.flush()
            result = pointer_view(row)
            return self.core.record(session, key, "apply_routing", payload, result, actor)

    def revert(
        self, pointer_id: str, *, expected_generation: int, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        generation(expected_generation)
        payload = {"pointer_id": pointer_id, "expected_generation": expected_generation}
        with self.core.write() as session:
            again = self.core.replay(session, key, "revert_routing", payload)
            if again is not None:
                return again
            row = session.get(ImprovementPointer, pointer_id)
            if row is None or row.kind != "routing":
                raise NotFoundError("not found")
            if row.state != "active" or row.generation != expected_generation:
                raise ConflictError("it changed in another tab")
            row.state, row.reason = "reverted", "owner"
            row.generation += 1
            row.updated_at = utcnow()
            result = pointer_view(row)
            return self.core.record(session, key, "revert_routing", payload, result, actor)

    def main_descriptions(self) -> dict[str, str]:
        """slug -> applied description, for switched-on skills still at the tested bytes."""
        with self._lock:
            cached = self._cache
            epoch = self._epoch
        if cached is None:
            cached = {}
            with self.core.read() as session:
                for row in session.scalars(
                    select(ImprovementPointer).where(
                        ImprovementPointer.kind == "routing", ImprovementPointer.state == "active"
                    )
                ).all():
                    target = session.get(ImprovementTarget, row.target_id)
                    cand = session.get(ImprovementRouting, row.ref_id)
                    if target is None or cand is None:
                        continue
                    cached[f"{target.slug}\n{row.base_hash}"] = cand.description
            with self._lock:
                if self._epoch == epoch:  # no change committed while reading
                    self._cache = cached
        out = {}
        for key, description in cached.items():
            slug, base = key.split("\n", 1)
            if self.core.current_hash("skill", slug) == base:
                out[slug] = description
        return out
