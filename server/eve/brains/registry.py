# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The list of Brains in the core database: create, rename, sort, default, pause (EVE-092).

Only labels and flags live here. A Brain's data is in its own folder and database; this module
never opens them (see :mod:`eve.brains.manager`).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select

from eve.brains.layout import new_brain_id, valid_brain_id
from eve.brains.models import BrainRecord
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.providers.models import ModelsSettingRecord
from eve.security.audit import AuditLog

LABEL_MAX = 60


class BrainNotFoundError(NotFoundError):
    """No open Brain has this id. The same answer for a bad, unknown or trashed id."""

    code = "brain_not_found"


class InvalidBrainError(EveError):
    """A label or order the server will not store."""

    status_code = 422
    code = "invalid_brain"


class BrainLimitError(ConflictError):
    """``EVE_MAX_BRAINS`` reached (round 7 B7)."""

    code = "brain_limit"


class DefaultBrainError(ConflictError):
    """The default Brain cannot go to the trash: make another one the default first (round 8 X1)."""

    code = "brain_is_default"


#: A Brain stays this long in the trash, then it is deleted for good (round 4).
TRASH_DAYS = 30


@dataclass(frozen=True)
class BrainInfo:
    """What the UI and the manager need to know about one Brain."""

    id: str
    label: str
    position: int
    is_default: bool
    paused: bool
    legacy_webhooks: bool
    vault_dir: str | None
    created_at: datetime
    trashed_at: datetime | None = None

    @classmethod
    def of(cls, row: BrainRecord) -> BrainInfo:
        return cls(
            id=row.id,
            label=row.label,
            position=row.position,
            is_default=row.is_default,
            paused=row.paused,
            legacy_webhooks=row.legacy_webhooks,
            vault_dir=row.vault_dir,
            created_at=row.created_at,
            trashed_at=row.trashed_at,
        )

    @property
    def purge_at(self) -> datetime | None:
        """When a Brain in the trash is deleted for good."""
        if self.trashed_at is None:
            return None
        return _aware(self.trashed_at) + timedelta(days=TRASH_DAYS)


