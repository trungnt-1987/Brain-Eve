# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The frame of a goal and the checks Eve runs by code, pure functions (v0.0.3 2C K7, as in
ma_nguon-mau's resonance framing, A3 method lane and A5 review).

* A goal has a frame: what the assistant understood, the owner's words it rests on, a horizon
  (deadline, review, event or maintain), a stage (discovery or delivery), a mode (achieve or
  maintain), assumptions, constraints, targets and open questions.
* Each criterion names how it is checked: ``artifact_contract`` (by code: at least N characters,
  must contain these phrases, optionally in a note), ``human_confirmation`` (the owner confirms
  this very version) or ``model`` (a read-only model check, Eve's way for criteria written in
  plain words).
* Guards are conditions Eve watches by code (a note must stay there and keep its phrases).
* A goal set from a chat rests on the owner's own words: ``relevant_quote`` must be a piece of
  the owner's message, a deadline or a target without such a quote does not become one.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from eve.core.errors import EveError

EVALUATORS = ("artifact_contract", "human_confirmation")
#: Older goals (before 06/12/2026) could say "model"; it now reads as the owner's confirmation
#: (bảng 2C B2: only code checks and the owner's confirmation, as ma_nguon-mau).
LEGACY_EVALUATORS = {"model": "human_confirmation"}
HORIZON_KINDS = ("deadline", "review", "event", "maintain")
STAGES = ("discovery", "delivery")
MODES = ("achieve", "maintain")
CRITERIA_MAX = 8
GUARDS_MAX = 5
QUESTIONS_MAX = 3
LIST_MAX = 20
TEXT_MAX = 300
MIN_CHARS_MAX = 200_000
CONTAINS_MAX = 10

#: Ways of working the method lane chooses between (ma_nguon-mau METHODS). The model never adds
#: or edits one; none of them touches the criteria, which code checks.
DEFAULT_METHOD = "work.v1"
METHODS = {
    "work.v1": {"label": "Cách làm mặc định", "addendum": ""},
    "work.checklist.v1": {
        "label": "Rà đủ ý trước khi trả",
        "addendum": (
            "Trước khi trả, đọc lại lời chủ và rà để sản phẩm có đủ MỌI việc, MỌI người phụ "
            "trách và MỌI mốc thời gian được nhắc tới; không bỏ sót ý nào."
        ),
    },
}
#: The only candidate when a goal is stuck: the method in use -> the method to try.
METHOD_CANDIDATES = {"work.v1": "work.checklist.v1"}
#: Share of the budget a trial may use, the held call that redoes the product, and the reserve.
EXPLORE_SHARE = 0.5
FOLLOWUP_CALLS = 1
RESERVE_CALLS = 1

REVIEW_INPUT_MAX = 60_000
REVIEW_FIXES_MAX = 4000


class FrameError(EveError):
    """A goal proposal that does not follow the rules; the message says what to fix."""

    code = "goal_rejected"
    status_code = 422


def norm(text: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text or "")).casefold().split())


def quoted(quote: Any, user_text: str) -> bool:
    q = norm(quote)
    return bool(q) and q in norm(user_text)


