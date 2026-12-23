# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Incidents of background work and Eve Core's decision on each (v0.0.3 C8, "Sự cố").

When a loop pauses itself, a reminder that runs a prompt fails, or Eve's work on a card fails,
Eve Core decides one of three things, as in ma_nguon-mau:

* ``retry``: run it again ONCE, for a passing problem (network, time-out, a busy Model). Only
  reminders and cards are run again; a loop or a webhook never is.
* ``notify``: tell the owner in one or two sentences when only the owner can fix it (sign in
  again, a key, a permission, a plan out of quota, a connection not set up, a job switched off).
* ``quiet``: the work is fine again by itself.

The model may only choose among what Eve's own hard rules allow: an error about signing in or a
key is never run again, an incident is run again at most once, and a retry that fails again is
reported once. Without a Model the rules decide alone from the error text.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from eve.core.db import Database, utcnow
from eve.core.errors import EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level, error_text
from eve.loops.models import Incident
from eve.providers.base import Message, ProviderRequest, Role
from eve.providers.registry import ProviderRegistry

logger = logging.getLogger(__name__)

RETRY_SOURCES = ("job", "card")
TRANSIENT = ("network", "timeout", "busy")
_CAUSES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "auth",
        re.compile(
            r"(401|403|unauthori|forbidden|sign.?in|log.?in|đăng nhập|token (hết hạn|expired)"
            r"|api key|khoá|invalid key|credential|oauth)",
            re.IGNORECASE,
        ),
    ),
    ("quota", re.compile(r"(429|quota|rate.?limit|hết lượt|usage limit|credit)", re.IGNORECASE)),
    ("timeout", re.compile(r"(timeout|timed out|hết giờ|took longer)", re.IGNORECASE)),
    (
        "network",
        re.compile(
            r"(connection|network|dns|unreachable|reset by peer|502|503|504|mạng)", re.IGNORECASE
        ),
    ),
    ("busy", re.compile(r"(busy|overloaded|đang bận|529)", re.IGNORECASE)),
    (
        "config",
        re.compile(
            r"(not connected|chưa kết nối|no model|chưa có model|not configured|missing)",
            re.IGNORECASE,
        ),
    ),
    ("off", re.compile(r"(switched off|disabled|đang tắt|paused|tạm dừng)", re.IGNORECASE)),
)
TRIAGE_SYSTEM = (
    "Bạn là Eve Core, lo sức khoẻ việc nền của bộ não. Đọc một sự cố và chọn đúng một quyết "
    "định: retry (chạy lại một lần, chỉ khi lỗi thoáng qua), notify (báo chủ khi chỉ chủ gỡ "
    "được), quiet (đã tự ổn). Không dùng công cụ. Chỉ trả về JSON "
    '{"decision": "retry|notify|quiet", "note": "một câu cho chủ"}.'
)


def classify(error: str) -> str:
    for cause, pattern in _CAUSES:
        if pattern.search(error or ""):
            return cause
    return "other"


def allowed_decisions(source: str, cause: str, retried: bool) -> tuple[str, ...]:
    """What Eve's hard rules allow for this incident."""
    if cause in ("auth", "config", "off", "quota"):
        return ("notify",)
    if source in RETRY_SOURCES and not retried and cause in TRANSIENT:
        return ("retry", "notify", "quiet")
    return ("notify", "quiet")


def rule_decision(source: str, cause: str, retried: bool) -> str:
    options = allowed_decisions(source, cause, retried)
    return "retry" if "retry" in options else "notify"


@dataclass(frozen=True)
class IncidentView:
    id: int
    source: str
    ref: str
    title: str
    error: str
    cause: str
    decision: str
    by_model: bool
    retried: bool
    status: str
    note: str
    created_at: datetime
    closed_at: datetime | None


def _view(row: Incident) -> IncidentView:
    return IncidentView(
        id=row.id,
        source=row.source,
        ref=row.ref,
        title=row.title,
        error=row.error,
        cause=row.cause,
        decision=row.decision,
        by_model=row.by_model,
        retried=row.retried,
        status=row.status,
        note=row.note,
        created_at=row.created_at,
        closed_at=row.closed_at,
    )


CAUSE_TEXT = {
    "auth": "Cần đăng nhập lại hoặc kiểm tra khoá của kết nối.",
    "quota": "Model hoặc dịch vụ đã hết lượt dùng.",
    "config": "Một kết nối hay Model chưa được thiết lập.",
    "off": "Việc hoặc kết nối đang tắt.",
    "timeout": "Việc chạy quá lâu.",
    "network": "Mạng chập chờn.",
    "busy": "Model đang quá tải.",
    "other": "Việc nền gặp lỗi.",
}


