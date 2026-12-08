# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M8: what to improve first, refinement steps, export/import, "Tạm ngừng tất cả" (like
ma_nguon-mau's improvement_library).

* :func:`rank_needs` accepts only the sources the design allows: the owner asked (an open
  experiment), the same mistake in at least two independent pieces of work (5G learning from
  mistakes), owner feedback naming the mistake, a review with a trace. Emoji, agreement,
  usage or "long time no change" never start anything; no signal means an empty list and no
  Model call.
* Refinement: at most two steps in a row for one failure family in one cycle; a third needs
  new evidence (a real comparison not used in this cycle) or the owner assigning it; three
  steps in a row that changed nothing is ``no_progress``; a consumed sealed set never allows
  another step.
* Export: the owner picks procedures; the package holds their text and Eve's version only
  (no reports, owner rules or chats). Text with a secret, a phone number, an e-mail address or
  a long token is REFUSED (never rewritten) so the owner sees why. The hash only detects
  damage; it is not a signature.
* Import: a foreign package is checked (format, hash, at most 20 procedures, valid slugs, the
  same privacy rules) and each item becomes an ``untested`` procedure proposal: nothing is
  applied, granted or scored.
* "Tạm ngừng tất cả": reconcile, then suspend every overlay in use (bundles first, members
  counted under them) with reason ``owner_pause``, end canaries and revoke every auto-scope
  grant, so no canary opens afterwards. The owner can still apply versions again one by one.
  This differs from policy ``off``, which stops new work but keeps what the owner applied.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from eve.core.db import utcnow
from eve.core.errors import NotFoundError
from eve.improvement.core import Core, ImprovementError, check_event_key, digest, sub_key
from eve.improvement.models import (
    POINTER_MODELS,
    ImprovementAutoScope,
    ImprovementProcedure,
    ImprovementRefinement,
    PointerColumns,
)
from eve.improvement.pointers import pointer_view
from eve.improvement.procedures import Procedures, validate
from eve.learning.safety import secret_findings

SOURCES = ("owner_request", "repeated_failure", "owner_feedback", "review_trace")
SEVERITY = {"critical": 3, "high": 2, "normal": 1}
MAX_STEPS = 2
NO_PROGRESS = 3
FORMAT = "eve-improvement-package"
VERSION = 1
MAX_IMPORT = 20
_FAMILY = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
_PRIVATE = re.compile(
    r"(?:\+?84|\b0)\d{9,10}\b|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[A-Fa-f0-9]{24,}\b|"
    r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b"
)


