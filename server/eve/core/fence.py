# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Text placed inside a fenced block of the system prompt.

Project documents (EVE-095) and a note attached to a chat question (M9 PR5, N7) are data, not
instructions. They go between tags such as ``<tai_lieu>`` or ``<ghi_chu>``; this module keeps
that text from opening or closing those tags.
"""

from __future__ import annotations

import re
import unicodedata

_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
#: Brackets that NFKC leaves alone but a model may still read as "<" or ">".
_LOOK_ALIKES = str.maketrans(
    {
        **dict.fromkeys("\u02c2\u2039\u27e8\u276e\u2770\u29fc\u3008\u300a", "\u2039"),
        **dict.fromkeys("\u02c3\u203a\u27e9\u276f\u2771\u29fd\u3009\u300b", "\u203a"),
    }
)


def fence_data(text: str) -> str:
    """Keep text from opening or closing the fences it is placed in.

    Look-alike forms (fullwidth brackets, zero-width characters) are folded first, then every
    angle bracket becomes a harmless single guillemet, so no text inside a fence can look
    like a fence tag.
    """
    folded = unicodedata.normalize("NFKC", _INVISIBLE.sub("", text))
    return folded.replace("<", "\u2039").replace(">", "\u203a").translate(_LOOK_ALIKES)
