# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Which notices ring, and which wait quietly (v0.0.3 Đợt 2, 2E: bell round 2, N9 to N12).

Every notice belongs to a GROUP (what it is about) and has a PRIORITY (info, important,
urgent). Each group has a MODE, the lowest priority that still rings: all, important, urgent or
off. A notice under its group's mode is still stored, already read and marked as filtered, so
the bell lists it under "Đã lọc (N)"; a group the owner turned off drops its notices and only
counts them. This follows ma_nguon-mau's notification commander in behaviour; the code is Eve's
own.

On top of the modes:

* a per-kind rule ("Không cần báo" mutes one kind, "Nên báo" on a filtered one makes it always
  ring); a kind is the group plus the title without numbers, ids and links (:func:`signature`);
* the repeat rule (N10): the same kind rings ``REPEAT_N`` times in ``REPEAT_WINDOW`` and is then
  filtered for the rest of that window; an urgent notice always rings, so does a card waiting
  for the owner, and a webhook event is only repeated by the very same event;
* feedback (N11): the owner's "Nên báo" / "Không cần báo" add up per group over 30 days; at
  ``GROUP_STEP`` points Eve moves the group one notch, and says so in the change list where the
  owner can undo it. Eve never hides an urgent notice by itself: only the owner can;
* the phone (N12): at most ``push_daily`` pushes a day (urgent ones always go), the rest wait for
  a digest at 11:30 and 17:30, and a seven day count of what happened;
* crying wolf (2E table N3): a job whose notices claim urgent on most of its recent runs loses
  the claim;
* what the owner does with a push (2E table N2): a tap or a swipe is recorded; a kind the owner
  did not open on its last ``LEARN_STREAK`` pushes, or opened less than ``LEARN_LOW_RATE`` of
  ``LEARN_MIN`` times, is muted by Eve (undoable);
* chat answers (2E table N4): one buzz per chat per ``CHAT_GAP`` seconds.

Everything is kept as one JSON document for the account (one owner in v0), on the user row next
to the notification choices, under one lock. Nothing here sends anything: the jobs module asks
:meth:`NotifyPolicy.decide` and :meth:`NotifyPolicy.push_gate` and does the delivery.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal, get_args
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

logger = logging.getLogger("eve.notify")

Group = Literal[
    "reminder",
    "question",
    "job",
    "agent",
    "suggest",
    "team",
    "incident",
    "connection",
    "chatbot",
    "cost",
    "update",
    "answer",
    "other",
]
GROUPS: tuple[str, ...] = get_args(Group)
Priority = Literal["info", "important", "urgent"]
PRIORITIES: tuple[str, ...] = get_args(Priority)
Mode = Literal["all", "important", "urgent", "off"]
MODES: tuple[str, ...] = get_args(Mode)
RANK = {"info": 0, "important": 1, "urgent": 2}
THRESHOLD = {"all": 0, "important": 1, "urgent": 2, "off": 2}

#: Table 1 of Đợt 2, N1: every group rings from "important" up, while reminders, questions that
#: wait for the owner, updates and chat answers ring on everything.
DEFAULT_MODE = "important"
GROUP_DEFAULT_MODE: dict[str, str] = {
    "reminder": "all",
    "question": "all",
    "update": "all",
    "answer": "all",
}

GROUP_NAMES: dict[str, str] = {
    "job": "Kết quả việc",
    "reminder": "Nhắc lịch",
    "question": "Câu hỏi chờ bạn",
    "agent": "Trợ lý chủ động",
    "suggest": "Gợi ý của trợ lý",
    "team": "Nhóm làm việc",
    "incident": "Sự cố",
    "connection": "Kết nối và đăng nhập",
    "chatbot": "Chatbot và khách",
    "cost": "Chi phí",
    "update": "Cập nhật",
    "answer": "Câu trả lời chat",
    "other": "Khác",
}
MODE_NAMES: dict[str, str] = {
    "all": "Tất cả",
    "important": "Đáng chú ý trở lên",
    "urgent": "Chỉ tin khẩn",
    "off": "Tắt",
}

REPEAT_N = 3
REPEAT_WINDOW = 6 * 3600.0
SCORE_WINDOW = 30 * 86400.0
GROUP_STEP = 4
#: Points of the two buttons under a notice.
AXES = {"needed": 2, "not_needed": -2}
FEEDBACK_KEEP = 500
CHANGES_KEEP = 100
RULES_KEEP = 300
LOUD_KEEP = 20
LOUD_KINDS = 1000
DAYS_KEEP = 14
DROPPED_KEEP = 1000

