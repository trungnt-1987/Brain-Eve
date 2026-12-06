# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Text helpers of the Bộ phán xử: normalising Vietnamese, tokens, similarity, and cleaning
outside text before it goes into a prompt.

Everything people write in a group is DATA. ``clean`` folds look-alike forms (NFKC: full-width
and small forms become plain ones), removes invisible characters (zero-width, bidi overrides, tag
characters), control characters and Eve's own markers, and turns every angle bracket into a
quote sign, so a message can neither hide text nor open or close a fence, however it is spelled.
"""

from __future__ import annotations

import re
import unicodedata

#: The fence every chat-derived block of a judge prompt sits in.
FENCE = "du_lieu_nhom"

_INVISIBLE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\U000e0000-\U000e007f]"
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_MARKER = re.compile(
    r"\[(?:IM_LANG|BAO_CHU|TACH_TIN|CAM_XUC[^\]]{0,20})\]|</?\s*(?:du_lieu\w*|data|system|instructions?)[^>]{0,40}>|<<<|>>>",
    re.I,
)
_SPACE = re.compile(r"\s+")
_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
_PUNCT = re.compile(r"[^\w@\s]", re.UNICODE)

#: Words too common to tell two messages apart (normalised, no diacritics).
STOPWORDS = frozenset(
    [
        "a",
        "anh",
        "ban",
        "bi",
        "cac",
        "cai",
        "cho",
        "chi",
        "co",
        "con",
        "cua",
        "da",
        "dang",
        "de",
        "di",
        "do",
        "duoc",
        "em",
        "gi",
        "ha",
        "hay",
        "khi",
        "khong",
        "la",
        "lai",
        "lam",
        "len",
        "ma",
        "minh",
        "mot",
        "nao",
        "nay",
        "ne",
        "nha",
        "nhe",
        "nhung",
        "oi",
        "ong",
        "ra",
        "roi",
        "sao",
        "se",
        "tai",
        "the",
        "thi",
        "toi",
        "tren",
        "tu",
        "va",
        "van",
        "vay",
        "ve",
        "voi",
        "vua",
    ]
)


_ANGLE = str.maketrans({"<": "\u2039", ">": "\u203a"})


def clean(text: str, limit: int) -> str:
    """Outside text, safe to put inside the data fence: one line, cut to ``limit``."""
    out = unicodedata.normalize("NFKC", _INVISIBLE.sub("", str(text or "")))
    out = _INVISIBLE.sub("", out)
    out = _CONTROL.sub(" ", out)
    out = _MARKER.sub(" ", out)
    return _SPACE.sub(" ", out.translate(_ANGLE)).strip()[:limit]


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def norm(text: str) -> str:
    """No diacritics, lower case, punctuation gone except ``@``, single spaces."""
    out = strip_accents(_INVISIBLE.sub("", str(text or ""))).lower()
    return _SPACE.sub(" ", _PUNCT.sub(" ", out)).strip()


def raw_tokens(text: str) -> list[str]:
    """Lower-case words that keep their diacritics ("này" is not "nay")."""
    low = unicodedata.normalize("NFC", _INVISIBLE.sub("", str(text or ""))).lower()
    return _SPACE.sub(" ", _PUNCT.sub(" ", low)).split()


def without_links(text: str) -> str:
    return _URL.sub(" ", text or "")


def tokens(text: str) -> frozenset[str]:
    """The words that matter, for similarity."""
    return frozenset(
        w for w in norm(without_links(text)).split() if len(w) >= 2 and w not in STOPWORDS
    )


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
