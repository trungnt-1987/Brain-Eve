# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Usage statistics (v0.1.0, F12, Settings > "Mức dùng").

Read-only sums over what Eve already stores: the tokens of each assistant message
(``chat_messages``), of each turn of a Team (``team_turns``) and of each
learning pass (``learning_runs``, one total), plus the calls of customer chatbots and
background jobs, the steps of workflows and the pictures drawn (``usage_events``, B7). No text
of any message leaves this module, only counts and the title of a chat. Eve keeps no price
list, so there is no cost here, only tokens and turns. What the figures cannot see is said in
``missing`` (calls made before Eve started counting them, or by a Model that reports no tokens).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select

from eve.chat.models import ChatMessage, Conversation
from eve.core.db import Database
from eve.core.errors import EveError
from eve.learning.models import LearningRun
from eve.teams.models import Team, TeamTurn
from eve.usage.models import UsageEvent

PERIODS = (
    "today",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "last_3_months",
    "this_year",
)
GROUPS = ("model", "provider", "assistant", "chat", "source")
#: Rows read from each table for one period: a guard, not a limit people reach.
MAX_ROWS = 200_000
#: Groups shown before the rest is folded into one "other" row.
TOP = 30
#: What the figures still cannot see, so the page can say so.
MISSING = ("unreported",)
CORE_KEY = "eve"


@dataclass
class Bucket:
    input: int = 0
    output: int = 0
    turns: int = 0
    estimated: bool = False
    label: str | None = None

    def add(self, tin: int, tout: int, estimated: bool) -> None:
        self.input += tin
        self.output += tout
        self.turns += 1
        self.estimated = self.estimated or estimated

    def out(self, key: str) -> dict[str, Any]:
        return {
            "key": key,
            "label": self.label,
            "input": self.input,
            "output": self.output,
            "turns": self.turns,
            "estimated": self.estimated,
        }


class UsageError(EveError):
    """Bad period, group or time zone."""

    status_code = 422
    code = "invalid_usage"


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise UsageError("unknown time zone") from exc


def _day_start(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)


def period_range(
    period: str, tz: ZoneInfo, now: datetime | None = None
) -> tuple[datetime, datetime]:
    """``[since, until)`` in UTC for the period, as the owner's calendar sees it."""
    if period not in PERIODS:
        raise UsageError(f"period must be one of {', '.join(PERIODS)}")
    today = (now or datetime.now(UTC)).astimezone(tz).date()
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    if period == "today":
        start, end = today, today + timedelta(days=1)
    elif period == "yesterday":
        start, end = today - timedelta(days=1), today
    elif period == "this_week":
        start, end = monday, monday + timedelta(days=7)
    elif period == "last_week":
        start, end = monday - timedelta(days=7), monday
    elif period == "this_month":
        start, end = first, _next_month(first)
    elif period == "last_month":
        start, end = _prev_month(first), first
    elif period == "last_3_months":
        start, end = _prev_month(_prev_month(first)), _next_month(first)
    else:
        start, end = (
            today.replace(month=1, day=1),
            today.replace(year=today.year + 1, month=1, day=1),
        )
    return _day_start(start, tz), _day_start(end, tz)


def _next_month(day: date) -> date:
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def _prev_month(day: date) -> date:
    return date(day.year - (day.month == 1), (day.month - 2) % 12 + 1, 1)