def sha(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def canon(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def clean_list(value: Any, limit: int = LIST_MAX, chars: int = TEXT_MAX) -> list[str]:
    out: list[str] = []
    for item in value if isinstance(value, list) else []:
        text = " ".join(str(item or "").split())[:chars]
        if text and text not in out:
            out.append(text)
    return out[:limit]


def _rel_path(raw: Any) -> str:
    path = str(raw or "").strip().replace("\\", "/")
    parts = path.split("/")
    if (
        not isinstance(raw, str)
        or len(path) > 260
        or path.startswith("/")
        or ":" in path
        or any(p in ("..", ".", "") or p.startswith(".") for p in parts)
    ):
        raise FrameError("path must be a relative path inside the Brain, without . or ..")
    return path


def artifact_params(raw: Any, *, need_path: bool = False) -> dict[str, Any]:
    """The parameters of an ``artifact_contract`` check: ``path``, ``min_chars``,
    ``must_contain``. Unknown keys are refused, not dropped silently."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise FrameError("params must be an object")
    extra = [k for k in raw if k not in ("path", "min_chars", "must_contain")]
    if extra:
        raise FrameError(
            f"unsupported params: {', '.join(map(str, extra[:5]))} "
            "(only path, min_chars, must_contain)"
        )
    out: dict[str, Any] = {}
    if raw.get("path") not in (None, ""):
        out["path"] = _rel_path(raw["path"])
    elif need_path:
        raise FrameError("a guard needs a path")
    chars = raw.get("min_chars")
    if chars not in (None, ""):
        if isinstance(chars, bool) or not isinstance(chars, int) or not 0 <= chars <= MIN_CHARS_MAX:
            raise FrameError(f"min_chars must be a whole number from 0 to {MIN_CHARS_MAX}")
        out["min_chars"] = chars
    need = raw.get("must_contain")
    if need not in (None, "", []):
        need = [need] if isinstance(need, str) else need
        if (
            not isinstance(need, list)
            or len(need) > CONTAINS_MAX
            or not all(isinstance(x, str) and x.strip() and len(x) <= 200 for x in need)
        ):
            raise FrameError(
                f"must_contain must list at most {CONTAINS_MAX} phrases of up to 200 characters"
            )
        out["must_contain"] = [x.strip() for x in need]
    return out


def criterion(raw: Any, index: int) -> dict[str, Any]:
    """One criterion. A plain sentence waits for the owner's confirmation (as ma_nguon-mau)."""
    if isinstance(raw, str):
        raw = {"description": raw, "evaluator": "human_confirmation"}
    if not isinstance(raw, dict):
        raise FrameError("a criterion is a sentence or an object")
    desc = " ".join(str(raw.get("description") or "").split())[:TEXT_MAX]
    if not desc:
        raise FrameError("each criterion must say what is checked")
    evaluator = str(raw.get("evaluator") or "human_confirmation")
    evaluator = LEGACY_EVALUATORS.get(evaluator, evaluator)
    if evaluator not in EVALUATORS:
        raise FrameError(f"evaluator must be one of {', '.join(EVALUATORS)}")
    params = artifact_params(raw.get("params")) if evaluator == "artifact_contract" else {}
    if evaluator == "artifact_contract" and not (
        params.get("min_chars") or params.get("must_contain") or params.get("path")
    ):
        raise FrameError(f"criterion «{desc[:60]}»: say what code checks (min_chars, must_contain)")
    return {"id": f"c{index + 1}", "description": desc, "evaluator": evaluator, "params": params}


def criteria_of(items: Any) -> list[dict[str, Any]]:
    raw = items if isinstance(items, list) else []
    clean = [x for x in raw if (str(x).strip() if isinstance(x, str) else x)]
    if not clean:
        raise FrameError("add at least one criterion")
    if len(clean) > CRITERIA_MAX:
        raise FrameError(f"at most {CRITERIA_MAX} criteria")
    return [criterion(x, i) for i, x in enumerate(clean)]


def criteria_hash(criteria: Iterable[dict[str, Any]]) -> str:
    keep = [{k: c.get(k) for k in ("id", "description", "evaluator", "params")} for c in criteria]
    return sha(canon(keep))


def guard_key(g: dict[str, Any]) -> tuple[str, str, str]:
    return (norm(g.get("description")), str(g.get("evaluator") or ""), canon(g.get("params") or {}))


def guards_of(
    items: Any, prior: list[dict[str, Any]] | None = None, seq: int = 0
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Guards kept and added. A guard already there is never dropped or loosened here (only the
    owner's "Bỏ" does that); ids come from a growing counter so a dropped id is never reused.
    Returns (guards, counter, notes on what was not applied)."""
    notes: list[str] = []
    proposed: list[dict[str, Any]] = []
    for raw in items if isinstance(items, list) else []:
        if not isinstance(raw, dict):
            continue
        desc = " ".join(str(raw.get("description") or "").split())[:TEXT_MAX]
        if not desc:
            continue
        evaluator = str(raw.get("evaluator") or "artifact_contract")
        if evaluator != "artifact_contract":
            raise FrameError("a guard is checked by code: evaluator artifact_contract with a path")
        params = artifact_params(raw.get("params"), need_path=True)
        proposed.append({"description": desc, "evaluator": evaluator, "params": params})
    kept = [dict(g) for g in prior or []]
    keys = {guard_key(g) for g in kept}
    new_keys = {guard_key(g) for g in proposed}
    if items is not None:
        for g in kept:
            if guard_key(g) not in new_keys:
                notes.append(f"Guard «{g.get('description')}» stays; only the owner removes one.")
    for g in proposed:
        if guard_key(g) in keys:
            continue
        if len(kept) >= GUARDS_MAX:
            notes.append(f"At most {GUARDS_MAX} guards; «{g['description']}» was not added.")
            continue
        seq += 1
        kept.append({"id": f"gd{seq}", **g})
        keys.add(guard_key(g))
    return kept, seq, notes


def _at(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def horizon_of(
    raw: Any, user_text: str | None, prior: dict[str, Any] | None, notes: list[str]
) -> tuple[dict[str, Any], datetime | None]:
    """The horizon and the deadline it sets. ``user_text`` None: the owner's own form, trusted.
    From a chat, a deadline needs the owner's words; otherwise it becomes an internal review
    moment. A deadline the owner gave earlier is kept as it is."""
    h = raw if isinstance(raw, dict) else {}
    kind = str(h.get("kind") or "")
    if not kind and prior:
        return dict(prior), _at(prior.get("at"))
    if not kind:
        # No horizon given: Eve's own periodic reviews (6 hours, growing to a week).
        return {"kind": "review", "from_user": False, "quote": "", "reason": ""}, None
    if kind not in HORIZON_KINDS:
        raise FrameError("horizon.kind must be deadline, review, event or maintain")
    at = _at(h.get("at")) if kind in ("deadline", "review") else None
    if at is not None and at.tzinfo is None:
        raise FrameError("the horizon time needs a time zone offset, e.g. +07:00")
    out: dict[str, Any] = {"kind": kind, "from_user": False, "quote": "", "reason": ""}
    out["reason"] = str(h.get("reason") or "")[:200]
    if kind == "deadline":
        if user_text is None:
            out["from_user"] = True
        elif quoted(h.get("quote"), user_text):
            out["from_user"], out["quote"] = True, str(h.get("quote"))[:200]
        else:
            kind = out["kind"] = "review"
    if kind in ("deadline", "review"):
        if at is None:
            raise FrameError("a deadline or review horizon needs `at` as ISO date-time")
        out["at"] = at.isoformat()
    if kind == "event":
        out["event"] = str(h.get("event") or "").strip()[:200]
        if not out["event"]:
            raise FrameError("an event horizon needs the event")
    owners = bool(prior and prior.get("kind") == "deadline" and prior.get("from_user"))
    if prior and owners and out != prior and user_text is not None:
        if not (out.get("kind") == "deadline" and out.get("at") == prior.get("at")):
            notes.append("The owner's deadline stays; only the owner changes it on the goal card.")
        out = dict(prior)
    deadline = _at(out.get("at")) if out.get("kind") == "deadline" else None
    return out, deadline


def frame_of(
    proposal: dict[str, Any],
    *,
    user_text: str | None,
    prior: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> tuple[dict[str, Any], datetime | None]:
    """Check a goal proposal and return (frame, deadline). ``user_text`` is the owner's message
    when the goal comes from a chat (None from the owner's own form). ``prior`` is the current
    frame when the goal is revised: fields left out are inherited, the owner's directives
    (deadline, targets, constraints) stay."""
    notes = notes if notes is not None else []
    base = dict(prior or {})
    quote = str(proposal.get("relevant_quote") or "").strip()
    if user_text is not None:
        if not quoted(quote, user_text):
            raise FrameError(
                "relevant_quote must be a piece of the owner's own message; a goal cannot rest "
                "on an idea of the assistant"
            )
    elif not quote:
        quote = str(base.get("relevant_quote") or "")
    horizon, deadline = horizon_of(proposal.get("horizon"), user_text, base.get("horizon"), notes)
    understanding = str(proposal.get("understanding") or base.get("understanding") or "")
    understanding = understanding.strip()[:500]
    assumptions = clean_list(proposal.get("assumptions", base.get("assumptions")))
    old_targets = {norm(t.get("text")): t for t in base.get("targets") or [] if isinstance(t, dict)}
    targets: list[dict[str, Any]] = []
    for t in proposal.get("targets") or []:
        if not isinstance(t, dict):
            continue
        text = str(t.get("text") or "").strip()[:200]
        if not text or any(norm(x["text"]) == norm(text) for x in targets):
            continue
        if norm(text) in old_targets:
            targets.append(dict(old_targets[norm(text)]))
        elif user_text is None or quoted(t.get("quote"), user_text):
            targets.append({"text": text, "quote": str(t.get("quote") or "")[:200]})
        else:
            note = f"Chỉ tiêu chưa có căn cứ từ lời chủ, không dùng làm thước đo: {text}"
            if note not in assumptions:
                assumptions.append(note)
    for key, t in old_targets.items():
        if not any(norm(x["text"]) == key for x in targets):
            targets.append(dict(t))
            if proposal.get("targets") is not None and user_text is not None:
                notes.append(f"The owner's target «{t.get('text')}» stays.")
    stage = proposal.get("stage") or base.get("stage")
    if stage not in STAGES:
        stage = "delivery" if understanding else "discovery"
    if not understanding:
        stage = "discovery"
    questions = clean_list(
        proposal.get("open_questions", base.get("open_questions")), limit=QUESTIONS_MAX
    )
    if proposal.get("user_unsure"):
        questions, stage = [], "discovery"
        note = "Chủ chưa rõ mong muốn; bắt đầu bằng một bước khám phá nhỏ, sửa được"
        if note not in assumptions:
            assumptions.append(note)
    constraints = clean_list(
        list(base.get("constraints") or []) + list(proposal.get("constraints") or [])
    )
    mode = str(proposal.get("mode") or base.get("mode") or "achieve")
    if horizon.get("kind") == "maintain":
        mode = "maintain"
    frame = {
        "understanding": understanding,
        "relevant_quote": quote[:TEXT_MAX],
        "horizon": horizon,
        "stage": stage,
        "mode": mode if mode in MODES else "achieve",
        "assumptions": assumptions[:LIST_MAX],
        "constraints": constraints,
        "targets": targets[:LIST_MAX],
        "open_questions": questions,
    }
    return frame, deadline


# ------------------------------------------------------------------ checks by code
def check_text(text: Any, params: dict[str, Any]) -> tuple[str, str]:
    """(met | not_met, why) of a text against ``min_chars`` and ``must_contain``."""
    body = str(text or "")
    need_chars = int(params.get("min_chars") or 0)
    if not body.strip():
        return "not_met", "sản phẩm rỗng"
    if len(body.strip()) < need_chars:
        return "not_met", f"mới {len(body.strip())} ký tự, cần ít nhất {need_chars}"
    need = params.get("must_contain") or []
    if isinstance(need, str):
        need = [need]
    low = norm(body)
    miss = [str(x) for x in need if norm(x) and norm(x) not in low]
    if miss:
        return "not_met", "thiếu: " + ", ".join(miss[:5])
    return "met", "đạt"


def overall(verdicts: Iterable[str]) -> str:
    items = list(verdicts)
    if items and all(v == "met" for v in items):
        return "met"
    if "not_met" in items:
        return "not_met"
    return "unknown"


def checkable(criteria: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Criteria code can grade on any text (a trial does not write notes)."""
    return [
        c
        for c in criteria
        if c.get("evaluator") == "artifact_contract"
        and any(k in (c.get("params") or {}) for k in ("min_chars", "must_contain"))
    ]


def host_criteria(criteria: Iterable[dict[str, Any]]) -> list[str]:
    """The criteria code grades, normalised to compare two revisions."""
    rows = []
    for c in checkable(criteria):
        p = c.get("params") or {}
        rows.append(canon({k: p[k] for k in ("min_chars", "must_contain") if k in p}))
    return sorted(rows)


def grade(text: str, criteria: Iterable[dict[str, Any]]) -> tuple[str, str]:
    """Code grades one trial output against every checkable criterion (paths left out)."""
    checks = [check_text(text, c.get("params") or {}) for c in checkable(criteria)]
    why = "; ".join(w for v, w in checks if v != "met")[:300] or "đạt"
    return overall(v for v, _ in checks), why


def trial_verdict(results: list[dict[str, Any]]) -> tuple[str, str]:
    """A narrow verdict that favours the method in use: a regression anywhere rejects, an
    unknown makes it inconclusive, better on the current case and no worse elsewhere wins."""
    ok = ("met", "not_met")
    comparable = [r for r in results if r["baseline"] in ok and r["candidate"] in ok]
    if any(r["baseline"] == "met" and r["candidate"] == "not_met" for r in comparable):
        return "rejected", "regression"
    if len(comparable) < len(results):
        return "inconclusive", "unknown"
    if any(
        r["split"] == "tuning" and r["baseline"] == "not_met" and r["candidate"] == "met"
        for r in comparable
    ):
        return "eligible", "improved"
    return "rejected", "no_improvement"


def trial_budget(budget: int, used: int, explore_used: int, cases: int) -> tuple[bool, str]:
    """A whole cycle fits: the trial (2 calls per case) inside the exploring share, plus the held
    call that redoes the product, plus a reserve."""
    cost = 2 * cases
    if explore_used + cost > int(budget * EXPLORE_SHARE):
        return False, "budget"
    if used + cost + FOLLOWUP_CALLS + RESERVE_CALLS > budget:
        return False, "budget"
    return True, ""


def method_label(ref: str) -> str:
    return (METHODS.get(ref) or METHODS[DEFAULT_METHOD])["label"]


# ------------------------------------------------------------------ review (A5)
def review_criteria(criteria: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Criteria sent to the reviewer, numbered from 0; the owner confirms those."""
    return [c for c in criteria if c.get("evaluator") != "human_confirmation"]


def parse_review(text: Any, n: int) -> dict[str, Any]:
    """The reviewer's conclusion, fail closed: one JSON object (a ```json fence is allowed),
    ``verdict`` pass or needs_changes, ``criteria`` covering every index 0..n-1 with a bool
    ``ok``. Contradictions are ``unknown/inconsistent``, anything else wrong ``unknown/
    parse_error``. No field can change criteria, permission, budget or roles."""
    bad: dict[str, Any] = {
        "verdict": "unknown",
        "reason_code": "parse_error",
        "criteria": [],
        "fixes": "",
    }
    s = str(text or "").strip()
    fence = re.fullmatch(r"```(?:json)?[ \t]*\n?(.*?)\n?[ \t]*```", s, re.S)
    if fence:
        s = fence.group(1).strip()
    try:
        obj = json.loads(s)
    except (ValueError, TypeError):
        return bad
    if not isinstance(obj, dict):
        return bad
    verdict, crit, fixes = obj.get("verdict"), obj.get("criteria"), obj.get("fixes", "")
    if verdict not in ("pass", "needs_changes") or not isinstance(crit, list):
        return bad
    if not isinstance(fixes, str):
        return bad
    seen: dict[int, dict[str, Any]] = {}
    for item in crit:
        if not isinstance(item, dict):
            return bad
        idx, ok = item.get("index"), item.get("ok")
        if (
            isinstance(idx, bool)
            or not isinstance(idx, int)
            or not isinstance(ok, bool)
            or idx in seen
            or not 0 <= idx < n
        ):
            return bad
        seen[idx] = {"index": idx, "ok": ok, "reason": str(item.get("reason") or "")[:500]}
    if len(seen) != n:
        return bad
    items = [seen[i] for i in sorted(seen)]
    out = {"verdict": verdict, "reason_code": "", "criteria": items, "fixes": fixes[:4000]}
    if verdict == "pass" and not all(x["ok"] for x in items):
        return {**out, "verdict": "unknown", "reason_code": "inconsistent"}
    if verdict == "needs_changes" and all(x["ok"] for x in items) and not fixes.strip():
        return {**out, "verdict": "unknown", "reason_code": "inconsistent"}
    return out


def describe(c: dict[str, Any]) -> str:
    """A criterion with what code checks, for prompts."""
    p = c.get("params") or {}
    extra = []
    if p.get("min_chars"):
        extra.append(f"ít nhất {p['min_chars']} ký tự")
    if p.get("must_contain"):
        extra.append("phải có: " + ", ".join(str(x) for x in p["must_contain"]))
    if c.get("evaluator") == "human_confirmation":
        extra.append("chủ sẽ tự xác nhận")
    return f"{c.get('description')}" + (f" ({'; '.join(extra)})" if extra else "")
