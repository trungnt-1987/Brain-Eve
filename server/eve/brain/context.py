# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Memory and skills for the system prompt (EVE-032, CHAT-02, BRN-03).

The chat module calls :meth:`BrainContext.sections` and places the result after the
system instructions. Selection is keyword based (BRN-06 decision for v0.0.0); embeddings
can replace :func:`_skill_score` later without changing the interface.

Frontmatter used:

* memory: ``pinned: true`` always loads; others load when relevant to the message.
* skills, agents, workflows: ``triggers: [words]`` and ``description``; ``enabled: false``
  hides a file. Only skills are auto-loaded into the prompt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from eve.brain.notes import Note, fold, tokens
from eve.brain.search import query_terms, score_note
from eve.brain.store import BrainStore
from eve.learning.memory_index import is_active

SectionKind = Literal["memory", "skill"]


@dataclass(frozen=True)
class ContextSection:
    """One block to insert into the prompt."""

    kind: SectionKind
    title: str
    path: str
    text: str


def _enabled(note: Note) -> bool:
    return note.frontmatter.get("enabled", True) is not False


def _triggers(note: Note) -> set[str]:
    raw = note.frontmatter.get("triggers", [])
    if isinstance(raw, str):
        raw = [raw]
    words: set[str] = set()
    if isinstance(raw, list):
        for item in raw:
            words.update(tokens(str(item)))
    return words


def _skill_score(note: Note, terms: list[str]) -> float:
    triggers = _triggers(note)
    trigger_hits = sum(1 for t in terms if t in triggers)
    # A phrase trigger such as "sao lưu" matches when all its words appear in the message.
    raw = note.frontmatter.get("triggers", [])
    phrases = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    message = " ".join(terms)
    phrase_hits = sum(1 for p in phrases if " " in str(p) and fold(str(p)) in message)
    description = str(note.frontmatter.get("description", ""))
    desc_hits = sum(1 for t in terms if t in tokens(description))
    return trigger_hits * 4 + phrase_hits * 6 + desc_hits * 2 + score_note(note, terms) * 0.2


class BrainContext:
    """Pick memory and skills relevant to a user message, within a character budget."""

    def __init__(self, store: BrainStore, max_skills: int = 3, max_memories: int = 8) -> None:
        self.store = store
        self.max_skills = max_skills
        self.max_memories = max_memories

    def memories(self, query: str) -> list[Note]:
        """Pinned memories first, then the most relevant others."""
        # the index files and memories another one replaced are never copied in (H4, H14)
        notes = [n for n in self.store.notes("memory") if is_active(n)]
        pinned = [n for n in notes if n.frontmatter.get("pinned") is True]
        terms = query_terms(query)
        scored = sorted(
            ((score_note(n, terms), n) for n in notes if n not in pinned),
            key=lambda s: (-s[0], s[1].path),
        )
        relevant = [n for s, n in scored if s > 0]
        return (pinned + relevant)[: self.max_memories]

    def skills(self, query: str) -> list[Note]:
        """Skills whose triggers or description match the message."""
        terms = query_terms(query)
        if not terms:
            return []
        notes = [n for n in self.store.notes("skills") if _enabled(n)]
        scored = sorted(
            ((_skill_score(n, terms), n) for n in notes), key=lambda s: (-s[0], s[1].path)
        )
        return [n for s, n in scored if s >= 2][: self.max_skills]

    def sections(self, query: str, *, max_chars: int = 6000) -> list[ContextSection]:
        """Memory then skills, trimmed so the total text stays under ``max_chars``."""
        if not self.store.root.is_dir():
            return []
        picked: list[tuple[SectionKind, Note]] = [("memory", n) for n in self.memories(query)]
        picked += [("skill", n) for n in self.skills(query)]
        result: list[ContextSection] = []
        budget = max_chars
        for kind, note in picked:
            text = note.body.strip()
            if not text or budget <= 0:
                continue
            if len(text) > budget:
                text = text[: max(0, budget - 1)].rstrip() + "…"
            budget -= len(text)
            result.append(ContextSection(kind=kind, title=note.title, path=note.path, text=text))
        return result

    @staticmethod
    def render(sections: list[ContextSection]) -> str:
        """Plain-text block for the prompt; empty string when nothing was selected."""
        parts = []
        for kind in ("memory", "skill"):
            items = [s for s in sections if s.kind == kind]
            if items:
                heading = "## Ký ức (memory)" if kind == "memory" else "## Kỹ năng (skills)"
                parts.append(heading)
                parts += [f"### {s.title}\n{s.text}" for s in items]
        return "\n\n".join(parts)
