# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A team's quality policy and its default acceptance template (v0.0.3 Đợt 4, 4E; owner
table 7 E4, written from ma_nguon-mau's team quality store).

* **Policy** (off by default): when on, every job of the team has an acceptance contract,
  from the team's template or, without one, "the owner confirms the result message". Cost is
  only observed (``cost_behavior`` is always ``observe_only``): Eve never picks a cheaper
  Model or skips a check to save money. Turning it on asks once what happens to the turn
  limit the team already has: ``retain`` keeps it, ``observe`` lets jobs the owner gave run
  past it (a limit the owner saves after turning the policy on applies again). A reference
  amount in USD can be noted; going over it only shows a note.
* **Template**: versioned, a saved version is never changed; saving needs the version the
  owner was looking at (compare-and-set). A job's contract keeps the version it came from.
* **Usage**: Model calls and tokens of a job or a team, as the Models reported them.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.teams.acceptance import (
    AcceptanceService,
    clean_criteria,
    clean_fix_rounds,
    clean_outputs,
)
from eve.teams.models import (
    Team,
    TeamJob,
    TeamQualityPolicy,
    TeamQualityPolicyHistory,
    TeamQualityTemplate,
    TeamTurn,
)

#: Limits the "observe" choice lets an owner's job run past (like the sample: turns only).
OBSERVED_CAPS = ("task_turns",)
MIGRATIONS = ("retain", "observe")
DEFAULT_POLICY: dict[str, Any] = {
    "enabled": False,
    "cost_behavior": "observe_only",
    "limit_migration": "retain",
    "reference_usd": None,
    "limit_migration_selected": False,
}
OPEN = ("queued", "running", "blocked")


class QualityError(EveError):
    code = "invalid_quality"
    status_code = 422


