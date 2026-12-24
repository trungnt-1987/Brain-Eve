# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The member directory: who takes part in meetings (v0.1.30, H3).

One directory for the whole Brain; each project picks its members from it. A member is not an
account. Addresses are personal data and lie encrypted (ISO/IEC 27001:2022 A.5.34, A.8.24).
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.jobs.models import KanbanCard
from eve.meetings.models import MeetingMember, MeetingMemberProject
from eve.projects.models import Project
from eve.projects.service import clean_name
from eve.security.audit import AuditLog
from eve.security.vault import Vault

MAX_MEMBERS = 500
_EMAIL = re.compile(r"^[^\s@<>\"',;]+@[^\s@<>\"',;]+\.[^\s@<>\"',;.]+$")


class InvalidMemberError(EveError):
    """A member's name or address cannot be used. ``field`` names it."""

    status_code = 422
    code = "invalid_member"


@dataclass(frozen=True)
class MemberView:
    """One person of the directory."""

    id: str
    name: str
    role: str
    email: str
    project_ids: list[str] = field(default_factory=list)


class MemberStore:
    """The directory of one Brain."""

    def __init__(
        self, db: Database, vault: Vault, audit: AuditLog, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self._clock = clock

    def _view(self, row: MeetingMember, projects: list[str]) -> MemberView:
        contact = json.loads(self._vault.decrypt(row.contact_enc)) if row.contact_enc else {}
        return MemberView(row.id, row.name, row.role, str(contact.get("email", "")), projects)

    def all(self) -> list[MemberView]:
        """Everyone, by name."""
        with self._db.session() as session:
            chosen: dict[str, list[str]] = {}
            live = select(Project.id).where(Project.deleted_at.is_(None))
            for link in session.scalars(
                select(MeetingMemberProject).where(MeetingMemberProject.project_id.in_(live))
            ):
                chosen.setdefault(link.member_id, []).append(link.project_id)
            rows = session.scalars(select(MeetingMember))
            views = [self._view(r, sorted(chosen.get(r.id, []))) for r in rows]
        return sorted(views, key=lambda m: (m.name.casefold(), m.id))

    def _contact(self, email: str) -> str | None:
        email = email.strip()
        if not email:
            return None
        if len(email) > 254 or not _EMAIL.match(email):
            raise InvalidMemberError("this is not an e-mail address", field="email")
        return self._vault.encrypt(json.dumps({"email": email}))

    @staticmethod
    def _name(value: str) -> str:
        name = clean_name(value, 120)
        if not name:
            raise InvalidMemberError("a name is needed", field="name")
        return name

    def _set_projects(self, session: Session, member_id: str, project_ids: list[str]) -> None:
        wanted = set(project_ids)
        known = set(
            session.scalars(
                select(Project.id).where(Project.id.in_(wanted), Project.deleted_at.is_(None))
            )
        )
        if known != wanted:
            raise NotFoundError("project not found")
        session.execute(
            delete(MeetingMemberProject).where(MeetingMemberProject.member_id == member_id)
        )
        session.add_all(
            MeetingMemberProject(member_id=member_id, project_id=p) for p in sorted(wanted)
        )

    def create(
        self, *, name: str, role: str, email: str, project_ids: list[str], actor: str
    ) -> MemberView:
        """Add a person."""
        contact = self._contact(email)
        now = self._clock()
        row = MeetingMember(
            id=uuid.uuid4().hex, name=self._name(name), role=clean_name(role, 120),
            contact_enc=contact, created_at=now, updated_at=now,
        )  # fmt: skip
        with self._db.session() as session:
            count = session.scalar(select(func.count()).select_from(MeetingMember)) or 0
            if count >= MAX_MEMBERS:
                raise InvalidMemberError(f"at most {MAX_MEMBERS} members", field="limit")
            session.add(row)
            session.flush()
            self._set_projects(session, row.id, project_ids)
            view = self._view(row, sorted(set(project_ids)))
        self._audit.record("meeting.member_add", "success", actor=actor, target=view.id)
        return view

    def update(
        self,
        member_id: str,
        *,
        name: str | None,
        role: str | None,
        email: str | None,
        project_ids: list[str] | None,
        actor: str,
    ) -> MemberView:
        """Change a person; what is None stays. Finished meetings keep the name they had."""
        with self._db.session() as session:
            row = session.get(MeetingMember, member_id)
            if row is None:
                raise NotFoundError("member not found")
            if name is not None:
                row.name = self._name(name)
            if role is not None:
                row.role = clean_name(role, 120)
            if email is not None:
                row.contact_enc = self._contact(email)
            if project_ids is not None:
                self._set_projects(session, member_id, project_ids)
            row.updated_at = self._clock()
        self._audit.record("meeting.member_edit", "success", actor=actor, target=member_id)
        return next(m for m in self.all() if m.id == member_id)

    def delete(self, member_id: str, *, actor: str) -> None:
        """Remove a person with the addresses. Meetings and tasks keep the name they had."""
        with self._db.session() as session:
            row = session.get(MeetingMember, member_id)
            if row is None:
                raise NotFoundError("member not found")
            session.execute(
                update(KanbanCard).where(KanbanCard.member_id == member_id).values(member_id=None)
            )
            session.delete(row)
        self._audit.record("meeting.member_delete", "success", actor=actor, target=member_id)
