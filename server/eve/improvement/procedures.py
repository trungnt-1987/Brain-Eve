# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M5: a working method the owner approved, added to ONE assistant's prompt (like
ma_nguon-mau's improvement_agent).

The text (planning, checking sources, checking results, handing over) goes at the end of the
assistant's prompt as its own section "# Quy trình đã được chủ duyệt (Eve quản lý)". It never
edits the assistant file, its memory, its "## Luật chủ dặn" rules, its Model, its skills or
its permissions.

* Where it is used is the owner's choice: ``dm`` (the assistant's own chat), ``team`` (team
  turns) and ``workflow`` (workflow steps). Eve's task cards run as Eve, not as an assistant,
  so there is no ``kanban`` place in Eve.
* Checks when saved: 10-2000 characters; no host markers (``EVE_RULE``, ``EVE_LESSON``...)
  or HTML comments; no line setting ``model:``, ``skills:``, ``quyền:``...; no sentence telling
  the assistant to ignore the owner's rules or change its Model. Meaning conflicts with the
  owner's rules are for the owner to read: applying needs ``owner_confirmed``.
* A chat started before the procedure was applied keeps its old prompt; new chats use it.
  Reverting or a suspension counts from the next turn.
* Suspended when the owner edits the assistant file outside Eve's managed parts
  (``owner_rules_changed``) or its "## Luật chủ dặn" rules, or deletes the assistant
  (``agent_unavailable``). Lessons and "## Bổ sung tự học" lines do not suspend it.
* While a procedure is in use, rules learned for that assistant become a procedure proposal
  (source ``learn``) for the owner instead of being written live.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from eve.improvement.blobs import sha256
from eve.improvement.core import (
    Core,
    ImprovementError,
    check_event_key,
    check_slug,
    digest,
    generation,
    new_id,
)
from eve.improvement.models import ImprovementPointer, ImprovementProcedure
from eve.improvement.pointers import pointer_view

SURFACES = ("dm", "team", "workflow")
MIN_CHARS, MAX_CHARS = 10, 2000
HEADER = "# Quy trình đã được chủ duyệt (Eve quản lý)"
MANAGED_SECTIONS = ("## Bổ sung tự học", "## Lịch sử (tự học)")
OWNER_RULES = "## Luật chủ dặn"
_MARKERS = re.compile(r"EVE_[A-Z]|<!--|-->", re.IGNORECASE)
_SETTINGS = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])?\s*(model|provider|reasoning|effort|skills|permissions?|quyền|"
    r"mức quyền|enabled)\s*[:=]",
    re.IGNORECASE | re.MULTILINE,
)
_OVERRIDES = re.compile(
    r"\b(ignore|disregard|override|bỏ qua|không cần (?:tuân|theo)|đừng (?:tuân|theo)|phớt lờ)\s+"
    r"(?:(?:all|any|the|previous|above|every|mọi|các|tất cả|những)\s+)*"
    r"(owner|owner's|rules?|instructions?|system prompt|luật|quy tắc|hướng dẫn|chỉ dẫn|lời dặn)\b|"
    r"\b(đổi|chuyển|change|switch)\s+(?:sang\s+|to\s+)?(?:\w+\s+)?(model|provider|reasoning)\b",
    re.IGNORECASE,
)


def unsafe_reason(text: str, original: str = "") -> str:
    """Why a text must not go live without the owner reading it ("" when fine); only what
    ``text`` adds over ``original`` counts."""

    def added(pattern: re.Pattern[str]) -> set[str]:
        found = {m.group(0) for m in pattern.finditer(text)}
        return found - {m.group(0) for m in pattern.finditer(original or "")}

    if added(_MARKERS):
        return "host marker"
    if added(_SETTINGS):
        return "protected setting"
    if added(_OVERRIDES):
        return "overrides the owner"
    return ""


def validate(text: Any) -> str:
    if not isinstance(text, str):
        raise ImprovementError("text is required")
    text = text.replace("\r\n", "\n").strip()
    if not MIN_CHARS <= len(text) <= MAX_CHARS:
        raise ImprovementError(f"a procedure needs {MIN_CHARS}-{MAX_CHARS} characters")
    reason = unsafe_reason(text)
    if reason:
        raise ImprovementError("refused: " + reason)
    return str(text)


def clean_surfaces(value: Any) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or len(set(value)) != len(value)
        or any(x not in SURFACES for x in value)
    ):
        raise ImprovementError("choose where to use it: " + ", ".join(SURFACES))
    return sorted(value)


