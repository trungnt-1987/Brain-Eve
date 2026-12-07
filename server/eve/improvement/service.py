# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One Brain's "Cải tiến có kiểm chứng" (v0.0.3 Đợt 5, part 5H): every part wired together.

See ADR 0026. Nothing here starts on its own: no Model call happens unless the owner presses
"So sánh" or "Eve viết giúp"; listing, capture and apply are code only.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from eve.core.db import Database
from eve.improvement.blobs import Blobs
from eve.improvement.bundles import Bundles
from eve.improvement.cases import Cases
from eve.improvement.core import Core
from eve.improvement.experiments import Experiments
from eve.improvement.library import Library
from eve.improvement.models import ImprovementExperiment
from eve.improvement.pointers import SkillPointers
from eve.improvement.procedures import Procedures
from eve.improvement.routing import Routing
from eve.improvement.targets import Targets
from eve.improvement.teams import TeamTrials, Transfers
from eve.providers.registry import ProviderRegistry
from eve.security.vault import Vault
from eve.skills.finder import SkillFinder


class Improvement:
    def __init__(
        self,
        db: Database,
        root: Path,
        blobs: Blobs,
        vault: Vault,
        registry: ProviderRegistry,
        finder: SkillFinder,
        *,
        is_system_skill: Callable[[str], bool],
        skill_enabled: Callable[[str], bool],
        agent_text: Callable[[str], str | None],
        memory_text: Callable[[str], str],
        team: Callable[[str], dict[str, Any] | None],
        member: Callable[[str], dict[str, Any] | None],
        acceptance: Callable[[str, str], Any],
        version: str,
    ) -> None:
        self.core = Core(
            db,
            root,
            blobs,
            vault,
            is_system_skill=is_system_skill,
            skill_enabled=skill_enabled,
        )
        self.targets = Targets(self.core)
        self.cases = Cases(self.core)
        self.experiments = Experiments(self.core, self.cases, registry)
        self.skills = SkillPointers(
            self.core, self.experiments, lambda slug: agent_text(slug) is not None
        )
        self.experiments.after_report = self.skills.auto_apply_for_report
        self.routing = Routing(self.core, finder)
        self.procedures = Procedures(self.core, agent_text, memory_text)
        self.bundles = Bundles(self.core, self.skills, self.procedures)
        self.teams = TeamTrials(self.core, self.procedures, team, member, acceptance)
        self.transfers = Transfers(self.core, self.procedures)
        self.library = Library(self.core, self.procedures, self.reconcile, self.signals, version)

    def reconcile(self) -> None:
        self.bundles.reconcile()  # skills and procedures first
        self.routing.reconcile()

    # ------------------------------------------------------------- read hooks
    def skill_text(self, slug: str, agent_slug: str, conversation_id: str) -> str | None:
        return self.skills.effective(slug, agent_slug, conversation_id)

    def procedure_block(
        self, agent_slug: str, surface: str, started_at: datetime | None = None
    ) -> str:
        return self.procedures.block(agent_slug, surface, started_at)

    def main_descriptions(self) -> dict[str, str]:
        return self.routing.main_descriptions()

    # ---------------------------------------------------------------- signals
    def signals(self) -> list[dict[str, Any]]:
        """Signals the M8 ranking accepts: open experiments (the owner asked) and mistakes
        that learning from mistakes judged in two or more separate pieces of work."""
        from eve.learning.models import AutoMistake

        out: list[dict[str, Any]] = []
        with self.core.read() as session:
            for row in session.scalars(
                select(ImprovementExperiment).where(ImprovementExperiment.status != "closed")
            ).all():
                out.append(
                    {
                        "family": f"experiment:{row.id}",
                        "source": "owner_request",
                        "independent_tasks": 1,
                        "last_at": row.updated_at.timestamp(),
                    }
                )
            for kind, slug, episodes, last in session.execute(
                select(
                    AutoMistake.kind,
                    AutoMistake.slug,
                    func.count(func.distinct(AutoMistake.episode_id)),
                    func.max(AutoMistake.created_at),
                ).group_by(AutoMistake.kind, AutoMistake.slug)
            ).all():
                out.append(
                    {
                        "family": f"{kind}:{slug}"[:80],
                        "source": "repeated_failure",
                        "independent_tasks": int(episodes),
                        "last_at": last.timestamp() if last else 0.0,
                    }
                )
        return out
