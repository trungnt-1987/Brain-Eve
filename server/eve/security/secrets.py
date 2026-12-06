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

#: Secrets whose name starts with one of these are server-wide (AI providers, the Web Push key,
#: web search keys, the GitHub sync token of 2E) and live in the core store under the master key
#: (ADR 0012). All other secrets (bot tokens, webhook secrets, MCP tokens) belong to one Brain
#: and use its key.
CORE_SECRET_PREFIXES: tuple[str, ...] = ("models.", "push.", "tool.", "sync.")
#: AI keys were named ``engine.*`` until "Engine" became "Models" (29/11/2026). Core migration
#: ``c0004_models_names`` renames them; a database from before the Brain split still holds
#: them, and the split moves them to the core store under their new name.
LEGACY_PROVIDER_PREFIX = "engine."
PROVIDER_PREFIX = "models."


def is_core_secret(name: str) -> bool:
    """Whether ``name`` is a server-wide secret kept in the core store."""
    return name.startswith((*CORE_SECRET_PREFIXES, LEGACY_PROVIDER_PREFIX))


def renamed_secret(name: str) -> str:
    """The name a secret has now: ``engine.x`` became ``models.x``."""
    if name.startswith(LEGACY_PROVIDER_PREFIX):
        return PROVIDER_PREFIX + name[len(LEGACY_PROVIDER_PREFIX) :]
    return name


class InvalidSecretError(EveError):
    """Bad secret name or value."""

    code = "invalid_secret"


def _check_name(name: str) -> None:
    if name.startswith(LEGACY_PROVIDER_PREFIX):
        raise InvalidSecretError(
            f"secret names engine.* are now models.*: use {renamed_secret(name)}"
        )
    if not _NAME.fullmatch(name):
        raise InvalidSecretError("secret name must match [a-z0-9][a-z0-9_.-]{0,127}")


class SecretStore:
    """CRUD for secrets. Values are only ever held in memory in plaintext.

    A Brain's store is given the ``core`` store: names for which :func:`is_core_secret` holds
    are read and written there, so services keep one ``secrets`` object.
    """

    def __init__(
        self, db: Database, vault: Vault, audit: AuditLog, *, core: SecretStore | None = None
    ) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self._core = core

    def _routed(self, name: str) -> SecretStore | None:
        if self._core is not None and is_core_secret(name):
            return self._core
        return None

    def set(
        self, name: str, value: str, *, description: str | None = None, actor: str | None = None
    ) -> None:
        """Create or replace a secret."""
        _check_name(name)
        if (core := self._routed(name)) is not None:
            core.set(name, value, description=description, actor=actor)
            return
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

    def replace_many(
        self, values: dict[str, str], *, forget: tuple[str, ...] = (), actor: str | None = None
    ) -> None:
        """Set several secrets and remove others in one transaction: all of it or none."""
        for name in values:
            _check_name(name)
        routed = {self._routed(name) for name in (*values, *forget)}
        if len(routed) > 1:
            raise InvalidSecretError("server-wide and Brain secrets cannot change together")
        if (core := next(iter(routed), None)) is not None:
            core.replace_many(values, forget=forget, actor=actor)
            return
        for name in (*values, *forget):
            _check_name(name)
        encrypted: dict[str, str] = {}
        for name, value in values.items():
            if not value or len(value.encode("utf-8")) > MAX_SECRET_BYTES:
                raise InvalidSecretError("secret value must be 1 byte to 64 KiB")
            encrypted[name] = self._vault.encrypt(value)
        removed: list[str] = []
        with self._db.session() as session:
            for name, ciphertext in encrypted.items():
                record = session.get(SecretRecord, name)
                if record is None:
                    session.add(SecretRecord(name=name, ciphertext=ciphertext))
                else:
                    record.ciphertext = ciphertext
            for name in forget:
                if name in encrypted:
                    continue
                record = session.get(SecretRecord, name)
                if record is not None:
                    session.delete(record)
                    removed.append(name)
        for name in encrypted:
            self._audit.record("secret.set", "success", actor=actor, target=name)
        for name in removed:
            self._audit.record("secret.delete", "success", actor=actor, target=name)

    def get(self, name: str) -> str:
        """Return the plaintext value. Not audited: called on every provider/channel use."""
        if (core := self._routed(name)) is not None:
            return core.get(name)
        with self._db.session() as session:
            record = session.get(SecretRecord, name)
            if record is None:
                raise NotFoundError(f"secret {name!r} not found")
            return self._vault.decrypt(record.ciphertext)

    def delete(self, name: str, *, actor: str | None = None) -> None:
        """Remove a secret."""
        if (core := self._routed(name)) is not None:
            core.delete(name, actor=actor)
            return
        with self._db.session() as session:
            record = session.get(SecretRecord, name)
            if record is None:
                raise NotFoundError(f"secret {name!r} not found")
            session.delete(record)
        self._audit.record("secret.delete", "success", actor=actor, target=name)

    def updated(self, names: list[str]) -> dict[str, datetime]:
        """When each of ``names`` that exists was last set. No values."""
        found: dict[str, datetime] = {}
        if self._core is not None:
            found.update(self._core.updated([n for n in names if is_core_secret(n)]))
            names = [n for n in names if not is_core_secret(n)]
        if not names:
            return found
        with self._db.session() as session:
            rows = session.execute(
                select(SecretRecord.name, SecretRecord.updated_at).where(
                    SecretRecord.name.in_(names)
                )
            )
            for name, stamp in rows:
                found[name] = stamp
            return found

    def names(self) -> list[str]:
        """Secret names only; values never leave the store in a listing."""
        with self._db.session() as session:
            own = list(session.scalars(select(SecretRecord.name).order_by(SecretRecord.name)))
        if self._core is None:
            return own
        core = [n for n in self._core.names() if is_core_secret(n)]
        return sorted({*core, *(n for n in own if not is_core_secret(n))})

    def reencrypt_all(self, *, actor: str | None = None) -> int:
        """Re-encrypt every secret of this store under its newest key (``eve keys rotate``).

        A Brain's store does only its own rows; the core store is rotated on its own.
        """
        count = 0
        with self._db.session() as session:
            for record in session.scalars(select(SecretRecord)):
                record.ciphertext = self._vault.rotate(record.ciphertext)
                count += 1
        self._audit.record("secret.reencrypt", "success", actor=actor, details={"count": count})
        return count
