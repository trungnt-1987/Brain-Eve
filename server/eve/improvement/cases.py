# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M1: cases with a pinned contract, checked by code (like ma_nguon-mau's improvement_cases).

A case is one task: its input (what the owner would ask) and its contract, a list of criteria
checked against the answer text by code, never by counting words or by a Model's opinion:

* ``contains`` / ``not_contains`` (case-insensitive text), ``regex``, ``equals`` (the whole
  answer, spaces and case folded), ``json_keys`` (the answer holds a JSON object with these
  keys), ``max_chars``;
* ``owner_confirm``: the owner marks the exact answer (its hash) passed or failed; until then
  the case is "unknown", never a pass or a fail.

``critical`` criteria decide the case; the others are reported. Splits: ``tuning`` (the
writer of a candidate may read them and their answers), ``qualification`` (sealed: never
shown to a writer; one final comparison consumes them) and ``regression`` (things the skill
must keep doing). Cases of one family stay on one side. Inputs and contracts are encrypted.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from sqlalchemy import select

from eve.core.errors import NotFoundError
from eve.improvement.core import Core, ImprovementError, check_event_key, digest, new_id
from eve.improvement.models import ImprovementCase, ImprovementTarget

SPLITS = ("tuning", "qualification", "regression")
KINDS = ("contains", "not_contains", "regex", "equals", "json_keys", "max_chars", "owner_confirm")
MAX_CRITERIA = 12
MAX_INPUT = 8000
MAX_CASES = 120
VERDICTS = ("pass", "fail", "unknown")


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def clean_contract(raw: Any) -> list[dict[str, Any]]:
    """The criteria, checked and normalised; at least one critical criterion."""
    if not isinstance(raw, list) or not raw or len(raw) > MAX_CRITERIA:
        raise ImprovementError(f"a case needs 1 to {MAX_CRITERIA} criteria")
    out: list[dict[str, Any]] = []
    for n, item in enumerate(raw, 1):
        if not isinstance(item, dict) or item.get("kind") not in KINDS:
            raise ImprovementError(f"criterion {n}: kind must be one of {', '.join(KINDS)}")
        kind = item["kind"]
        value = item.get("value", "")
        if kind in ("contains", "not_contains", "equals"):
            if not isinstance(value, str) or not value.strip() or len(value) > 2000:
                raise ImprovementError(f"criterion {n}: text (1-2000 characters) is required")
        elif kind == "regex":
            if not isinstance(value, str) or not value or len(value) > 300:
                raise ImprovementError(f"criterion {n}: pattern (1-300 characters) is required")
            try:
                re.compile(value)
            except re.error as exc:
                raise ImprovementError(f"criterion {n}: bad pattern") from exc
        elif kind == "json_keys":
            if (
                not isinstance(value, list)
                or not value
                or len(value) > 30
                or not all(isinstance(k, str) and 0 < len(k) <= 80 for k in value)
            ):
                raise ImprovementError(f"criterion {n}: a list of 1-30 keys is required")
        elif kind == "max_chars":
            if type(value) is not int or not 1 <= value <= 200_000:
                raise ImprovementError(f"criterion {n}: a number of characters is required")
        else:
            value = str(item.get("value") or "")[:500]  # what the owner should look for
        out.append(
            {
                "id": f"k{n}",
                "kind": kind,
                "value": value,
                "critical": bool(item.get("critical", True)),
                "description": str(item.get("description") or "")[:300],
            }
        )
    if not any(c["critical"] for c in out):
        raise ImprovementError("at least one criterion must decide the case (critical)")
    return out


def _json_object(text: str) -> dict[str, Any] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def check_criterion(criterion: dict[str, Any], answer: str, confirms: dict[str, str]) -> str:
    kind, value = criterion["kind"], criterion["value"]
    if kind == "contains":
        return "pass" if _fold(value) in _fold(answer) else "fail"
    if kind == "not_contains":
        return "fail" if _fold(value) in _fold(answer) else "pass"
    if kind == "equals":
        return "pass" if _fold(value) == _fold(answer) else "fail"
    if kind == "regex":
        try:
            return "pass" if re.search(value, answer[:200_000]) else "fail"
        except re.error:
            return "unknown"
    if kind == "json_keys":
        obj = _json_object(answer)
        return "pass" if obj is not None and all(k in obj for k in value) else "fail"
    if kind == "max_chars":
        return "pass" if len(answer) <= value else "fail"
    return confirms.get(criterion["id"], "unknown")


def evaluate(
    contract: list[dict[str, Any]], answer: str, confirms: dict[str, str] | None = None
) -> tuple[str, list[dict[str, Any]]]:
    """(case verdict, per-criterion results). A failed critical criterion fails the case;
    an unknown one (owner not asked yet) leaves it unknown, never passed."""
    confirms = confirms or {}
    rows = [
        {
            "id": c["id"],
            "kind": c["kind"],
            "critical": c["critical"],
            "verdict": check_criterion(c, answer, confirms),
        }
        for c in contract
    ]
    critical = [r["verdict"] for r in rows if r["critical"]]
    if "fail" in critical:
        verdict = "fail"
    elif "unknown" in critical:
        verdict = "unknown"
    else:
        verdict = "pass"
    return verdict, rows


def public_contract(contract: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(c) for c in contract]


