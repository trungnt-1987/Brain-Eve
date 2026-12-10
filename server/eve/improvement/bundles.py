# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M6: a skill change and a procedure for one assistant, applied and reverted together (like
ma_nguon-mau's improvement_bundle).

* Exactly two members of different kinds: a skill candidate (served in the assistant's own
  chat, M2E) and a procedure of the same assistant used in its own chat only (``dm``).
* All or nothing: a member is served only while the bundle is active and every member still
  holds. Reverting one member alone is refused; if a member stops another way, the other
  stops serving at once and the next reconcile suspends the bundle (``member_unavailable``)
  and reverts the rest.
* A bundle stuck in ``applying`` for more than 120 seconds (a crash half way) is marked
  ``failed`` (``interrupted``) and whatever it applied is reverted.
* Evidence is always ``manual_trial``: a bundle has no comparison of its own, and it does not
  inherit its members' results (:func:`attribution`).
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select

from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from eve.improvement.core import Core, check_event_key, check_slug, generation, new_id, sub_key
from eve.improvement.models import (
    POINTER_MODELS,
    ImprovementBundleActivation,
    ImprovementProcedure,
    get_pointer,
)
from eve.improvement.pointers import SkillPointers, pointer_view
from eve.improvement.procedures import Procedures

STUCK_SECONDS = 120


def attribution(arms: dict[str, str]) -> dict[str, str]:
    """Pure report over arms the owner ran ("base", "skill", "procedure", "bundle" -> result
    pass/fail). With only base and the whole bundle, the parts are ``confounded``; good alone
    but bad together is ``conflict``."""
    out: dict[str, str] = {}
    if set(arms) <= {"base", "bundle"}:
        return {
            "skill": "confounded",
            "procedure": "confounded",
            "bundle": arms.get("bundle", "unknown"),
        }
    for part in ("skill", "procedure"):
        out[part] = arms.get(part, "untested")
    bundle = arms.get("bundle", "untested")
    if bundle == "fail" and out["skill"] == "pass" and out["procedure"] == "pass":
        bundle = "conflict"
    out["bundle"] = bundle
    return out


