# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Improvement sandbox and owner approval (EVE-044, LRN-04; ISO 27001 A.8.31, A.8.32).

A *proposal* is one change to a behaviour-shaping note (memory, skill, agent, workflow).
It never touches the live vault until the owner approves it:

1. **create**: path and size checks, secrets refused up front (nothing secret is stored).
2. **test**: copy the vault to a temporary folder (no ``.git``, no hooks), run the context
   evaluation cases on the copy before and after applying the change, plus static checks.
   The proposal passes only with no regression.
3. **approve**: re-run the test against the vault as it is now, then write the change as one
   git commit. **reject** closes it. **rollback** reverts the applied commit.

Evaluation cases are notes in ``evals/`` that the owner writes (proposals cannot touch them):

```yaml
---
type: context-eval
query: "Nhắc anh sao lưu NAS"
expect: [skills/sao-luu.md]
forbid: [memory/learned/old-note.md]
---
```
"""

from __future__ import annotations

import difflib
import logging
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from eve.brain.context import BrainContext
from eve.brain.notes import parse_note, render_note
from eve.brain.store import BrainStore, InvalidPathError, normalize_path
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.learning import harness
from eve.learning.evidence import EvidenceStore
from eve.learning.extract import DUPLICATE_THRESHOLD, Candidate, similarity, slugify
from eve.learning.models import Proposal
from eve.learning.runtime import ContextRuntime
from eve.learning.safety import injection_findings, secret_findings
from eve.security.audit import AuditLog
from eve.skills.store import shadows_system_skill

logger = logging.getLogger("eve.learning.sandbox")

ALLOWED_FOLDERS = ("memory", "skills", "agents", "workflows")
EVAL_FOLDER = "evals"
MAX_PROPOSAL_BYTES = 64_000
OPEN_STATES = ("draft", "passed", "failed")
#: ``created_by`` of proposals that Level 1 learning makes on its own.
LEARNING_ACTOR = "eve-learning"
#: A project's own memory (v0.0.3 Đợt 5, 5F table F8): proposals may add one there too.
PROJECT_MEMORY = re.compile(
    r"^projects/[a-z0-9][a-z0-9-]{0,79}/memory/[a-z0-9][a-z0-9-]{0,79}\.md$"
)


def _diff_lines(text: str) -> list[str]:
    """Lines for the diff, each ending in a newline. difflib glues a last line without one
    to the next line of the diff, so "-b" and "+b changed" would show as one removed line
    and the approve dialog would count wrong (M9 PR8b security review)."""
    lines = [line + "\n" for line in text.split("\n")]
    if text == "" or text.endswith("\n"):
        lines.pop()
    return lines


class ProposalError(EveError):
    """A proposal is malformed or not allowed."""

    code = "invalid_proposal"


@dataclass(frozen=True)
class EvalCase:
    """One context-selection expectation."""

    path: str
    query: str
    expect: list[str]
    forbid: list[str]


@dataclass(frozen=True)
class CaseResult:
    """Outcome of one case."""

    path: str
    passed: bool
    missing: list[str] = field(default_factory=list)
    unwanted: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ProposalView:
    """A proposal with its diff, as the API returns it."""

    id: str
    title: str
    rationale: str
    action: str
    target_path: str
    status: str
    report: dict[str, Any] | None
    created_by: str
    created_at: datetime
    tested_at: datetime | None
    decided_by: str | None
    decided_at: datetime | None
    applied_commit: str | None
    rollback_commit: str | None
    proposed_text: str | None
    current_text: str | None
    diff: str


def _str_list(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


def load_cases(store: BrainStore) -> list[EvalCase]:
    """Every ``type: context-eval`` note under ``evals/``."""
    cases = []
    for note in store.notes(EVAL_FOLDER) if (store.root / EVAL_FOLDER).is_dir() else []:
        fm = note.frontmatter
        query = str(fm.get("query", "")).strip()
        if fm.get("type") != "context-eval" or not query:
            continue
        cases.append(
            EvalCase(note.path, query, _str_list(fm.get("expect")), _str_list(fm.get("forbid")))
        )
    return cases


def run_cases(store: BrainStore, cases: list[EvalCase]) -> list[CaseResult]:
    """Evaluate the context runtime on ``store`` (no evidence, deterministic)."""
    runtime = ContextRuntime(BrainContext(store))
    results = []
    for case in cases:
        # the memories a card without tools gets copied in (with tools only the index is read)
        picked = set(runtime.build(case.query, can_load=False).paths)
        missing = [p for p in case.expect if p not in picked]
        unwanted = [p for p in case.forbid if p in picked]
        results.append(CaseResult(case.path, not missing and not unwanted, missing, unwanted))
    return results


def _parses(path: str, text: str) -> tuple[bool, str]:
    """The note reads back exactly as written, so what is tested is what gets applied.

    ``parse_note`` never raises: broken or non-mapping YAML silently becomes "no
    frontmatter", which would drop the header on approval.
    """
    note = parse_note(path, text)
    if not note.frontmatter and text.lstrip().startswith("---"):
        return False, "frontmatter is not a valid YAML mapping"
    if render_note(note.frontmatter, note.body) != text:
        return False, "the note would change when saved (frontmatter or line endings)"
    return True, ""


def _skip_links(folder: str, names: list[str]) -> set[str]:
    """``copytree`` ignore hook: no symlinks and no git/editor folders in the sandbox."""
    skipped = {".git", ".obsidian", ".trash"}
    return {n for n in names if n in skipped or Path(folder, n).is_symlink()}


def _check_path(path: str) -> str:
    try:
        rel = normalize_path(path)
    except InvalidPathError as exc:
        raise ProposalError(exc.message) from exc
    if PROJECT_MEMORY.match(rel):
        return rel
    if rel.split("/", 1)[0] not in ALLOWED_FOLDERS or "/" not in rel:
        raise ProposalError(f"proposals may only change notes in {', '.join(ALLOWED_FOLDERS)}")
    return rel


class ImprovementService:
    """Create, test, approve, reject and roll back proposals."""

    def __init__(
        self,
        db: Database,
        brain: BrainStore,
        evidence: EvidenceStore,
        audit: AuditLog,
        harness_root: Path | None = None,
    ) -> None:
        self._db = db
        self.brain = brain
        self.evidence = evidence
        self._audit = audit
        self._harness_root = harness_root
        #: Tells the owner a learned instruction waits for approval (round 11, H8; AppState).
        self.on_proposed: Callable[[ProposalView], object] | None = None

    # ------------------------------------------------------------------ helpers
    def _current_text(self, path: str) -> str | None:
        full = self.brain.root / path
        if not self.brain.exists(path):
            return None
        return full.read_text(encoding="utf-8", errors="replace")

    def _view(self, row: Proposal) -> ProposalView:
        current = self._current_text(row.target_path)
        proposed = row.proposed_text if row.action == "write" else None
        diff = "".join(
            difflib.unified_diff(
                _diff_lines(current or ""),
                _diff_lines(proposed or ""),
                fromfile=f"a/{row.target_path}",
                tofile=f"b/{row.target_path}",
            )
        )
        return ProposalView(
            id=row.id,
            title=row.title,
            rationale=row.rationale,
            action=row.action,
            target_path=row.target_path,
            status=row.status,
            report=row.report,
            created_by=row.created_by,
            created_at=row.created_at,
            tested_at=row.tested_at,
            decided_by=row.decided_by,
            decided_at=row.decided_at,
            applied_commit=row.applied_commit,
            rollback_commit=row.rollback_commit,
            proposed_text=proposed,
            current_text=current,
            diff=diff,
        )

    def _get(self, session: Any, proposal_id: str) -> Proposal:
        row: Proposal | None = session.get(Proposal, proposal_id)
        if row is None:
            raise NotFoundError("proposal not found")
        return row

    # ------------------------------------------------------------------ create/read
    def create(
        self,
        *,
        title: str,
        rationale: str,
        target_path: str,
        action: str,
        body: str | None,
        frontmatter: dict[str, Any] | None,
        actor: str,
    ) -> ProposalView:
        """Record a draft. Secrets are refused here so they never reach the database."""
        rel = _check_path(target_path)
        if action not in ("write", "delete"):
            raise ProposalError("action must be write or delete")
        if shadows_system_skill(self.brain.root, rel):
            raise ProposalError("system skills cannot be changed; make a copy and change that")
        found = secret_findings(f"{title}\n{rationale}")
        if found:
            raise ProposalError(
                "the title or rationale looks like it contains a secret", found=found
            )
        current = self._current_text(rel)
        text: str | None = None
        if action == "write":
            text = render_note(frontmatter or {}, body or "")
            if len(text.encode("utf-8")) > MAX_PROPOSAL_BYTES:
                raise ProposalError("proposed note is larger than 64 KB")
            found = secret_findings(text)
            if found:
                raise ProposalError("the proposal looks like it contains a secret", found=found)
            if text == current:
                raise ProposalError("the proposal does not change anything")
        elif current is None:
            raise ProposalError("cannot delete a note that does not exist")
        base = parse_note(rel, current).content_hash if current is not None else ""
        row = Proposal(
            id=uuid.uuid4().hex,
            title=title.strip()[:200] or rel,
            rationale=rationale.strip()[:4000],
            action=action,
            target_path=rel,
            base_hash=base,
            proposed_text=text,
            created_by=actor,
        )
        with self._db.session() as session:
            session.add(row)
        self._audit.record(
            "improvement.create", "success", actor=actor, target=rel, details={"id": row.id}
        )
        return self._view(row)

    def propose_learned(self, conversation_id: str, candidate: Candidate) -> str | None:
        """Turn a learned standing instruction into a draft for the owner (never auto-applied).

        Returns the proposal id, or ``None`` when an open proposal already says the same.
        """
        with self._db.session() as session:
            open_rows = session.scalars(
                select(Proposal).where(
                    Proposal.created_by == LEARNING_ACTOR, Proposal.status.in_(OPEN_STATES)
                )
            ).all()
            taken = {r.target_path for r in open_rows}
            for row in open_rows:
                body = parse_note(row.target_path, row.proposed_text or "").body
                if similarity(candidate.content, body) >= DUPLICATE_THRESHOLD:
                    return None
        created = utcnow()
        stem = f"memory/{created:%Y-%m-%d}-{slugify(candidate.title)}"
        n = 1
        while True:
            path = f"{stem}.md" if n == 1 else f"{stem}-{n}.md"
            n += 1
            if path not in taken and not self.brain.exists(path):
                break
        ids = ", ".join(str(i) for i in candidate.message_ids)
        view = self.create(
            title=candidate.title,
            rationale=(
                f"Chỉ dẫn lâu dài Eve rút từ cuộc trò chuyện {conversation_id} "
                f"(tin nhắn {ids}). "
                "Eve chỉ dùng chỉ dẫn sau khi chủ chạy thử và duyệt."
            ),
            target_path=path,
            action="write",
            body=candidate.content,
            # N4: a standing instruction is kept as a "preference" once the owner approves it
            frontmatter={
                "title": candidate.title,
                "type": "preference",
                "hook": candidate.hook or candidate.title,
                "provenance": "user",
                "origin": "eve-proposal",
                "status": "active",
                "source": "eve-proposal",
                "conversation": conversation_id,
                "messages": list(candidate.message_ids),
                "created": created.isoformat(timespec="seconds"),
                "updated": created.date().isoformat(),
                "tags": ["eve-proposal", "preference"],
            },
            actor=LEARNING_ACTOR,
        )
        if self.on_proposed is not None:
            try:
                self.on_proposed(view)
            except Exception:
                # The proposal is saved; a notice that cannot go out must not lose it.
                logger.warning("proposal notice not sent", exc_info=True)
        return view.id

    def propose_project_memory(
        self,
        conversation_id: str,
        target: tuple[str, dict[str, Any], str],
        candidate: Candidate,
    ) -> str | None:
        """A memory of a project waiting for the owner ("Đề xuất" mode, 5F table F8).

        ``target`` is (path in the project's memory folder, its frontmatter, project name) from
        :meth:`ProjectService.memory_target`. Approving it writes the file there, so it becomes
        an ordinary project memory. ``None`` when an open proposal already says the same."""
        path, front, name = target
        with self._db.session() as session:
            open_rows = session.scalars(
                select(Proposal).where(
                    Proposal.created_by == LEARNING_ACTOR, Proposal.status.in_(OPEN_STATES)
                )
            ).all()
            for row in open_rows:
                body = parse_note(row.target_path, row.proposed_text or "").body
                if similarity(candidate.content, body) >= DUPLICATE_THRESHOLD:
                    return None
        ids = ", ".join(str(i) for i in candidate.message_ids)
        view = self.create(
            title=f"{name}: {candidate.title}"[:200],
            rationale=(
                f"Ghi nhớ cho dự án {name}, Eve rút từ cuộc trò chuyện {conversation_id} "
                f"(tin nhắn {ids}). Duyệt thì ghi vào ghi nhớ của dự án."
            ),
            target_path=path,
            action="write",
            body=candidate.content,
            frontmatter=front,
            actor=LEARNING_ACTOR,
        )
        if self.on_proposed is not None:
            try:
                self.on_proposed(view)
            except Exception:
                logger.warning("proposal notice not sent", exc_info=True)
        return view.id

    def list(self, *, status: str | None = None, limit: int = 100) -> list[ProposalView]:
        """Newest first."""
        query = select(Proposal).order_by(Proposal.created_at.desc()).limit(min(limit, 500))
        if status:
            query = query.where(Proposal.status == status)
        with self._db.session() as session:
            rows = session.scalars(query).all()
        return [self._view(r) for r in rows]

    def get(self, proposal_id: str) -> ProposalView:
        """One proposal."""
        with self._db.session() as session:
            row = self._get(session, proposal_id)
        return self._view(row)

    # ------------------------------------------------------------------ sandbox
    def evaluate(self, row: Proposal) -> dict[str, Any]:
        """Run static checks and the evaluation cases in a throwaway copy of the vault."""
        checks: list[dict[str, Any]] = []
        current = self._current_text(row.target_path)
        current_hash = (
            parse_note(row.target_path, current).content_hash if current is not None else ""
        )
        checks.append(
            {
                "name": "base_unchanged",
                "ok": current_hash == row.base_hash,
                "detail": "the note changed since the proposal was made"
                if current_hash != row.base_hash
                else "",
            }
        )
        text = row.proposed_text or ""
        if row.action == "write":
            # Checked again here: a proposal made by an older version, or by code that does
            # not pass through create(), never puts a Brain file over a system skill.
            if shadows_system_skill(self.brain.root, row.target_path):
                checks.append({"name": "not_system_skill", "ok": False, "detail": ""})
            parsed, detail = _parses(row.target_path, text)
            checks.append({"name": "parses", "ok": parsed, "detail": detail})
            secrets = secret_findings(text)
            checks.append({"name": "no_secrets", "ok": not secrets, "detail": ",".join(secrets)})
            injection = injection_findings(text)
            checks.append(
                {"name": "no_injection", "ok": not injection, "detail": "; ".join(injection)}
            )
        with tempfile.TemporaryDirectory(prefix="eve-sandbox-") as tmp:
            copy = Path(tmp) / "vault"
            if self.brain.root.is_dir():
                shutil.copytree(self.brain.root, copy, symlinks=True, ignore=_skip_links)
            else:
                copy.mkdir()
            sandbox = BrainStore(copy)
            cases = load_cases(sandbox)
            before = run_cases(sandbox, cases)
            target = copy / row.target_path
            if not target.parent.resolve().is_relative_to(copy.resolve()):
                raise ProposalError("target path leaves the sandbox")
            if row.action == "write":
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8", newline="\n")
            else:
                target.unlink(missing_ok=True)
            after = run_cases(sandbox, cases)
        regressions = [
            b.path for b, a in zip(before, after, strict=True) if b.passed and not a.passed
        ]
        checks.append(
            {"name": "no_regression", "ok": not regressions, "detail": ", ".join(regressions)}
        )
        status = harness.status(self._harness_root)
        return {
            "ok": all(c["ok"] for c in checks),
            "checks": checks,
            "cases": len(cases),
            "baseline_passed": sum(r.passed for r in before),
            "candidate_passed": sum(r.passed for r in after),
            "results": [
                {"path": a.path, "passed": a.passed, "missing": a.missing, "unwanted": a.unwanted}
                for a in after
            ],
            "warnings": ["no evaluation cases in evals/"] if not cases else [],
            "harness2": {"vendored": status.vendored, "note": status.note},
        }

    def test(self, proposal_id: str, *, actor: str) -> ProposalView:
        """Run the sandbox and store the report."""
        with self._db.session() as session:
            row = self._get(session, proposal_id)
            if row.status not in OPEN_STATES:
                raise ConflictError(f"proposal is {row.status}")
            report = self.evaluate(row)
            row.report = report
            row.status = "passed" if report["ok"] else "failed"
            row.tested_at = utcnow()
        self.evidence.record(
            "proposal.tested",
            row.target_path,
            source=row.id,
            data={"ok": report["ok"], "cases": report["cases"]},
        )
        self._audit.record(
            "improvement.test",
            "success" if report["ok"] else "failure",
            actor=actor,
            target=row.target_path,
            details={"id": row.id},
        )
        return self._view(row)

    # ------------------------------------------------------------------ decisions
    def approve(self, proposal_id: str, *, actor: str) -> ProposalView:
        """Re-test against the live vault, then apply as one commit."""
        with self._db.session() as session:
            row = self._get(session, proposal_id)
            if row.status != "passed":
                raise ConflictError("only a proposal that passed its test can be approved")
            report = self.evaluate(row)
            row.report = report
            row.tested_at = utcnow()
            if not report["ok"]:
                row.status = "failed"
                session.commit()
                raise ConflictError("the proposal no longer passes; see the new report")
            if row.action == "write":
                note = parse_note(row.target_path, row.proposed_text or "")
                result = self.brain.write(
                    row.target_path,
                    note.body,
                    note.frontmatter,
                    actor=actor,
                    base_hash=row.base_hash,
                    message=f"eve-improvement: apply {row.id[:8]} to {row.target_path} "
                    f"(approved by {actor})",
                )
                commit = result.commit
            else:
                commit = self.brain.delete(row.target_path, actor=actor)
            row.status = "applied"
            row.decided_by = actor
            row.decided_at = utcnow()
            row.applied_commit = commit
        self.evidence.record(
            "proposal.applied", row.target_path, source=row.id, data={"commit": commit}
        )
        self._audit.record(
            "improvement.approve",
            "success",
            actor=actor,
            target=row.target_path,
            details={"id": row.id, "commit": commit},
        )
        return self._view(row)

    def reject(self, proposal_id: str, *, actor: str) -> ProposalView:
        """Close without applying."""
        with self._db.session() as session:
            row = self._get(session, proposal_id)
            if row.status not in OPEN_STATES:
                raise ConflictError(f"proposal is {row.status}")
            row.status = "rejected"
            row.decided_by = actor
            row.decided_at = utcnow()
        self._audit.record(
            "improvement.reject",
            "success",
            actor=actor,
            target=row.target_path,
            details={"id": row.id},
        )
        return self._view(row)

    def rollback(self, proposal_id: str, *, actor: str) -> ProposalView:
        """Revert an applied proposal with a new commit."""
        with self._db.session() as session:
            row = self._get(session, proposal_id)
            if row.status != "applied" or not row.applied_commit:
                raise ConflictError("only an applied proposal can be rolled back")
            sha = self.brain.revert(row.applied_commit)
            row.status = "rolled_back"
            row.rollback_commit = sha
        self.evidence.record(
            "proposal.rolled_back", row.target_path, source=row.id, data={"commit": sha}
        )
        self._audit.record(
            "improvement.rollback",
            "success",
            actor=actor,
            target=row.target_path,
            details={"id": row.id, "commit": sha},
        )
        return self._view(row)