def rank_needs(signals: Any, *, now: float, half_life_s: float = 7 * 86400) -> list[dict[str, Any]]:
    if not isinstance(signals, list):
        raise ImprovementError("signals must be a list")
    needs: dict[str, dict[str, Any]] = {}
    for signal in signals:
        if not isinstance(signal, dict) or signal.get("source") not in SOURCES:
            continue
        family = signal.get("family")
        if not isinstance(family, str) or not _FAMILY.match(family):
            continue
        try:
            tasks = int(signal.get("independent_tasks") or 0)
            last = float(signal.get("last_at") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if (signal["source"] == "repeated_failure" and tasks < 2) or not math.isfinite(last):
            continue
        fresh = 10 * 0.5 ** (max(0.0, now - last) / half_life_s)
        score = SEVERITY.get(str(signal.get("severity")), 1) * 10 + min(max(tasks, 0), 10) + fresh
        if signal["source"] == "owner_request":
            score += 100
        item = needs.setdefault(family, {"score": 0.0, "sources": set()})
        item["score"] = max(item["score"], score)
        item["sources"].add(signal["source"])
    out = [
        {"family": f, "score": round(v["score"], 4), "sources": sorted(v["sources"])}
        for f, v in needs.items()
    ]
    return sorted(out, key=lambda x: (-x["score"], x["family"]))


def refinement_decision(
    steps: list[dict[str, Any]],
    *,
    new_evidence: bool,
    owner_assigned: bool,
    holdout_consumed: bool,
) -> dict[str, Any]:
    if holdout_consumed:
        return {"allowed": False, "reason": "holdout_consumed"}
    if len(steps) >= NO_PROGRESS and not any(s.get("changed") for s in steps[-NO_PROGRESS:]):
        return {"allowed": False, "reason": "no_progress"}
    if len(steps) >= MAX_STEPS and not (new_evidence or owner_assigned):
        return {"allowed": False, "reason": "refinement_limit"}
    return {"allowed": True, "reason": ""}


def shareable(text: str) -> str:
    """Refuse (never rewrite) text that would carry private data out of the Brain."""
    if secret_findings(text):
        raise ImprovementError("refused: the text holds a secret")
    if _PRIVATE.search(text):
        raise ImprovementError("refused: the text holds a phone number, an e-mail or a token")
    return text


def export_package(procedures: list[dict[str, str]], version: str) -> dict[str, Any]:
    items = [
        {"agent_slug": p["agent_slug"], "text": shareable(validate(p["text"]))} for p in procedures
    ]
    package = {"format": FORMAT, "version": VERSION, "eve": version, "procedures": items}
    return {**package, "package_hash": digest(package)}


def import_package(package: Any) -> list[dict[str, str]]:
    if (
        not isinstance(package, dict)
        or package.get("format") != FORMAT
        or package.get("version") != VERSION
    ):
        raise ImprovementError("not an Eve improvement package")
    body = {k: package[k] for k in ("format", "version", "eve", "procedures") if k in package}
    if package.get("package_hash") != digest(body):
        raise ImprovementError("the package is damaged (hash does not match)")
    items = package.get("procedures") or []
    if not isinstance(items, list) or len(items) > MAX_IMPORT:
        raise ImprovementError(f"at most {MAX_IMPORT} procedures per package")
    out = []
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != {"agent_slug", "text"}
            or not isinstance(item["agent_slug"], str)
            or not _SLUG.match(item["agent_slug"])
        ):
            raise ImprovementError("invalid procedure in the package")
        out.append({"agent_slug": item["agent_slug"], "text": shareable(validate(item["text"]))})
    return out


def _live_rows(session: Any) -> list[PointerColumns]:
    """Every overlay in use or being applied, all kinds."""
    out: list[PointerColumns] = []
    for model in POINTER_MODELS.values():
        out.extend(session.scalars(select(model).where(model.state.in_(("active", "applying")))))
    return out


