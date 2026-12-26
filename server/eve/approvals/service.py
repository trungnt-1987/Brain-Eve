# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The shared approval queue ("Phê duyệt", v0.0.3 Đợt 3, 3A).

A chatbot at "Toàn quyền" (Q3) and a Team step (Đợt 4) never take an action that reaches outside
Eve, or cannot be undone, by themselves: they put it here and the owner decides with the
"Phê duyệt" button next to the bell.

Rules (ISO/IEC 27001:2022 A.5.15, A.8.2; as in ma_nguon-mau ``team_approval.py``):

* only the owner decides, through the HTTP route; text in a chat never approves anything;
* an ``action`` holds ONE exact tool call (name + arguments, fingerprinted); approving runs that
  call and nothing else;
* a decision is a compare-and-set on the item's status, with the click's idempotency key: two
  clicks (two tabs, a retry) cannot approve twice, and the same click sent again gets the same
  answer;
* the approved call is marked ``running`` in the same transaction that approves it, so it runs
  exactly once; a restart in the middle never runs it again (``recover`` marks it failed);
* an item bound to a step (``binding`` + ``rev``) is superseded when the step changes, and items
  of a source's ``ref`` are cancelled when it goes away (a bot deleted, a job stopped).
"""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select, update

from eve.approvals.models import Approval
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.security.audit import AuditLog
from eve.security.vault import Vault, VaultError

logger = logging.getLogger("eve.approvals")

Kind = Literal["action", "plan", "question"]
KINDS: tuple[str, ...] = ("action", "plan", "question")
Decision = Literal["approve", "request_changes", "reject", "revoke"]
DECISIONS: tuple[str, ...] = ("approve", "request_changes", "reject", "revoke")
#: Statuses that still wait for the owner.
OPEN = ("pending",)
#: Every status an item can have.
STATUSES = (
    "pending",
    "approved",
    "running",
    "done",
    "failed",
    "rejected",
    "changes_requested",
    "revoked",
    "superseded",
    "cancelled",
    "expired",
)
DEFAULT_TTL_HOURS = 72
MAX_TITLE = 200
MAX_SUMMARY = 4000
MAX_NOTE = 500
MAX_RESULT = 4000
MAX_ARGUMENTS = 64_000
#: Items kept in the "Đã xử lý" list.
KEEP_DONE = 500


class InvalidApprovalError(EveError):
    """Bad approval input."""

    code = "invalid_approval"


Executor = Callable[["ApprovalView", dict[str, Any]], Awaitable[str]]
Listener = Callable[["ApprovalView"], Awaitable[None] | None]


@dataclass(frozen=True)
class ApprovalSource:
    """How a source's items continue: ``execute`` runs an approved ``action`` (its answer is
    stored as the result); ``on_decided`` hears every decision (to tell a customer, to move a
    step on)."""

    execute: Executor | None = None
    on_decided: Listener | None = None
    label: str = ""


@dataclass(frozen=True)
class ApprovalView:
    id: str
    source: str
    source_label: str
    kind: str
    ref: str
    binding: str
    rev: int
    title: str
    summary: str
    tool: str | None
    fingerprint: str
    arguments_preview: str
    context: dict[str, Any]
    untrusted: bool
    status: str
    note: str
    result: str
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime
    expires_at: datetime | None


def fingerprint(tool: str, arguments: dict[str, Any]) -> str:
    """SHA-256 of the tool name and its exact arguments (key order does not matter)."""
    body = json.dumps(
        {"tool": tool, "arguments": arguments},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _preview(arguments: dict[str, Any] | None) -> str:
    if not arguments:
        return ""
    text = json.dumps(arguments, ensure_ascii=False, indent=1, sort_keys=True)
    return _clip(text, 2000)


class ApprovalService:
    """The approval queue of one Brain."""

    def __init__(
        self,
        db: Database,
        vault: Vault,
        audit: AuditLog,
        *,
        notify: Callable[[ApprovalView], object] | None = None,
    ) -> None:
        self._db = db
        self._vault = vault
        self._audit = audit
        self.notify = notify
        self.sources: dict[str, ApprovalSource] = {}
        #: Called after any change of the list (the web button refreshes its count).
        self.changed: list[Callable[[], None]] = []

    # ------------------------------------------------------------------ sources
    def register(
        self,
        source: str,
        *,
        execute: Executor | None = None,
        on_decided: Listener | None = None,
        label: str = "",
    ) -> None:
        """Say how items of ``source`` continue once decided (e.g. ``chatbot``, ``team``)."""
        self.sources[source] = ApprovalSource(execute, on_decided, label or source)

    # ------------------------------------------------------------------ views
    def _view(self, row: Approval, *, arguments: dict[str, Any] | None = None) -> ApprovalView:
        if arguments is None and row.arguments_enc:
            arguments = self._arguments(row)
        try:
            context = json.loads(row.context or "{}")
        except ValueError:
            context = {}
        source = self.sources.get(row.source)
        return ApprovalView(
            id=row.id,
            source=row.source,
            source_label=source.label if source else row.source,
            kind=row.kind,
            ref=row.ref,
            binding=row.binding,
            rev=row.rev,
            title=row.title,
            summary=row.summary,
            tool=row.tool,
            fingerprint=row.fingerprint,
            arguments_preview=_preview(arguments),
            context=context if isinstance(context, dict) else {},
            untrusted=row.untrusted,
            status=row.status,
            note=row.note,
            result=row.result,
            decided_by=row.decided_by,
            decided_at=row.decided_at,
            created_at=row.created_at,
            expires_at=row.expires_at,
        )

    def _arguments(self, row: Approval) -> dict[str, Any]:
        if not row.arguments_enc:
            return {}
        try:
            data = json.loads(self._vault.decrypt(row.arguments_enc))
        except (VaultError, ValueError):
            logger.warning("approval arguments unreadable", extra={"approval": row.id})
            return {}
        return data if isinstance(data, dict) else {}

    def _changed(self) -> None:
        for listener in list(self.changed):
            try:
                listener()
            except Exception:  # a listener must never fail the queue
                logger.warning("approval listener failed", exc_info=True)

    # ------------------------------------------------------------------ asking
    def request(
        self,
        source: str,
        kind: Kind,
        title: str,
        *,
        summary: str = "",
        ref: str = "",
        tool: str | None = None,
        arguments: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        binding: str = "",
        rev: int = 0,
        untrusted: bool = True,
        ttl_hours: int = DEFAULT_TTL_HOURS,
    ) -> ApprovalView:
        """Put an item in the queue (or return the same one still waiting).

        An ``action`` needs ``tool``; its ``arguments`` are kept exactly, encrypted. The same
        call asked again by the same asker while the first still waits is not stored twice."""
        if kind not in KINDS:
            raise InvalidApprovalError("unknown approval kind")
        title = _clip(title, MAX_TITLE)
        if not title or not source:
            raise InvalidApprovalError("title and source are required")
        if kind == "action" and not tool:
            raise InvalidApprovalError("an action names its tool")
        args = dict(arguments or {})
        raw = json.dumps(args, ensure_ascii=False, sort_keys=True)
        if len(raw) > MAX_ARGUMENTS:
            raise InvalidApprovalError("the arguments are too long")
        print_ = fingerprint(tool or "", args) if tool else ""
        context_text = json.dumps(context or {}, ensure_ascii=False, sort_keys=True)
        if len(context_text) > MAX_ARGUMENTS:
            raise InvalidApprovalError("the context is too long")
        now = utcnow()
        with self._db.session() as session:
            if print_:
                same = session.scalars(
                    select(Approval).where(
                        Approval.source == source,
                        Approval.ref == ref,
                        Approval.fingerprint == print_,
                        Approval.status == "pending",
                    )
                ).first()
                if same is not None:
                    return self._view(same, arguments=args)
            row = Approval(
                id=uuid.uuid4().hex,
                source=source,
                kind=kind,
                ref=_clip(ref, 120),
                binding=_clip(binding, 200),
                rev=rev,
                title=title,
                summary=_clip(summary, MAX_SUMMARY),
                tool=tool,
                fingerprint=print_,
                arguments_enc=self._vault.encrypt(raw) if tool else None,
                context=context_text,
                untrusted=untrusted,
                status="pending",
                created_at=now,
                expires_at=now + timedelta(hours=max(1, ttl_hours)),
            )
            session.add(row)
            session.flush()
            view = self._view(row, arguments=args)
        self._audit.record(
            "approval.request",
            "success",
            actor=source,
            target=view.id,
            details={"kind": kind, "tool": tool or "", "ref": view.ref},
        )
        if self.notify is not None:
            try:
                self.notify(view)
            except Exception:  # the bell must not stop the request
                logger.warning("approval notice failed", exc_info=True)
        self._changed()
        return view

    # ------------------------------------------------------------------ reading
    def get(self, approval_id: str) -> ApprovalView:
        with self._db.session() as session:
            row = session.get(Approval, approval_id)
            if row is None:
                raise NotFoundError("approval not found")
            return self._view(row)

    def arguments(self, approval_id: str) -> dict[str, Any]:
        """The exact arguments of a held call (decrypted)."""
        with self._db.session() as session:
            row = session.get(Approval, approval_id)
            if row is None:
                raise NotFoundError("approval not found")
            return self._arguments(row)

    def listing(self, which: str = "pending", *, limit: int = 100) -> list[ApprovalView]:
        """``pending`` (waiting, oldest first) or ``done`` (decided, newest first)."""
        self.expire()
        with self._db.session() as session:
            query = select(Approval)
            if which == "pending":
                query = query.where(Approval.status.in_(OPEN)).order_by(Approval.created_at)
            else:
                query = query.where(Approval.status.not_in(OPEN)).order_by(
                    Approval.updated_at.desc()
                )
            rows = session.scalars(query.limit(max(1, min(limit, 500)))).all()
            return [self._view(row) for row in rows]

    def pending_count(self, *, fresh: bool = False) -> int:
        """How many wait. ``fresh``: :meth:`listing` has just closed what ran out."""
        if not fresh:
            self.expire()
        with self._db.session() as session:
            query = select(func.count(Approval.id)).where(Approval.status.in_(OPEN))
            return int(session.scalar(query) or 0)

    def of_ref(self, source: str, ref: str, *, limit: int = 50) -> list[ApprovalView]:
        with self._db.session() as session:
            rows = session.scalars(
                select(Approval)
                .where(Approval.source == source, Approval.ref == ref)
                .order_by(Approval.created_at.desc())
                .limit(limit)
            ).all()
            return [self._view(row) for row in rows]

    # ------------------------------------------------------------------ deciding
    def _set(
        self,
        approval_id: str,
        frm: tuple[str, ...],
        to: str,
        **values: Any,
    ) -> bool:
        """Compare-and-set: change the status only when it is still one of ``frm``."""
        with self._db.session() as session:
            result = session.execute(
                update(Approval)
                .where(Approval.id == approval_id, Approval.status.in_(frm))
                .values(status=to, updated_at=utcnow(), **values)
                .execution_options(synchronize_session=False)
            )
            return bool(getattr(result, "rowcount", 0))

    async def decide(
        self,
        approval_id: str,
        decision: str,
        *,
        actor: str,
        note: str = "",
        idempotency_key: str | None = None,
    ) -> ApprovalView:
        """The owner's decision on one item. Only this method (behind the owner-only route)
        ever approves. Returns the item as it is afterwards."""
        if decision not in DECISIONS:
            raise InvalidApprovalError("unknown decision")
        note = _clip(note, MAX_NOTE)
        if decision == "request_changes" and not note:
            raise InvalidApprovalError("say what should change")
        key = (idempotency_key or "").strip()[:64] or None
        self.expire()
        current = self.get(approval_id)
        if key and current.status != "pending":
            with self._db.session() as session:
                row = session.get(Approval, approval_id)
                if row is not None and row.idempotency_key == key:
                    return self._view(row)  # the same click again: same answer
        source = self.sources.get(current.source)
        runs_here = (
            decision == "approve"
            and current.kind == "action"
            and source is not None
            and source.execute is not None
        )
        targets = {
            "approve": "running" if runs_here else "approved",
            "request_changes": "changes_requested",
            "reject": "rejected",
            "revoke": "revoked",
        }
        frm = ("approved",) if decision == "revoke" else ("pending",)
        done = self._set(
            approval_id,
            frm,
            targets[decision],
            note=note,
            decided_by=actor,
            decided_at=utcnow(),
            idempotency_key=key,
        )
        if not done:
            raise ConflictError(
                "this item was already decided", status=self.get(approval_id).status
            )
        self._audit.record(
            f"approval.{decision}",
            "success",
            actor=actor,
            target=approval_id,
            details={"source": current.source, "tool": current.tool or ""},
        )
        if runs_here and source is not None and source.execute is not None:
            await self._run(approval_id, source.execute)
        view = self.get(approval_id)
        if source is not None and source.on_decided is not None:
            try:
                outcome = source.on_decided(view)
                if inspect.isawaitable(outcome):
                    await outcome
            except Exception:  # the decision stands even when the source cannot continue
                logger.warning("approval follow-up failed", exc_info=True)
        self._changed()
        return view

    async def _run(self, approval_id: str, execute: Executor) -> None:
        view = self.get(approval_id)
        arguments = self.arguments(approval_id)
        if fingerprint(view.tool or "", arguments) != view.fingerprint:
            # The stored call no longer matches what the owner saw: never run it.
            self._set(approval_id, ("running",), "failed", result="the held call changed")
            return
        try:
            text = await execute(view, arguments)
        except Exception as exc:
            logger.warning("approved action failed", exc_info=True)
            message = exc.message if isinstance(exc, EveError) else type(exc).__name__
            self._set(approval_id, ("running",), "failed", result=_clip(message, MAX_RESULT))
            return
        self._set(approval_id, ("running",), "done", result=_clip(str(text), MAX_RESULT))

    def consume(self, approval_id: str, print_: str) -> bool:
        """For a source that runs the approved call itself (a Team step): take the approval
        for exactly this call, once. ``False`` when it is not approved or for another call."""
        view = self.get(approval_id)
        if view.fingerprint != print_:
            return False
        done = self._set(approval_id, ("approved",), "done", result="used")
        if done:
            self._changed()
        return done

    # ------------------------------------------------------------------ housekeeping
    def supersede(self, source: str, binding: str, rev: int) -> int:
        """Items of ``binding`` older than ``rev`` stop waiting: the step changed."""
        with self._db.session() as session:
            result = session.execute(
                update(Approval)
                .where(
                    Approval.source == source,
                    Approval.binding == binding,
                    Approval.rev < rev,
                    Approval.status.in_(("pending", "approved")),
                )
                .values(status="superseded", updated_at=utcnow())
                .execution_options(synchronize_session=False)
            )
            count = int(getattr(result, "rowcount", 0) or 0)
        if count:
            self._changed()
        return count

    def pending_of(self, source: str, ref: str) -> int:
        """How many items of ``ref`` wait for a decision."""
        with self._db.session() as session:
            return int(
                session.scalar(
                    select(func.count())
                    .select_from(Approval)
                    .where(
                        Approval.source == source,
                        Approval.ref == ref,
                        Approval.status == "pending",
                    )
                )
                or 0
            )

    def forget_where(self, source: str, ref: str, context: dict[str, str]) -> int:
        """Delete the items of ``ref`` whose context holds all of ``context`` (a customer's
        data erased, Q5)."""
        removed = 0
        with self._db.session() as session:
            rows = session.scalars(
                select(Approval).where(Approval.source == source, Approval.ref == ref)
            ).all()
            for row in rows:
                try:
                    ctx = json.loads(row.context or "{}")
                except ValueError:
                    ctx = {}
                if isinstance(ctx, dict) and all(ctx.get(k) == v for k, v in context.items()):
                    session.delete(row)
                    removed += 1
        if removed:
            self._changed()
        return removed

    def cancel(self, source: str, ref: str) -> int:
        """Everything still open for ``ref`` (a deleted bot, a stopped job) is cancelled."""
        with self._db.session() as session:
            result = session.execute(
                update(Approval)
                .where(
                    Approval.source == source,
                    Approval.ref == ref,
                    Approval.status.in_(("pending", "approved")),
                )
                .values(status="cancelled", updated_at=utcnow())
                .execution_options(synchronize_session=False)
            )
            count = int(getattr(result, "rowcount", 0) or 0)
        if count:
            self._changed()
        return count

    def forget(self, source: str, ref: str) -> int:
        """Delete every item of ``ref`` (a customer's data erased, a bot deleted for good)."""
        with self._db.session() as session:
            rows = session.scalars(
                select(Approval).where(Approval.source == source, Approval.ref == ref)
            ).all()
            for row in rows:
                session.delete(row)
            return len(rows)

    def expire(self, now: datetime | None = None) -> int:
        """Items nobody decided in time stop waiting (nothing runs)."""
        moment = now or utcnow()
        with self._db.session() as session:
            result = session.execute(
                update(Approval)
                .where(
                    Approval.status.in_(("pending", "approved")),
                    Approval.expires_at.is_not(None),
                    Approval.expires_at < moment,
                )
                .values(status="expired", updated_at=moment)
                .execution_options(synchronize_session=False)
            )
            count = int(getattr(result, "rowcount", 0) or 0)
        if count:
            self._prune()
        return count

    def _prune(self) -> None:
        with self._db.session() as session:
            old = session.scalars(
                select(Approval)
                .where(Approval.status.not_in(("pending", "approved", "running")))
                .order_by(Approval.updated_at.desc())
                .offset(KEEP_DONE)
            ).all()
            for row in old:
                session.delete(row)

    def recover(self) -> int:
        """At start: a call cut short by a restart is marked failed and never run again."""
        with self._db.session() as session:
            result = session.execute(
                update(Approval)
                .where(Approval.status == "running")
                .values(
                    status="failed",
                    result="Eve restarted while this ran; it is not run again.",
                    updated_at=utcnow(),
                )
                .execution_options(synchronize_session=False)
            )
            return int(getattr(result, "rowcount", 0) or 0)