#: "Crying wolf" (keep/remove 2E, N3, ma_nguon-mau push_policy E): a background job whose
#: notices were urgent on more than ``CLAIM_SHARE`` of its last ``CLAIM_WINDOW`` notices (once
#: it has ``CLAIM_MIN`` of them) is lowered to important, so the repeat rule and the group's mode
#: apply again. Only work results: a reminder, a question, an incident or a security notice
#: stays urgent.
CLAIM_GROUPS = ("job", "agent")
CLAIM_WINDOW = 8
CLAIM_MIN = 6
CLAIM_SHARE = 0.5
CLAIM_KINDS = 500

#: What the owner does with a push (N2, ma_nguon-mau push_policy A).
SENT_KEEP = 800
LEARN_IGNORE_AFTER = 24 * 3600.0
LEARN_STREAK = 5
LEARN_MIN = 10
LEARN_LOW_RATE = 0.2
#: Kinds never learned from: the digest counts others, a test push is the owner's own.
NO_LEARN_GROUPS = ("digest", "test")
#: Chat answers (N4): one buzz per chat per 10 minutes.
CHAT_GAP = 600.0
CHAT_KEEP = 300
#: The kind every chat-answer push belongs to (group "answer").
ANSWER_TITLE = "Câu trả lời chat"

#: The phone (N12): a daily budget (0 = no limit, at most ``PUSH_DAILY_MAX``) and two digests.
DEFAULT_PUSH_DAILY = 8
PUSH_DAILY_MAX = 50
DIGEST_TIMES = ("11:30", "17:30")
DIGEST_KEEP = 24 * 3600.0
DIGEST_MAX = 200

Verdict = Literal["loud", "quiet", "drop"]


@dataclass(frozen=True)
class Decision:
    """What happens to one notice. ``why``: ``mode`` (under the group's mode), ``off`` (group
    turned off: dropped), ``muted`` or ``always`` (a per-kind rule), ``repeat`` (N10) or ``""``."""

    group: str
    priority: str
    sig: str
    verdict: Verdict = "loud"
    why: str = ""
    #: The notice claimed urgent but its job cries wolf: ``priority`` was lowered (N3).
    lowered: bool = False

    @property
    def filtered(self) -> str | None:
        """The reason a stored notice did not ring, or None when it rang."""
        return (self.why or "mode") if self.verdict == "quiet" else None


# -- what a notice is ----------------------------------------------------------------------------


def group_of(kind: str, level: str = "info", source_ref: str | None = None) -> str:
    """The group of a notice from where it came from (a producer may also name it)."""
    ref = (source_ref or "").split(":", 1)[0]
    if kind == "reminder":
        return "reminder"
    if kind == "learning":
        return "question"
    if kind == "learning_digest":
        return "other"
    if kind in ("webhook", "kanban", "loop"):
        return "job"
    if kind == "job":
        return "agent" if ref == "persona" else "job"
    if ref == "incident":
        return "incident"
    if ref in ("models", "chat") or source_ref == "settings:account":
        return "connection"
    if ref in ("update", "update-run"):
        return "update"
    return "other"


def priority_of(group: str, level: str = "info", kind: str = "") -> str:
    """A reminder or a question someone waits on is urgent, a failure is urgent; anything else
    is important (a producer names "info" itself, as a goal's progress note). The daily
    learning summary stays important, so it keeps ringing the bell once a day (round 11 H8)."""
    if group in ("reminder", "question"):
        return "urgent"
    if level == "error":
        return "urgent"
    return "important"


_URL = re.compile(r"https?://\S+")
_HEX = re.compile(r"\b[0-9a-f]{6,}\b")
_NUM = re.compile(r"\d+")
_PUNCT = re.compile(r"[^\w#' ]+")


def signature(title: str) -> str:
    """What makes two notices "the same kind": the title without numbers, ids, times and links,
    so "Lỗi lần 3" and "Lỗi lần 4" match while two jobs with different names do not."""
    text = _URL.sub(" ", str(title or "").lower())
    text = _HEX.sub("#", text)
    text = _NUM.sub("#", text)
    text = _PUNCT.sub(" ", text)
    return " ".join(text.split())[:100]


def repeat_key(group: str, sig: str, source: str | None, title: str, body: str) -> str | None:
    """What the repeat rule (N10) counts: the kind of the notice, except for a card waiting for
    the owner (never a repeat: None) and an event another system sent, where the title says
    little and a number in it says a lot ("Máy chủ 4 ngừng"): the event as a whole."""
    ref = (source or "").split(":", 1)[0]
    if ref == "approval":
        return None
    if ref == "webhook":
        text = json.dumps([source, title, body])
        return _key(group, hashlib.sha256(text.encode()).hexdigest()[:32])
    return _key(group, sig)


