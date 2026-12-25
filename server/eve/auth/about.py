# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The user profile ("Hồ sơ người dùng", v0.0.3 Đợt 5, H16).

As in ma_nguon-mau: a short text the person writes about how they want to be addressed, the
language, layout and level of detail they like. Every Brain reads it before its own memory,
and the Brain's memory wins where the two differ. One file for the whole server,
``<data_dir>/user_profile.md``, as in ma_nguon-mau (one installation is one person; 5F
keep/remove table, F1), set in Cài đặt > Tài khoản or by asking in a chat
(``eve_memory op=profile``). Backups carry it as ``core/user_profile.md``.
"""

from __future__ import annotations

import os
import re
import tempfile
import unicodedata
from pathlib import Path

from eve.core import hostos

ABOUT_MAX = 4000
#: File name inside the data folder (and ``core/`` of a backup).
PROFILE_FILE = "user_profile.md"
#: Bytes read at most: a hand-edited file never floods the prompt.
_READ_MAX = 64_000


def read_profile(data_dir: Path) -> str:
    """The profile text, or empty (missing, unreadable, a link)."""
    path = data_dir / PROFILE_FILE
    try:
        if path.is_symlink() or not path.is_file():
            return ""
        with path.open("rb") as handle:
            raw = handle.read(_READ_MAX)
    except OSError:
        return ""
    return clean_about(raw.decode("utf-8", errors="replace"))


def write_profile(data_dir: Path, text: str) -> None:
    """Replace the file atomically (owner-only); an empty text removes it."""
    path = data_dir / PROFILE_FILE
    if not text:
        path.unlink(missing_ok=True)
        return
    data_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=data_dir, prefix=".profile-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
        os.chmod(tmp, 0o600)
        hostos.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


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


#: The profile already says how to address the person ("xưng hô", "gọi tôi là", "call me").
_ADDRESSED = re.compile(
    r"xưng|gọi (tôi|mình|em|anh|chị)|call me|address me|refer to me", re.IGNORECASE
)

ADDRESS_ASK = (
    "\n\n## Cách xưng hô\n"
    "Người dùng chưa cho biết muốn được xưng hô thế nào. Trả lời câu hỏi của họ trước; nếu "
    "trong cuộc trò chuyện này bạn chưa hỏi, thêm một câu hỏi ngắn: họ muốn được gọi là gì và "
    'muốn Eve tự xưng thế nào (ví dụ gọi "anh", xưng "em"). Khi họ trả lời, dùng đúng cách '
    "đó suốt cuộc trò chuyện; có công cụ eve_memory thì lưu bằng op=profile, không có thì nhắc "
    'họ lưu ở Cài đặt, Tài khoản, Hồ sơ người dùng. Chưa biết thì xưng "mình" và gọi "bạn", '
    "không đoán giới tính hay tuổi. Chỉ hỏi một lần, và viết cùng ngôn ngữ người dùng đang dùng."
)


def address_block(profile: str) -> str:
    """Ask once how to be addressed while the profile does not say (v0.1.13). Eve is for many
    people, each with their own install: no form of address is built in."""
    return "" if _ADDRESSED.search(profile or "") else ADDRESS_ASK
