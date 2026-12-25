# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Name the device behind a session from its User-Agent (Cài đặt > Thiết bị, M9 PR9 S4).

Only a rough label for the owner ("Chrome trên Windows"), never used for any security
decision: a User-Agent is whatever the browser, or an attacker, chooses to send.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Kind = Literal["phone", "tablet", "desktop", "unknown"]

#: Checked in order: Edge, Opera and Samsung Internet also say "Chrome", Chrome says "Safari".
_BROWSERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Eve Brain", re.compile(r"^EveBrain-Windows/")),  # the window of Eve for Windows
    ("Edge", re.compile(r"\bEdg(?:e|A|iOS)?/")),
    ("Opera", re.compile(r"\b(?:OPR|Opera)/")),
    ("Samsung Internet", re.compile(r"\bSamsungBrowser/")),
    ("Firefox", re.compile(r"\b(?:Firefox|FxiOS)/")),
    ("Chrome", re.compile(r"\b(?:Chrome|CriOS)/")),
    ("Safari", re.compile(r"\bVersion/[\d.]+.*\bSafari/")),
)
_SYSTEMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Android", re.compile(r"\bAndroid\b")),
    ("iPadOS", re.compile(r"\biPad\b")),
    ("iOS", re.compile(r"\b(?:iPhone|iPod)\b")),
    ("ChromeOS", re.compile(r"\bCrOS\b")),
    ("Windows", re.compile(r"\bWindows\b")),
    ("macOS", re.compile(r"\bMac OS X\b|\bMacintosh\b")),
    ("Linux", re.compile(r"\bLinux\b")),
)


@dataclass(frozen=True)
class Device:
    """What the device list shows. Every field may be unknown."""

    browser: str | None
    os: str | None
    kind: Kind


def describe(user_agent: str | None) -> Device:
    """Browser, system and kind of device, or ``None`` / ``"unknown"`` where it cannot tell."""
    text = (user_agent or "")[:256]
    if not text:
        return Device(None, None, "unknown")
    browser = next((name for name, pattern in _BROWSERS if pattern.search(text)), None)
    system = next((name for name, pattern in _SYSTEMS if pattern.search(text)), None)
    kind: Kind
    if system == "iPadOS" or (system == "Android" and "Mobile" not in text):
        kind = "tablet"
    elif system in {"iOS", "Android"} or "Mobile" in text:
        kind = "phone"
    elif system is not None:
        kind = "desktop"
    else:
        kind = "unknown"
    return Device(browser, system, kind)
