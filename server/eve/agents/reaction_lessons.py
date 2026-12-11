# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The owner's emoji as praise or criticism in an assistant's lessons (v0.4.0, B6).

An emoji the owner puts on an assistant's answer, in its own chat or in a Team, adds one short
lesson to that assistant ("Đã học" tab), scoped to where the emoji was given:

* 👍 ❤️ 😮 are praise: "keep doing it like this";
* 😢 😡 are criticism: "change how you do this kind of work, ask when unsure";
* 😂 is laughter and says nothing about quality, so it teaches no lesson.

Like ma_nguon-mau, an emoji is a feeling, not a grade or an order: the lesson says so, the
owner's own rules stay above it, and nothing here grants a permission or changes a task. No Model
is called. The lesson quotes only the first words of the assistant's own answer, and never when
that answer came from a chat that read third-party content (SR-01). Taking the emoji away, or
changing it, takes the lesson back; one the owner revoked on the tab is not written again.
"""

from __future__ import annotations

import re

from eve.agents.lessons import LessonStore, clean_text

PRAISE = frozenset({"like", "love", "wow", "👍", "❤️", "😮"})
CRITICISM = frozenset({"sad", "angry", "😢", "😡"})
SOURCE = "reaction"
EXCERPT = 70
_QUOTES = re.compile(r"[«»\"“”`]")


def tone(value: str | None) -> str | None:
    """``praise``, ``criticism`` or None (no emoji, or one that says nothing about quality)."""
    if value in PRAISE:
        return "praise"
    if value in CRITICISM:
        return "criticism"
    return None


def excerpt(text: str) -> str:
    """The first words of an answer, one line, no quotes or list marks."""
    flat = re.sub(r"[\r\n#>*_\-]+", " ", text or "")
    flat = _QUOTES.sub("", clean_text(flat))
    if len(flat) <= EXCERPT:
        return flat
    cut = flat[:EXCERPT].rsplit(" ", 1)[0] or flat[:EXCERPT]
    return cut + "…"


def lesson_text(kind: str, quote: str) -> str:
    if kind == "praise":
        return f"Chủ khen câu trả lời «{quote}»: giữ cách làm đó với việc cùng kiểu."
    return (
        f"Chủ chưa hài lòng với câu trả lời «{quote}»: với việc cùng kiểu, đổi cách làm hoặc "
        "hỏi lại chủ khi chưa rõ."
    )


class ReactionLessons:
    def __init__(self, lessons: LessonStore) -> None:
        self._lessons = lessons

    def apply(
        self,
        agent: str,
        scope: str,
        ref: str,
        value: str | None,
        text: str,
        *,
        untrusted: bool = False,
    ) -> None:
        """Replace what the emoji on message ``ref`` taught. Never raises: an emoji must work
        even when the lesson cannot be written."""
        try:
            self._lessons.drop_by_ref(agent, f"rx:{ref}")
            kind = tone(value)
            quote = excerpt(text)
            if kind is None or untrusted or not quote:
                return
            self._lessons.add(
                agent,
                scope,
                lesson_text(kind, quote),
                source=SOURCE,
                kind="method",
                refs=[f"rx:{ref}"],
                by="reaction",
            )
        except Exception:  # noqa: BLE001 - see the docstring
            return
