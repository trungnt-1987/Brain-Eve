# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/plan`` and ``/goal`` in the chat box (v0.1.0, B4), as in ma_nguon-mau.

``/plan <task>`` is one read-only turn: Eve reads what it needs and answers with a short plan
(goal, steps, what needs the owner's approval, risks), then asks whether to go ahead. The
write tools are not offered to the Model at all for that turn, whatever the card (the gate is
Eve's own tool level, not only a line in the prompt).

``/goal <goal>`` works toward a goal in rounds. Each round is an ordinary chat turn with the
owner's tool level and permissions; the Model ends its answer with one ``EVE_GOAL:`` line saying
whether the goal is reached. The Model only *proposes* that: whether another round starts is
decided here, so a goal that cannot be reached never becomes an endless loop. Another round
starts only when the Model says ``continue`` with something still missing, fewer than
``MAX_ROUNDS`` rounds were run, and the missing part is not the same as the round before.
The page sends the next round (it only runs while the chat is open, like ma_nguon-mau).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

MAX_ROUNDS = 5
GOAL_MAX_CHARS = 800
NOTE_MAX_CHARS = 300
STATES = ("done", "continue", "blocked", "ask")
_GOAL = re.compile(
    r"^[ \t]*EVE_GOAL:[ \t]*([a-z]+)[ \t]*(?:[:\-\u2013\u2014][ \t]*(.*?))?[ \t]*$",
    re.MULTILINE,
)

PLAN_NOTE = (
    "\n\n## Chế độ /plan\n"
    "Lượt này CHỈ đọc và đề xuất: không ghi tệp, không gửi tin, không đăng bài, không tạo hay "
    "sửa dữ liệu, không xếp việc nền hay đặt nhắc hẹn (công cụ ghi đã bị khoá ở lượt này). Đọc "
    "những gì cần đọc rồi đưa ra một kế hoạch ngắn: mục tiêu, các bước, việc nào cần chủ duyệt, "
    "rủi ro. Cuối cùng hỏi chủ có muốn làm theo không."
)

GOAL_NOTE = (
    "\n\n## Chế độ /goal (vòng {round}/{max})\n"
    "Mục tiêu của chủ: «{goal}»\n"
    "Làm phần việc cần làm ở vòng này bằng các công cụ có sẵn (đúng quyền hạn chủ đã cấp), rồi tự "
    "kiểm tra bằng dữ liệu thật xem mục tiêu đã đạt chưa. Kết thúc câu trả lời bằng ĐÚNG MỘT dòng, "
    "không viết gì sau nó:\n"
    "EVE_GOAL: done\n"
    "EVE_GOAL: continue: <còn thiếu gì, một câu>\n"
    "EVE_GOAL: blocked: <thiếu quyền, công cụ, kết nối hay dữ liệu nào, và cách gỡ>\n"
    "EVE_GOAL: ask: <câu hỏi cần chủ quyết>\n"
    "Chỉ chọn done khi đã kiểm tra thấy mục tiêu đạt. Chọn blocked khi không làm tiếp được thay "
    "vì lặp lại. Chọn ask khi cần chủ quyết một điều."
)

STOP_TEXT = {
    "done": "Mục tiêu đã đạt.",
    "blocked": "Eve không làm tiếp được.",
    "ask": "Eve cần anh/chị quyết một điều.",
    "max_rounds": "Đã chạy hết số vòng mà chưa đạt.",
    "no_progress": "Hai vòng liền còn thiếu y hệt nhau.",
    "unclear": "Eve không báo được mục tiêu đã đạt hay chưa.",
}


@dataclass(frozen=True)
class GoalTurn:
    """One round of a goal: the owner's goal and which round this is."""

    text: str
    round: int

    @property
    def meta(self) -> dict[str, Any]:
        return {"round": self.round, "auto": self.round > 1}

    def note(self) -> str:
        return GOAL_NOTE.format(round=self.round, max=MAX_ROUNDS, goal=self.text)


def clean_goal(text: str) -> str:
    """The goal on one line, without the characters that could close the quotes of the note."""
    flat = " ".join(str(text or "").split())
    return flat.replace("«", "“").replace("»", "”")[:GOAL_MAX_CHARS]


def parse_goal(raw: Any) -> GoalTurn | None:
    """The ``goal`` of a chat frame (``{"text", "round"}``), or None when it is not one."""
    if not isinstance(raw, dict):
        return None
    text = clean_goal(str(raw.get("text") or ""))
    try:
        number = int(raw.get("round", 1))
    except (TypeError, ValueError):
        return None
    if not text or not 1 <= number <= MAX_ROUNDS:
        return None
    return GoalTurn(text, number)


def split_goal(answer: str) -> tuple[str, tuple[str, str] | None]:
    """The answer without its ``EVE_GOAL`` lines, and the last one as ``(state, note)``."""
    found = list(_GOAL.finditer(answer))
    if not found:
        return answer, None
    clean = _GOAL.sub("", answer)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    last = found[-1]
    state = last.group(1).lower()
    note = " ".join((last.group(2) or "").split())[:NOTE_MAX_CHARS]
    return clean, (state, note) if state in STATES else None


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.lower())
    return re.sub(
        r"\W+", " ", "".join(c for c in folded if unicodedata.category(c) != "Mn")
    ).strip()


def decide(turn: GoalTurn, said: tuple[str, str] | None, before: str | None) -> dict[str, Any]:
    """What the page does next. ``before`` is what the round before said was missing.

    ``next`` is true only for ``continue`` with a missing part, under the round limit, when the
    missing part is not the same as the round before.
    """
    if said is None:
        state, note, reason = "unclear", "", "unclear"
    else:
        state, note = said
        reason = state
        if state == "continue" and not note:
            state, reason = "unclear", "unclear"
    out: dict[str, Any] = {"round": turn.round, "state": state, "note": note, "next": False}
    if state == "continue":
        if turn.round >= MAX_ROUNDS:
            reason = "max_rounds"
        elif before and _norm(before) == _norm(note):
            reason = "no_progress"
        else:
            out["next"] = True
            return out
    out["reason"] = reason
    return out