class QualityService:
    """Policy, template and usage of the teams of one Brain."""

    def __init__(
        self,
        db: Database,
        teams: Any,
        acceptance: AcceptanceService,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self.teams = teams
        self.acceptance = acceptance
        self._clock = clock

    # ------------------------------------------------------------------ policy
    @staticmethod
    def _body(session: Any, team_id: str) -> dict[str, Any]:
        row = session.get(TeamQualityPolicy, team_id)
        out = dict(DEFAULT_POLICY)
        if row is not None:
            out.update(row.body or {})
        return out

    def enabled(self, session: Any, team_id: str) -> bool:
        return bool(self._body(session, team_id).get("enabled"))

    def _team(self, session: Any, team_id: str) -> Team:
        team: Team | None = session.get(Team, team_id)
        if team is None:
            raise NotFoundError("team not found")
        return team

    def policy(self, team_id: str) -> dict[str, Any]:
        with self._db.session() as session:
            self._team(session, team_id)
            return self._public(self._body(session, team_id))

    @staticmethod
    def _public(body: dict[str, Any]) -> dict[str, Any]:
        out = {k: body.get(k) for k in DEFAULT_POLICY}
        out["limit_migrated_at"] = body.get("limit_migrated_at")
        out["explicit_caps"] = list(body.get("explicit_caps") or [])
        return out

    def set_policy(self, team_id: str, body: Any, *, actor: str) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise QualityError("chính sách không hợp lệ")
        if "enabled" in body and not isinstance(body["enabled"], bool):
            raise QualityError("trạng thái phải là bật hoặc tắt")
        if body.get("cost_behavior", "observe_only") != "observe_only":
            raise QualityError("chi phí chỉ dùng để theo dõi")
        if "limit_migration" in body and body["limit_migration"] not in MIGRATIONS:
            raise QualityError("cách áp dụng trần lượt không hợp lệ")
        if "reference_usd" in body:
            value = body["reference_usd"]
            ok = value is None or (
                not isinstance(value, bool)
                and isinstance(value, int | float)
                and math.isfinite(value)
                and 0 <= value <= 1_000_000_000
            )
            if not ok:
                raise QualityError("mức tham khảo phải là số không âm")
        root = self.acceptance._root()
        template = self.template(team_id)
        now = self._clock()
        added = 0
        with self._db.session() as session:
            # A write first: the transaction holds the write lock before it reads the policy,
            # so two saves at once never lose each other's change (review L1).
            session.execute(update(Team).where(Team.id == team_id).values(rev=Team.rev))
            team = self._team(session, team_id)
            if team.status != "active":
                raise ConflictError("the team is archived")
            old = self._body(session, team_id)
            if body.get("enabled") and not old["enabled"] and "limit_migration" not in body:
                raise QualityError(
                    "chọn một lần cách áp dụng trần lượt hiện có trước khi bật",
                    error="limit_migration_required",
                )
            out = dict(old)
            out.update(
                {k: body[k] for k in ("enabled", "limit_migration", "reference_usd") if k in body}
            )
            out["cost_behavior"] = "observe_only"
            out["limit_migration_selected"] = bool(
                old.get("limit_migration_selected") or "limit_migration" in body
            )
            if out["enabled"] and (
                not old["enabled"] or out["limit_migration"] != old["limit_migration"]
            ):
                # Limits the owner saves from now on apply again (sample: owner_caps_after).
                out["limit_migrated_at"] = now.isoformat()
                out["explicit_caps"] = []
            row = session.get(TeamQualityPolicy, team_id)
            if row is None:
                session.add(TeamQualityPolicy(team_id=team_id, body=out, updated_at=now))
            else:
                row.body, row.updated_at = out, now
            session.add(
                TeamQualityPolicyHistory(team_id=team_id, body=out, actor=actor[:90], at=now)
            )
            if out["enabled"] and not old["enabled"]:
                jobs = session.scalars(
                    select(TeamJob).where(TeamJob.team_id == team_id, TeamJob.status.in_(OPEN))
                ).all()
                for job in jobs:
                    added += int(self.acceptance.ensure_contract(session, job, template, root=root))
            if out["enabled"] != old["enabled"]:
                self.teams.add_message(
                    session,
                    team_id,
                    "system",
                    "Đã bật nghiệm thu mặc định cho mọi việc của team."
                    if out["enabled"]
                    else "Đã tắt nghiệm thu mặc định.",
                    kind="system",
                )
        self.teams._audit.record(
            "team.quality",
            "success",
            actor=actor,
            target=team_id,
            details={
                "action": "policy",
                "enabled": out["enabled"],
                "limit_migration": out["limit_migration"],
                "contracts_added": added,
            },
        )
        return self._public(out)

    # ------------------------------------------------------------------ template
    @staticmethod
    def _template_of(row: TeamQualityTemplate | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return dict(row.body or {}, version=row.version, created_at=row.created_at, actor=row.actor)

    def _latest(self, session: Any, team_id: str) -> TeamQualityTemplate | None:
        row: TeamQualityTemplate | None = session.scalar(
            select(TeamQualityTemplate)
            .where(TeamQualityTemplate.team_id == team_id)
            .order_by(TeamQualityTemplate.version.desc())
            .limit(1)
        )
        return row

    def template(self, team_id: str) -> dict[str, Any] | None:
        with self._db.session() as session:
            self._team(session, team_id)
            return self._template_of(self._latest(session, team_id))

    def set_template(self, team_id: str, body: Any, *, actor: str) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise QualityError("mẫu không hợp lệ")
        expected = body.get("expected_version")
        if isinstance(expected, bool) or not isinstance(expected, int):
            raise QualityError("cần phiên bản mẫu đang xem", error="expected_version_required")
        criteria = clean_criteria(body.get("criteria"))
        sources = clean_outputs(body.get("source_refs"))
        for item in sources:
            item.pop("sha256", None)  # pinned when a job takes the template, never typed in
        out: dict[str, Any] = {
            "criteria": criteria,
            "fix_rounds": clean_fix_rounds(body.get("fix_rounds")),
            "expected_outputs": clean_outputs(body.get("expected_outputs")),
            "source_refs": sources,
        }
        now = self._clock()
        try:
            with self._db.session() as session:
                team = self._team(session, team_id)
                if team.status != "active":
                    raise ConflictError("the team is archived")
                latest = self._latest(session, team_id)
                version = latest.version if latest is not None else 0
                if expected != version:
                    raise ConflictError(
                        "the template was changed meanwhile, reload", error="version_conflict"
                    )
                row = TeamQualityTemplate(
                    team_id=team_id, version=version + 1, body=out, actor=actor[:90], created_at=now
                )
                session.add(row)
                session.flush()
                saved = self._template_of(row)
        except IntegrityError as exc:  # two saves of the same version at once
            raise ConflictError(
                "the template was changed meanwhile, reload", error="version_conflict"
            ) from exc
        self.teams._audit.record(
            "team.quality",
            "success",
            actor=actor,
            target=team_id,
            details={
                "action": "template",
                "version": version + 1,
                "criteria": len(criteria),
                "commands": sum(1 for c in criteria if c["kind"] == "command_ok"),
            },
        )
        return saved or {}

    # ------------------------------------------------------------------ hooks
    def ensure(self, session: Any, job: TeamJob) -> bool:
        """A job just opened: it gets the team's contract when the policy is on."""
        if not self.enabled(session, job.team_id):
            return False
        template = self._template_of(self._latest(session, job.team_id))
        return self.acceptance.ensure_contract(session, job, template, root=self.acceptance._root())

    def caps_saved(self, session: Any, team_id: str, keys: list[str]) -> None:
        """The owner saved limits: under "observe" they apply again from now on."""
        row = session.get(TeamQualityPolicy, team_id)
        if row is None:
            return
        body = dict(row.body or {})
        if not body.get("enabled") or body.get("limit_migration") != "observe":
            return
        explicit = list(body.get("explicit_caps") or [])
        for key in keys:
            if key in OBSERVED_CAPS and key not in explicit:
                explicit.append(key)
        if explicit != list(body.get("explicit_caps") or []):
            body["explicit_caps"] = explicit
            row.body = body

    def job_caps(self, session: Any, job: TeamJob, caps: dict[str, Any]) -> dict[str, Any]:
        """The team's limits for a job: under "observe" a job the owner gave runs past the
        turn limit that was there before the policy (sample: limits observed, not enforced)."""
        body = self._body(session, job.team_id)
        if (
            body.get("enabled")
            and body.get("limit_migration") == "observe"
            and job.opened_by == "owner"
        ):
            explicit = set(body.get("explicit_caps") or [])
            for key in OBSERVED_CAPS:
                if key not in explicit:
                    caps[key] = None
        return caps

    # ------------------------------------------------------------------ usage
    def usage(self, team_id: str, job_id: int | None = None) -> dict[str, Any]:
        """Model calls and tokens of a job (or the whole team), split by role. Money is not
        known in Eve (no price list): it is shown as not measured, like the sample does when
        a provider reports none."""
        with self._db.session() as session:
            self._team(session, team_id)
            q = select(
                TeamTurn.role,
                func.count(),
                func.sum(TeamTurn.requests),
                func.sum(TeamTurn.tokens_in),
                func.sum(TeamTurn.tokens_out),
                func.max(TeamTurn.estimated),
                func.count(TeamTurn.engine_at),
            ).where(TeamTurn.team_id == team_id, TeamTurn.status.not_in(("queued", "refunded")))
            if job_id is not None:
                q = q.where(TeamTurn.job_id == job_id)
            rows = session.execute(q.group_by(TeamTurn.role)).all()
            reference = self._body(session, team_id).get("reference_usd")
        roles: dict[str, dict[str, int]] = {}
        partial = False
        for role, attempts, requests, tin, tout, estimated, called in rows:
            roles[str(role)] = {
                "attempts": int(attempts or 0),
                "requests": int(requests or 0),
                "tokens_in": int(tin or 0),
                "tokens_out": int(tout or 0),
            }
            partial = partial or bool(estimated) or int(requests or 0) < int(called or 0)
        total = {
            k: sum(r[k] for r in roles.values())
            for k in ("attempts", "requests", "tokens_in", "tokens_out")
        }
        return {
            **total,
            "roles": roles,
            "money": {
                "reported_usd": None,
                "estimated_usd": None,
                "subscription_equivalent_usd": None,
            },
            "coverage": {"status": "partial" if partial or not rows else "observed"},
            "reference_usd": reference,
        }

    # ------------------------------------------------------------------ cleanup
    def forget_team(self, session: Any, team_id: str) -> None:
        for model in (TeamQualityTemplate, TeamQualityPolicyHistory, TeamQualityPolicy):
            session.execute(delete(model).where(model.team_id == team_id))


__all__ = ["QualityError", "QualityService"]