class Library:
    def __init__(
        self,
        core: Core,
        procedures: Procedures,
        reconcile: Callable[[], None],
        signals: Callable[[], list[dict[str, Any]]],
        version: str,
    ) -> None:
        self.core = core
        self.procedures = procedures
        self.reconcile_all = reconcile
        self.signals = signals
        self.version = version

    def needs(self) -> list[dict[str, Any]]:
        return rank_needs(self.signals(), now=time.time())

    # -------------------------------------------------------------- refinement
    def steps(self, family: str, cycle: str) -> list[dict[str, Any]]:
        with self.core.read() as session:
            return [
                {
                    "changed": r.changed,
                    "evidence_ref": r.evidence_ref,
                    "owner_assigned": r.owner_assigned,
                    "created_at": r.created_at.isoformat(),
                }
                for r in session.scalars(
                    select(ImprovementRefinement)
                    .where(
                        ImprovementRefinement.family == family, ImprovementRefinement.cycle == cycle
                    )
                    .order_by(ImprovementRefinement.id)
                ).all()
            ]

    def record_step(
        self,
        family: str,
        cycle: str,
        *,
        changed: bool,
        evidence_ref: str = "",
        owner_assigned: bool = False,
        holdout_consumed: bool = False,
    ) -> dict[str, Any]:
        if not _FAMILY.match(family or "") or not _FAMILY.match(cycle or ""):
            raise ImprovementError("invalid family or cycle")
        steps = self.steps(family, cycle)
        used = {s["evidence_ref"] for s in steps if s["evidence_ref"]}
        new_evidence = bool(evidence_ref) and evidence_ref not in used
        decision = refinement_decision(
            steps,
            new_evidence=new_evidence,
            owner_assigned=owner_assigned,
            holdout_consumed=holdout_consumed,
        )
        if not decision["allowed"]:
            return decision
        with self.core.write() as session:
            session.add(
                ImprovementRefinement(
                    family=family,
                    cycle=cycle,
                    changed=bool(changed),
                    evidence_ref=evidence_ref[:80],
                    owner_assigned=bool(owner_assigned),
                )
            )
        return decision

    # ---------------------------------------------------------- export/import
    def export(self, procedure_ids: list[str], *, event_key: str, actor: str) -> dict[str, Any]:
        key = check_event_key(event_key)
        if not isinstance(procedure_ids, list) or not 1 <= len(procedure_ids) <= MAX_IMPORT:
            raise ImprovementError(f"choose 1 to {MAX_IMPORT} procedures")
        with self.core.read() as session:
            items = []
            for pid in procedure_ids:
                row = session.get(ImprovementProcedure, pid)
                if row is None:
                    raise NotFoundError("procedure not found")
                items.append({"agent_slug": row.agent_slug, "text": row.text})
        package = export_package(items, self.version)
        payload = {"ids": sorted(procedure_ids)}
        with self.core.write() as session:
            again = self.core.replay(session, key, "export", payload)
            if again is None:
                # Only the hash is kept: the procedures themselves stay in their own rows.
                self.core.record(
                    session,
                    key,
                    "export",
                    payload,
                    {"package_hash": package["package_hash"]},
                    actor,
                )
        return {"package_hash": package["package_hash"], "package": package}

    def import_(self, package: Any, *, event_key: str, actor: str) -> dict[str, Any]:
        key = check_event_key(event_key)
        items = import_package(package)
        staged = []
        for n, item in enumerate(items):
            try:
                row = self.procedures.stage(
                    item["agent_slug"],
                    item["text"],
                    source="import",
                    status="untested",
                    origin={"package_hash": package.get("package_hash", "")},
                    event_key=sub_key(key, str(n)),
                    actor=actor,
                )
                staged.append(
                    {
                        "agent_slug": item["agent_slug"],
                        "result": "staged",
                        "procedure_id": row["procedure_id"],
                    }
                )
            except Exception as exc:  # e.g. this Brain has no assistant with that name
                staged.append(
                    {
                        "agent_slug": item["agent_slug"],
                        "result": "skipped",
                        "reason": getattr(exc, "message", str(exc))[:200],
                    }
                )
        return {"items": staged}

    def imports(self) -> list[dict[str, Any]]:
        with self.core.read() as session:
            return [
                {
                    "procedure_id": r.id,
                    "agent_slug": r.agent_slug,
                    "status": r.status,
                    "origin": r.origin,
                    "created_at": r.created_at.isoformat(),
                }
                for r in session.scalars(
                    select(ImprovementProcedure)
                    .where(ImprovementProcedure.source == "import")
                    .order_by(ImprovementProcedure.created_at.desc())
                ).all()
            ]

    # -------------------------------------------------------------- governance
    def live(self) -> dict[str, Any]:
        self.reconcile_all()
        with self.core.read() as session:
            rows = _live_rows(session)
            grants = session.scalars(
                select(ImprovementAutoScope).where(ImprovementAutoScope.status == "active")
            ).all()
            top = [pointer_view(r) for r in rows if not r.bundle_id]
            return {
                "live": top,
                "count": len(top),
                "grants": len(grants),
                "policy": self.core.policy(),
            }

    def suspend_all(self, *, event_key: str, actor: str) -> dict[str, Any]:
        key = check_event_key(event_key)
        self.reconcile_all()
        payload: dict[str, Any] = {"suspend_all": True}
        with self.core.write() as session:
            again = self.core.replay(session, key, "suspend_all", payload)
            if again is not None:
                return again
            now = utcnow()
            rows = _live_rows(session)
            count = 0
            for row in sorted(rows, key=lambda r: r.kind != "bundle"):
                if row.state == "applying":
                    row.state, row.reason = "failed", "owner_pause"
                else:
                    row.state, row.reason = "suspended", "owner_pause"
                if row.canary_state == "canary":
                    row.canary_state = "ended"
                row.generation += 1
                row.updated_at = now
                if not row.bundle_id:
                    count += 1
            revoked = 0
            for grant in session.scalars(
                select(ImprovementAutoScope).where(ImprovementAutoScope.status == "active")
            ).all():
                grant.status, grant.generation = "revoked", grant.generation + 1
                revoked += 1
            result = {"suspended": count, "grants_revoked": revoked, "event": "governance_pause"}
            return self.core.record(session, key, "suspend_all", payload, result, actor)