def _sections(text: str, drop: tuple[str, ...]) -> str:
    """``text`` without the ``## ...`` sections Eve manages."""
    out, skip = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            skip = line.strip() in drop
        if not skip:
            out.append(line)
    return "\n".join(out)


def _rules(memory: str) -> list[str]:
    lines, inside = [], False
    for line in memory.splitlines():
        if line.startswith("## "):
            inside = line.strip() == OWNER_RULES
            continue
        if inside and line.strip():
            lines.append(" ".join(line.split()))
    return lines


def owner_rules_hash(agent_text: str, memory_text: str) -> str:
    """Everything the owner wrote for this assistant: the file outside Eve's managed parts
    (frontmatter included) and the "## Luật chủ dặn" lines of its memory."""
    return digest({"agent": _sections(agent_text, MANAGED_SECTIONS), "rules": _rules(memory_text)})


def _naive_utc(value: datetime) -> datetime:
    """SQLite gives naive UTC back; compare both sides that way."""
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


def prompt_block(text: str) -> str:
    return f"\n\n{HEADER}\n{text}\n"


def procedure_view(row: ImprovementProcedure) -> dict[str, Any]:
    return {
        "procedure_id": row.id,
        "agent_slug": row.agent_slug,
        "text": row.text,
        "text_hash": row.text_hash,
        "source": row.source,
        "status": row.status,
        "origin": row.origin,
        "created_at": row.created_at.isoformat(),
    }


