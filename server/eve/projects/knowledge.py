# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Split document text into chunks and find the ones relevant to a question (round 5, W3).

Selection is lexical (SQLite FTS5 with BM25, diacritics folded), the same approach the chat
search uses. Embeddings can replace :func:`rank_texts` and the FTS query later without
changing the callers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from eve.brain.notes import tokens

CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
SUMMARY_CHARS = 280
_SPACES = re.compile(r"[ \t\f\v]+")
_BLANKS = re.compile(r"\n{3,}")
_WORD = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class Piece:
    """A chunk with its position in the document (``ord`` starts at 0)."""

    ord: int
    text: str


def normalize(text: str) -> str:
    """Collapse runs of spaces and blank lines; keep paragraph breaks."""
    lines = [_SPACES.sub(" ", line).strip() for line in text.replace("\r", "").split("\n")]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def chunk(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[Piece]:
    """Cut ``text`` into pieces of at most ``size`` characters, preferring paragraph and
    sentence boundaries, with ``overlap`` characters repeated between neighbours."""
    text = normalize(text)
    pieces: list[Piece] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            window = text[start:end]
            cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(". "))
            if cut > size // 2:
                end = start + cut + 1
        piece = text[start:end].strip()
        if piece:
            pieces.append(Piece(len(pieces), piece))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def summarize(name: str, text: str) -> str:
    """A short description for the document list: the first meaningful sentences."""
    flat = " ".join(normalize(text).split())
    if not flat:
        return name
    if len(flat) <= SUMMARY_CHARS:
        return flat
    cut = flat.rfind(" ", 0, SUMMARY_CHARS)
    return flat[: cut if cut > SUMMARY_CHARS // 2 else SUMMARY_CHARS].rstrip(" ,;:") + "…"


def fts_any(query: str, max_terms: int = 16) -> str | None:
    """FTS5 query matching ANY of the question's words (quoted, prefix-matched).

    Quoting every token means operators typed by the owner are plain words. OR (not AND)
    because a question rarely shares all its words with the passage that answers it.
    """
    words = [w for w in _WORD.findall(query) if len(w) > 1][:max_terms]
    if not words:
        return None
    return " OR ".join(f'"{w}"*' for w in dict.fromkeys(words))


def rank_texts(query: str, texts: list[str]) -> list[tuple[float, int]]:
    """Score in-memory texts (linked notes) by shared folded words. Returns (score, index)."""
    terms = set(tokens(query))
    if not terms:
        return []
    scored = []
    for i, text in enumerate(texts):
        words = tokens(text)
        if not words:
            continue
        hits = sum(1 for w in words if w in terms)
        distinct = len(terms.intersection(words))
        if distinct:
            scored.append((distinct * 2 + hits / max(20, len(words)) * 10, i))
    return sorted(scored, key=lambda s: (-s[0], s[1]))
