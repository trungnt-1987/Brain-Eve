# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Read the audit trail for Cài đặt > Nhật ký bảo mật (M9 PR9, round 12 S5).

Read-only by design (ISO 27001 A.8.15): nothing here changes or deletes an event. The web
page shows the last 90 days, filtered by kind and result, and can download the same rows as
CSV. Kinds are worked out from the action name, so new actions fall into a kind without a
schema change. By default the page keeps to the events that matter for security (Trung 28/11,
see :func:`important`); every event stays in the table and in the CSV of "all events".
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, and_, false, not_, or_, select, true

from eve.core.db import Database, utcnow
from eve.security.models import AuditEvent

Category = Literal["login", "account", "data", "settings"]
Outcome = Literal["ok", "denied"]

CATEGORIES: tuple[Category, ...] = ("login", "account", "data", "settings")
MAX_DAYS = 90
PAGE_MAX = 200
CSV_MAX_ROWS = 50_000

#: Whole action names that belong somewhere else than their first word says.
_EXACT: dict[str, Category] = {
    "auth.login": "login",
    "auth.logout": "login",
    "auth.unlock": "login",
    "auth.lock": "login",
    "account.notify": "settings",
    "learning.settings": "settings",
}
#: First word of the action name. Anything not listed here is "data".
_HEADS: dict[str, Category] = {
    "auth": "account",
    "account": "account",
    "user": "account",
    "keys": "account",
    "secret": "account",  # nosec B105 - action name prefix ("secret.*"), not a password
    "audit": "account",
    "tool": "settings",
    "plugin": "settings",
    "mcp": "settings",
    "channel": "settings",
    "webhook": "settings",
    "models": "settings",
    "system": "settings",
}
DEFAULT_CATEGORY: Category = "data"


def category(action: str) -> Category:
    """The kind of an action, for the filter and the CSV."""
    exact = _EXACT.get(action)
    if exact is not None:
        return exact
    return _HEADS.get(action.split(".", 1)[0], DEFAULT_CATEGORY)


def _head_like(head: str) -> ColumnElement[bool]:
    escaped = head.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return AuditEvent.action.like(f"{escaped}.%", escape="\\")


def _category_filter(wanted: Category) -> ColumnElement[bool]:
    """SQL for ``category(action) == wanted``."""
    exact_in = [a for a, c in _EXACT.items() if c == wanted]
    exact_out = [a for a, c in _EXACT.items() if c != wanted]
    if wanted == DEFAULT_CATEGORY:
        other_heads = [h for h, c in _HEADS.items() if c != wanted]
        by_head: ColumnElement[bool] = not_(or_(*[_head_like(h) for h in other_heads]))
    else:
        heads = [h for h, c in _HEADS.items() if c == wanted]
        by_head = or_(*[_head_like(h) for h in heads]) if heads else false()
    exact = AuditEvent.action.in_(exact_in) if exact_in else false()
    return or_(exact, and_(by_head, AuditEvent.action.not_in(exact_out)))


#: Events that matter for security (Trung 28/11): sign-ins, the account and its keys, data
#: leaving or entering Eve, data edited, and new ways into Eve (channels, webhooks, MCP,
#: tool levels, plugins, approved self-improvements), and the AI keys and addresses of the
#: Models page (EVE-100).
IMPORTANT_ACTIONS: frozenset[str] = frozenset(
    {
        "auth.login",
        "account.password",
        "account.session_end",
        "account.sessions_end_others",
        "account.session_limit",
        "auth.pin_set",
        "auth.pin_change",
        "auth.pin_remove",
        "auth.pin_disabled",
        "user.create",
        "user.password_reset",
        "user.totp_reset",
        "user.unlock",
        "keys.rotate",
        "secret.set",
        "secret.reencrypt",
        "audit.export",
        "brain.export",
        "brain.export_download",
        "brain.import",
        "brain.import_upload",
        "project.import",
        "brain.note.write",
        "brain.revert",
        "memory.edited",
        "memory.reverted",
        "learning.memory.edit",
        "learning.memory.undo",
        "project.memory_edit",
        "project.document_edit",
        "project.instructions",
        "chat.truncate",
        "models.connect",
        "models.key_change",
        "models.disconnect",
        "models.endpoint",
        "models.notice_ack",
        "mcp.server_add",
        "mcp.server_update",
        "mcp.oauth",
        "tool.configure",
        "plugin.enable",
        "plugin.disable",
        "channel.pair",
        "channel.unpair",
        "channel.enable",
        "channel.rotate_path",
        "webhook.create",
        "webhook.enable",
        "webhook.rotate",
        "improvement.approve",
        "improvement.rollback",
        "proposal.applied",
        "proposal.rolled_back",
    }
)
#: Anything deleted, emptied or moved to the trash.
_DELETE_ENDINGS = (".delete", ".deleted", "_delete", ".purge", ".trash")
#: Failures that say nothing about security: a model that did not answer, a memory Eve chose
#: not to keep, a scheduled run or a connection test that failed.
_ROUTINE_FAILURES: frozenset[str] = frozenset(
    {
        "chat.provider_error",
        "chat.engine_error",  # the same event before the Models rename (29/11/2026)
        "memory.refused",
        "memory.duplicate",
        "project.memory_refused",
        "job.run",
        "mcp.server_connect",
        "mcp.server_refresh",
        "channel.check",
        "channel.test",
    }
)


