# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What the Bộ phán xử keeps, per bot and per chat, in the Brain's database (3C).

Text is encrypted with the Brain's key. Unlabelled decisions go after 14 days; labelled ones,
learned cases (the owner's too, only the starting cases stay) and the change log after 180 days;
expired watches and old questions go too. The clean-up runs every 400 writes and every hour from
the review loop. Caps: 500 cases per bot, 200 per chat, 15 lessons.
"""

from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update

from eve.chatbots.judge.models import (
    JudgeCase,
    JudgeChange,
    JudgeCount,
    JudgeDecision,
    JudgeLesson,
    JudgeOffset,
    JudgeProfile,
    JudgeQuestion,
    JudgeReview,
    JudgeTuning,
    JudgeWatch,
)
from eve.chatbots.judge.policy import OFFSET_LIMIT, STORE_TEXT_MAX, Case
from eve.chatbots.judge.text import jaccard, tokens
from eve.core.db import Database, utcnow
from eve.security.vault import Vault, VaultError

UNLABELLED_DAYS = 14
LABELLED_DAYS = 180
OFFSET_HALF_LIFE_DAYS = 14
MAX_CASES_PER_BOT = 500
MAX_CASES_PER_CHAT = 200
MAX_LESSONS = 15
PURGE_EVERY = 400
CASE_SCAN = 600
#: Decrypted cases of a bot are reused this long (any change to the cases drops them).
CASE_CACHE_S = 60.0
CHANGE_DAYS = 180
LIVE_CHANGES = ("applied", "kept")


@dataclass
class DecisionView:
    id: int
    bot_id: str
    account_id: str
    chat_id: str
    msg_id: str
    at: datetime
    text: str
    sender: str
    sender_id: str
    sender_role: str
    level: str
    signals: dict[str, Any]
    candidate: bool
    verdict: str
    score: float | None
    threshold: float | None
    reason: str
    code: str
    label: str | None
    label_weight: float
    reaction: str

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "account_id": self.account_id,
            "chat_id": self.chat_id,
            "at": self.at.isoformat(),
            "text": self.text,
            "sender": self.sender,
            "sender_id": self.sender_id,
            "sender_role": self.sender_role,
            "level": self.level,
            "candidate": self.candidate,
            "verdict": self.verdict,
            "score": self.score,
            "threshold": self.threshold,
            "reason": self.reason,
            "code": self.code,
            "label": self.label,
            "reaction": self.reaction,
        }


def _age_days(at: datetime, now: datetime) -> float:
    if at.tzinfo is None and now.tzinfo is not None:
        now = now.replace(tzinfo=None)
    return max(0.0, (now - at).total_seconds() / 86400)


def _count(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


class JudgeStore:
    """Decisions, cases, watches, profiles, thresholds, lessons, knobs, changes, reviews."""

    def __init__(self, db: Database, vault: Vault) -> None:
        self._db = db
        self._vault = vault
        self._writes = 0
        self._lock = threading.Lock()
        #: bot id -> (monotonic time, rows): the cases decrypted once, not on every message.
        self._case_cache: dict[str, tuple[float, list[tuple[Any, ...]]]] = {}

    def _cases_changed(self) -> None:
        with self._lock:
            self._case_cache.clear()

    # ------------------------------------------------------------------ helpers
    def _enc(self, text: str) -> str:
        return self._vault.encrypt(text) if text else ""

    def _dec(self, token: str) -> str:
        if not token:
            return ""
        try:
            return self._vault.decrypt(token)
        except VaultError:
            return ""

    def _wrote(self) -> None:
        with self._lock:
            self._writes += 1
            due = self._writes % PURGE_EVERY == 0
        if due:
            self.purge()

    def _decision(self, row: JudgeDecision) -> DecisionView:
        try:
            signals = json.loads(row.signals or "{}")
        except ValueError:
            signals = {}
        return DecisionView(
            row.id, row.bot_id, row.account_id, row.chat_id, row.msg_id, row.at,
            self._dec(row.text_enc), self._dec(row.sender_enc), row.sender_id, row.sender_role,
            row.level, signals if isinstance(signals, dict) else {}, row.candidate, row.verdict,
            row.score, row.threshold, self._dec(row.reason_enc), row.code, row.label,
            row.label_weight, row.reaction,
        )  # fmt: skip

    # ------------------------------------------------------------------ decisions
    def add_decision(
        self,
        *,
        bot_id: str,
        account_id: str,
        chat_id: str,
        msg_id: str,
        text: str,
        sender: str,
        sender_id: str,
        sender_role: str,
        level: str,
        signals: dict[str, Any],
        candidate: bool,
        verdict: str,
        score: float | None,
        threshold: float | None,
        reason: str,
        code: str,
        reaction: str = "",
    ) -> int:
        with self._db.session() as session:
            row = JudgeDecision(
                bot_id=bot_id, account_id=account_id, chat_id=chat_id[:128], msg_id=msg_id[:128],
                text_enc=self._enc(text[:STORE_TEXT_MAX]), sender_enc=self._enc(sender[:120]),
                sender_id=sender_id[:128], sender_role=sender_role[:8], level=level[:8],
                signals=json.dumps(signals)[:2000], candidate=candidate, verdict=verdict[:8],
                score=score, threshold=threshold, reason_enc=self._enc(reason[:200]),
                code=code[:24], reaction=reaction[:8], label_weight=0.0,
            )  # fmt: skip
            session.add(row)
            session.flush()
            new_id = row.id
        self._wrote()
        return new_id

    def decision(self, decision_id: int) -> DecisionView | None:
        with self._db.session() as session:
            row = session.get(JudgeDecision, decision_id)
            return self._decision(row) if row is not None else None

    def retract(self, decision_id: int, code: str) -> None:
        """A reply that was not sent after all: silent, and no longer watched."""
        with self._db.session() as session:
            session.execute(
                update(JudgeDecision)
                .where(JudgeDecision.id == decision_id, JudgeDecision.label.is_(None))
                .values(verdict="silent", code=code[:24])
            )
            session.execute(delete(JudgeWatch).where(JudgeWatch.decision_id == decision_id))

    def set_label(
        self, decision_id: int, label: str, weight: float, *, force: bool
    ) -> tuple[str | None, float] | None:
        """Label a decision. Returns the previous (label, weight), or None when nothing
        changed (already labelled and not forced, or the same label again)."""
        with self._db.session() as session:
            row = session.get(JudgeDecision, decision_id)
            if row is None:
                return None
            before = (row.label, row.label_weight)
            if row.label is not None and not force:
                return None
            if row.label == label and abs(row.label_weight - weight) < 1e-9:
                return None
            row.label, row.label_weight, row.label_at = label, weight, utcnow()
        return before

    def decisions(
        self,
        bot_id: str,
        *,
        limit: int = 100,
        only_silent: bool = False,
        account_id: str = "",
        chat_id: str = "",
        since: datetime | None = None,
        labels: tuple[str, ...] = (),
        codes: tuple[str, ...] = (),
        candidates_only: bool = False,
    ) -> list[DecisionView]:
        stmt = select(JudgeDecision).where(JudgeDecision.bot_id == bot_id)
        if only_silent:
            stmt = stmt.where(JudgeDecision.verdict == "silent")
        if account_id:
            stmt = stmt.where(JudgeDecision.account_id == account_id)
        if chat_id:
            stmt = stmt.where(JudgeDecision.chat_id == chat_id)
        if since is not None:
            stmt = stmt.where(JudgeDecision.at >= since)
        if labels:
            stmt = stmt.where(JudgeDecision.label.in_(labels))
        if codes:
            stmt = stmt.where(JudgeDecision.code.in_(codes))
        if candidates_only:
            stmt = stmt.where(JudgeDecision.candidate.is_(True))
        stmt = stmt.order_by(JudgeDecision.id.desc()).limit(max(1, min(limit, 1000)))
        with self._db.session() as session:
            return [self._decision(r) for r in session.scalars(stmt).all()]

    def counts(self, bot_id: str, since: datetime | None = None) -> dict[str, Any]:
        """Totals by verdict, code and label (for the panel and the review)."""
        out: dict[str, Any] = {"total": 0, "verdict": {}, "code": {}, "label": {}}
        with self._db.session() as session:
            base = select(JudgeDecision).where(JudgeDecision.bot_id == bot_id)
            if since is not None:
                base = base.where(JudgeDecision.at >= since)
            sub = base.subquery()
            for col, name in (
                (sub.c.verdict, "verdict"),
                (sub.c.code, "code"),
                (sub.c.label, "label"),
            ):
                for key, n in session.execute(select(col, func.count()).group_by(col)).all():
                    if key is not None:
                        out[name][str(key)] = int(n)
            out["total"] = int(session.scalar(select(func.count()).select_from(sub)) or 0)
        return out

    def window_counts(
        self, bot_id: str, start: datetime, end: datetime | None = None
    ) -> dict[str, Any]:
        """Labels, silent decisions and all decisions made in ``[start, end)`` (the review)."""
        where = [JudgeDecision.bot_id == bot_id, JudgeDecision.at >= start]
        if end is not None:
            where.append(JudgeDecision.at < end)
        with self._db.session() as session:
            labels = {
                str(k): int(n)
                for k, n in session.execute(
                    select(JudgeDecision.label, func.count())
                    .where(*where, JudgeDecision.label.is_not(None))
                    .group_by(JudgeDecision.label)
                ).all()
            }
            silent = session.scalar(
                select(func.count()).where(*where, JudgeDecision.verdict == "silent")
            )
            total = session.scalar(select(func.count()).where(*where))
        return {"labels": labels, "silent": int(silent or 0), "total": int(total or 0)}

    def active_bots(self, since: datetime) -> list[str]:
        with self._db.session() as session:
            return [
                str(b)
                for b in session.scalars(
                    select(JudgeDecision.bot_id).where(JudgeDecision.at >= since).distinct()
                ).all()
            ]

    # ------------------------------------------------------------------ watches
    def open_watch(
        self, decision_id: int, bot_id: str, account_id: str, chat_id: str, seconds: int, left: int
    ) -> None:
        with self._db.session() as session:
            session.merge(
                JudgeWatch(
                    decision_id=decision_id, bot_id=bot_id, account_id=account_id,
                    chat_id=chat_id[:128], expires_at=utcnow() + timedelta(seconds=seconds),
                    left=left,
                )
            )  # fmt: skip

    def take_watches(self, bot_id: str, account_id: str, chat_id: str) -> list[DecisionView]:
        """The decisions still watched in a chat; each call spends one message of each watch."""
        now = utcnow()
        out: list[DecisionView] = []
        with self._db.session() as session:
            rows = session.scalars(
                select(JudgeWatch).where(
                    JudgeWatch.bot_id == bot_id,
                    JudgeWatch.account_id == account_id,
                    JudgeWatch.chat_id == chat_id[:128],
                )
            ).all()
            for watch in rows:
                expires = watch.expires_at
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=now.tzinfo)
                if expires <= now or watch.left <= 0:
                    session.delete(watch)
                    continue
                watch.left -= 1
                decision = session.get(JudgeDecision, watch.decision_id)
                if decision is None or decision.label is not None:
                    session.delete(watch)
                    continue
                out.append(self._decision(decision))
        return out

    def close_watch(self, decision_id: int) -> None:
        with self._db.session() as session:
            session.execute(delete(JudgeWatch).where(JudgeWatch.decision_id == decision_id))

    # ------------------------------------------------------------------ cases
    def _case_rows(self, bot_id: str) -> list[tuple[Any, ...]]:
        with self._lock:
            hit = self._case_cache.get(bot_id)
        if hit is not None and time.monotonic() - hit[0] < CASE_CACHE_S:
            return hit[1]
        with self._db.session() as session:
            rows = session.scalars(
                select(JudgeCase)
                .where(JudgeCase.bot_id == bot_id)
                .order_by(JudgeCase.id.desc())
                .limit(CASE_SCAN)
            ).all()
            out: list[tuple[Any, ...]] = []
            for r in rows:
                try:
                    feats = json.loads(r.features or "{}")
                except ValueError:
                    feats = {}
                out.append(
                    (
                        r.id, self._dec(r.text_enc), r.verdict, self._dec(r.reason_enc), r.source,
                        r.weight, r.at, r.account_id, r.chat_id,
                        feats if isinstance(feats, dict) else {},
                    )
                )  # fmt: skip
        with self._lock:
            if len(self._case_cache) >= 200:
                self._case_cache.clear()
            self._case_cache[bot_id] = (time.monotonic(), out)
        return out

    def cases(self, bot_id: str, account_id: str, chat_id: str) -> list[Case]:
        now = utcnow()
        return [
            Case(
                cid, text, verdict, reason, source, weight, _age_days(at, now),
                bool(c_chat) and c_chat == chat_id and c_account == account_id, dict(feats),
            )
            for cid, text, verdict, reason, source, weight, at, c_account, c_chat, feats in (
                self._case_rows(bot_id)
            )
        ]  # fmt: skip

    def case_list(self, bot_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._db.session() as session:
            rows = session.scalars(
                select(JudgeCase)
                .where(JudgeCase.bot_id == bot_id)
                .order_by(JudgeCase.id.desc())
                .limit(max(1, min(limit, 500)))
            ).all()
            return [
                {
                    "id": r.id, "account_id": r.account_id, "chat_id": r.chat_id,
                    "sender_id": r.sender_id, "at": r.at.isoformat(),
                    "text": self._dec(r.text_enc), "verdict": r.verdict,
                    "reason": self._dec(r.reason_enc), "source": r.source, "weight": r.weight,
                }
                for r in rows
            ]  # fmt: skip

    def case_counts(self, bot_id: str) -> dict[str, int]:
        with self._db.session() as session:
            return {
                str(k): int(n)
                for k, n in session.execute(
                    select(JudgeCase.source, func.count())
                    .where(JudgeCase.bot_id == bot_id)
                    .group_by(JudgeCase.source)
                ).all()
            }

    def add_case(
        self,
        bot_id: str,
        *,
        text: str,
        verdict: str,
        reason: str,
        source: str,
        weight: float,
        features: dict[str, Any],
        account_id: str = "",
        chat_id: str = "",
        sender_id: str = "",
        decision_id: int | None = None,
    ) -> int:
        with self._db.session() as session:
            row = JudgeCase(
                bot_id=bot_id, account_id=account_id, chat_id=chat_id[:128],
                sender_id=sender_id[:128],
                text_enc=self._enc(text[:STORE_TEXT_MAX]), features=json.dumps(features),
                verdict=verdict, reason_enc=self._enc(reason[:200]), source=source[:10],
                weight=weight, decision_id=decision_id,
            )  # fmt: skip
            session.add(row)
            session.flush()
            new_id = row.id
        self._trim_cases(bot_id, account_id, chat_id)
        self._cases_changed()
        self._wrote()
        return new_id

    def _trim_cases(self, bot_id: str, account_id: str, chat_id: str) -> None:
        """Over a cap, the case worth least goes: weight, fading over 30 days; owner cases count
        a hundred times more."""
        now = utcnow()

        def worth(r: JudgeCase) -> float:
            value = r.weight * math.pow(0.5, _age_days(r.at, now) / 30)
            return value * (100 if r.source == "owner" else 1)

        with self._db.session() as session:
            for where, cap in (
                ((JudgeCase.bot_id == bot_id,), MAX_CASES_PER_BOT),
                (
                    (
                        JudgeCase.bot_id == bot_id,
                        JudgeCase.account_id == account_id,
                        JudgeCase.chat_id == chat_id,
                    ),
                    MAX_CASES_PER_CHAT,
                ),
            ):
                if where is not None and chat_id == "" and cap == MAX_CASES_PER_CHAT:
                    continue
                rows = session.scalars(select(JudgeCase).where(*where)).all()
                if len(rows) <= cap:
                    continue
                for r in sorted(rows, key=worth)[: len(rows) - cap]:
                    session.delete(r)

    def delete_case(self, bot_id: str, case_id: int) -> bool:
        self._cases_changed()
        with self._db.session() as session:
            return (
                _count(
                    session.execute(
                        delete(JudgeCase).where(JudgeCase.id == case_id, JudgeCase.bot_id == bot_id)
                    )
                )
                > 0
            )

    def delete_cases_of(self, decision_id: int) -> None:
        self._cases_changed()
        with self._db.session() as session:
            session.execute(delete(JudgeCase).where(JudgeCase.decision_id == decision_id))

    def fade_bootstrap_like(self, bot_id: str, text: str) -> None:
        """A real case like a bootstrap one halves that one's weight (gone below 0.1)."""
        mine = tokens(text)
        self._cases_changed()
        with self._db.session() as session:
            for r in session.scalars(
                select(JudgeCase).where(JudgeCase.bot_id == bot_id, JudgeCase.source == "bootstrap")
            ).all():
                if jaccard(mine, tokens(self._dec(r.text_enc))) >= 0.5:
                    r.weight /= 2
                    if r.weight < 0.1:
                        session.delete(r)

    def replace_bootstrap(self, bot_id: str, cases: list[tuple[str, str, str]]) -> None:
        self._cases_changed()
        with self._db.session() as session:
            session.execute(
                delete(JudgeCase).where(JudgeCase.bot_id == bot_id, JudgeCase.source == "bootstrap")
            )
            for text, verdict, reason in cases:
                session.add(
                    JudgeCase(
                        bot_id=bot_id, text_enc=self._enc(text[:STORE_TEXT_MAX]), features="{}",
                        verdict=verdict, reason_enc=self._enc(reason[:200]), source="bootstrap",
                        weight=0.5,
                    )
                )  # fmt: skip

    # ------------------------------------------------------------------ profile
    def profile(self, bot_id: str) -> tuple[str, str, bool]:
        """(text, agent_hash, by_owner)."""
        with self._db.session() as session:
            row = session.get(JudgeProfile, bot_id)
            if row is None:
                return "", "", False
            return self._dec(row.text_enc), row.agent_hash, row.by_owner

    def set_profile(self, bot_id: str, text: str, agent_hash: str, *, by_owner: bool) -> None:
        with self._db.session() as session:
            session.merge(
                JudgeProfile(
                    bot_id=bot_id, text_enc=self._enc(text[:3000]), agent_hash=agent_hash[:16],
                    by_owner=by_owner, updated_at=utcnow(),
                )
            )  # fmt: skip

    # ------------------------------------------------------------------ offsets
    def offset(self, bot_id: str, account_id: str, chat_id: str) -> float:
        with self._db.session() as session:
            row = session.get(JudgeOffset, (bot_id, account_id, chat_id[:128]))
            if row is None:
                return 0.0
            return row.offset * math.pow(
                0.5, _age_days(row.updated_at, utcnow()) / OFFSET_HALF_LIFE_DAYS
            )

    def offsets(self, bot_id: str) -> list[dict[str, Any]]:
        now = utcnow()
        with self._db.session() as session:
            return [
                {
                    "account_id": r.account_id,
                    "chat_id": r.chat_id,
                    "offset": round(
                        r.offset
                        * math.pow(0.5, _age_days(r.updated_at, now) / OFFSET_HALF_LIFE_DAYS),
                        3,
                    ),
                }
                for r in session.scalars(
                    select(JudgeOffset).where(JudgeOffset.bot_id == bot_id).limit(200)
                ).all()
            ]

    def set_offset(self, bot_id: str, account_id: str, chat_id: str, value: float) -> float:
        value = max(-OFFSET_LIMIT, min(OFFSET_LIMIT, value))
        with self._db.session() as session:
            session.merge(
                JudgeOffset(
                    bot_id=bot_id, account_id=account_id, chat_id=chat_id[:128], offset=value,
                    updated_at=utcnow(),
                )
            )  # fmt: skip
        return value

    def adjust_offset(self, bot_id: str, account_id: str, chat_id: str, delta: float) -> float:
        return self.set_offset(
            bot_id, account_id, chat_id, self.offset(bot_id, account_id, chat_id) + delta
        )

    # ------------------------------------------------------------------ lessons
    def lessons(self, bot_id: str) -> list[dict[str, Any]]:
        with self._db.session() as session:
            return [
                {
                    "id": r.id,
                    "text": self._dec(r.text_enc),
                    "source": r.source,
                    "at": r.at.isoformat(),
                }
                for r in session.scalars(
                    select(JudgeLesson).where(JudgeLesson.bot_id == bot_id).order_by(JudgeLesson.id)
                ).all()
            ]

    def add_lesson(self, bot_id: str, text: str, source: str) -> int | None:
        """A lesson (deduplicated). Over 15 the review's go first; a review lesson never pushes
        out the owner's (it is refused instead). None when refused or a duplicate."""
        body = text.strip()[:200]
        if not body:
            return None
        mine = tokens(body)
        current = self.lessons(bot_id)
        if any(jaccard(mine, tokens(x["text"])) >= 0.8 for x in current):
            return None
        with self._db.session() as session:
            if len(current) >= MAX_LESSONS:
                review = [x for x in current if x["source"] == "review"]
                if review:
                    session.execute(delete(JudgeLesson).where(JudgeLesson.id == review[0]["id"]))
                elif source == "review":
                    return None
                else:
                    session.execute(delete(JudgeLesson).where(JudgeLesson.id == current[0]["id"]))
            row = JudgeLesson(bot_id=bot_id, text_enc=self._enc(body), source=source[:12])
            session.add(row)
            session.flush()
            return row.id

    def remove_lesson(self, bot_id: str, lesson_id: int) -> dict[str, Any] | None:
        for lesson in self.lessons(bot_id):
            if lesson["id"] == lesson_id:
                with self._db.session() as session:
                    session.execute(delete(JudgeLesson).where(JudgeLesson.id == lesson_id))
                return lesson
        return None

    # ------------------------------------------------------------------ knobs
    def tuning(self, bot_id: str) -> dict[str, str]:
        with self._db.session() as session:
            return {
                r.key: r.value
                for r in session.scalars(
                    select(JudgeTuning).where(JudgeTuning.bot_id == bot_id)
                ).all()
            }

    def set_tuning(self, bot_id: str, key: str, value: str | None) -> None:
        with self._db.session() as session:
            if value is None:
                session.execute(
                    delete(JudgeTuning).where(JudgeTuning.bot_id == bot_id, JudgeTuning.key == key)
                )
            else:
                session.merge(JudgeTuning(bot_id=bot_id, key=key, value=value, updated_at=utcnow()))

    # ------------------------------------------------------------------ changes, reviews
    def add_change(
        self,
        bot_id: str,
        *,
        actor: str,
        op: str,
        target: str,
        before: Any,
        after: Any,
        reason: str,
        evidence: list[int],
        review_id: str = "",
        status: str = "applied",
    ) -> int:
        with self._db.session() as session:
            row = JudgeChange(
                bot_id=bot_id, actor=actor, review_id=review_id, op=op, target=target[:200],
                before_enc=self._enc(json.dumps(before, ensure_ascii=False)),
                after_enc=self._enc(json.dumps(after, ensure_ascii=False)),
                reason_enc=self._enc(reason[:500]), evidence=json.dumps(evidence[:50]),
                status=status,
            )  # fmt: skip
            session.add(row)
            session.flush()
            return row.id

    def changes(
        self, bot_id: str, *, limit: int = 20, review_id: str = "", since: datetime | None = None
    ) -> list[dict[str, Any]]:
        stmt = select(JudgeChange).where(JudgeChange.bot_id == bot_id)
        if review_id:
            stmt = stmt.where(JudgeChange.review_id == review_id)
        if since is not None:
            stmt = stmt.where(JudgeChange.at >= since)
        stmt = stmt.order_by(JudgeChange.id.desc()).limit(max(1, min(limit, 500)))
        out = []
        with self._db.session() as session:
            for r in session.scalars(stmt).all():
                out.append(
                    {
                        "id": r.id, "at": r.at, "actor": r.actor, "review_id": r.review_id,
                        "op": r.op, "target": r.target,
                        "before": _loads(self._dec(r.before_enc)),
                        "after": _loads(self._dec(r.after_enc)),
                        "reason": self._dec(r.reason_enc), "evidence": _loads(r.evidence) or [],
                        "status": r.status,
                    }
                )  # fmt: skip
        return out

    def set_change_status(self, change_id: int, status: str) -> None:
        with self._db.session() as session:
            session.execute(
                update(JudgeChange)
                .where(JudgeChange.id == change_id)
                .values(status=status, status_at=utcnow())
            )

    def last_review(self, bot_id: str) -> datetime | None:
        with self._db.session() as session:
            row = session.get(JudgeReview, bot_id)
            return row.last_at if row is not None else None

    def set_last_review(self, bot_id: str, at: datetime) -> None:
        with self._db.session() as session:
            session.merge(JudgeReview(bot_id=bot_id, last_at=at))

    # ------------------------------------------------------------------ open questions
    def open_question(
        self, bot_id: str, account_id: str, chat_id: str, addressee: str, asked_by: str
    ) -> None:
        with self._db.session() as session:
            session.merge(
                JudgeQuestion(
                    bot_id=bot_id, account_id=account_id, chat_id=chat_id[:128],
                    addressee=addressee[:128], asked_at=utcnow(), asked_by=asked_by, answer_key="",
                )
            )  # fmt: skip

    def clear_question(self, bot_id: str, account_id: str, chat_id: str, addressee: str) -> None:
        with self._db.session() as session:
            session.execute(
                delete(JudgeQuestion).where(
                    JudgeQuestion.bot_id == bot_id,
                    JudgeQuestion.account_id == account_id,
                    JudgeQuestion.chat_id == chat_id[:128],
                    JudgeQuestion.addressee == addressee[:128],
                )
            )

    def claim_question(
        self, bot_id: str, account_id: str, chat_id: str, addressee: str, key: str, max_age_s: int
    ) -> str:
        """``bot``/``staff`` when this message answers an open question to its sender (the
        same message asking again gets the same answer), else ""."""
        with self._db.session() as session:
            row = session.get(JudgeQuestion, (bot_id, account_id, chat_id[:128], addressee[:128]))
            if row is None:
                return ""
            asked = (
                row.asked_at
                if row.asked_at.tzinfo
                else row.asked_at.replace(tzinfo=utcnow().tzinfo)
            )
            if (utcnow() - asked).total_seconds() > max_age_s:
                session.delete(row)
                return ""
            if row.answer_key and row.answer_key != key[:160]:
                return ""
            row.answer_key = key[:160]
            return row.asked_by

    # ------------------------------------------------------------------ learning limits
    def bump(self, bot_id: str, key: str, bucket: str, cap: int) -> bool:
        """Count one more; False (and nothing counted) when ``cap`` is reached."""
        with self._db.session() as session:
            row = session.get(JudgeCount, (bot_id, key[:160], bucket))
            if row is None:
                session.add(JudgeCount(bot_id=bot_id, key=key[:160], bucket=bucket, n=1))
                return True
            if row.n >= cap:
                return False
            row.n += 1
            return True

    # ------------------------------------------------------------------ forget, purge
    def forget(self, bot_id: str, account_id: str = "", chat_id: str = "") -> dict[str, int]:
        """ "Quên hết": everything learned and the decision log; bootstrap cases and the role
        profile stay. With a chat, only that chat."""
        out: dict[str, int] = {}
        self._cases_changed()
        with self._db.session() as session:
            if chat_id:
                in_chat = (JudgeCase.account_id == account_id, JudgeCase.chat_id == chat_id)
                out["cases"] = _count(
                    session.execute(
                        delete(JudgeCase).where(
                            JudgeCase.bot_id == bot_id, JudgeCase.source != "bootstrap", *in_chat
                        )
                    )
                )
                out["decisions"] = _count(
                    session.execute(
                        delete(JudgeDecision).where(
                            JudgeDecision.bot_id == bot_id,
                            JudgeDecision.account_id == account_id,
                            JudgeDecision.chat_id == chat_id,
                        )
                    )
                )
                session.execute(
                    delete(JudgeOffset).where(
                        JudgeOffset.bot_id == bot_id,
                        JudgeOffset.account_id == account_id,
                        JudgeOffset.chat_id == chat_id,
                    )
                )
                session.execute(
                    delete(JudgeWatch).where(
                        JudgeWatch.bot_id == bot_id,
                        JudgeWatch.account_id == account_id,
                        JudgeWatch.chat_id == chat_id,
                    )
                )
                session.execute(
                    delete(JudgeQuestion).where(
                        JudgeQuestion.bot_id == bot_id,
                        JudgeQuestion.account_id == account_id,
                        JudgeQuestion.chat_id == chat_id,
                    )
                )
                self._scrub_changes(
                    session,
                    lambda c: c.get("account_id") == account_id and c.get("chat_id") == chat_id,
                    bot_id,
                )
                return out
            out["cases"] = _count(
                session.execute(
                    delete(JudgeCase).where(
                        JudgeCase.bot_id == bot_id, JudgeCase.source != "bootstrap"
                    )
                )
            )
            out["decisions"] = _count(
                session.execute(delete(JudgeDecision).where(JudgeDecision.bot_id == bot_id))
            )
            out["lessons"] = _count(
                session.execute(delete(JudgeLesson).where(JudgeLesson.bot_id == bot_id))
            )
            for model in (
                JudgeOffset,
                JudgeTuning,
                JudgeChange,
                JudgeReview,
                JudgeQuestion,
                JudgeWatch,
                JudgeCount,
            ):
                session.execute(delete(model).where(model.bot_id == bot_id))
        return out  # fmt: skip

    def delete_bot(self, bot_id: str) -> None:
        self._cases_changed()
        with self._db.session() as session:
            for model in (
                JudgeDecision, JudgeCase, JudgeWatch, JudgeProfile, JudgeOffset, JudgeLesson,
                JudgeTuning, JudgeChange, JudgeReview, JudgeQuestion, JudgeCount,
            ):  # fmt: skip
                session.execute(delete(model).where(model.bot_id == bot_id))

    def forget_chat_text(self, account_id: str, chat_id: str = "", sender_id: str = "") -> int:
        """A customer's data erased (Q5) or a chat deleted: decisions and cases of that chat (or
        from that person) go, so their words do not stay in the judge: their cases (the owner's
        and the review's too), and the text a logged change kept of them."""
        self._cases_changed()
        with self._db.session() as session:
            if sender_id:
                where_d: tuple[Any, ...] = (
                    JudgeDecision.account_id == account_id,
                    (JudgeDecision.sender_id == sender_id) | (JudgeDecision.chat_id == sender_id),
                )
            else:
                where_d = (JudgeDecision.account_id == account_id, JudgeDecision.chat_id == chat_id)
            ids = list(session.scalars(select(JudgeDecision.id).where(*where_d)))
            if ids:
                session.execute(delete(JudgeCase).where(JudgeCase.decision_id.in_(ids)))
                session.execute(delete(JudgeWatch).where(JudgeWatch.decision_id.in_(ids)))
                session.execute(delete(JudgeDecision).where(JudgeDecision.id.in_(ids)))
            if chat_id:
                for model in (JudgeCase, JudgeWatch, JudgeOffset, JudgeQuestion):
                    session.execute(
                        delete(model).where(
                            model.account_id == account_id, model.chat_id == chat_id
                        )
                    )
            if sender_id:
                session.execute(
                    delete(JudgeQuestion).where(
                        JudgeQuestion.account_id == account_id,
                        JudgeQuestion.addressee == sender_id,
                    )
                )
                session.execute(delete(JudgeCount).where(JudgeCount.key == f"sender:{sender_id}"))
                session.execute(
                    delete(JudgeCase).where(
                        JudgeCase.account_id == account_id, JudgeCase.sender_id == sender_id
                    )
                )
                # A private chat's id is the person's id: their chat's cases go as well.
                session.execute(
                    delete(JudgeCase).where(
                        JudgeCase.account_id == account_id, JudgeCase.chat_id == sender_id
                    )
                )

            def theirs(c: dict[str, Any]) -> bool:
                if c.get("account_id") != account_id:
                    return False
                if sender_id and sender_id in (c.get("sender_id"), c.get("chat_id")):
                    return True
                return bool(chat_id) and c.get("chat_id") == chat_id

            self._scrub_changes(session, theirs)
            return len(ids)  # fmt: skip

    def _scrub_changes(self, session: Any, match: Any, bot_id: str = "") -> int:
        """Blank what logged changes kept of erased text (a removed case's words); such a change
        can no longer be undone (``superseded``), so the words do not come back."""
        stmt = select(JudgeChange).where(JudgeChange.op == "case_remove")
        if bot_id:
            stmt = stmt.where(JudgeChange.bot_id == bot_id)
        n = 0
        for row in session.scalars(stmt).all():
            before = _loads(self._dec(row.before_enc))
            if not isinstance(before, dict) or not match(before):
                continue
            row.before_enc = ""
            if row.status in LIVE_CHANGES:
                row.status, row.status_at = "superseded", utcnow()
            n += 1
        return n

    def export_sender(self, account_id: str, sender_id: str) -> list[dict[str, Any]]:
        """What the judge kept of one person's messages (Q5 export)."""
        with self._db.session() as session:
            rows = session.scalars(
                select(JudgeDecision)
                .where(JudgeDecision.account_id == account_id, JudgeDecision.sender_id == sender_id)
                .order_by(JudgeDecision.id)
                .limit(5000)
            ).all()
            out: list[dict[str, Any]] = [
                {k: v for k, v in self._decision(r).public().items() if k != "sender_id"}
                for r in rows
            ]
            cases = session.scalars(
                select(JudgeCase)
                .where(JudgeCase.account_id == account_id, JudgeCase.sender_id == sender_id)
                .order_by(JudgeCase.id)
                .limit(2000)
            ).all()
            out += [
                {
                    "case": r.id, "chat_id": r.chat_id, "at": r.at.isoformat(),
                    "text": self._dec(r.text_enc), "verdict": r.verdict, "source": r.source,
                }
                for r in cases
            ]  # fmt: skip
            return out

    def forget_account(self, account_id: str) -> int:
        """A channel account removed: every judge row of its chats goes (its conversations are
        deleted too)."""
        self._cases_changed()
        with self._db.session() as session:
            n = len(
                list(
                    session.scalars(
                        select(JudgeDecision.id).where(JudgeDecision.account_id == account_id)
                    )
                )
            )
            for model in (JudgeDecision, JudgeCase, JudgeWatch, JudgeOffset, JudgeQuestion):
                session.execute(delete(model).where(model.account_id == account_id))
            self._scrub_changes(session, lambda c: c.get("account_id") == account_id)
            return n

    def purge(self) -> None:
        self._cases_changed()
        now = utcnow()
        short = now - timedelta(days=UNLABELLED_DAYS)
        long = now - timedelta(days=LABELLED_DAYS)
        with self._db.session() as session:
            session.execute(
                delete(JudgeDecision).where(JudgeDecision.label.is_(None), JudgeDecision.at < short)
            )
            session.execute(delete(JudgeDecision).where(JudgeDecision.at < long))
            session.execute(
                # Learned cases carry customers' words: 180 days for all of them. The starting
                # cases are written by the Model from the Cộng sự (no customer text) and stay.
                delete(JudgeCase).where(JudgeCase.source != "bootstrap", JudgeCase.at < long)
            )
            # The change log keeps lessons and removed cases' words: 180 days too.
            session.execute(delete(JudgeChange).where(JudgeChange.at < long))
            session.execute(delete(JudgeWatch).where(JudgeWatch.expires_at < now))
            session.execute(
                delete(JudgeQuestion).where(JudgeQuestion.asked_at < now - timedelta(days=1))
            )
            session.execute(
                delete(JudgeCount).where(
                    JudgeCount.bucket < (now - timedelta(days=2)).strftime("%Y-%m-%d")
                )
            )


def _loads(text: str) -> Any:
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None