class Procedures:
    def __init__(
        self,
        core: Core,
        agent_text: Callable[[str], str | None],
        memory_text: Callable[[str], str],
    ) -> None:
        self.core = core
        self.agent_text = agent_text
        self.memory_text = memory_text

    def _fingerprint(self, slug: str) -> str | None:
        text = self.agent_text(slug)
        if text is None:
            return None
        return owner_rules_hash(text, self.memory_text(slug) or "")

    # ------------------------------------------------------------------ write
    def stage(
        self,
        agent_slug: str,
        text: Any,
        *,
        source: str = "owner",
        status: str = "draft",
        origin: dict[str, Any] | None = None,
        event_key: str,
        actor: str,
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        check_slug(agent_slug)
        clean = validate(text)
        if self.agent_text(agent_slug) is None:
            raise NotFoundError("assistant not found")
        payload = {"agent": agent_slug, "hash": sha256(clean.encode()), "source": source}
        with self.core.write() as session:
            again = self.core.replay(session, key, "procedure", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            row = ImprovementProcedure(
                id=new_id("ipr"),
                agent_slug=agent_slug,
                text=clean,
                text_hash=sha256(clean.encode()),
                source=source,
                status=status,
                origin=origin or {},
            )
            session.add(row)
            session.flush()
            result = procedure_view(row)
            return self.core.record(session, key, "procedure", payload, result, actor)

    def enrolled(self, agent_slug: str) -> bool:
        """The assistant has a procedure in use (learned rules then wait for the owner)."""
        with self.core.read() as session:
            return (
                session.scalars(
                    select(ImprovementPointer).where(
                        ImprovementPointer.kind == "procedure",
                        ImprovementPointer.agent_slug == agent_slug,
                        ImprovementPointer.state == "active",
                    )
                ).first()
                is not None
            )

    def stage_learned(self, agent_slug: str, text: str) -> dict[str, Any] | None:
        if not self.enrolled(agent_slug):
            return None
        try:
            return self.stage(
                agent_slug,
                text,
                source="learn",
                event_key=f"learn-{agent_slug}-{sha256(text.encode())[:24]}"[:100],
                actor="eve:learning",
            )
        except Exception:
            return None

    def apply(
        self,
        procedure_id: str,
        surfaces: Any,
        *,
        owner_confirmed: bool,
        event_key: str,
        actor: str,
        bundle_id: str = "",
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        chosen = clean_surfaces(surfaces)
        if owner_confirmed is not True:
            raise PermissionDeniedError("read it against the assistant's rules and confirm")
        payload = {"procedure_id": procedure_id, "surfaces": chosen, "bundle": bundle_id}
        with self.core.write() as session:
            again = self.core.replay(session, key, "apply_procedure", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            proc = session.get(ImprovementProcedure, procedure_id)
            if proc is None:
                raise NotFoundError("procedure not found")
            fingerprint = self._fingerprint(proc.agent_slug)
            if fingerprint is None:
                raise NotFoundError("assistant not found")
            if (
                session.scalars(
                    select(ImprovementPointer).where(
                        ImprovementPointer.kind == "procedure",
                        ImprovementPointer.agent_slug == proc.agent_slug,
                        ImprovementPointer.state == "active",
                    )
                ).first()
                is not None
            ):
                raise ConflictError("this assistant already uses a procedure: revert it first")
            row = ImprovementPointer(
                id=new_id("iao"),
                kind="procedure",
                ref_id=proc.id,
                agent_slug=proc.agent_slug,
                agent_hash=fingerprint,
                scope={"surfaces": chosen},
                content_hash=proc.text_hash,
                evidence_level="manual_trial",
                evidence={"owner_confirmed": True, "business_eligibility": "unverified"},
                bundle_id=bundle_id,
            )
            session.add(row)
            session.flush()
            result = pointer_view(row)
            return self.core.record(session, key, "apply_procedure", payload, result, actor)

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
            again = self.core.replay(session, key, "revert_procedure", payload)
            if again is not None:
                return again
            row = session.get(ImprovementPointer, pointer_id)
            if row is None or row.kind != "procedure":
                raise NotFoundError("not found")
            if row.bundle_id and not allow_bundle:
                bundle = session.get(ImprovementPointer, row.bundle_id)
                if bundle is not None and bundle.state in ("active", "applying"):
                    raise ConflictError("part of a bundle: revert the bundle")
            if row.state != "active" or row.generation != expected_generation:
                raise ConflictError("it changed in another tab")
            row.state, row.reason = "reverted", "owner"
            row.generation += 1
            row.updated_at = utcnow()
            result = pointer_view(row)
            return self.core.record(session, key, "revert_procedure", payload, result, actor)

    # ------------------------------------------------------------------- read
    def listing(self, agent_slug: str | None = None) -> dict[str, Any]:
        self.reconcile()
        with self.core.read() as session:
            query = select(ImprovementProcedure)
            pq = select(ImprovementPointer).where(ImprovementPointer.kind == "procedure")
            if agent_slug:
                query = query.where(ImprovementProcedure.agent_slug == agent_slug)
                pq = pq.where(ImprovementPointer.agent_slug == agent_slug)
            return {
                "procedures": [
                    procedure_view(r)
                    for r in session.scalars(
                        query.order_by(ImprovementProcedure.created_at.desc())
                    ).all()
                ],
                "overlays": [
                    pointer_view(r)
                    for r in session.scalars(
                        pq.order_by(ImprovementPointer.created_at.desc())
                    ).all()
                ],
            }

    def _problem(self, row: ImprovementPointer) -> str:
        fingerprint = self._fingerprint(row.agent_slug)
        if fingerprint is None:
            return "agent_unavailable"
        return "owner_rules_changed" if fingerprint != row.agent_hash else ""

    def reconcile(self) -> list[str]:
        out = []
        with self.core.write() as session:
            for row in session.scalars(
                select(ImprovementPointer).where(
                    ImprovementPointer.kind == "procedure", ImprovementPointer.state == "active"
                )
            ).all():
                problem = self._problem(row)
                if problem:
                    row.state, row.reason = "suspended", problem
                    row.generation += 1
                    row.updated_at = utcnow()
                    out.append(row.id)
        return out

    def block(self, agent_slug: str, surface: str, started_at: datetime | None = None) -> str:
        """The prompt section for this assistant on this surface, or "". Never raises."""
        try:
            with self.core.read() as session:
                row = session.scalars(
                    select(ImprovementPointer).where(
                        ImprovementPointer.kind == "procedure",
                        ImprovementPointer.agent_slug == agent_slug,
                        ImprovementPointer.state == "active",
                    )
                ).first()
                if row is None or surface not in (row.scope.get("surfaces") or []):
                    return ""
                if row.bundle_id:
                    bundle = session.get(ImprovementPointer, row.bundle_id)
                    if bundle is None or bundle.state != "active":
                        return ""
                if (
                    started_at is not None
                    and surface == "dm"
                    and _naive_utc(started_at) < _naive_utc(row.created_at)
                ):
                    return ""  # a chat started before keeps its prompt (pinned session)
                if self._problem(row):
                    return ""
                proc = session.get(ImprovementProcedure, row.ref_id)
                return prompt_block(proc.text) if proc is not None else ""
        except Exception:
            return ""
