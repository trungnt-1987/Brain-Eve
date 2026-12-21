# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/secrets``: set and remove UI-settable secrets (round 6, D1).

* ``GET /api/secrets``: every registered secret with ``set``, ``hint`` and ``updated_at``. Never
  a value.
* ``PUT /api/secrets/{name}`` ``{value, code}``: create or replace. ``code`` is the owner's
  password or PIN (M12, owner 03/12; a TOTP code before).
* ``DELETE /api/secrets/{name}`` ``{code}``: remove. Needs the password or PIN.
* ``PUT /api/secrets`` ``{values: {name: value}, code}``: set several at once with one password
  or PIN (a channel tab saves all its fields together). All names are checked before anything is
  written, so a bad entry changes nothing.

Only names in :mod:`eve.core.secrets_registry` are accepted, so the UI can never overwrite a
generated or internal secret. A missing code is refused with ``secret_required`` (not counted);
a wrong one is ``wrong_secret`` and counts towards the login lockout. Audit events carry the name
only (``secret.set``, ``secret.delete``).
"""

from __future__ import annotations

import contextlib
import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from eve.auth.confirm import confirm_with_secret
from eve.auth.routes import SessionDep, StateDep
from eve.core import secrets_registry
from eve.core.errors import NotFoundError, RateLimitedError
from eve.security.secrets import InvalidSecretError
from eve.security.web import client_ip

router = APIRouter(tags=["secrets"])

MAX_VALUE_LENGTH = 4096
_PRINTABLE = re.compile(r"[\x21-\x7e]+")


class SecretOut(BaseModel):
    """A registered secret without its value."""

    name: str
    label: str
    group: str
    set: bool
    hint: str | None
    updated_at: datetime | None


class SecretIn(BaseModel):
    value: str = Field(max_length=MAX_VALUE_LENGTH)
    code: str | None = Field(default=None, max_length=256)


MAX_BATCH = 8


class BatchIn(BaseModel):
    values: dict[str, Annotated[str, Field(max_length=MAX_VALUE_LENGTH)]] = Field(
        min_length=1, max_length=MAX_BATCH
    )
    code: str | None = Field(default=None, max_length=256)


class CodeIn(BaseModel):
    code: str | None = Field(default=None, max_length=256)


def _spec(name: str) -> secrets_registry.SecretSpec:
    spec = secrets_registry.get(name)
    if spec is None:
        # Same answer for "not registered" and "does not exist": nothing to probe.
        raise NotFoundError("unknown secret")
    return spec


class SecretFormatError(InvalidSecretError):
    """The value does not have the shape this secret always has (v0.1.24)."""

    code = "secret_format"


def _clean(value: str, spec: secrets_registry.SecretSpec | None = None) -> str:
    value = value.strip()
    if not value:
        raise InvalidSecretError("the value is empty")
    # Tokens and keys are printable ASCII. Anything else (spaces, line breaks, control or
    # non-ASCII characters) would end up in a platform URL path or HTTP header.
    if not _PRINTABLE.fullmatch(value):
        raise InvalidSecretError("the value may only contain printable ASCII without spaces")
    if spec is not None and spec.pattern is not None and not spec.pattern.fullmatch(value):
        raise SecretFormatError(spec.pattern_message or "the value has the wrong format")
    return value


def _limit(request: Request, state: StateDep) -> None:
    ip = client_ip(request.scope, state.settings.trusted_proxy_header)
    wait = state.login_limiter.hit(f"secret:{ip}")
    if wait:
        raise RateLimitedError("too many secret changes", retry_after=wait)


def _out(state: StateDep, specs: list[secrets_registry.SecretSpec]) -> list[SecretOut]:
    stamps = state.secrets.updated([s.name for s in specs])
    rows: list[SecretOut] = []
    for spec in specs:
        stamp = stamps.get(spec.name)
        hint = None
        if stamp is not None:
            try:
                hint = secrets_registry.hint(state.secrets.get(spec.name))
            except Exception:  # an unreadable value still counts as set
                hint = None
        rows.append(
            SecretOut(
                name=spec.name,
                label=spec.label,
                group=spec.group,
                set=stamp is not None,
                hint=hint,
                updated_at=stamp,
            )
        )
    return rows


@router.get("/api/secrets")
def list_secrets(state: StateDep, _: SessionDep, group: str | None = None) -> list[SecretOut]:
    return _out(state, secrets_registry.all_specs(group))


@router.put("/api/secrets/{name}")
def set_secret(
    name: str, body: SecretIn, request: Request, state: StateDep, info: SessionDep
) -> SecretOut:
    spec = _spec(name)
    value = _clean(body.value, spec)
    _limit(request, state)
    confirm_with_secret(state, request, info.user_id, body.code)
    state.channels.check_secret(spec.name, value)  # one bot serves one Brain (ADR 0012)
    state.secrets.set(spec.name, value, actor=info.username)
    for other in spec.clears:
        _forget(state, other, actor=info.username)
    return _out(state, [spec])[0]


@router.put("/api/secrets")
def set_secrets(
    body: BatchIn, request: Request, state: StateDep, info: SessionDep
) -> list[SecretOut]:
    specs = [_spec(name) for name in body.values]
    values = [_clean(body.values[spec.name], spec) for spec in specs]
    _limit(request, state)
    confirm_with_secret(state, request, info.user_id, body.code)
    for spec, value in zip(specs, values, strict=True):
        state.channels.check_secret(spec.name, value)
    # One transaction: a storage error half way leaves every old value in place.
    state.secrets.replace_many(
        {spec.name: value for spec, value in zip(specs, values, strict=True)},
        forget=tuple(other for spec in specs for other in spec.clears),
        actor=info.username,
    )
    return _out(state, specs)


@router.delete("/api/secrets/{name}")
def delete_secret(
    name: str, body: CodeIn, request: Request, state: StateDep, info: SessionDep
) -> SecretOut:
    spec = _spec(name)
    _limit(request, state)
    confirm_with_secret(state, request, info.user_id, body.code)
    _forget(state, spec.name, actor=info.username)
    for other in spec.clears:
        _forget(state, other, actor=info.username)
    return _out(state, [spec])[0]


def _forget(state: StateDep, name: str, *, actor: str) -> None:
    with contextlib.suppress(NotFoundError):
        state.secrets.delete(name, actor=actor)
