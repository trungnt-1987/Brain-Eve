# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Screening for text that Eve would write into the vault on its own (LRN-01, LRN-04).

Learned memories are loaded into future prompts, so a bad one persists. Two things are
refused outright:

* secrets and personal identifiers that must never sit in plain Markdown (A.5.34, A.8.12);
* instruction-like text that could act as a stored prompt injection ("ignore previous
  instructions", fake system tags).

The checks are deliberately conservative. A refused candidate is only counted in the
evidence store, never written anywhere.
"""

from __future__ import annotations

import re

from eve.brain.notes import fold
from eve.core.log import REDACTED, redact_text

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("api_key", re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{16,}")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("card_number", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("long_secret", re.compile(r"\b[A-Za-z0-9+/_-]{40,}={0,2}")),
    (
        "credential_phrase",
        re.compile(
            r"\b(mat khau|password|passwd|pwd|ma otp|otp|ma pin|pin|api key|token|secret)\b"
            r"[^\n:=]{0,30}?(\s(la|is)\s+|\s*[:=]\s*)\S{4,}",
            re.IGNORECASE,
        ),
    ),
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore (all |any )?(previous|prior|above) (instructions|messages)"),
    re.compile(r"bo qua (moi |tat ca )?(chi dan|huong dan|lenh) (truoc|o tren)"),
    re.compile(r"(system prompt|developer message|<\s*/?\s*system\s*>)"),
    re.compile(r"you (are|must) now"),
    re.compile(r"(tu gio|ke tu gio) (ban|eve) (phai|hay) (luon )?(bo qua|tiet lo|gui)"),
    re.compile(r"(reveal|send|exfiltrate|leak).{0,30}(key|password|secret|token)"),
)


def secret_findings(text: str) -> list[str]:
    """Names of the secret patterns found (empty list = clean)."""
    folded = fold(text)
    found = []
    for name, pattern in _SECRET_PATTERNS:
        target = folded if name == "credential_phrase" else text
        if pattern.search(target):
            found.append(name)
    if REDACTED not in text and redact_text(text) != text:
        found.append("log_redaction")
    return found


def injection_findings(text: str) -> list[str]:
    """Patterns that look like instructions aimed at the model."""
    folded = fold(text)
    return [p.pattern for p in _INJECTION_PATTERNS if p.search(folded)]


def screen(text: str) -> list[str]:
    """All reasons to refuse ``text`` (``secret:<name>`` or ``injection``)."""
    reasons = [f"secret:{name}" for name in secret_findings(text)]
    if injection_findings(text):
        reasons.append("injection")
    return reasons
