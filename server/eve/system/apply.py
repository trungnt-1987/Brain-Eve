# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Hệ thống > Cập nhật: "Cập nhật ngay" and "Quay lại bản trước" (M9 PR11b; ADR 0013 section 9).

Eve still never runs git or Docker. The host updater's apply step (root, systemd) does the
work and checks every request again on its own: the newest release, signed with the key pinned
on the host, newer than what runs. Eve's side is small:

* read ``apply.json`` from the state folder (read-only mount): whether the apply step is
  installed and ready, the run in progress or the last one with its steps, the history, and
  the rollback on offer;
* leave ``update-<id>.json`` or ``rollback-<id>.json`` in the request folder, once the owner
  confirmed with a fresh TOTP code.

Everything in ``apply.json`` is read as untrusted input: a field that does not fit is dropped
or read as ``internal``; a history entry that does not fit is left out alone.
"""

from __future__ import annotations

import logging
import os
import re
import stat
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from eve.core import hostos

logger = logging.getLogger("eve.system.apply")

APPLY_NAME = "apply.json"
MAX_APPLY_BYTES = 1_000_000
#: The history the page shows (the updater keeps more for root).
MAX_HISTORY = 50
ID_PATTERN = r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$"
#: Used with fullmatch only (review N2 of PR11a).
APPLY_REQUEST_NAME = re.compile(r"(update|rollback)-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.json")
#: Why the apply step cannot take requests at all (its own check of the host).
APPLY_PROBLEMS: tuple[str, ...] = (
    "needs_attention",
    "repo_owner",
    "no_signers",
    "signers_unsafe",
    "docker",
)
#: Things the apply step warns about without refusing (v0.0.3, K8). Unknown ones are dropped.
APPLY_WARNINGS: tuple[str, ...] = ("no_buildx",)
#: Why a run was refused or failed. Anything else reads as "internal".
RUN_ERRORS: tuple[str, ...] = (
    *APPLY_PROBLEMS,
    "not_latest",
    "not_signed",
    "not_newer",
    "tree_dirty",
    "no_space",
    "layout_unsupported",
    "too_soon",
    "rollback_unavailable",
    "rollback_expired",
    "backup_missing",
    "code_failed",
    "build_failed",
    "stop_failed",
    "backup_failed",
    "restore_failed",
    "start_failed",
    "health_failed",
    "wrong_version",
    "revert_failed",
    "interrupted",
    "internal",
)
Action = Literal["update", "rollback"]
Result = Literal["success", "refused", "failed", "reverted", "revert_failed", "interrupted"]
StepKey = Literal[
    "verify", "code", "build", "stop", "backup", "restore", "start", "health", "revert"
]
StepState = Literal["pending", "running", "done", "failed", "skipped"]


def _known(value: object, allowed: tuple[str, ...]) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) and value in allowed else "internal"


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class _Model(BaseModel):
    # A newer updater may add fields; they are ignored, never shown.
    model_config = ConfigDict(extra="ignore", frozen=True)


class Ref(_Model):
    """A version on the host: what it answered, its release tag, its commit."""

    version: str | None = Field(default=None, max_length=40, pattern=r"^[0-9A-Za-z.+-]{1,40}$")
    tag: str | None = Field(default=None, pattern=r"^eve-v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$")
    commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,40}$")


def _none_is_default(value: Any, info: Any) -> Any:
    """The updater writes ``null`` for a field a run never reached (a run cut short)."""
    if value is not None:
        return value
    return {"origin": {}, "target": {}, "count": 1, "data_restored": False}[info.field_name]


class Step(_Model):
    key: StepKey
    state: StepState


class RunInfo(_Model):
    """The run in progress, or the last one."""

    id: str = Field(pattern=ID_PATTERN)
    action: Action
    state: Literal["running", "done"]
    result: Result | None = None
    error: str | None = None
    started_at: datetime | None = None
    updated_at: datetime | None = None
    finished_at: datetime | None = None
    origin: Ref = Field(default_factory=Ref, alias="from")
    target: Ref = Field(default_factory=Ref, alias="to")
    steps: list[Step] = Field(default_factory=list, max_length=12)

    _nulls = field_validator("origin", "target", mode="before")(_none_is_default)

    @field_validator("error", mode="before")
    @classmethod
    def _err(cls, value: object) -> str | None:
        return _known(value, RUN_ERRORS)

    @field_validator("started_at", "updated_at", "finished_at")
    @classmethod
    def _when(cls, value: datetime | None) -> datetime | None:
        return _aware(value)


class HistoryEntry(_Model):
    """One run of the history, as root's history lets Eve show it (no paths, no output)."""

    id: str = Field(pattern=ID_PATTERN)
    action: Action
    by: str = Field(default="", max_length=64)
    requested_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    result: Result
    error: str | None = None
    origin: Ref = Field(default_factory=Ref, alias="from")
    target: Ref = Field(default_factory=Ref, alias="to")
    migrations: int | None = Field(default=None, ge=0, le=999)
    data_restored: bool = False
    #: The same refusal again and again is one entry with a count.
    count: int = Field(default=1, ge=1, le=9999)

    _nulls = field_validator("origin", "target", "count", "data_restored", mode="before")(
        _none_is_default
    )

    @field_validator("error", mode="before")
    @classmethod
    def _err(cls, value: object) -> str | None:
        return _known(value, RUN_ERRORS)

    @field_validator("requested_at", "started_at", "finished_at")
    @classmethod
    def _when(cls, value: datetime | None) -> datetime | None:
        return _aware(value)

    @field_validator("by")
    @classmethod
    def _plain(cls, value: str) -> str:
        return re.sub(r"[^0-9A-Za-z._@-]", "", value)[:64]