def important(action: str, outcome: str) -> bool:
    """Whether the page shows this event with "Chỉ sự kiện quan trọng" on: every refused or
    failed attempt (wrong password, PIN or code, lock-outs, bad signatures) except routine
    failures, every deletion, and :data:`IMPORTANT_ACTIONS`."""
    if action in IMPORTANT_ACTIONS or action.endswith(_DELETE_ENDINGS):
        return True
    return outcome != "success" and action not in _ROUTINE_FAILURES


def _ending_like(ending: str) -> ColumnElement[bool]:
    escaped = ending.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return AuditEvent.action.like(f"%{escaped}", escape="\\")


def _important_filter() -> ColumnElement[bool]:
    """SQL for :func:`important`."""
    return or_(
        AuditEvent.action.in_(sorted(IMPORTANT_ACTIONS)),
        *[_ending_like(e) for e in _DELETE_ENDINGS],
        and_(
            AuditEvent.outcome != "success",
            AuditEvent.action.not_in(sorted(_ROUTINE_FAILURES)),
        ),
    )


def _outcome_filter(wanted: Outcome | None) -> ColumnElement[bool]:
    if wanted == "ok":
        return AuditEvent.outcome == "success"
    if wanted == "denied":
        return AuditEvent.outcome != "success"
    return true()


_MASKED = re.compile(r".?…\(\d+\)")


def mask(name: str) -> str:
    """``p…(12)``: the first character and the length of a sign-in name that does not exist.
    A name that is already masked stays as it is (no real sign-in name has "…" or brackets)."""
    if _MASKED.fullmatch(name):
        return name
    return f"{name[:1]}…({len(name)})"


@dataclass(frozen=True)
class LogEntry:
    """One event as the page shows it."""

    id: int
    ts: datetime
    action: str
    category: Category
    outcome: str
    ok: bool
    actor: str | None
    target: str | None
    ip: str | None
    brain_id: str | None
    details: dict[str, Any] | None

    @classmethod
    def of(cls, row: AuditEvent) -> LogEntry:
        ts = row.ts if row.ts.tzinfo else row.ts.replace(tzinfo=UTC)
        details = row.details if isinstance(row.details, dict) else None
        target = row.target
        if target and details and details.get("reason") == "unknown_user":
            # A name nobody has may be a password typed into the wrong box: never show it.
            target = mask(target)
        return cls(
            id=row.id,
            ts=ts,
            action=row.action,
            category=category(row.action),
            outcome=row.outcome,
            ok=row.outcome == "success",
            actor=row.actor,
            target=target,
            ip=row.ip,
            brain_id=row.brain_id,
            details=details,
        )


@dataclass(frozen=True)
class LogPage:
    entries: list[LogEntry]
    #: Pass as ``before`` for the next, older page; None when this is the last one.
    next_before: int | None


class AuditReader:
    """Pages of the audit trail across every Brain (the owner's own log)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def _where(
        self, days: int, wanted: Category | None, outcome: Outcome | None, only_important: bool
    ) -> list[ColumnElement[bool]]:
        cutoff = utcnow() - timedelta(days=max(1, min(days, MAX_DAYS)))
        where = [AuditEvent.ts >= cutoff, _outcome_filter(outcome)]
        if wanted is not None:
            where.append(_category_filter(wanted))
        if only_important:
            where.append(_important_filter())
        return where

    def page(
        self,
        *,
        days: int = MAX_DAYS,
        wanted: Category | None = None,
        outcome: Outcome | None = None,
        before: int | None = None,
        limit: int = 50,
        only_important: bool = False,
    ) -> LogPage:
        """Newest first, ``limit`` at a time."""
        limit = max(1, min(limit, PAGE_MAX))
        where = self._where(days, wanted, outcome, only_important)
        if before is not None:
            where.append(AuditEvent.id < before)
        stmt = select(AuditEvent).where(*where).order_by(AuditEvent.id.desc()).limit(limit + 1)
        with self._db.session() as session:
            rows = list(session.scalars(stmt).all())
        more = len(rows) > limit
        entries = [LogEntry.of(r) for r in rows[:limit]]
        return LogPage(entries, entries[-1].id if more and entries else None)

    def rows(
        self,
        *,
        days: int = MAX_DAYS,
        wanted: Category | None = None,
        outcome: Outcome | None = None,
        only_important: bool = False,
    ) -> list[LogEntry]:
        """Everything the filters match, newest first, at most :data:`CSV_MAX_ROWS`."""
        stmt = (
            select(AuditEvent)
            .where(*self._where(days, wanted, outcome, only_important))
            .order_by(AuditEvent.id.desc())
            .limit(CSV_MAX_ROWS)
        )
        with self._db.session() as session:
            return [LogEntry.of(r) for r in session.scalars(stmt).all()]


#: A spreadsheet runs a cell that starts with one of these as a formula (CSV injection).
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_START):
        return "'" + text
    return text


CSV_HEADER = (
    "time_utc",
    "category",
    "action",
    "outcome",
    "actor",
    "target",
    "ip",
    "brain",
    "details",
)


def to_csv(entries: Iterable[LogEntry], brain_names: Mapping[str, str]) -> str:
    """CSV text with a byte order mark, so Excel reads the Vietnamese right."""
    out = io.StringIO()
    out.write("﻿")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for e in entries:
        brain = brain_names.get(e.brain_id, e.brain_id) if e.brain_id else ""
        details = json.dumps(e.details, ensure_ascii=False, sort_keys=True) if e.details else ""
        writer.writerow(
            [
                _cell(v)
                for v in (
                    e.ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    e.category,
                    e.action,
                    e.outcome,
                    e.actor,
                    e.target,
                    e.ip,
                    brain,
                    details,
                )
            ]
        )
    return out.getvalue()
