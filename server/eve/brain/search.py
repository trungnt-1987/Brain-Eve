# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Simple ranked full-text search over the vault.

The vault is small (personal notes), so notes are scanned in memory on each query; no
index or database table is needed. Matching ignores case and Vietnamese diacritics.
"""

from __future__ import annotations

from dataclasses import dataclass

from eve.brain.notes import Note, fold, tokens

_STOP = frozenset(
    {
        *("a", "an", "and", "are", "for", "in", "is", "of", "on", "or", "the", "to"),
        *("va", "la", "cua", "cho", "voi", "nhung", "cac", "mot", "thi", "co"),
    }
)


#: A term this long also matches the start of a word (a search typed half way).
PREFIX_MIN = 3


@dataclass(frozen=True)
class SearchHit:
    """One matching note."""

    path: str
    title: str
    score: float
    snippet: str


def query_terms(query: str) -> list[str]:
    """Folded, de-duplicated terms, dropping stop words and single letters."""
    return list(dict.fromkeys(t for t in tokens(query) if len(t) > 1 and t not in _STOP))


def score_note(note: Note, terms: list[str], *, prefix: bool = False) -> float:
    """Title hits weigh 5, tags 3, path 2, each body occurrence 1 (capped).

    With ``prefix`` (the search box and the search tool, not the pick of memories for a
    prompt), a term of :data:`PREFIX_MIN` letters or more that is no whole word of the note
    counts at half weight where a word starts with it: a search typed half way ("Nguy" for
    "Nguyễn") still finds the note, below the notes that hold the whole word (QA3-014)."""
    if not terms:
        return 0.0
    title = set(tokens(note.title))
    tags = {fold(t) for t in note.tags}
    path = set(tokens(note.path))
    body = tokens(note.body)
    score = 0.0
    matched = 0
    for term in terms:
        hit = 0.0
        hit += 5 if term in title else 0
        hit += 3 if term in tags else 0
        hit += 2 if term in path else 0
        hit += min(body.count(term), 10)
        if not hit and prefix and len(term) >= PREFIX_MIN:
            hit += 2.5 if any(w.startswith(term) for w in title) else 0
            hit += 1.5 if any(w.startswith(term) for w in tags) else 0
            hit += 1 if any(w.startswith(term) for w in path) else 0
            hit += min(sum(1 for w in body if w.startswith(term)), 10) / 2
        if hit:
            matched += 1
        score += hit
    # Prefer notes that match every term.
    return score * (matched / len(terms)) ** 2


def snippet(body: str, terms: list[str], width: int = 160) -> str:
    """Text around the first matching term, on one line."""
    flat = " ".join(body.split())
    folded = fold(flat)
    positions = [folded.find(t) for t in terms if folded.find(t) >= 0]
    start = max(0, min(positions) - width // 3) if positions else 0
    piece = flat[start : start + width]
    return ("…" if start else "") + piece + ("…" if start + width < len(flat) else "")


def search(notes: list[Note], query: str, limit: int = 20) -> list[SearchHit]:
    """Best matches first."""
    terms = query_terms(query)
    scored = [(score_note(n, terms, prefix=True), n) for n in notes]
    ranked = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1].path))
    return [
        SearchHit(path=n.path, title=n.title, score=round(s, 2), snippet=snippet(n.body, terms))
        for s, n in ranked[:limit]
    ]