def _previous(since: datetime, until: datetime) -> tuple[datetime, datetime]:
    """The span just before, as long as this one (for the change in percent)."""
    return since - (until - since), since


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class UsageService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def report(
        self,
        user_id: int,
        *,
        period: str = "this_month",
        group: str = "model",
        tz_name: str = "UTC",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if group not in GROUPS:
            raise UsageError(f"group must be one of {', '.join(GROUPS)}")
        tz = zone(tz_name)
        since, until = period_range(period, tz, now)
        before = _previous(since, until)
        with self._db.session() as session:
            events, truncated = self._events(session, user_id, since, until)
            previous, _ = self._events(session, user_id, *before)
            learning = self._learning(session, since, until)
        totals = Bucket()
        buckets: dict[str, Bucket] = defaultdict(Bucket)
        days: dict[date, Bucket] = defaultdict(Bucket)
        sources: dict[str, Bucket] = defaultdict(Bucket)
        for event in events:
            totals.add(event["in"], event["out"], event["estimated"])
            sources[event["source"]].add(event["in"], event["out"], event["estimated"])
            key, label = _group_of(event, group)
            bucket = buckets[key]
            bucket.label = bucket.label or label
            bucket.add(event["in"], event["out"], event["estimated"])
            days[event["at"].astimezone(tz).date()].add(
                event["in"], event["out"], event["estimated"]
            )
        before_total = sum(e["in"] + e["out"] for e in previous)
        now_total = totals.input + totals.output
        delta = (
            None if before_total == 0 else round((now_total - before_total) * 100 / before_total, 1)
        )
        ranked = sorted(buckets.items(), key=lambda kv: kv[1].input + kv[1].output, reverse=True)
        rows = [bucket.out(key) for key, bucket in ranked[:TOP]]
        if len(ranked) > TOP:
            rest = Bucket(label=None)
            for _, bucket in ranked[TOP:]:
                rest.input += bucket.input
                rest.output += bucket.output
                rest.turns += bucket.turns
                rest.estimated = rest.estimated or bucket.estimated
            rows.append(rest.out("~other"))
        series = [
            {
                "day": day.isoformat(),
                "input": bucket.input,
                "output": bucket.output,
                "turns": bucket.turns,
            }
            for day, bucket in sorted(days.items())
        ]
        return {
            "period": period,
            "group": group,
            "tz": tz_name,
            "since": since.isoformat(),
            "until": until.isoformat(),
            "totals": {
                "input": totals.input,
                "output": totals.output,
                "turns": totals.turns,
                "estimated": totals.estimated,
            },
            "delta_pct": delta,
            "rows": rows,
            "series": series,
            "sources": {
                **{name: bucket.out(name) for name, bucket in sources.items()},
                "learning": learning,
            },
            "missing": list(MISSING),
            "truncated": truncated,
        }

    # -- reading ---------------------------------------------------------------------------

    def _events(
        self, session: Any, user_id: int, since: datetime, until: datetime
    ) -> tuple[list[dict[str, Any]], bool]:
        out: list[dict[str, Any]] = []
        rows = session.execute(
            select(
                ChatMessage.created_at,
                ChatMessage.provider,
                ChatMessage.model,
                ChatMessage.input_tokens,
                ChatMessage.output_tokens,
                ChatMessage.tokens_estimated,
                ChatMessage.conversation_id,
                Conversation.title,
                Conversation.persona,
            )
            .join(Conversation, Conversation.id == ChatMessage.conversation_id)
            .where(
                Conversation.user_id == user_id,
                ChatMessage.role == "assistant",
                ChatMessage.created_at >= since,
                ChatMessage.created_at < until,
            )
            .limit(MAX_ROWS)
        ).all()
        for at, provider, model, tin, tout, estimated, conv, title, persona in rows:
            if (persona or "").startswith("workflow:") and not (provider or tin or tout):
                continue  # the result of a run: its steps are counted as they run (RQA3-03)
            who = (
                persona.removeprefix("agent:")
                if persona and persona.startswith("agent:")
                else (CORE_KEY if not persona or persona == "core" else persona)
            )
            out.append(
                {
                    "source": "chat",
                    "at": _aware(at),
                    "provider": provider or "",
                    "model": model or "",
                    "in": int(tin or 0),
                    "out": int(tout or 0),
                    "estimated": bool(estimated),
                    "assistant": who,
                    "chat": conv,
                    "title": title or "",
                }
            )
        turns = session.execute(
            select(
                TeamTurn.engine_at,
                TeamTurn.agent,
                TeamTurn.team_id,
                TeamTurn.tokens_in,
                TeamTurn.tokens_out,
                TeamTurn.estimated,
                TeamTurn.provider,
                TeamTurn.model,
                Team.name,
            )
            .join(Team, Team.id == TeamTurn.team_id, isouter=True)
            .where(
                TeamTurn.engine_at.is_not(None),
                TeamTurn.engine_at >= since,
                TeamTurn.engine_at < until,
            )
            .limit(MAX_ROWS)
        ).all()
        for at, agent, team_id, tin, tout, estimated, provider, model, team_name in turns:
            if not (tin or tout):
                continue
            out.append(
                {
                    "source": "team",
                    "at": _aware(at),
                    "provider": provider or "",
                    "model": model or "",
                    "in": int(tin or 0),
                    "out": int(tout or 0),
                    "estimated": bool(estimated),
                    "assistant": agent,
                    "chat": f"team:{team_id}",
                    "title": team_name or "",
                }
            )
        counted = session.execute(
            select(
                UsageEvent.at,
                UsageEvent.source,
                UsageEvent.provider,
                UsageEvent.model,
                UsageEvent.tokens_in,
                UsageEvent.tokens_out,
                UsageEvent.estimated,
            )
            .where(UsageEvent.at >= since, UsageEvent.at < until)
            .limit(MAX_ROWS)
        ).all()
        for at, source, provider, model, tin, tout, estimated in counted:
            out.append(
                {
                    "source": source,
                    "at": _aware(at),
                    "provider": provider or "",
                    "model": model or "",
                    "in": int(tin or 0),
                    "out": int(tout or 0),
                    "estimated": bool(estimated),
                    # Not tied to one assistant or chat: "@" and the kind of work, which the page
                    # names (it called the empty key "Eve", beside the real one; QA1-13).
                    "assistant": f"@{source}",
                    "chat": f"@{source}",
                    "title": "",
                }
            )
        return out, any(len(part) >= MAX_ROWS for part in (rows, turns, counted))

    @staticmethod
    def _learning(session: Any, since: datetime, until: datetime) -> dict[str, Any]:
        rows = session.execute(
            select(LearningRun.tokens).where(
                LearningRun.started_at >= since, LearningRun.started_at < until
            )
        ).all()
        tokens = sum(int(r[0] or 0) for r in rows)
        # One total per pass: the split into in and out is not kept.
        return {"key": "learning", "label": None, "total": tokens, "turns": len(rows)}


def _group_of(event: dict[str, Any], group: str) -> tuple[str, str | None]:
    """The key of the row an event belongs to, and the name to show (None = the page names it)."""
    if group == "model":
        return event["model"] or "", event["model"] or None
    if group == "provider":
        return event["provider"] or "", event["provider"] or None
    if group == "assistant":
        key = event["assistant"]
        return key, None if key == CORE_KEY or key.startswith("@") else key
    if group == "chat":
        return event["chat"], event["title"] or None
    return event["source"], None
