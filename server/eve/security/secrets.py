# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Named secrets stored encrypted in the database."""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select

from eve.core.db import Database
from eve.core.errors import EveError, NotFoundError
from eve.security.audit import AuditLog
from eve.security.models import SecretRecord
from eve.security.vault import Vault

_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")
MAX_SECRET_BYTES = 64 * 1024


class InvalidSecretError(EveError):
    """Bad secret name or value."""

    code = "invalid_secret"


def _check_name(name: str) -> None:
    if not _NAME.fullmatch(name):
        raise InvalidSecretError("secret name must match [a-z0-9][a-z0-9_.-]{0,127}")


class SecretStore:
    """CRUD for secrets. Values are only ever held in memory in plaintext."""

    def __init__(self, db: Database, vault: Vault, audit: AuditLog) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit

    def set(
        self, name: str, value: str, *, description: str | None = None, actor: str | None = None
    ) -> None:
        """Create or replace a secret."""
        _check_name(name)
        if not value or len(value.encode("utf-8")) > MAX_SECRET_BYTES:
            raise InvalidSecretError("secret value must be 1 byte to 64 KiB")
        ciphertext = self._vault.encrypt(value)
        with self._db.session() as session:
            record = session.get(SecretRecord, name)
            if record is None:
                session.add(SecretRecord(name=name, ciphertext=ciphertext, description=description))
            else:
                record.ciphertext = ciphertext
                if description is not None:
                    record.description = description
        self._audit.record("secret.set", "success", actor=actor, target=name)

    def get(self, name: str) -> str:
        """Return the plaintext value. Not audited: called on every engine/channel use."""
        with self._db.session() as session:
            record = session.get(SecretRecord, name)
            if record is None:
                raise NotFoundError(f"secret {name!r} not found")
            return self._vault.decrypt(record.ciphertext)

    def delete(self, name: str, *, actor: str | None = None) -> None:
        """Remove a secret."""
        with self._db.session() as session:
            record = session.get(SecretRecord, name)
            if record is None:
                raise NotFoundError(f"secret {name!r} not found")
            session.delete(record)
        self._audit.record("secret.delete", "success", actor=actor, target=name)

    def updated(self, names: list[str]) -> dict[str, datetime]:
        """When each of ``names`` that exists was last set. No values."""
        if not names:
            return {}
        with self._db.session() as session:
            rows = session.execute(
                select(SecretRecord.name, SecretRecord.updated_at).where(
                    SecretRecord.name.in_(names)
                )
            )
            found: dict[str, datetime] = {}
            for name, stamp in rows.tuples():
                found[name] = stamp
            return found

    def names(self) -> list[str]:
        """Secret names only; values never leave the store in a listing."""
        with self._db.session() as session:
            return list(session.scalars(select(SecretRecord.name).order_by(SecretRecord.name)))

    def reencrypt_all(self, *, actor: str | None = None) -> int:
        """Re-encrypt every secret under the newest key (after ``eve keys rotate``)."""
        count = 0
        with self._db.session() as session:
            for record in session.scalars(select(SecretRecord)):
                record.ciphertext = self._vault.rotate(record.ciphertext)
                count += 1
        self._audit.record("secret.reencrypt", "success", actor=actor, details={"count": count})
        return count