def _aware(value: datetime) -> datetime:
    """SQLite gives naive datetimes back; Eve stores UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def free_label(label: str, taken: set[str]) -> str:
    """``label``, or ``label (n)`` with the first n >= 2 that no Brain in ``taken`` has."""
    if label.casefold() not in taken:
        return label
    for n in range(2, 1000):
        suffix = f" ({n})"
        candidate = label[: LABEL_MAX - len(suffix)].rstrip() + suffix
        if candidate.casefold() not in taken:
            return candidate
    raise ConflictError("another Brain already has this name")  # pragma: no cover


def clean_label(label: str) -> str:
    """Trim, normalise (NFC) and check a label: 1 to 60 visible characters, no control chars."""
    text = unicodedata.normalize("NFC", " ".join(label.split()))
    if not text or len(text) > LABEL_MAX:
        raise InvalidBrainError(f"a Brain name has 1 to {LABEL_MAX} characters")
    if any(unicodedata.category(ch).startswith("C") for ch in text):
        raise InvalidBrainError("a Brain name cannot contain control characters")
    return text


class BrainRegistry:
    """CRUD on the ``brains`` table. Every change is audited with the Brain's id."""

    def __init__(self, db: Database, audit: AuditLog, *, max_brains: int) -> None:
        self._db = db
        self._audit = audit
        self.max_brains = max_brains

    # ----------------------------------------------------------------------------- reading
    def listing(self) -> list[BrainInfo]:
        """Open Brains (not in the trash), in the owner's order."""
        with self._db.session() as session:
            rows = session.scalars(
                select(BrainRecord)
                .where(BrainRecord.trashed_at.is_(None))
                .order_by(BrainRecord.position, BrainRecord.created_at)
            )
            return [BrainInfo.of(r) for r in rows]

    def get(self, brain_id: str) -> BrainInfo:
        """One open Brain, or :class:`BrainNotFoundError`."""
        if not valid_brain_id(brain_id):
            raise BrainNotFoundError("Brain not found")
        with self._db.session() as session:
            row = session.get(BrainRecord, brain_id)
            if row is None or row.trashed_at is not None:
                raise BrainNotFoundError("Brain not found")
            return BrainInfo.of(row)

    def count(self) -> int:
        """How many Brains exist, the trash included (they still use disk)."""
        with self._db.session() as session:
            return int(session.scalar(select(func.count()).select_from(BrainRecord)) or 0)

    def trashed(self) -> list[BrainInfo]:
        """Brains in the trash, most recently deleted first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(BrainRecord)
                .where(BrainRecord.trashed_at.is_not(None))
                .order_by(BrainRecord.trashed_at.desc())
            )
            return [BrainInfo.of(r) for r in rows]

    def trashed_one(self, brain_id: str) -> BrainInfo:
        """One Brain in the trash, or :class:`BrainNotFoundError`."""
        if not valid_brain_id(brain_id):
            raise BrainNotFoundError("Brain not found")
        with self._db.session() as session:
            row = session.get(BrainRecord, brain_id)
            if row is None or row.trashed_at is None:
                raise BrainNotFoundError("Brain not found")
            return BrainInfo.of(row)

    def known_ids(self) -> set[str]:
        """Every id in use, the trash included (a new Brain never reuses one)."""
        with self._db.session() as session:
            return set(session.scalars(select(BrainRecord.id)))

    def vault_dirs(self) -> dict[str, str]:
        """Notes folders outside ``brains/<id>/`` by Brain id, the trash included."""
        with self._db.session() as session:
            rows = session.execute(
                select(BrainRecord.id, BrainRecord.vault_dir).where(
                    BrainRecord.vault_dir.is_not(None)
                )
            )
            return {str(i): str(v) for i, v in rows}

    # ----------------------------------------------------------------------------- writing
    def create(
        self,
        label: str,
        *,
        actor: str | None,
        legacy_webhooks: bool = False,
        vault_dir: str | None = None,
        brain_id: str | None = None,
    ) -> BrainInfo:
        """Add a Brain at the end of the list. The first Brain becomes the default one.

        ``brain_id`` is given by the split of eve.db, which names the folder first, and by the
        GitHub sync for a Brain another machine made (2E).
        """
        text = clean_label(label)
        if brain_id is not None and not valid_brain_id(brain_id):
            raise InvalidBrainError("invalid Brain id")
        with self._db.session() as session:
            rows = list(session.scalars(select(BrainRecord)))
            # Brains in the trash do not count (round 8 X5): they run nothing.
            if sum(1 for r in rows if r.trashed_at is None) >= self.max_brains:
                raise BrainLimitError(f"at most {self.max_brains} Brains (EVE_MAX_BRAINS)")
            self._check_unique(rows, text)
            taken = {r.id for r in rows}
            if brain_id in taken:
                raise ConflictError("a Brain with this id already exists")
            if brain_id is None:
                brain_id = new_brain_id()
                while brain_id in taken:  # pragma: no cover - 1 in 2.8e12
                    brain_id = new_brain_id()
            open_rows = [r for r in rows if r.trashed_at is None]
            row = BrainRecord(
                id=brain_id,
                label=text,
                position=max((r.position for r in open_rows), default=-1) + 1,
                is_default=not open_rows,
                legacy_webhooks=legacy_webhooks,
                vault_dir=vault_dir,
            )
            session.add(row)
            session.flush()
            info = BrainInfo.of(row)
        self._record("brain.create", info.id, actor)
        return info

    def rename(self, brain_id: str, label: str, *, actor: str | None) -> BrainInfo:
        """Change the label only; the folder keeps the id (round 4)."""
        text = clean_label(label)
        with self._db.session() as session:
            row = self._open_row(session, brain_id)
            others = [r for r in session.scalars(select(BrainRecord)) if r.id != brain_id]
            self._check_unique(others, text)
            row.label = text
            info = BrainInfo.of(row)
        self._record("brain.rename", brain_id, actor)
        return info

    def reorder(self, ids: list[str], *, actor: str | None) -> list[BrainInfo]:
        """Put the open Brains in the order of ``ids``, which must name each exactly once."""
        with self._db.session() as session:
            rows = {
                r.id: r
                for r in session.scalars(
                    select(BrainRecord).where(BrainRecord.trashed_at.is_(None))
                )
            }
            if len(ids) != len(set(ids)) or set(ids) != set(rows):
                raise InvalidBrainError("the new order must list every Brain once")
            for position, brain_id in enumerate(ids):
                rows[brain_id].position = position
        self._record("brain.reorder", None, actor)
        return self.listing()

    def set_default(self, brain_id: str, *, actor: str | None) -> BrainInfo:
        """Make ``brain_id`` the Brain that opens first (and that ``/api/...`` without id uses)."""
        with self._db.session() as session:
            target = self._open_row(session, brain_id)
            for row in session.scalars(select(BrainRecord).where(BrainRecord.is_default)):
                row.is_default = False
            target.is_default = True
            info = BrainInfo.of(target)
        self._record("brain.default", brain_id, actor)
        return info

    def set_paused(self, brain_id: str, paused: bool, *, actor: str | None) -> BrainInfo:
        """Stop or resume the Brain's background work (round 7 B6)."""
        with self._db.session() as session:
            row = self._open_row(session, brain_id)
            row.paused = paused
            info = BrainInfo.of(row)
        self._record("brain.pause" if paused else "brain.resume", brain_id, actor)
        return info

    def trash(self, brain_id: str, *, actor: str | None) -> BrainInfo:
        """Move a Brain to the trash. The default Brain must be replaced first (round 8 X1)."""
        with self._db.session() as session:
            row = self._open_row(session, brain_id)
            if row.is_default:
                raise DefaultBrainError("make another Brain the default before deleting this one")
            row.trashed_at = utcnow()
            info = BrainInfo.of(row)
        self._record("brain.trash", brain_id, actor)
        return info

    def restore(self, brain_id: str, *, actor: str | None) -> BrainInfo:
        """Take a Brain out of the trash, paused, at the end of the list (round 8 X4, X5).

        If another Brain took its name meanwhile, the restored one gets a number after it.
        """
        with self._db.session() as session:
            row = session.get(BrainRecord, brain_id) if valid_brain_id(brain_id) else None
            if row is None or row.trashed_at is None:
                raise BrainNotFoundError("Brain not found")
            rows = [r for r in session.scalars(select(BrainRecord)) if r.trashed_at is None]
            if len(rows) >= self.max_brains:
                raise BrainLimitError(f"at most {self.max_brains} Brains (EVE_MAX_BRAINS)")
            row.label = free_label(row.label, {r.label.casefold() for r in rows})
            row.trashed_at = None
            row.paused = True
            row.position = max((r.position for r in rows), default=-1) + 1
            info = BrainInfo.of(row)
        self._record("brain.restore", brain_id, actor)
        return info

    def back_to_trash(self, before: BrainInfo) -> None:
        """Undo a restore whose files would not open: the row as it was in the trash.

        The 30-day clock keeps its first date, so a Brain that cannot open is not kept longer.
        """
        with self._db.session() as session:
            row = session.get(BrainRecord, before.id)
            if row is None or before.trashed_at is None:  # pragma: no cover - checked by caller
                raise BrainNotFoundError("Brain not found")
            row.trashed_at = before.trashed_at
            row.label, row.position, row.paused = before.label, before.position, before.paused
            row.is_default = False
        self._record("brain.trash", before.id, "system")

    def forget(self, brain_id: str, *, actor: str | None, action: str = "brain.purge") -> None:
        """Remove the row of a Brain in the trash (its files are already gone)."""
        with self._db.session() as session:
            row = session.get(BrainRecord, brain_id) if valid_brain_id(brain_id) else None
            if row is None or row.trashed_at is None:
                raise BrainNotFoundError("Brain not found")
            session.delete(row)
            # Where its bots were reading (``ChannelService._place_name``) goes with it.
            places = ModelsSettingRecord.name.startswith(f"poll:{brain_id}:", autoescape=True)
            session.execute(delete(ModelsSettingRecord).where(places))
        self._record(action, brain_id, actor)

    def unique_label(self, label: str) -> str:
        """``label`` or, when an open Brain has it, ``label (2)``, ``label (3)``..."""
        text = clean_label(label)
        with self._db.session() as session:
            taken = {
                r.label.casefold()
                for r in session.scalars(
                    select(BrainRecord).where(BrainRecord.trashed_at.is_(None))
                )
            }
        return free_label(text, taken)

    # ----------------------------------------------------------------------------- helpers
    @staticmethod
    def _open_row(session: object, brain_id: str) -> BrainRecord:
        if not valid_brain_id(brain_id):
            raise BrainNotFoundError("Brain not found")
        row = session.get(BrainRecord, brain_id)  # type: ignore[attr-defined]
        if row is None or row.trashed_at is not None:
            raise BrainNotFoundError("Brain not found")
        result: BrainRecord = row
        return result

    @staticmethod
    def _check_unique(rows: list[BrainRecord], label: str) -> None:
        folded = label.casefold()
        if any(r.label.casefold() == folded and r.trashed_at is None for r in rows):
            raise ConflictError("another Brain already has this name")

    def _record(self, action: str, brain_id: str | None, actor: str | None) -> None:
        audit = self._audit.for_brain(brain_id) if brain_id else self._audit
        audit.record(action, "success", actor=actor, target=brain_id)
