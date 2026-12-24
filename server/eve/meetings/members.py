# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The member directory: who takes part in meetings (v0.1.30, H3).

One directory for the whole Brain; each project picks its members from it. A member is not an
account. Addresses are personal data and lie encrypted (ISO/IEC 27001:2022 A.5.34, A.8.24).
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.jobs.models import KanbanCard
from eve.meetings.models import MeetingMember, MeetingMemberProject
from eve.meetings.speech import clean
from eve.projects.models import Project
from eve.projects.service import clean_name
from eve.security.audit import AuditLog
from eve.security.vault import Vault, VaultError

logger = logging.getLogger("eve.meetings")

MAX_MEMBERS = 500
#: A Zalo account of the owner (:data:`eve.channels.zalo_personal.ACCOUNT_ID`), a person there.
_ACCOUNT = re.compile(r"^[a-f0-9]{12}$")
_FRIEND = re.compile(r"^[0-9]{1,40}$")
#: The addresses a mail can really go to, without quotes, comments or other letters than ASCII.
_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_EMAIL = re.compile(rf"{_ATOM}(?:\.{_ATOM})*@{_LABEL}(?:\.{_LABEL})+")


class InvalidMemberError(EveError):
    """A member's name or address cannot be used. ``field`` names it."""

    status_code = 422
    code = "invalid_member"


@dataclass(frozen=True)
class ZaloFriend:
    """A person as one of the owner's Zalo accounts knows them."""

    account: str
    id: str
    name: str


@dataclass(frozen=True)
class MemberView:
    """One person of the directory."""

    id: str
    name: str
    role: str
    email: str
    project_ids: list[str] = field(default_factory=list)
    zalo: ZaloFriend | None = None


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
        contact = self._read_contact(row)
        zalo = contact.get("zalo")
        friend = ZaloFriend(**zalo) if zalo else None
        return MemberView(
            row.id, row.name, row.role, str(contact.get("email", "")), projects, friend
        )

    def _read_contact(self, row: MeetingMember) -> dict[str, Any]:
        if not row.contact_enc:
            return {}
        try:
            return dict(json.loads(self._vault.decrypt(row.contact_enc)))
        except VaultError:  # one address that cannot be opened never hides the whole directory
            logger.warning("the addresses of a member cannot be opened", extra={"member": row.id})
            return {}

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

    def _contact(self, email: str, zalo: ZaloFriend | None) -> str | None:
        # A pasted address brings zero-width characters nobody sees; it could not be sent to.
        email = "".join(ch for ch in email if unicodedata.category(ch) != "Cf").strip()
        if email and (len(email) > 254 or "=?" in email or not _EMAIL.fullmatch(email)):
            raise InvalidMemberError("this is not an e-mail address", field="email")
        contact: dict[str, Any] = {"email": email} if email else {}
        if zalo is not None:
            if not _ACCOUNT.match(zalo.account) or not _FRIEND.match(zalo.id):
                raise InvalidMemberError("this is not someone on Zalo", field="zalo")
            contact["zalo"] = {**asdict(zalo), "name": clean_name(zalo.name, 100)}
        return self._vault.encrypt(json.dumps(contact)) if contact else None

    @staticmethod
    def _name(value: str) -> str:
        name = clean(value)[:120].strip()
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
        # A project in the trash is not on show: its members are there again when it is.
        trashed = select(Project.id).where(Project.deleted_at.is_not(None))
        session.execute(
            delete(MeetingMemberProject).where(
                MeetingMemberProject.member_id == member_id,
                MeetingMemberProject.project_id.not_in(trashed),
            )
        )
        session.add_all(
            MeetingMemberProject(member_id=member_id, project_id=p) for p in sorted(wanted)
        )

    def create(
        self,
        *,
        name: str,
        role: str,
        email: str,
        project_ids: list[str],
        zalo: ZaloFriend | None = None,
        actor: str,
    ) -> MemberView:
        """Add a person."""
        contact = self._contact(email, zalo)
        now = self._clock()
        row = MeetingMember(
            id=uuid.uuid4().hex, name=self._name(name), role=clean(role)[:120].strip(),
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
        zalo: ZaloFriend | None = None,
        set_zalo: bool = False,
        actor: str,
    ) -> MemberView:
        """Change a person; what is None stays. ``set_zalo``: ``zalo`` is the new one, None takes
        it away. Finished meetings keep the name they had."""
        with self._db.session() as session:
            row = session.get(MeetingMember, member_id)
            if row is None:
                raise NotFoundError("member not found")
            if name is not None:
                row.name = self._name(name)
            if role is not None:
                row.role = clean(role)[:120].strip()
            if email is not None or set_zalo:
                old = self._view(row, [])
                row.contact_enc = self._contact(
                    old.email if email is None else email, zalo if set_zalo else old.zalo
                )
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