class Cases:
    def __init__(self, core: Core) -> None:
        self.core = core

    def _target(self, session: Any, target_id: str) -> ImprovementTarget:
        row: ImprovementTarget | None = session.get(ImprovementTarget, target_id)
        if row is None or row.status != "live" or row.kind != "skill":
            raise NotFoundError("skill target not found")
        return row

    def decrypt(self, row: ImprovementCase) -> tuple[str, list[dict[str, Any]]]:
        return (
            self.core.vault.decrypt(row.input_enc),
            json.loads(self.core.vault.decrypt(row.contract_enc)),
        )

    def view(self, row: ImprovementCase, *, sealed: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {
            "case_id": row.id,
            "split": row.split,
            "family": row.family,
            "title": row.title,
            "seal": row.seal,
            "synthetic": row.synthetic,
            "active": row.active,
            "created_at": row.created_at.isoformat(),
        }
        # The owner sees every case; ``sealed`` only hides answers from a candidate writer.
        if not sealed or row.split != "qualification":
            text, contract = self.decrypt(row)
            out["input"] = text
            out["contract"] = public_contract(contract)
        return out

    def listing(self, target_id: str, *, owner: bool = True) -> list[dict[str, Any]]:
        with self.core.read() as session:
            self._target(session, target_id)
            rows = session.scalars(
                select(ImprovementCase)
                .where(ImprovementCase.target_id == target_id)
                .order_by(ImprovementCase.created_at)
            ).all()
            return [self.view(r, sealed=not owner) for r in rows]

    def rows(self, target_id: str, split: str) -> list[ImprovementCase]:
        with self.core.read() as session:
            rows = session.scalars(
                select(ImprovementCase).where(
                    ImprovementCase.target_id == target_id,
                    ImprovementCase.split == split,
                    ImprovementCase.active.is_(True),
                )
            ).all()
            for row in rows:
                session.expunge(row)
            return list(rows)

    def _auto_split(self, session: Any, target_id: str, family: str) -> str:
        rows = session.scalars(
            select(ImprovementCase).where(ImprovementCase.target_id == target_id)
        ).all()
        for row in rows:
            if row.family == family and row.split in ("tuning", "qualification"):
                return str(row.split)
        families: dict[str, set[str]] = {"tuning": set(), "qualification": set()}
        for row in rows:
            if row.split in families:
                families[row.split].add(row.family or row.id)
        return (
            "tuning"
            if len(families["tuning"]) <= len(families["qualification"])
            else ("qualification")
        )

    def add(
        self,
        target_id: str,
        *,
        input_text: str,
        contract: Any,
        split: str = "auto",
        family: str = "",
        title: str = "",
        synthetic: bool = False,
        event_key: str,
        actor: str,
    ) -> dict[str, Any]:
        key = check_event_key(event_key)
        text = str(input_text or "").strip()
        if not text or len(text) > MAX_INPUT:
            raise ImprovementError(f"the task text needs 1-{MAX_INPUT} characters")
        criteria = clean_contract(contract)
        family = re.sub(r"\s+", " ", str(family or "")).strip()[:80]
        if split not in (*SPLITS, "auto"):
            raise ImprovementError("split must be tuning, qualification, regression or auto")
        payload = {
            "target_id": target_id,
            "input": digest(text),
            "contract": digest(criteria),
            "split": split,
            "family": family,
            "synthetic": bool(synthetic),
        }
        with self.core.write() as session:
            again = self.core.replay(session, key, "case", payload)
            if again is not None:
                return again
            self.core.require_on(session)
            self._target(session, target_id)
            count = len(
                session.scalars(
                    select(ImprovementCase.id).where(ImprovementCase.target_id == target_id)
                ).all()
            )
            if count >= MAX_CASES:
                raise ImprovementError(f"at most {MAX_CASES} cases per skill")
            case_id = new_id("imc")
            chosen = self._auto_split(session, target_id, family) if split == "auto" else split
            session.add(
                ImprovementCase(
                    id=case_id,
                    target_id=target_id,
                    split=chosen,
                    family=family or case_id,
                    # Never derived from the (encrypted) task text.
                    title=str(title or f"Ca {count + 1}")[:200],
                    input_enc=self.core.vault.encrypt(text),
                    contract_enc=self.core.vault.encrypt(json.dumps(criteria, ensure_ascii=False)),
                    synthetic=bool(synthetic),
                )
            )
            result = {"case_id": case_id, "split": chosen}
            return self.core.record(session, key, "case", payload, result, actor)

    def retire(self, case_id: str, *, event_key: str, actor: str) -> dict[str, Any]:
        """Stop using a case (kept for the history of reports that used it)."""
        key = check_event_key(event_key)
        payload = {"case_id": case_id}
        with self.core.write() as session:
            again = self.core.replay(session, key, "case_retire", payload)
            if again is not None:
                return again
            row = session.get(ImprovementCase, case_id)
            if row is None:
                raise NotFoundError("case not found")
            row.active = False
            result = {"case_id": case_id, "active": False}
            return self.core.record(session, key, "case_retire", payload, result, actor)

    def consume(self, case_ids: list[str]) -> None:
        """Sealed cases used by a final comparison can never judge another candidate."""
        with self.core.write() as session:
            for case_id in case_ids:
                row = session.get(ImprovementCase, case_id)
                if row is not None and row.split == "qualification":
                    row.seal = "consumed"

    def reserve(self, case_ids: list[str]) -> None:
        with self.core.write() as session:
            for case_id in case_ids:
                row = session.get(ImprovementCase, case_id)
                if row is not None and row.split == "qualification" and row.seal == "unseen":
                    row.seal = "reserved"
