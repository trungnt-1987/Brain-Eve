# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The owner's emoji as praise or criticism in an assistant's lessons (v0.4.0, B6)."""

from __future__ import annotations

import asyncio

from eve.agents.reaction_lessons import excerpt, lesson_text, tone
from eve.state import AppState
from tests.test_chat import owner_id
from tests.test_resonance import _messages, brain
from tests.test_teams import Play
from tests.test_teams_4d import team_with
from tests.test_teams_owner_emoji import agent_message
from tests.test_agents import Script, make_agent

__all__ = ["brain", "owner_id"]


def reaction_lessons(state: AppState, slug: str) -> list[tuple[str, str, str]]:
    return [
        (v.scope, v.source, v.text)
        for v in state.lessons.listing(slug)
        if v.source == "reaction"
    ]


def test_tones_and_excerpts() -> None:
    assert [tone(v) for v in ("like", "❤️", "wow", "sad", "😡", "haha", "😂", None, "x")] == [
        "praise",
        "praise",
        "praise",
        "criticism",
        "criticism",
        None,
        None,
        None,
        None,
    ]
    assert excerpt("# Tiêu đề\n\n- ý «một» \"hai\"") == "Tiêu đề ý một hai"
    long = excerpt("từ " * 100)
    assert len(long) <= 72 and long.endswith("…")
    assert "keep" not in lesson_text("praise", "x")
    assert "Chủ khen" in lesson_text("praise", "x")
    assert "chưa hài lòng" in lesson_text("criticism", "x")


def test_a_team_emoji_teaches_the_author_and_takes_it_back(brain: AppState) -> None:
    tid, (a, b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    mid = agent_message(brain, tid, a)
    judge = brain.teams.judge
    judge.owner_react(tid, mid, "love")
    [(scope, source, text)] = reaction_lessons(brain, a)
    assert (scope, source) == (f"team:{tid}", "reaction")
    assert "Chủ khen" in text and "Kết quả đây." in text
    assert reaction_lessons(brain, b) == []  # only the author learns
    # The same emoji again, or laughter, changes nothing more; criticism replaces the praise.
    judge.owner_react(tid, mid, "love")
    assert len(reaction_lessons(brain, a)) == 1
    judge.owner_react(tid, mid, "angry")
    [(_, _, text)] = reaction_lessons(brain, a)
    assert "chưa hài lòng" in text
    judge.owner_react(tid, mid, "haha")
    assert reaction_lessons(brain, a) == []
    # Taking it away gives the lesson back its place: the words can be learned again.
    judge.owner_react(tid, mid, "like")
    assert len(reaction_lessons(brain, a)) == 1
    judge.owner_react(tid, mid, None)
    assert reaction_lessons(brain, a) == []


def test_a_lesson_the_owner_revoked_is_not_written_again(brain: AppState) -> None:
    tid, (a, _b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    mid = agent_message(brain, tid, a)
    judge = brain.teams.judge
    judge.owner_react(tid, mid, "like")
    [lesson] = [v for v in brain.lessons.listing(a) if v.source == "reaction"]
    brain.lessons.revoke(a, lesson.id)
    judge.owner_react(tid, mid, None)
    judge.owner_react(tid, mid, "like")
    assert reaction_lessons(brain, a) == []


def test_two_messages_with_the_same_words_share_one_lesson(brain: AppState) -> None:
    tid, (a, _b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    first, second = agent_message(brain, tid, a), agent_message(brain, tid, a)
    judge = brain.teams.judge
    judge.owner_react(tid, first, "like")
    judge.owner_react(tid, second, "like")
    assert len(reaction_lessons(brain, a)) == 1
    judge.owner_react(tid, first, None)
    assert len(reaction_lessons(brain, a)) == 1  # the other message still stands behind it
    judge.owner_react(tid, second, None)
    assert reaction_lessons(brain, a) == []


def test_an_untrusted_answer_teaches_nothing(brain: AppState) -> None:
    tid, (a, _b) = team_with(brain, Play(["Ok."] * 3), "Bán hàng", "Kho hàng")
    mid = agent_message(brain, tid, a)
    from eve.teams.models import TeamMessage

    with brain.db.session() as session:
        row = session.get(TeamMessage, mid)
        assert row is not None
        row.meta = {"untrusted": True}
    brain.teams.judge.owner_react(tid, mid, "like")
    assert reaction_lessons(brain, a) == []


def test_an_emoji_in_the_assistants_own_chat_teaches_its_private_scope(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Có tin mới."]))
    slug = make_agent(brain, "Tin tức", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    asyncio.run(brain.auto.wake(slug, "rhythm", []))
    [msg] = _messages(brain, slug)
    brain.auto.react(1, msg.id, "😮", None)
    [(scope, source, text)] = reaction_lessons(brain, slug)
    assert (scope, source) == (f"dm:{slug}", "reaction")
    assert "Có tin mới." in text
    brain.auto.react(1, msg.id, "😢", None)
    [(_, _, text)] = reaction_lessons(brain, slug)
    assert "chưa hài lòng" in text
    brain.auto.react(1, msg.id, None, None)
    assert reaction_lessons(brain, slug) == []