class Bundles:
    def __init__(self, core: Core, skills: SkillPointers, procedures: Procedures) -> None:
        self.core = core
        self.skills = skills
        self.procedures = procedures

    def listing(self, agent_slug: str | None = None) -> list[dict[str, Any]]:
        self.reconcile()
        with self.core.read() as session:
            query = select(ImprovementBundleActivation)
            if agent_slug:
                query = query.where(ImprovementBundleActivation.agent_slug == agent_slug)
            return [
                pointer_view(r)
                for r in session.scalars(
                    query.order_by(ImprovementBundleActivation.created_at.desc())
                ).all()
            ]

    def apply(
        self,
        agent_slug: str,
        candidate_id: str,
        procedure_id: str,
        *,
        owner_confirmed: bool,
        event_key: str,
        actor: str,
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        check_slug(agent_slug)
        if owner_confirmed is not True:
            raise PermissionDeniedError("read both parts and confirm")
        payload = {"agent": agent_slug, "candidate": candidate_id, "procedure": procedure_id}
        with self.core.write() as session:
            again = self.core.replay(session, key, "bundle", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            proc = session.get(ImprovementProcedure, procedure_id)
            if proc is None or proc.agent_slug != agent_slug:
                raise ConflictError("the procedure belongs to another assistant")
            if (
                session.scalars(
                    select(ImprovementBundleActivation).where(
                        ImprovementBundleActivation.agent_slug == agent_slug,
                        ImprovementBundleActivation.state.in_(("active", "applying")),
                    )
                ).first()
                is not None
            ):
                raise ConflictError("this assistant already has a bundle: revert it first")
            bundle = ImprovementBundleActivation(
                id=new_id("ibd"),
                kind="bundle",
                agent_slug=agent_slug,
                state="applying",
                scope={"members": {}},
                heartbeat=time.time(),
                evidence_level="manual_trial",
                evidence={"business_eligibility": "unverified", "owner_confirmed": True},
            )
            session.add(bundle)
            bundle_id = bundle.id
        members: dict[str, str] = {}
        try:
            skill = self.skills.apply(
                candidate_id,
                agent_slug,
                event_key=sub_key(key, "skill"),
                actor=actor,
                bundle_id=bundle_id,
            )
            members["skill"] = skill["pointer_id"]
            self._beat(bundle_id)
            procedure = self.procedures.apply(
                procedure_id,
                ["dm"],
                owner_confirmed=True,
                event_key=sub_key(key, "procedure"),
                actor=actor,
                bundle_id=bundle_id,
            )
            members["procedure"] = procedure["pointer_id"]
        except Exception:
            self._unwind(bundle_id, members, "failed", "member_apply_failed", actor)
            raise
        with self.core.write() as session:
            row = session.get(ImprovementBundleActivation, bundle_id)
            if row is None or row.state != "applying":
                lost = True
            else:
                lost = False
                row.state, row.scope = "active", {"members": members}
                row.generation += 1
                row.updated_at = utcnow()
                result = pointer_view(row)
                self.core.record(session, key, "bundle", payload, result, actor)
        if lost:  # reconcile took it over (stuck): undo what we did
            self._unwind(bundle_id, members, "failed", "interrupted", actor)
            raise ConflictError("the bundle was interrupted")
        return result

    def _beat(self, bundle_id: str) -> None:
        with self.core.write() as session:
            row = session.get(ImprovementBundleActivation, bundle_id)
            if row is None or row.state != "applying":
                raise ConflictError("the bundle was interrupted")
            row.heartbeat = time.time()

    def _unwind(
        self, bundle_id: str, members: dict[str, str], state: str, reason: str, actor: str
    ) -> None:
        with self.core.write() as session:
            row = session.get(ImprovementBundleActivation, bundle_id)
            if row is not None and row.state in ("applying", "active"):
                row.state, row.reason = state, reason
                row.generation += 1
                row.updated_at = utcnow()
            for pointer_id in members.values():
                member = get_pointer(session, pointer_id)
                if member is not None and member.state == "active":
                    member.state, member.reason = "reverted", f"bundle_{reason}"
                    member.generation += 1
                    member.updated_at = utcnow()

    def revert(
        self, bundle_id: str, *, expected_generation: int, event_key: str, actor: str
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        generation(expected_generation)
        payload = {"bundle_id": bundle_id, "expected_generation": expected_generation}
        with self.core.write() as session:
            again = self.core.replay(session, key, "revert_bundle", payload)
            if again is not None:
                return again
            row = session.get(ImprovementBundleActivation, bundle_id)
            if row is None or row.kind != "bundle":
                raise NotFoundError("not found")
            if row.state != "active" or row.generation != expected_generation:
                raise ConflictError("it changed in another tab")
            members = dict(row.scope.get("members") or {})
            row.state, row.reason = "reverted", "owner"
            row.generation += 1
            row.updated_at = utcnow()
            for pointer_id in members.values():
                member = get_pointer(session, pointer_id)
                if member is not None and member.state == "active":
                    member.state, member.reason = "reverted", "bundle_reverted"
                    member.generation += 1
                    member.updated_at = utcnow()
            result = pointer_view(row)
            return self.core.record(session, key, "revert_bundle", payload, result, actor)

    def reconcile(self) -> list[str]:
        """Suspend a bundle a member left; fail one stuck applying; revert what remains."""
        self.skills.reconcile()
        self.procedures.reconcile()
        out = []
        now = time.time()
        with self.core.write() as session:
            for row in session.scalars(
                select(ImprovementBundleActivation).where(
                    ImprovementBundleActivation.state.in_(("active", "applying")),
                )
            ).all():
                if row.state == "applying":
                    if now - row.heartbeat <= STUCK_SECONDS:
                        continue
                    state, reason = "failed", "interrupted"
                    members = [
                        member
                        for kind in ("skill", "procedure")
                        for member in session.scalars(
                            select(POINTER_MODELS[kind]).where(
                                POINTER_MODELS[kind].bundle_id == row.id
                            )
                        ).all()
                    ]
                else:
                    found = [
                        get_pointer(session, pid)
                        for pid in (row.scope.get("members") or {}).values()
                    ]
                    members = [m for m in found if m is not None]
                    if all(m is not None and m.state == "active" for m in members):
                        continue
                    state, reason = "suspended", "member_unavailable"
                row.state, row.reason = state, reason
                row.generation += 1
                row.updated_at = utcnow()
                for member in members:
                    if member is not None and member.state == "active":
                        member.state, member.reason = "reverted", f"bundle_{reason}"
                        member.generation += 1
                        member.updated_at = utcnow()
                out.append(row.id)
        return out