class RollbackOffer(_Model):
    """ "Quay lại bản trước": the last successful update, less than 7 days ago."""

    update_id: str = Field(pattern=ID_PATTERN)
    target: Ref = Field(alias="to")
    until: datetime
    restores_data: bool
    backup_at: datetime | None = None

    @field_validator("until", "backup_at")
    @classmethod
    def _when(cls, value: datetime | None) -> datetime | None:
        return _aware(value)


class ApplyStatus(_Model):
    """``apply.json``, as the apply step writes it (schema 1, ADR 0013 section 9)."""

    schema_version: Literal[1] = Field(alias="schema")
    updater: str = Field(default="", max_length=40, pattern=r"^[0-9A-Za-z.+-]*$")
    written_at: datetime
    ready: bool
    problem: str | None = None
    warnings: list[str] = Field(default_factory=list)
    cooldown_until: datetime | None = None
    run: RunInfo | None = None
    history: list[HistoryEntry] = Field(default_factory=list, max_length=MAX_HISTORY)
    rollback: RollbackOffer | None = None

    @field_validator("problem", mode="before")
    @classmethod
    def _problem(cls, value: object) -> str | None:
        return _known(value, APPLY_PROBLEMS)

    @field_validator("warnings", mode="before")
    @classmethod
    def _warnings(cls, value: object) -> list[str]:
        """Only the warnings Eve has words for, each once; anything else is left out."""
        if not isinstance(value, list):
            return []
        return [w for w in APPLY_WARNINGS if w in value]

    @field_validator("written_at", "cooldown_until")
    @classmethod
    def _when(cls, value: datetime | None) -> datetime | None:
        return _aware(value)

    @field_validator("run", "rollback", mode="before")
    @classmethod
    def _or_none(cls, value: Any, info: Any) -> Any:
        """A run or an offer that does not fit reads as none: the page then offers nothing."""
        if value is None:
            return None
        model = RunInfo if info.field_name == "run" else RollbackOffer
        try:
            return model.model_validate(value)
        except ValidationError:
            logger.warning("updater apply file: the %s does not fit, left out", info.field_name)
            return None

    @field_validator("history", mode="before")
    @classmethod
    def _each(cls, value: Any) -> Any:
        """One entry that does not fit is left out, not the whole history."""
        if not isinstance(value, list):
            return []
        kept: list[HistoryEntry] = []
        for raw in value[: 2 * MAX_HISTORY]:
            try:
                kept.append(HistoryEntry.model_validate(raw))
            except ValidationError:
                logger.warning("updater apply file: a history entry does not fit and is left out")
            if len(kept) == MAX_HISTORY:
                break
        return kept


ApplyProblem = Literal["unreadable", "too_large"]


@dataclass(frozen=True)
class ApplyRead:
    """``apply.json``: missing (the apply step is not installed), read, or not usable."""

    installed: bool
    status: ApplyStatus | None = None
    problem: ApplyProblem | None = None


def read_apply(folder: Path | None) -> ApplyRead:
    """Read ``apply.json`` without following a link or blocking on a pipe; nothing of its
    content is logged when it does not fit."""
    if folder is None:
        return ApplyRead(installed=False)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = hostos.open_fd(folder / APPLY_NAME, flags)
    except FileNotFoundError:
        return ApplyRead(installed=False)
    except OSError:
        logger.warning("updater apply file cannot be opened")
        return ApplyRead(installed=True, problem="unreadable")
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            logger.warning("updater apply file is not a regular file")
            return ApplyRead(installed=True, problem="unreadable")
        if info.st_size > MAX_APPLY_BYTES:
            logger.warning("updater apply file is too large")
            return ApplyRead(installed=True, problem="too_large")
        raw = os.read(fd, MAX_APPLY_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_APPLY_BYTES:
        return ApplyRead(installed=True, problem="too_large")
    try:
        status = ApplyStatus.model_validate_json(raw)
    except ValidationError:
        logger.warning("updater apply file does not match schema 1")
        return ApplyRead(installed=True, problem="unreadable")
    return ApplyRead(installed=True, status=status)


#: Why "Cập nhật ngay" is not offered now; the page says it in words.
Blocked = Literal[
    "no_update",  # nothing newer than what runs
    "apply_missing",  # the apply step is not installed (no apply.json)
    "apply_unreadable",
    "no_folder",  # Eve cannot write to the request folder
    "needs_attention",  # a run ended badly; root clears it after the runbook (review L3)
    "repo_owner",
    "no_signers",
    "signers_unsafe",
    "docker",
    "not_signed",  # the newest release is not signed with the pinned key
    "running",  # a run is in progress
    "pending",  # a request waits for the apply step
    "cooldown",  # a real run ended less than 5 minutes ago
]


@dataclass(frozen=True)
class ApplyView:
    """What the page shows about updating now and going back."""

    installed: bool
    ready: bool
    #: Why "Cập nhật ngay" is off, or ``None`` when it can be used.
    update_blocked: Blocked | None
    #: Why "Quay lại bản trước" is off while an offer exists, or ``None``.
    rollback_blocked: Blocked | None
    pending: bool
    cooldown_until: datetime | None
    run: RunInfo | None
    history: list[HistoryEntry]
    rollback: RollbackOffer | None
    #: Known warnings of the apply step (``no_buildx``); they never block.
    warnings: list[str] = field(default_factory=list)
