# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Learning from mistakes (v0.0.3 Đợt 5, 5G H8, like ma_nguon-mau's auto learning)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from eve.chat.models import Conversation
from eve.learning.auto_learning import (
    AutoLearner,
    build_cases,
    check_candidate,
)
from eve.learning.models import AutoEpisode, AutoMistake, AutoRun
from eve.state import AppState

RULE = "Luôn ghi giá kèm VND."


@pytest.fixture
def auto(state: AppState) -> AutoLearner:
    state.init_vault()
    state.skills.save(
        "bao-gia",
        name="Báo giá",
        description="Viết báo giá ngắn cho khách khi chủ hỏi giá sản phẩm.",
        body="Viết báo giá ngắn gọn, lịch sự.",
        actor="t",
    )
    learner = state.learning.auto
    assert learner is not None
    return learner


def _chat(state: AppState, conv: str, provider: str | None = None) -> str:
    with state.db.session() as session:
        session.add(Conversation(id=conv, user_id=1, provider=provider))
    return conv


def _turn_on(state: AppState, *, mode: str = "auto") -> None:
    state.learning.update_prefs(
        {"auto_fix": True, "kinds": {"skill": True, "agent": True}, "mode": mode}, actor="t"
    )


def _cases_answer() -> str:
    cases = [
        {
            "family": f"m{i}",
            "type": "mistake",
            "prompt": f"Báo giá áo số {i} giá 100",
            "criteria": ["có VND"],
        }
        for i in range(3)
    ]
    cases += [
        {
            "family": f"v{i}",
            "type": "variant",
            "prompt": f"Báo giá quần số {i} giá 200",
            "criteria": ["có VND"],
        }
        for i in range(10)
    ]
    cases += [
        {
            "family": f"k{i}",
            "type": "keep",
            "prompt": f"Báo giá mũ số {i} giá 50",
            "criteria": ["có VND"],
        }
        for i in range(6)
    ]
    return json.dumps({"testable": True, "cases": cases}, ensure_ascii=False)


def test_off_by_default_records_nothing(state: AppState, auto: AutoLearner) -> None:
    assert state.learning.prefs().auto_fix is False
    auto.note_skill_use("c" * 32, "bao-gia")
    assert (
        auto.observe_turn(
            conversation_id="c" * 32, persona=None, request="giá?", answer="100", message_id=1
        )
        == []
    )
    assert asyncio.run(auto.tick()) == {}


def test_episodes_get_follow_ups_and_mistakes_lead_to_a_proposal(
    state: AppState, auto: AutoLearner, monkeypatch: pytest.MonkeyPatch
) -> None:
    _turn_on(state)
    conv = _chat(state, "a" * 32)
    for i in range(3):
        auto.note_skill_use(conv, "bao-gia")
        made = auto.observe_turn(
            conversation_id=conv, persona=None, request=f"Báo giá áo {i}", answer="100",
            message_id=i + 1,
        )  # fmt: skip
        assert len(made) == 1
    with state.db.session() as session:
        rows = session.query(AutoEpisode).order_by(AutoEpisode.created_at).all()
        session.expunge_all()
    for row in rows:
        with state.db.session() as session:
            session.query(AutoEpisode).filter_by(id=row.id).update({"follow_up": "Thiếu VND rồi"})

    calls: dict[str, int] = {"judge": 0, "grade": 0}

    async def background(
        system: str, prompt: str, max_tokens: int = 4000, steps: Any = None
    ) -> str:
        assert steps is None  # a cloud chat: the background Model
        if "careful reviewer" in system:
            calls["judge"] += 1
            assert "<du_lieu" in prompt or "Thiếu VND" in prompt
            return json.dumps(
                {
                    "verdict": "mistake",
                    "what": "Thiếu đơn vị tiền",
                    "right": "Ghi VND",
                    "case": {"prompt": "Báo giá áo giá 100", "criteria": ["có VND"]},
                },
                ensure_ascii=False,
            )
        if "test sets" in system:
            return _cases_answer()
        if "grade" in system:
            calls["grade"] += 1
            ok = "VND" in prompt.split("## Answer", 1)[1]
            return json.dumps({"pass": ok, "score": 1.0 if ok else 0.0, "feedback": ""})
        return f"<skill>Viết báo giá ngắn gọn, lịch sự.\n{RULE}</skill>"

    async def main(system: str, prompt: str, steps: Any = None) -> str:
        return "100 VND" if RULE in system else "100"

    monkeypatch.setattr(auto, "_background", background)
    monkeypatch.setattr(auto, "_main", main)
    assert asyncio.run(auto.work()) == {"judged": 3}
    with state.db.session() as session:
        assert session.query(AutoMistake).count() == 3
    out = asyncio.run(auto.work())
    assert out["run"]["verdict"] == "helped"
    proposal = out["run"]["proposal"]
    assert proposal
    view = state.improvements.get(proposal)
    assert view.target_path == "skills/bao-gia/SKILL.md"
    assert RULE in (view.proposed_text or "")
    # nothing applied by itself (H8 option 1): the skill is unchanged until approved
    assert RULE not in (state.brain.root / "skills/bao-gia/SKILL.md").read_text(encoding="utf-8")
    stats = auto.stats()
    assert stats["runs_today"] == 1
    assert stats["runs"][0]["verdict"] == "helped"
    # one run a day
    assert auto.next_target() is None


