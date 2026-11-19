# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Token estimates for when a provider reports none, and for compaction decisions.

The estimate is deliberately pessimistic (about 3 characters per token). Vietnamese text with
diacritics uses more tokens per character than English, so over-counting is the safe side:
compaction then starts a little early instead of a request failing for being too long.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Protocol

CHARS_PER_TOKEN = 3.0
PER_MESSAGE_OVERHEAD = 4


class _HasContent(Protocol):
    @property
    def content(self) -> str: ...


def estimate_tokens(text: str) -> int:
    """Rough token count of ``text``."""
    if not text:
        return 0
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def estimate_messages_tokens(messages: Iterable[_HasContent], system: str | None = None) -> int:
    """Rough token count of a whole prompt."""
    total = estimate_tokens(system or "")
    for message in messages:
        total += estimate_tokens(message.content) + PER_MESSAGE_OVERHEAD
    return total
