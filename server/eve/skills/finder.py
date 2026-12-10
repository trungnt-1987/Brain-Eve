# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Find the skills a request needs (v0.0.3 A8), rewritten for Eve after ma_nguon-mau's router.

Three layers, as in the sample:

1. the system prompt names every switched-on skill (slug only, by group), a stable text the
   provider can cache;
2. each turn the request (and the two before it, weighted less) is ranked against every skill
   by its whole text; the few that fit go in front of the model with their whole description,
   and when one fits clearly its body is loaded right away;
3. ``eve_use_skill(find=...)`` searches the same index on demand.

Ranking is BM25 over the skill's slug and name (weigh most), description, "Khi nào dùng"
part, headings, group and the requests learned for it, plus word pairs for phrases. A Vietnamese
phrase of :mod:`eve.skills.concepts` also looks for its English words (skills written in
English), as another way of saying the same part of the request. Scores are
counted in units of "one word only this skill has", so the thresholds hold for three skills
or three hundred. Nothing here may break a chat turn: any error means no suggestion.
"""

from __future__ import annotations

import itertools
import logging
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace

from eve.brain.notes import tokens
from eve.brain.search import query_terms
from eve.skills.concepts import EXPANSION_WEIGHT, concept_groups
from eve.skills.store import Skill, SkillStore

logger = logging.getLogger("eve.skills")

SUGGEST_MAX = 3
SUGGEST_CHARS = 3600
SUGGEST_MIN_UNITS = 2.5
SUGGEST_MIN_COVERAGE = 0.15
SUGGEST_RELATIVE = 0.3
LOAD_MIN_UNITS = 5.0
LOAD_MIN_COVERAGE = 0.5
LOAD_MARGIN = 1.35
SEARCH_MIN_UNITS = 1.0
RECENT_WEIGHTS = (0.4, 0.25)
ROUTER_CHARS = 4000
LOAD_BODY_CHARS = 8000

_K1 = 1.2
_B = 0.75
_WEIGHTS = {"name": 2.0, "desc": 1.0, "when": 0.8, "learned": 1.0, "group": 0.6, "head": 0.3}

SUGGESTIONS_HEAD = (
    "[Kỹ năng có thể hợp với yêu cầu này, tốt nhất trước. Chỉ nạp một kỹ năng (eve_use_skill "
    "name=<slug>) khi nó thật sự khớp việc được hỏi; nếu không thì bỏ qua danh sách này."
)


@dataclass(frozen=True)
class Match:
    """One skill and how well it fits."""

    skill: Skill
    units: float
    coverage: float


def _terms(text: str) -> list[str]:
    words = query_terms(text)
    return words + [f"{a}_{b}" for a, b in itertools.pairwise(words)]


def _groups(text: str, weight: float) -> list[dict[str, float]]:
    """One group per part of the request: a word or a pair of words, or a known phrase with its
    English words. A skill covers a part when it has any word of its group."""
    groups: dict[str, dict[str, float]] = {term: {term: weight} for term in _terms(text)}
    for span, english in concept_groups(text):
        pairs = [f"{a}_{b}" for a, b in itertools.pairwise(span)]
        literal = [t for t in (*span, *pairs) if t in groups]
        group = dict.fromkeys(literal, weight)
        group.update({w: weight * EXPANSION_WEIGHT for w in english if w not in group})
        for term in literal:
            groups.pop(term, None)
        groups["~" + "_".join(span)] = group
    return [g for g in groups.values() if g]


def _doc_terms(text: str) -> list[str]:
    words = [w for w in tokens(text) if len(w) > 1]
    return words + [f"{a}_{b}" for a, b in itertools.pairwise(words)]


class _Index:
    def __init__(self, skills: list[Skill], learned: dict[str, list[str]]) -> None:
        self.skills = skills
        self.fields: list[dict[str, Counter[str]]] = []
        df: Counter[str] = Counter()
        lengths: list[int] = []
        for skill in skills:
            fields = {
                "name": Counter(_doc_terms(f"{skill.slug.replace('-', ' ')} {skill.name}")),
                "desc": Counter(_doc_terms(skill.description)),
                "when": Counter(_doc_terms(skill.when)),
                "learned": Counter(_doc_terms(" ".join(learned.get(skill.slug, [])))),
                "group": Counter(_doc_terms(skill.group)),
                "head": Counter(_doc_terms(" ".join(skill.headings))),
            }
            self.fields.append(fields)
            seen: set[str] = set()
            for counter in fields.values():
                seen.update(counter)
            df.update(seen)
            lengths.append(sum(sum(c.values()) for c in fields.values()))
        self.n = len(skills)
        self.df = df
        self.lengths = lengths
        self.avg = (sum(lengths) / len(lengths)) if lengths else 1.0
        # "one word only this skill has"
        self.unit = self.idf(1) or 1.0

    def idf(self, df: int) -> float:
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def score(self, groups: list[dict[str, float]], query: str) -> list[tuple[float, float, int]]:
        """``(units, coverage, index)`` of every skill that matches at all, best first.

        Parts of the request no skill has say nothing about which skill fits and are left out
        of the coverage; a word of the slug or name adds a flat bonus; a skill named outright
        ("dùng kỹ năng bao-cao-tuan") is the one."""
        known = [{t: w for t, w in g.items() if self.df.get(t)} for g in groups]
        known = [g for g in known if g]
        terms: dict[str, float] = {}
        for group in known:
            for term, weight in group.items():
                terms[term] = max(terms.get(term, 0.0), weight)
        possible = sum(max(self.idf(self.df[t]) * w for t, w in g.items()) for g in known)
        folded = " " + " ".join(tokens(query)) + " "
        out: list[tuple[float, float, int]] = []
        for i, fields in enumerate(self.fields):
            norm = _K1 * (1 - _B + _B * (self.lengths[i] / (self.avg or 1.0)))
            score = 0.0
            hit: set[str] = set()
            for term, weight in terms.items():
                idf = self.idf(self.df[term])
                tf = sum(
                    _WEIGHTS[name] * fields[name].get(term, 0) for name in fields if name != "name"
                )
                value = (_WEIGHTS["name"] if fields["name"].get(term) else 0.0) + (
                    tf * (_K1 + 1) / (tf + norm) if tf else 0.0
                )
                if value:
                    score += weight * idf * value
                    hit.add(term)
            got = sum(
                max((self.idf(self.df[t]) * w for t, w in g.items() if t in hit), default=0.0)
                for g in known
            )
            coverage = got / possible if possible else 0.0
            skill = self.skills[i]
            exact = {" ".join(tokens(skill.slug)), " ".join(tokens(skill.name))}
            if any(e and f" {e} " in folded for e in exact):
                score, coverage = score + 4 * self.unit, 1.0
            if score:
                out.append((score / self.unit, coverage, i))
        out.sort(key=lambda r: (-r[0], self.skills[r[2]].slug))
        return out


class SkillFinder:
    """Rank one Brain's switched-on skills for a request."""

    def __init__(self, store: SkillStore) -> None:
        self.store = store
        #: Descriptions the owner applied for the main chat (5H, M4): slug -> description.
        self.main_descriptions: Callable[[], dict[str, str]] | None = None

    def _index(self, descriptions: dict[str, str] | None = None) -> _Index:
        skills = self.store.enabled()
        if descriptions:
            skills = [
                replace(s, description=descriptions[s.slug]) if s.slug in descriptions else s
                for s in skills
            ]
        learned = {s.slug: self.store.learned(s.slug) for s in skills}
        return _Index(skills, learned)

    def overlay(self) -> dict[str, str]:
        if self.main_descriptions is None:
            return {}
        try:
            return self.main_descriptions()
        except Exception:  # an overlay never breaks a chat turn
            logger.warning("skill description overlay unavailable", exc_info=True)
            return {}

    def rank(
        self,
        query: str,
        recent: tuple[str, ...] = (),
        descriptions: dict[str, str] | None = None,
    ) -> list[Match]:
        groups: list[dict[str, float]] = []
        for text, weight in ((query, 1.0), *zip(recent, RECENT_WEIGHTS, strict=False)):
            groups.extend(_groups(text or "", weight))
        if not groups:
            return []
        index = self._index(descriptions)
        return [
            Match(index.skills[i], units, cover) for units, cover, i in index.score(groups, query)
        ]

    def suggest(
        self,
        query: str,
        recent: tuple[str, ...] = (),
        *,
        main: bool = False,
        descriptions: dict[str, str] | None = None,
    ) -> tuple[list[Match], bool]:
        """The few skills that fit, and whether the first fits clearly enough to load now.
        ``main``: the Brain's main chat, where applied descriptions (5H, M4) count."""
        if descriptions is None and main:
            descriptions = self.overlay()
        try:
            ranked = self.rank(query, recent, descriptions)
        except Exception:  # never break a chat turn
            logger.warning("skill ranking failed", exc_info=True)
            return [], False
        picked: list[Match] = []
        for match in ranked:
            if len(picked) >= SUGGEST_MAX:
                break
            if match.units < SUGGEST_MIN_UNITS or match.coverage < SUGGEST_MIN_COVERAGE:
                continue
            if picked and match.units < picked[0].units * SUGGEST_RELATIVE:
                break
            picked.append(match)
        load = False
        if picked:
            first = picked[0]
            runner = next((m.units for m in ranked if m.skill.slug != first.skill.slug), 0.0)
            load = (
                first.units >= LOAD_MIN_UNITS
                and first.coverage >= LOAD_MIN_COVERAGE
                and first.units >= runner * LOAD_MARGIN
            )
        return picked, load

    def search(self, query: str, limit: int = 8) -> list[Match]:
        try:
            ranked = self.rank(query)
        except Exception:
            logger.warning("skill search failed", exc_info=True)
            return []
        return [m for m in ranked if m.units >= SEARCH_MIN_UNITS][:limit]

    # ---------------------------------------------------------------- prompt text
    def router(self) -> str:
        """Every switched-on skill named by group (stable, cache friendly)."""
        skills = self.store.enabled()
        if not skills:
            return ""
        groups: dict[str, list[str]] = {}
        for skill in skills:
            groups.setdefault(skill.group, []).append(skill.slug)
        lines = [
            "## Kỹ năng (skills)",
            f"Có {len(skills)} kỹ năng, theo nhóm (chỉ tên; mô tả đi kèm gợi ý của từng lượt):",
        ]
        used, cut = 0, 0
        for group, slugs in groups.items():
            shown = []
            for slug in slugs:
                if used + len(slug) + 2 > ROUTER_CHARS:
                    cut += 1
                    continue
                shown.append(slug)
                used += len(slug) + 2
            if shown:
                lines.append(f"- {group}: " + ", ".join(shown))
        if cut:
            lines.append(f"…(+{cut} kỹ năng nữa; eve_use_skill(find=...) tìm được chúng)")
        lines.append(
            "Cách dùng: khi yêu cầu khớp một kỹ năng (trong gợi ý của lượt hoặc theo tên ở đây), "
            "nạp nó bằng công cụ eve_use_skill(name=<slug>) rồi làm theo. Cần việc mà gợi ý không "
            "có thì eve_use_skill(find=<việc cần làm>). Chỉ nạp khi thật sự khớp."
        )
        return "\n".join(lines)

    @staticmethod
    def render_suggestions(matches: list[Match]) -> str:
        if not matches:
            return ""
        lines, used = [SUGGESTIONS_HEAD], len(SUGGESTIONS_HEAD)
        for i, match in enumerate(matches):
            skill = match.skill
            label = skill.name if skill.name and skill.name != skill.slug else ""
            label = (label + " · " if label else "") + skill.group
            line = f"- `{skill.slug}` ({label}): {skill.description or '(chưa có mô tả)'}"
            if used + len(line) > SUGGEST_CHARS and i:
                line = line[: max(200, SUGGEST_CHARS - used)].rstrip() + "…"
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines) + "]"

    @staticmethod
    def body_block(skill: Skill, *, max_chars: int = LOAD_BODY_CHARS) -> str:
        """A skill's instructions for the prompt (loaded ahead, or for a card without tools)."""
        body = skill.body
        if len(body) > max_chars:
            body = body[: max_chars - 1].rstrip() + "…"
        return f"### Kỹ năng đã nạp: {skill.name} (`{skill.slug}`)\n{body}"