def default_mode(group: str) -> str:
    return GROUP_DEFAULT_MODE.get(group, DEFAULT_MODE)


def _blank() -> dict[str, Any]:
    return {
        "v": 1,
        "groups": {},
        "rules": {},
        "changes": [],
        "feedback": [],
        "loud": {},
        "dropped": {},
        "push": {"date": "", "count": 0},
        "digest": {"queue": [], "last_slot": ""},
        "days": {},
        "migrated": False,
        "claims": {},
        "sent": [],
        "learned": {},
        "chat_last": {},
    }


def _key(group: str, sig: str) -> str:
    return f"{group}|{sig}"


class NotifyPolicy:
    """The account's filter. ``load``/``save`` read and write the stored JSON; ``timezone``
    names the owner's zone (days and digest times)."""

    def __init__(
        self,
        load: Callable[[], str | None],
        save: Callable[[str], None],
        *,
        timezone: Callable[[], str] = lambda: "UTC",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._load_raw = load
        self._save_raw = save
        self._timezone = timezone
        self._clock = clock
        self._lock = threading.RLock()
        self._state: dict[str, Any] | None = None
        #: Called with each change Eve made by itself (``set_by == "eve"``), for the audit trail.
        self.on_change: Callable[[dict[str, Any]], None] | None = None

    # -- storage ---------------------------------------------------------------------------------

    def _data(self) -> dict[str, Any]:
        if self._state is None:
            state = _blank()
            try:
                raw = self._load_raw()
                stored = json.loads(raw) if raw else None
            except (ValueError, TypeError):
                stored = None
            except Exception:
                logger.warning("notification filter unreadable; using defaults", exc_info=True)
                stored = None
            if isinstance(stored, dict):
                for key, blank in state.items():
                    value = stored.get(key)
                    if isinstance(value, type(blank)):
                        state[key] = value
            self._state = state
        return self._state

    def _save(self) -> None:
        if self._state is None:
            return
        try:
            self._save_raw(json.dumps(self._state, ensure_ascii=False, separators=(",", ":")))
        except Exception:
            # The filter must never stop a notice: the next change tries again.
            logger.warning("notification filter not saved", exc_info=True)

    def reload(self) -> None:
        """Drop the cached state (tests, restore)."""
        with self._lock:
            self._state = None

    def _zone(self) -> ZoneInfo:
        try:
            return ZoneInfo(self._timezone() or "UTC")
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")

    def _day(self, now: float) -> str:
        return datetime.fromtimestamp(now, self._zone()).strftime("%Y-%m-%d")

    def _count(self, data: dict[str, Any], now: float, field: str, by: int = 1) -> None:
        days: dict[str, dict[str, int]] = data["days"]
        day = self._day(now)
        row = days.setdefault(day, {})
        row[field] = int(row.get(field) or 0) + by
        if len(days) > DAYS_KEEP:
            for old in sorted(days)[: len(days) - DAYS_KEEP]:
                days.pop(old, None)

    # -- modes and rules -------------------------------------------------------------------------

    def mode_of(self, group: str) -> dict[str, Any]:
        with self._lock:
            return self._mode(self._data(), group)

    @staticmethod
    def _mode(data: dict[str, Any], group: str) -> dict[str, Any]:
        stored = data["groups"].get(group) or {}
        mode = stored.get("mode") if stored.get("mode") in MODES else default_mode(group)
        return {
            "mode": mode,
            "set_by": str(stored.get("set_by") or "default"),
            "since": float(stored.get("since") or 0),
        }

    def decide(
        self, group: str, priority: str, title: str, source: str | None = None, body: str = ""
    ) -> Decision:
        """The verdict on one notice, recorded for the repeat rule and the day's numbers.
        ``source`` names where it came from (its ``source_ref``), for the crying-wolf check and,
        with ``body``, for what counts as a repeat (:func:`repeat_key`). Never raises: a broken
        filter rings."""
        group = group if group in GROUPS else "other"
        priority = priority if priority in PRIORITIES else "important"
        sig = signature(title)
        try:
            with self._lock:
                data = self._data()
                lowered = self._claim(data, group, priority, source or sig)
                if lowered:
                    priority = "important"
                again = repeat_key(group, sig, source, title, body)
                decision = self._decide(data, group, priority, sig, self._clock(), again)
                if lowered:
                    decision = replace(decision, lowered=True)
                self._count(data, self._clock(), decision.verdict)
                self._save()
                return decision
        except Exception:
            logger.warning("notification filter failed; ringing", exc_info=True)
            return Decision(group, priority, sig)

    @staticmethod
    def _claim(data: dict[str, Any], group: str, priority: str, source: str) -> bool:
        """Record one work result's urgent claim. True when the claim does not stand: the job
        claimed urgent on more than half of its recent notices."""
        if group not in CLAIM_GROUPS:
            return False
        claims: dict[str, list[int]] = data["claims"]
        key = _key(group, source[:140])
        runs = [*(claims.pop(key, None) or []), 1 if priority == "urgent" else 0][-CLAIM_WINDOW:]
        claims[key] = runs
        if len(claims) > CLAIM_KINDS:
            for stale in list(claims)[: CLAIM_KINDS // 5]:
                claims.pop(stale, None)
        if priority != "urgent" or len(runs) < CLAIM_MIN:
            return False
        return sum(runs) / len(runs) > CLAIM_SHARE

    def _decide(
        self,
        data: dict[str, Any],
        group: str,
        priority: str,
        sig: str,
        now: float,
        key: str | None,
    ) -> Decision:
        mode = self._mode(data, group)
        rule = data["rules"].get(_key(group, sig)) or {}
        if mode["mode"] == "off" and mode["set_by"] != "eve":
            dropped = data["dropped"]
            dropped[group] = int(dropped.get(group) or 0) + 1
            return Decision(group, priority, sig, "drop", "off")
        if rule.get("rule") == "mute" and (priority != "urgent" or rule.get("set_by") == "owner"):
            return Decision(group, priority, sig, "quiet", "muted")
        why = ""
        if rule.get("rule") == "always":
            why = "always"
        elif RANK[priority] < THRESHOLD[mode["mode"]]:
            # Eve's own "off" still lets an urgent notice ring (THRESHOLD["off"] is urgent).
            return Decision(group, priority, sig, "quiet", "mode")
        if key is None:
            return Decision(group, priority, sig, "loud", why)
        times = [t for t in data["loud"].get(key) or [] if now - float(t) < REPEAT_WINDOW]
        if priority != "urgent" and len(times) >= REPEAT_N:
            return Decision(group, priority, sig, "quiet", "repeat")
        data["loud"][key] = [*times, now][-LOUD_KEEP:]
        if len(data["loud"]) > LOUD_KINDS:
            oldest = sorted(data["loud"], key=lambda k: max(data["loud"][k] or [0]))
            for stale in oldest[: LOUD_KINDS // 2]:
                data["loud"].pop(stale, None)
        return Decision(group, priority, sig, "loud", why)

    def _change(
        self,
        data: dict[str, Any],
        kind: str,
        target: str,
        before: Any,
        after: Any,
        *,
        reason: str,
        set_by: str,
        label: str = "",
        project: str | None = None,
        was: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        change = {
            "id": uuid.uuid4().hex[:12],
            "at": self._clock(),
            "kind": kind,
            "target": target,
            "from": before,
            "to": after,
            "reason": reason[:300],
            "set_by": set_by,
            "label": label[:120],
            "project": project,
            "undone": False,
        }
        if was:
            # Another place's rule was replaced: an undo gives it back its own title and project.
            change["was"] = {"label": was.get("label") or "", "project": was.get("project")}
        data["changes"] = [*data["changes"], change][-CHANGES_KEEP:]
        return change

    def set_mode(
        self, group: str, mode: str, *, set_by: str = "owner", reason: str = ""
    ) -> dict[str, Any] | None:
        """Set a group's mode. Returns the change, or None when nothing changed."""
        if group not in GROUPS or mode not in MODES:
            raise ValueError("unknown group or mode")
        with self._lock:
            data = self._data()
            current = self._mode(data, group)
            if current["mode"] == mode and current["set_by"] == set_by:
                return None
            data["groups"][group] = {"mode": mode, "set_by": set_by, "since": self._clock()}
            change = self._change(
                data, "group", group, current["mode"], mode, reason=reason, set_by=set_by
            )
            self._save()
        self._tell(change)
        return change

    def set_rule(
        self,
        group: str,
        sig: str,
        rule: str | None,
        *,
        set_by: str = "owner",
        label: str = "",
        reason: str = "",
        project: str | None = None,
    ) -> dict[str, Any] | None:
        """``mute``, ``always`` or None (remove) for one kind. ``project``: where it was asked
        for (empty: outside every project, None: not known), so that ``eve_notify`` tells the
        title to that project only (H5)."""
        if group not in GROUPS or not sig or rule not in ("mute", "always", None):
            raise ValueError("unknown group, kind or rule")
        sig = sig[:100]
        with self._lock:
            data = self._data()
            key = _key(group, sig)
            old = data["rules"].get(key) or {}
            current = old.get("rule")
            if current == rule:
                return None
            if rule is None:
                data["rules"].pop(key, None)
                label = label or str(old.get("label") or sig)
                project = old.get("project")
            else:
                data["rules"][key] = {
                    "rule": rule,
                    "set_by": set_by,
                    "label": (label or sig)[:120],
                    "project": project,
                    "at": self._clock(),
                }
                if len(data["rules"]) > RULES_KEEP:
                    oldest = sorted(data["rules"], key=lambda k: data["rules"][k].get("at") or 0)
                    data["rules"].pop(oldest[0], None)
            change = self._change(
                data,
                "rule",
                key,
                current,
                rule,
                reason=reason,
                set_by=set_by,
                label=label or sig,
                project=project,
                was=old if rule is not None else None,
            )
            self._save()
        self._tell(change)
        return change

    def undo(self, change_id: str, *, by: str = "owner") -> dict[str, Any] | None:
        """Take one change back (the newest state of its target must still be what it set).
        Returns the change, or None when it is unknown, undone already or overtaken."""
        with self._lock:
            data = self._data()
            change = next((c for c in data["changes"] if c.get("id") == change_id), None)
            if change is None or change.get("undone"):
                return None
            target = str(change.get("target") or "")
            if change.get("kind") == "group":
                if self._mode(data, target)["mode"] != change.get("to"):
                    return None
                before = change.get("from")
                if before in MODES:
                    data["groups"][target] = {"mode": before, "set_by": by, "since": self._clock()}
            else:
                current = (data["rules"].get(target) or {}).get("rule")
                if current != change.get("to"):
                    return None
                before = change.get("from")
                if before in ("mute", "always"):
                    named = change.get("was") or change
                    data["rules"][target] = {
                        "rule": before,
                        "set_by": by,
                        "label": str(named.get("label") or ""),
                        "project": named.get("project"),
                        "at": self._clock(),
                    }
                else:
                    data["rules"].pop(target, None)
            change["undone"] = True
            self._save()
            return dict(change)

    def _tell(self, change: dict[str, Any] | None) -> None:
        if change is not None and change.get("set_by") == "eve" and self.on_change is not None:
            try:
                self.on_change(change)
            except Exception:
                logger.warning("notification filter change not recorded", exc_info=True)

    # -- feedback (N11) -------------------------------------------------------------------------

    def react(
        self, group: str, title: str, *, priority: str, filtered: bool, axis: str
    ) -> list[dict[str, Any]]:
        """The owner pressed "Nên báo" (``needed``) or "Không cần báo" (``not_needed``) under a
        notice. Records it, then lets Eve adjust; returns Eve's changes.

        * "Không cần báo" mutes that kind (an urgent kind too: the owner said so);
        * "Nên báo" on a filtered notice makes that kind always ring;
        * a group whose points since its last change, over 30 days, reach ``-GROUP_STEP`` goes
          one notch quieter; ``+GROUP_STEP`` on filtered notices one notch louder.
        """
        if axis not in AXES:
            raise ValueError("unknown feedback")
        group = group if group in GROUPS else "other"
        sig = signature(title)
        label = title[:120] or sig
        now = self._clock()
        with self._lock:
            data = self._data()
            data["feedback"] = [
                *data["feedback"],
                {"at": now, "group": group, "score": AXES[axis], "filtered": filtered},
            ][-FEEDBACK_KEEP:]
            self._save()
        changes: list[dict[str, Any]] = []
        if not sig:
            return changes
        if axis == "not_needed":
            change = self.set_rule(
                group,
                sig,
                "mute",
                set_by="owner" if priority == "urgent" else "eve",
                label=label,
                reason="Bạn bấm Không cần báo.",
            )
            if change:
                changes.append(change)
        elif filtered:
            change = self.set_rule(
                group,
                sig,
                "always",
                set_by="eve",
                label=label,
                reason="Bạn bấm Nên báo trên một tin đã lọc.",
            )
            if change:
                changes.append(change)
        with self._lock:
            data = self._data()
            mode = self._mode(data, group)
            since = max(mode["since"], now - SCORE_WINDOW)
            recent = [
                f
                for f in data["feedback"]
                if f.get("group") == group and float(f.get("at") or 0) >= since
            ]
            total = sum(int(f.get("score") or 0) for f in recent)
            up = sum(
                int(f.get("score") or 0)
                for f in recent
                if f.get("filtered") and int(f.get("score") or 0) > 0
            )
        order = list(MODES)
        index = order.index(mode["mode"])
        step: dict[str, Any] | None = None
        if total <= -GROUP_STEP and index < len(order) - 1:
            step = self.set_mode(
                group,
                order[index + 1],
                set_by="eve",
                reason=f"Điểm phản hồi của nhóm là {total}: nhiều tin bạn thấy không cần.",
            )
        elif up >= GROUP_STEP and index > 0:
            step = self.set_mode(
                group,
                order[index - 1],
                set_by="eve",
                reason=f"Bạn chấm {up} điểm Nên báo trên các tin đã lọc của nhóm.",
            )
        if step:
            changes.append(step)
        return changes

    # -- the phone (N12) -------------------------------------------------------------------------

    def push_gate(self, priority: str, budget: int) -> bool:
        """Whether one loud notice may buzz the phone now. An urgent one always may; past the
        day's ``budget`` (0 = no limit) the others wait for the digest. Counts the day."""
        now = self._clock()
        try:
            with self._lock:
                data = self._data()
                push = data["push"]
                day = self._day(now)
                if push.get("date") != day:
                    push.update(date=day, count=0)
                if priority != "urgent" and budget > 0 and int(push.get("count") or 0) >= budget:
                    self._count(data, now, "held")
                    self._save()
                    return False
                push["count"] = int(push.get("count") or 0) + 1
                self._count(data, now, "push")
                self._save()
                return True
        except Exception:
            logger.warning("push budget unreadable; sending", exc_info=True)
            return True

    def would_ring(self, group: str, priority: str, title: str) -> bool:
        """Whether a notice of this kind would ring now, without recording anything (a chat
        answer that only buzzes the phone and never enters the bell, N4)."""
        group = group if group in GROUPS else "other"
        priority = priority if priority in PRIORITIES else "important"
        try:
            with self._lock:
                data = self._data()
                mode = self._mode(data, group)
                if mode["mode"] == "off" and mode["set_by"] != "eve":
                    return False
                rule = data["rules"].get(_key(group, signature(title))) or {}
                if rule.get("rule") == "mute" and (
                    priority != "urgent" or rule.get("set_by") == "owner"
                ):
                    return False
                return rule.get("rule") == "always" or RANK[priority] >= THRESHOLD[mode["mode"]]
        except Exception:
            logger.warning("notification filter unreadable; ringing", exc_info=True)
            return True

    # -- the phone: what the owner does with a push (N2), chat answers (N4) ---------------------

    def record_push(
        self,
        group: str,
        title: str,
        *,
        kind: str = "bell",
        priority: str = "important",
        conversation: str = "",
    ) -> str:
        """Remember one push, for learning from what the owner does with it. Returns its id,
        carried by the push to the service worker (``nid``): 128 random bits, the only thing
        that lets a tap or a swipe be reported."""
        nid = secrets.token_hex(16)
        now = self._clock()
        try:
            with self._lock:
                data = self._data()
                sent: list[dict[str, Any]] = data["sent"]
                sent.append(
                    {
                        "id": nid,
                        "ts": now,
                        "key": _key(group, signature(title)),
                        "kind": kind[:12],
                        "label": title[:120],
                        "conv": conversation[:64],
                        "level": priority if priority in PRIORITIES else "important",
                        "ev": "",
                    }
                )
                del sent[:-SENT_KEEP]
                if kind == "answer" and conversation:
                    last: dict[str, float] = data["chat_last"]
                    last.pop(conversation[:64], None)
                    last[conversation[:64]] = now
                    if len(last) > CHAT_KEEP:
                        for stale in list(last)[: CHAT_KEEP // 3]:
                            last.pop(stale, None)
                self._save()
        except Exception:
            logger.warning("push not remembered", exc_info=True)
        return nid

    def engage(self, nid: str, event: str) -> dict[str, Any] | None:
        """The owner tapped (``open``) or swiped away (``close``) one push. A tap is never
        overwritten by a later swipe. None when the push is unknown."""
        if event not in ("open", "close") or not nid:
            return None
        now = self._clock()
        with self._lock:
            data = self._data()
            for row in reversed(data["sent"]):
                if row.get("id") != nid:
                    continue
                if row.get("ev") != "open":
                    if event == "open":
                        self._count(data, now, "opened")
                    row["ev"] = event
                    row["ev_ts"] = now
                    self._save()
                return dict(row)
        return None

    def chat_throttled(self, conversation: str) -> bool:
        """A buzz for this chat went out less than ``CHAT_GAP`` seconds ago (N4)."""
        with self._lock:
            last = float(self._data()["chat_last"].get(conversation[:64]) or 0)
        return self._clock() - last < CHAT_GAP

    def _outcome(
        self, row: dict[str, Any], now: float, seen: Callable[[dict[str, Any]], bool] | None
    ) -> str:
        event = str(row.get("ev") or "")
        if event in ("open", "close"):
            return event
        if now - float(row.get("ts") or 0) < LEARN_IGNORE_AFTER:
            return ""  # too early to say
        try:
            if seen is not None and seen(row):
                return "neutral"  # read another way (the chat was opened on some device)
        except Exception:
            logger.debug("seen check failed", exc_info=True)
        return "ignore"

    def learn(self, seen: Callable[[dict[str, Any]], bool] | None = None) -> list[dict[str, Any]]:
        """Kinds the owner keeps ignoring on the phone: ``[{"key", "label", "reason"}]``. Only
        pushes after the last decision on a kind count, so an undone mute needs a fresh streak
        before it comes back. Urgent pushes never count."""
        now = self._clock()
        with self._lock:
            data = self._data()
            sent = [dict(row) for row in data["sent"]]
            learned = dict(data["learned"])
        rows: dict[str, list[tuple[str, str]]] = {}
        for row in sent:
            key = str(row.get("key") or "")
            if not key or key.split("|", 1)[0] in NO_LEARN_GROUPS or row.get("level") == "urgent":
                continue
            if float(row.get("ts") or 0) <= float(learned.get(key) or 0):
                continue
            outcome = self._outcome(row, now, seen)
            if outcome in ("open", "close", "ignore"):
                rows.setdefault(key, []).append((outcome, str(row.get("label") or "")))
        found: list[dict[str, Any]] = []
        for key, items in rows.items():
            outcomes = [o for o, _ in items]
            opened = outcomes.count("open")
            if len(outcomes) >= LEARN_STREAK and "open" not in outcomes[-LEARN_STREAK:]:
                reason = (
                    f"{LEARN_STREAK} lần gần nhất loại tin này báo lên điện thoại "
                    "đều không được mở."
                )
            elif len(outcomes) >= LEARN_MIN and opened / len(outcomes) < LEARN_LOW_RATE:
                reason = (
                    f"Loại tin này báo lên điện thoại chỉ được mở {opened}/{len(outcomes)} lần."
                )
            else:
                continue
            found.append({"key": key, "label": items[-1][1], "reason": reason})
        return found

    def apply_learning(
        self, seen: Callable[[dict[str, Any]], bool] | None = None
    ) -> list[dict[str, Any]]:
        """Mute the kinds :meth:`learn` found, as rules set by Eve that the owner can undo in
        "Thay đổi gần đây". Returns the changes. Never raises."""
        changes: list[dict[str, Any]] = []
        try:
            for found in self.learn(seen):
                group, _, sig = found["key"].partition("|")
                if group in GROUPS and sig:
                    change = self.set_rule(
                        group,
                        sig,
                        "mute",
                        set_by="eve",
                        label=found["label"] or sig,
                        reason=found["reason"],
                    )
                    if change is not None:
                        changes.append(change)
                with self._lock:
                    self._data()["learned"][found["key"]] = self._clock()
                    self._save()
        except Exception:
            logger.warning("learning from pushes failed", exc_info=True)
        return changes

    def queue_digest(self, group: str, title: str, item: int, brain: str = "") -> None:
        """A notice worth a look that did not buzz the phone: counted in the next digest."""
        now = self._clock()
        with self._lock:
            data = self._data()
            queue = [
                q for q in data["digest"]["queue"] if now - float(q.get("at") or 0) < DIGEST_KEEP
            ]
            queue.append(
                {"at": now, "group": group, "title": title[:120], "item": item, "b": brain}
            )
            data["digest"]["queue"] = queue[-DIGEST_MAX:]
            self._save()

    def digest_due(self) -> str:
        """The digest slot that has come and not been sent yet ("2026-12-06 11:30"), or ""."""
        now = datetime.fromtimestamp(self._clock(), self._zone())
        with self._lock:
            last = str(self._data()["digest"].get("last_slot") or "")
        due = ""
        for slot in DIGEST_TIMES:
            hour, minute = (int(p) for p in slot.split(":"))
            if (now.hour, now.minute) >= (hour, minute):
                due = f"{now:%Y-%m-%d} {slot}"
        return due if due and due != last else ""

    def take_digest(self, slot: str) -> list[dict[str, Any]]:
        """Empty the queue for ``slot`` (once per slot) and return what was in it."""
        now = self._clock()
        with self._lock:
            data = self._data()
            if data["digest"].get("last_slot") == slot:
                return []
            items = [
                q for q in data["digest"]["queue"] if now - float(q.get("at") or 0) < DIGEST_KEEP
            ]
            data["digest"] = {"queue": [], "last_slot": slot}
            if items:
                self._count(data, now, "digest")
            self._save()
            return items

    # -- reading --------------------------------------------------------------------------------

    def stats(self, days: int = 7) -> list[dict[str, Any]]:
        """The last ``days`` days, oldest first: rang, filtered, dropped, pushed, held back for
        the digest, digests sent, pushes the owner opened (N2)."""
        now = self._clock()
        with self._lock:
            stored = dict(self._data()["days"])
        out: list[dict[str, Any]] = []
        for back in range(days - 1, -1, -1):
            day = self._day(now - back * 86400)
            row = stored.get(day) or {}
            out.append(
                {
                    "day": day,
                    **{
                        k: int(row.get(k) or 0)
                        for k in ("loud", "quiet", "drop", "push", "held", "digest", "opened")
                    },
                }
            )
        return out

    def status(self, changes: int = 20) -> dict[str, Any]:
        """Every group with its mode and dropped count, the per-kind rules, recent changes."""
        with self._lock:
            data = self._data()
            groups = [
                {
                    "group": g,
                    "name": GROUP_NAMES[g],
                    **self._mode(data, g),
                    "default": default_mode(g),
                    "dropped": int(data["dropped"].get(g) or 0),
                }
                for g in GROUPS
            ]
            rules = [
                {
                    "group": key.split("|", 1)[0],
                    "sig": key.split("|", 1)[1],
                    "rule": r.get("rule"),
                    "set_by": r.get("set_by"),
                    "label": r.get("label") or "",
                    "project": r.get("project"),
                    "at": r.get("at") or 0,
                }
                for key, r in sorted(
                    data["rules"].items(), key=lambda kv: -float(kv[1].get("at") or 0)
                )
                if "|" in key
            ]
            recent = [dict(c) for c in reversed(data["changes"][-changes:])] if changes else []
        return {"groups": groups, "rules": rules, "changes": recent}

    def find_rules(self, query: str) -> list[dict[str, Any]]:
        """Per-kind rules whose label or kind holds ``query`` (the chat tool's "unmute")."""
        q = signature(query)
        if not q:
            return []
        return [
            r
            for r in self.status(0)["rules"]
            if q in str(r.get("sig") or "") or q in signature(str(r.get("label") or ""))
        ]

    # -- the switch from round 11 ----------------------------------------------------------------

    def migrate(self, bell_off: set[str]) -> bool:
        """Once: categories whose bell the owner turned off before 2E (round 11, T4) become
        "Chỉ tin khẩn" for the group they now belong to, when every category of that group was
        off. Returns whether anything was done (it runs once whatever the answer)."""
        groups_of = {
            "reminder": "reminder",
            "job": "job",
            "job_error": "job",
            "webhook": "job",
            "loop": "job",
            "system": "other",
            "learning": "question",
            "learning_digest": "other",
        }
        with self._lock:
            data = self._data()
            if data.get("migrated"):
                return False
            data["migrated"] = True
            changed = False
            for group in set(groups_of.values()):
                members = {c for c, g in groups_of.items() if g == group}
                if members <= bell_off and group not in data["groups"]:
                    data["groups"][group] = {
                        "mode": "urgent",
                        "set_by": "owner",
                        "since": self._clock(),
                    }
                    changed = True
            self._save()
            return changed


def describe(change: dict[str, Any]) -> str:
    """One sentence about a change, for the chat tool and the change list."""
    to, before = change.get("to"), change.get("from")
    if change.get("kind") == "group":
        name = GROUP_NAMES.get(str(change.get("target")), str(change.get("target")))
        return (
            f"Nhóm {name} chuyển từ {MODE_NAMES.get(str(before), str(before))} sang "
            f"{MODE_NAMES.get(str(to), str(to))}."
        )
    label = str(change.get("label") or "")
    if to == "mute":
        return f'Loại tin "{label}" không báo nữa.'
    if to == "always":
        return f'Loại tin "{label}" luôn được báo.'
    return f'Loại tin "{label}" trở lại theo mức của nhóm.'


def digest_text(items: list[dict[str, Any]]) -> tuple[str, str]:
    """The digest push: how many notices are worth a look and of which groups, never their
    text ("5 thông báo đáng xem", "Kết quả việc 3, Gợi ý của trợ lý 2")."""
    counts: dict[str, int] = {}
    for item in items:
        group = str(item.get("group") or "other")
        counts[group] = counts.get(group, 0) + 1
    parts = [
        f"{GROUP_NAMES.get(g, GROUP_NAMES['other'])} {n}"
        for g, n in sorted(counts.items(), key=lambda kv: -kv[1])
    ]
    return f"{len(items)} thông báo đáng xem", ", ".join(parts)