class IncidentService:
    """Incidents of one Brain."""

    def __init__(
        self, db: Database, inbox: InboxService, *, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self._db = db
        self._inbox = inbox
        self._clock = clock
        #: Set by the app: the models, and how to run a reminder or a card again.
        self.providers: ProviderRegistry | None = None
        self.retry: Callable[[str, str], Awaitable[None]] | None = None
        self.enabled: Callable[[], bool] = lambda: True

    def all(self, *, open_only: bool = False, limit: int = 200) -> list[IncidentView]:
        with self._db.session() as session:
            stmt = select(Incident)
            if open_only:
                stmt = stmt.where(Incident.status == "open")
            rows = session.scalars(stmt.order_by(Incident.created_at.desc()).limit(limit))
            return [_view(r) for r in rows]

    def summary(self, hours: int = 24) -> list[dict[str, Any]]:
        """Errors of the last ``hours`` grouped by cause, for the "Sự cố" tab."""
        since = self._clock() - timedelta(hours=hours)
        groups: dict[str, int] = {}
        with self._db.session() as session:
            for row in session.scalars(select(Incident).where(Incident.created_at >= since)):
                groups[row.cause] = groups.get(row.cause, 0) + 1
        return [{"cause": c, "count": n} for c, n in sorted(groups.items(), key=lambda x: -x[1])]

    def close(self, incident_id: int) -> IncidentView:
        with self._db.session() as session:
            row = session.get(Incident, incident_id)
            if row is None:
                raise NotFoundError("incident not found")
            row.status, row.closed_at = "closed", self._clock()
            return _view(row)

    def open_count(self) -> int:
        return len(self.all(open_only=True))

    def _was_retried(self, source: str, ref: str) -> bool:
        """A retry for the same work in the last hour (its failure is reported, not retried)."""
        since = self._clock() - timedelta(hours=1)
        with self._db.session() as session:
            row = session.scalars(
                select(Incident).where(
                    Incident.source == source,
                    Incident.ref == ref,
                    Incident.decision == "retry",
                    Incident.created_at >= since,
                )
            ).first()
            return row is not None

    async def report(
        self, source: str, ref: str, title: str, error: str, *, tell: bool = True
    ) -> IncidentView:
        """Record one incident, let Eve Core decide, and act on the decision. ``tell=False``
        when the work already told the owner itself (a loop that paused)."""
        cause = classify(error)
        retried = await asyncio.to_thread(self._was_retried, source, ref)
        decision, note, by_model = rule_decision(source, cause, retried), "", False
        if self.enabled() and self.providers is not None:
            try:
                decision, note, by_model = await self._ask_model(
                    source, title, error, cause, retried
                )
            except Exception:
                logger.warning("incident triage by the model failed", exc_info=True)
        view = await asyncio.to_thread(
            self._save, source, ref, title, error, cause, decision, note, by_model, retried
        )
        if decision == "notify" or (decision == "retry" and self.retry is None):
            if tell:
                await asyncio.to_thread(self._tell, view)
        elif decision == "retry" and self.retry is not None:
            try:
                await self.retry(source, ref)
            except Exception:
                logger.warning("retry after an incident failed", exc_info=True)
        return view

    async def _ask_model(
        self, source: str, title: str, error: str, cause: str, retried: bool
    ) -> tuple[str, str, bool]:
        if self.providers is None:
            raise EveError("providers are not available")
        options = allowed_decisions(source, cause, retried)
        steps = await asyncio.to_thread(self.providers.background, "light")
        prompt = json.dumps(
            {
                "source": source,
                "title": title,
                "error": error[:500],
                "cause": cause,
                "already_retried": retried,
                "allowed": list(options),
            },
            ensure_ascii=False,
        )
        request = ProviderRequest(
            messages=[Message(Role.USER, prompt)], system=TRIAGE_SYSTEM, max_tokens=300
        )
        completion, _ = await self.providers.complete(request, steps)
        match = re.search(r"\{.*\}", completion.text, re.DOTALL)
        if not match:
            raise EveError("no JSON in the triage answer")
        data = json.loads(match.group(0))
        decision = str(data.get("decision") or "").strip().lower()
        note = str(data.get("note") or "").strip()[:300]
        if decision not in options:
            # The hard rules win over the model.
            return rule_decision(source, cause, retried), note, False
        return decision, note, True

    def _save(
        self,
        source: str,
        ref: str,
        title: str,
        error: str,
        cause: str,
        decision: str,
        note: str,
        by_model: bool,
        retried: bool,
    ) -> IncidentView:
        with self._db.session() as session:
            row = Incident(
                source=source,
                ref=ref[:120],
                title=title[:200],
                error=error[:500],
                cause=cause,
                decision=decision,
                by_model=by_model,
                retried=retried,
                # "quiet" and "retry" need nothing from the owner; a retry that fails again
                # comes back as a new incident that tells the owner.
                status="open" if decision == "notify" else "closed",
                note=note,
                created_at=self._clock(),
                closed_at=None if decision == "notify" else self._clock(),
            )
            session.add(row)
            session.flush()
            return _view(row)

    def _tell(self, view: IncidentView) -> None:
        body = view.note or CAUSE_TEXT.get(view.cause, CAUSE_TEXT["other"])
        if view.retried:
            body += " Đã chạy lại một lần nhưng vẫn lỗi."
        self._inbox.add(
            InboxKind.SYSTEM,
            f"Sự cố: {view.title}",
            f"{body}\nLỗi: {error_text(view.error[:300])}",
            level=Level.ERROR,
            source_ref=f"incident:{view.id}",
        )
