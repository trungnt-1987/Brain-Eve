# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The user profile ("Hồ sơ người dùng", v0.0.3 Đợt 5, H16).

As in ma_nguon-mau: a short text the person writes about how they want to be addressed, the
language, layout and level of detail they like. Every Brain reads it before its own memory,
and the Brain's memory wins where the two differ. Eve keeps one per account (many people use one
server), set in Cài đặt > Tài khoản or by asking in a chat (``eve_memory op=profile``).
"""

from __future__ import annotations

import unicodedata

ABOUT_MAX = 4000


def clean_about(value: str | None) -> str:
    """Plain text: no control characters but line breaks, at most :data:`ABOUT_MAX` long."""
    text = unicodedata.normalize("NFC", str(value or "")).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(
        ch for ch in text if ch in "\n\t" or unicodedata.category(ch) not in ("Cc", "Cf", "Cs")
    )
    lines = [line.rstrip() for line in text.strip().split("\n")]
    return "\n".join(lines)[:ABOUT_MAX].strip()


def about_block(text: str) -> str:
    """The prompt block, placed before the Brain's memory; empty when there is no profile."""
    body = text.strip()[:ABOUT_MAX]
    if not body:
        return ""
    return (
        "\n\n## Hồ sơ người dùng (do người dùng viết, dùng cho mọi Brain)\n"
        "Cách người dùng muốn được xưng hô, ngôn ngữ, cách trình bày và mức chi tiết. Ghi nhớ "
        "riêng của Brain ở dưới được ưu tiên khi hai bên khác nhau.\n" + body
    )
