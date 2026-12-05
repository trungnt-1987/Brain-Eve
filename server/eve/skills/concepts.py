# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Vietnamese words for what a skill makes, and the English words skill authors use for it.

Many skills are written in English (shared skill packs: docx, pptx, xlsx, pdf...) while the
owner asks in Vietnamese. As ma_nguon-mau's router does, a request that names one of these
phrases also looks for its English words, at a lower weight, as another way of saying the same
thing: "làm slide thuyết trình" finds a skill described as "presentation deck (pptx)". Eve's own
table, generic only: no names of people, companies or products of one owner.

Keys are folded (no diacritics, lower case), one or more words; values are English words.
"""

from __future__ import annotations

from eve.brain.notes import tokens

EXPANSION_WEIGHT = 0.8

_ROWS: tuple[tuple[str, str], ...] = (
    # files and documents
    ("thuyet trinh|trinh chieu|bai trinh bay|slide", "presentation slides deck pptx powerpoint"),
    ("bang tinh|file excel|trang tinh", "spreadsheet excel xlsx sheet"),
    ("cong thuc excel|ham excel", "formula spreadsheet"),
    ("van ban|file word|tai lieu word", "document docx word"),
    ("hop dong", "contract agreement"),
    ("file pdf|tai lieu pdf", "pdf document"),
    ("trich xuat|boc tach|lay du lieu", "extract parse"),
    ("gop file|ghep file", "merge combine"),
    ("tach file|chia file", "split"),
    ("dien mau|dien form|to khai", "form fill"),
    # writing
    ("soan thao|viet bai|viet lai", "write draft rewrite"),
    ("tom tat|tom luoc", "summary summarize"),
    ("dich|phien dich|dich thuat", "translate translation"),
    ("thu dien tu|email|thu tu", "email mail letter"),
    ("bao cao", "report"),
    ("bien ban hop|cuoc hop", "meeting minutes notes"),
    ("ke hoach", "plan planning"),
    ("quy trinh", "process procedure workflow"),
    ("kiem tra loi|soat loi|chinh ta", "proofread review grammar"),
    # data and pictures
    ("bieu do|do thi", "chart graph plot visualization"),
    ("phan tich", "analysis analyze"),
    ("thong ke", "statistics stats"),
    ("hinh anh|anh chup|buc anh", "image picture photo"),
    ("ve hinh|thiet ke", "design draw diagram"),
    ("so do|luu do", "diagram flowchart"),
    # code and systems
    ("lap trinh|viet code|ma nguon", "code programming source"),
    ("sua loi|go loi", "debug fix bug"),
    ("kiem thu", "test testing"),
    ("trang web|website", "web website page"),
    ("bao mat", "security secure"),
    ("sao luu", "backup"),
    ("may chu", "server"),
)


def _build() -> dict[tuple[str, ...], tuple[str, ...]]:
    table: dict[tuple[str, ...], tuple[str, ...]] = {}
    for keys, words in _ROWS:
        english = tuple(dict.fromkeys(words.split()))
        for key in keys.split("|"):
            folded = tuple(tokens(key))
            if folded:
                table[folded] = tuple(dict.fromkeys(table.get(folded, ()) + english))
    return table


CONCEPTS = _build()
_LONGEST = max(len(k) for k in CONCEPTS)


def concept_groups(text: str) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    """``[(words of the phrase, English words)]`` for the phrases a text names, longest first,
    left to right; a word belongs to one phrase at most."""
    words = tokens(text)
    out: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    i = 0
    while i < len(words):
        for n in range(min(_LONGEST, len(words) - i), 0, -1):
            span = tuple(words[i : i + n])
            hit = CONCEPTS.get(span)
            if hit:
                out.append((span, hit))
                i += n
                break
        else:
            i += 1
    return out