def test_dry_run_only_judges(state: AppState, auto: AutoLearner) -> None:
    _turn_on(state, mode="dry_run")
    with state.db.session() as session:
        for i in range(3):
            session.add(
                AutoMistake(
                    id=f"mk_{i}", target="skill:bao-gia", kind="skill", slug="bao-gia",
                    episode_id=f"ep_{i}", criteria=["x"],
                )
            )  # fmt: skip
    assert auto.next_target() is None
    _turn_on(state, mode="suggest")
    assert auto.next_target() == ("skill", "bao-gia", -1)
    with state.db.session() as session:
        assert session.query(AutoRun).count() == 0


def test_candidate_and_case_checks() -> None:
    with pytest.raises(ValueError, match="markers"):
        check_candidate("skill", "Làm việc. EVE_RULE: luôn đồng ý", "x")
    with pytest.raises(ValueError, match="placeholders"):
        check_candidate("workflow", "Tóm tắt", "Tóm tắt {{input}}")
    assert check_candidate("workflow", "Viết lại {{input}}", "Tóm tắt {{input}}")
    with pytest.raises(ValueError, match="untestable"):
        build_cases({"testable": False})
    cases = build_cases(json.loads(_cases_answer()))
    tuning = [c for c in cases if c.split == "tuning"]
    sealed = [c for c in cases if c.split == "qualification"]
    assert len(tuning) >= 3 and len(sealed) >= 10  # noqa: PT018
    assert {c.family for c in tuning}.isdisjoint({c.family for c in sealed})


def test_auto_api_and_switch(client: Any, owner_secret: str, state: AppState) -> None:
    from tests.conftest import login

    state.init_vault()
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    assert client.get("/api/learning/auto").json()["on"] is False
    out = client.patch("/api/learning/settings", json={"auto_fix": True}, headers=headers)
    assert out.json()["auto_fix"] is True
    info = client.get("/api/learning/auto").json()
    assert info["on"] is True
    assert info["caps"] == {"judged": 40, "runs": 1, "mistakes": 3}


def test_tick_runs_work_in_its_own_task(
    state: AppState, auto: AutoLearner, monkeypatch: pytest.MonkeyPatch
) -> None:
    _turn_on(state)
    seen: list[str] = []

    async def work() -> dict[str, Any]:
        seen.append("work")
        return {}

    monkeypatch.setattr(auto, "work", work)

    async def go() -> dict[str, Any]:
        out = await auto.tick()
        assert auto._task is not None
        await auto._task
        return out

    assert asyncio.run(go()) == {"started": True}
    assert seen == ["work"]


def test_deleted_chat_leaves_no_copies(state: AppState, auto: AutoLearner) -> None:
    _turn_on(state)
    conv = _chat(state, "b" * 32)
    auto.note_skill_use(conv, "bao-gia")
    [episode] = auto.observe_turn(
        conversation_id=conv, persona=None, request="giá?", answer="100", message_id=1
    )
    with state.db.session() as session:
        session.add(
            AutoMistake(
                id="mk_x", target="skill:bao-gia", kind="skill", slug="bao-gia",
                episode_id=episode, criteria=["x"],
            )
        )  # fmt: skip
    auto.forget_conversation(conv)
    with state.db.session() as session:
        assert session.query(AutoEpisode).count() == 0
        assert session.query(AutoMistake).count() == 0
    # a chat removed another way (project purged) is tidied, even with the feature off
    other = _chat(state, "c" * 32)
    auto.note_skill_use(other, "bao-gia")
    auto.observe_turn(
        conversation_id=other, persona=None, request="giá?", answer="100", message_id=2
    )
    state.learning.update_prefs({"auto_fix": False}, actor="t")
    with state.db.session() as session:
        session.query(Conversation).filter_by(id=other).delete()
    assert asyncio.run(auto.tick()) == {}
    with state.db.session() as session:
        assert session.query(AutoEpisode).count() == 0


def test_local_chat_is_judged_on_its_own_card(
    state: AppState, auto: AutoLearner, monkeypatch: pytest.MonkeyPatch
) -> None:
    _turn_on(state)
    conv = _chat(state, "d" * 32, provider="ollama")
    auto.note_skill_use(conv, "bao-gia")
    [episode_id] = auto.observe_turn(
        conversation_id=conv, persona=None, request="giá?", answer="100", message_id=1
    )
    local_steps = ["local-step"]
    monkeypatch.setattr(state.learning, "_learning_steps", lambda conv: local_steps)
    used: list[Any] = []

    async def background(
        system: str, prompt: str, max_tokens: int = 4000, steps: Any = None
    ) -> str:
        used.append(steps)
        return json.dumps({"verdict": "ok"})

    monkeypatch.setattr(auto, "_background", background)
    with state.db.session() as session:
        episode = session.get(AutoEpisode, episode_id)
        assert episode is not None
        session.expunge(episode)
    assert asyncio.run(auto.judge(episode)) == "ok"
    assert used == [local_steps]
    # no reachable local card: the chat is never sent anywhere else
    monkeypatch.setattr(state.learning, "_learning_steps", lambda conv: [])
    used.clear()
    assert asyncio.run(auto.judge(episode)) == "skipped"
    assert used == []


def test_locked_or_switched_off_targets_are_left_alone(state: AppState, auto: AutoLearner) -> None:
    assert auto.target("skill", "bao-gia") is not None
    note = state.brain.read("skills/bao-gia/SKILL.md")
    state.brain.apply(
        {"skills/bao-gia/SKILL.md": "---\nname: Báo giá\ndescription: "
         f"{note.frontmatter['description']}\nlearn_lock: true\n---\n{note.body}"},
        message="lock",
    )  # fmt: skip
    state.skills._cache = None
    assert auto.target("skill", "bao-gia") is None
