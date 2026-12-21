# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Secrets the owner may set from the web UI (M11 EVE-105, shared with M10 EVE-100).

Only names registered here can be written through ``/api/secrets``; every other secret in the
store (generated webhook secrets, internal keys) stays reachable only from the server CLI.
Modules register their names once, at import time. Registering a name twice is a programming
error and raises, so two modules can never silently claim the same secret.

ISO/IEC 27001:2022 A.5.15, A.8.24: values are write-only; a listing shows at most the last four
characters, and only for values long enough that four characters reveal little.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")
_GROUP = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

#: A hint (last four characters) is shown only for values at least this long.
HINT_MIN_LENGTH = 16
HINT_LENGTH = 4


@dataclass(frozen=True)
class SecretSpec:
    """One UI-settable secret.

    ``clears`` names other secrets that stop being valid when this one changes (for example
    the webhook secret Eve generated for the previous bot token); they are deleted with it.
    """

    name: str
    label: str
    group: str
    clears: tuple[str, ...] = ()
    #: Optional shape of a valid value (``fullmatch``), with the message shown when it does not
    #: match, so a token pasted without its first part is refused at once (v0.1.24).
    pattern: re.Pattern[str] | None = None
    pattern_message: str = ""


_REGISTRY: dict[str, SecretSpec] = {}


def register(
    name: str,
    label: str,
    group: str,
    *,
    clears: tuple[str, ...] = (),
    pattern: str | None = None,
    pattern_message: str = "",
) -> SecretSpec:
    """Allow the owner to set ``name`` from the UI. A name can be registered only once."""
    if not _NAME.fullmatch(name):
        raise ValueError(f"invalid secret name {name!r}")
    if not _GROUP.fullmatch(group):
        raise ValueError(f"invalid secret group {group!r}")
    if not label.strip():
        raise ValueError("a secret needs a label")
    if name in _REGISTRY:
        raise ValueError(f"secret {name!r} is already registered")
    compiled = re.compile(pattern) if pattern else None
    spec = SecretSpec(
        name=name,
        label=label,
        group=group,
        clears=tuple(clears),
        pattern=compiled,
        pattern_message=pattern_message,
    )
    _REGISTRY[name] = spec
    return spec


def get(name: str) -> SecretSpec | None:
    """The registered spec, or None when the name may not be set from the UI."""
    return _REGISTRY.get(name)


def all_specs(group: str | None = None) -> list[SecretSpec]:
    """Registered secrets in registration order, optionally of one group."""
    return [s for s in _REGISTRY.values() if group is None or s.group == group]


def hint(value: str) -> str | None:
    """Last four characters of a long value; None for short ones."""
    if len(value) < HINT_MIN_LENGTH:
        return None
    return value[-HINT_LENGTH:]
