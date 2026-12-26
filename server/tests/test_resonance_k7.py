# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Cộng hưởng as in ma_nguon-mau (2C keep/remove table K7): goal frame, checks in tiers, the
owner's confirmations, guards, product receipts, the reviewer assistant, the method lane,
maintain mode and Auto's opportunities."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.chat.models import ChatMessage
from eve.core.errors import ConflictError, NotFoundError
from eve.mcp.types import ToolContext
from eve.resonance import frame as fr
from eve.resonance.auto import InvalidInputError
from eve.resonance.goals import criteria_of_row
from eve.resonance.models import Goal, MethodTrial, PulseOpportunity
from eve.state import AppState
from tests.conftest import login
from tests.test_agents import Script, make_agent
from tests.test_chat import owner_id
from tests.test_resonance import _messages, brain, say

__all__ = ["brain", "owner_id"]

CODE = {"description": "Có giá và đủ dài", "evaluator": "artifact_contract"}


def code(**params: Any) -> dict[str, Any]:
    return {**CODE, "params": params}


def due_now(state: AppState, gid: int) -> None:
    with state.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.next_wake_at = datetime.now(UTC)


def reports(state: AppState, slug: str) -> list[str]:
    return [m.meta["goal"]["report"] for m in _messages(state, slug) if m.meta and "goal" in m.meta]


# -- frame (pure) ----------------------------------------------------------------------------


def test_frame_rests_on_the_owners_words() -> None:
    words = "Viết thư mời khách dự tiệc tất niên, gửi trước thứ sáu nhé"
    with pytest.raises(fr.FrameError):
        fr.frame_of({"relevant_quote": "ý của trợ lý"}, user_text=words)
    frame, deadline = fr.frame_of(
        {
            "relevant_quote": "thư mời khách",
            "understanding": "Thư mời tiệc tất niên",
            "horizon": {"kind": "deadline", "at": "2026-12-11T17:00+07:00", "quote": "thứ hai"},
            "targets": [
                {"text": "50 khách", "quote": "năm mươi khách"},
                {"text": "trước thứ sáu", "quote": "trước thứ sáu"},
            ],
        },
        user_text=words,
    )
    # A deadline the owner did not say is only an internal review moment.
    assert frame["horizon"]["kind"] == "review"
    assert deadline is None
    assert [t["text"] for t in frame["targets"]] == ["trước thứ sáu"]
    assert any("50 khách" in a for a in frame["assumptions"])
    assert frame["stage"] == "delivery"
    frame2, deadline2 = fr.frame_of(
        {
            "relevant_quote": "thư mời",
            "horizon": {"kind": "deadline", "at": "2026-12-11T17:00+07:00", "quote": "thứ sáu"},
        },
        user_text=words,
    )
    assert frame2["horizon"]["from_user"]
    assert deadline2 is not None
    # No understanding: a small discovery step first.
    assert frame2["stage"] == "discovery"
    # A revision keeps the owner's deadline and targets.
    notes: list[str] = []
    frame3, _ = fr.frame_of(
        {"relevant_quote": "tất niên", "horizon": {"kind": "review", "at": "2027-01-01T00:00Z"}},
        user_text=words,
        prior=frame2,
        notes=notes,
    )
    assert frame3["horizon"] == frame2["horizon"]
    assert notes


def test_artifact_params_and_guards_are_strict() -> None:
    with pytest.raises(fr.FrameError):
        fr.artifact_params({"path": "../x.md"})
    with pytest.raises(fr.FrameError):
        fr.artifact_params({"regex": "."})
    with pytest.raises(fr.FrameError):
        fr.artifact_params({"min_chars": True})
    assert fr.check_text("Giá 100k", {"must_contain": ["giá"], "min_chars": 3}) == ("met", "đạt")
    assert fr.check_text("abc", {"must_contain": ["Giá"]})[0] == "not_met"
    guards, seq, _ = fr.guards_of([{"description": "Bảng giá còn", "params": {"path": "a/b.md"}}])
    assert guards[0]["id"] == "gd1"
    assert seq == 1
    kept, seq2, notes = fr.guards_of([], guards, seq)
    assert kept == guards
    assert notes
    assert seq2 == 1
    with pytest.raises(fr.FrameError):
        fr.guards_of([{"description": "x", "params": {}}])


def test_old_model_criteria_wait_for_the_owner() -> None:
    """Bảng 2C B2: no "model" judge any more; old criteria become the owner's confirmation."""
    assert fr.EVALUATORS == ("artifact_contract", "human_confirmation")
    assert fr.criterion({"description": "Đủ ý", "evaluator": "model"}, 0)["evaluator"] == (
        "human_confirmation"
    )
    assert fr.criterion("Đủ ý", 0)["evaluator"] == "human_confirmation"
    row = Goal(criteria=[{"id": "c1", "description": "Đủ ý", "evaluator": "model", "params": {}}])
    assert criteria_of_row(row)[0]["evaluator"] == "human_confirmation"


def test_parse_review_fails_closed() -> None:
    ok = '{"verdict": "pass", "criteria": [{"index": 0, "ok": true}], "fixes": ""}'
    assert fr.parse_review(ok, 1)["verdict"] == "pass"
    assert fr.parse_review("```json\n" + ok + "\n```", 1)["verdict"] == "pass"
    assert fr.parse_review(ok, 2)["reason_code"] == "parse_error"
    bad = '{"verdict": "pass", "criteria": [{"index": 0, "ok": false}], "fixes": ""}'
    assert fr.parse_review(bad, 1)["reason_code"] == "inconsistent"
    assert fr.parse_review("Đạt rồi", 1)["verdict"] == "unknown"
    lazy = '{"verdict": "needs_changes", "criteria": [{"index": 0, "ok": true}], "fixes": ""}'
    assert fr.parse_review(lazy, 1)["reason_code"] == "inconsistent"


def test_trial_verdict_favours_the_method_in_use() -> None:
    base = {"split": "tuning", "baseline": "not_met", "candidate": "met"}
    hold = {"split": "holdout", "baseline": "met", "candidate": "met"}
    assert fr.trial_verdict([base, hold]) == ("eligible", "improved")
    worse = {**hold, "candidate": "not_met"}
    assert fr.trial_verdict([base, worse]) == ("rejected", "regression")
    assert fr.trial_verdict([base, {**hold, "candidate": "unknown"}])[0] == "inconclusive"
    assert fr.trial_budget(6, 2, 0, 2) == (False, "budget")
    assert fr.trial_budget(16, 2, 0, 2) == (True, "")


def test_a_deadline_that_has_passed_is_refused(brain: AppState) -> None:
    """QA3-17: the owner's form, new or edited; an old goal whose deadline went by can still
    be edited without touching it."""
    slug = make_agent(brain, "Hạn", provider="fake")
    past = datetime(2020, 1, 1, tzinfo=UTC)
    with pytest.raises(InvalidInputError, match="already passed"):
        brain.goals.create(slug, title="X", criteria=["ok"], deadline=past, actor="t")
    later = datetime(2100, 1, 1, tzinfo=UTC)
    gid = brain.goals.create(slug, title="X", criteria=["ok"], deadline=later, actor="t").id
    old = {"horizon": {"kind": "deadline", "at": past.isoformat()}}
    with pytest.raises(InvalidInputError, match="already passed"):
        brain.goals.command(gid, "revise", actor="t", proposal=old)
    assert brain.goals.get(gid).deadline == later
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.deadline = past
    brain.goals.command(gid, "revise", actor="t", title="Y", proposal=old)
    assert brain.goals.get(gid).title == "Y"


# -- checks in tiers ------------------------------------------------------------------------


def test_code_checks_need_no_model_call(brain: AppState) -> None:
    provider = Script(["Bản giới thiệu, giá 100k, giao tận nơi."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Code", provider="fake")
    gid = brain.goals.create(
        slug, title="Giới thiệu", criteria=[code(must_contain=["giá"], min_chars=10)], actor="t"
    ).id
    assert asyncio.run(brain.goals.wake(gid)) == "succeeded"
    assert len(provider.requests) == 1  # the maker only, code did the check
    goal = brain.goals.get(gid)
    assert goal.accepted_sha
    assert goal.submissions[0].source == "background"


def test_owner_confirms_the_very_version(brain: AppState) -> None:
    provider = Script(["Bản 1 có giá", "Bản 2 có giá"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Xác nhận", provider="fake")
    crit = [
        code(must_contain=["giá"]),
        {"description": "Giọng thân mật", "evaluator": "human_confirmation"},
    ]
    gid = brain.goals.create(slug, title="Thư", criteria=crit, actor="t").id
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert (goal.status, goal.block_reason) == ("waiting", "confirm")
    assert reports(brain, slug)[-1] == "confirm"
    with pytest.raises(InvalidInputError):
        brain.goals.command(gid, "confirm", actor="trung", criterion="c1", verdict="met")
    # "Cần chỉnh": the comment goes to the next turn; the new version needs a new yes.
    view = brain.goals.command(
        gid, "confirm", actor="trung", criterion="c2", verdict="not_met", note="thân hơn"
    )
    assert (view.status, view.wake_reason) == ("open", "feedback")
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert goal.block_reason == "confirm"
    assert goal.confirmations == {}
    assert "thân hơn" in (provider.requests[1].messages[0].content or "")
    view = brain.goals.command(gid, "confirm", actor="trung", criterion="c2", verdict="met")
    assert view.status == "succeeded"


def test_guard_stops_the_goal_and_owner_drops_it(brain: AppState) -> None:
    provider = Script(["Bản có giá"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Guard", provider="fake")
    brain.brain.write("bang/gia.md", "Giá gốc 100k\n", {}, actor="trung")
    gid = brain.goals.create(
        slug,
        title="Khuyến mãi",
        criteria=[code(must_contain=["giá"])],
        actor="t",
        proposal={
            "mode": "maintain",
            "guards": [
                {
                    "description": "Bảng giá còn giá gốc",
                    "params": {"path": "bang/gia.md", "must_contain": ["giá gốc"]},
                }
            ],
        },
    ).id
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert (goal.status, goal.health, goal.wake_reason) == ("open", "healthy", "review")
    brain.brain.delete("bang/gia.md", actor="trung")
    due_now(brain, gid)
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert (goal.status, goal.block_reason) == ("waiting", "guard")
    assert reports(brain, slug)[-1] == "guard"
    view = brain.goals.command(gid, "drop_guard", actor="trung", guard_id="gd1")
    assert view.status == "open"
    assert view.guards == []


def test_maintain_mode_redoes_when_the_note_drifts(brain: AppState) -> None:
    provider = Script(["Lịch trực: có giá", "Lịch trực mới có giá"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Duy trì", provider="fake")
    gid = brain.goals.create(
        slug,
        title="Lịch",
        criteria=[code(must_contain=["giá"])],
        target_path="lich/truc.md",
        allow_write=True,
        actor="t",
        proposal={"horizon": {"kind": "maintain"}},
    ).id
    asyncio.run(brain.goals.wake(gid))
    assert brain.goals.get(gid).health == "healthy"
    note = brain.brain.read("lich/truc.md")
    brain.brain.write("lich/truc.md", "đã xoá hết\n", dict(note.frontmatter), actor="trung")
    due_now(brain, gid)
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert (goal.health, goal.wake_reason) == ("drifted", "drift")
    assert "drift" in reports(brain, slug)


def test_deleted_note_is_published_again(brain: AppState) -> None:
    provider = Script(["Nội dung có giá"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Đăng lại", provider="fake")
    gid = brain.goals.create(
        slug,
        title="Trang",
        criteria=[code(must_contain=["giá"])],
        target_path="trang/gia.md",
        allow_write=True,
        actor="t",
        proposal={"mode": "maintain"},
    ).id
    asyncio.run(brain.goals.wake(gid))
    brain.brain.delete("trang/gia.md", actor="trung")
    due_now(brain, gid)
    asyncio.run(brain.goals.wake(gid))
    assert brain.brain.read("trang/gia.md").body.strip() == "Nội dung có giá"
    assert next(s.source for s in brain.goals.get(gid).submissions) == "republish"


# -- product receipts (A4) -------------------------------------------------------------------


def test_chat_submission_is_kept_checked_and_replay_safe(brain: AppState, owner_id: int) -> None:
    provider = Script([])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Nộp", provider="fake")
    gid = brain.goals.create(
        slug,
        title="Bảng giá",
        criteria=[code(must_contain=["giá"])],
        actor="t",
        target_path="gia/bang.md",
    ).id
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}")
    tool = brain.tooling.hub.find("eve_submit_deliverable")
    assert tool is not None
    ctx = ToolContext(actor="t", conversation_id=conv.id)
    args = {"goal_id": gid, "content": "Bảng giá mới", "submission_key": "v1"}
    out = asyncio.run(tool.handler(args, ctx))
    assert "awaiting_scope" in getattr(out, "text", "")
    again = asyncio.run(tool.handler(args, ctx))
    assert "same submission" in getattr(again, "text", "")
    with pytest.raises(Exception, match="other content"):
        asyncio.run(tool.handler({**args, "content": "khác"}, ctx))
    goal = brain.goals.get(gid)
    assert goal.wake_reason == "check"
    assert goal.has_draft
    assert asyncio.run(brain.goals.wake(gid)) == "succeeded"
    assert provider.requests == []  # checked without a maker turn
    assert not brain.brain.exists("gia/bang.md")  # still waits for "Cho phép"
    brain.goals.command(gid, "approve_scope", actor="trung")
    assert brain.brain.read("gia/bang.md").body.strip() == "Bảng giá mới"
    # Another assistant cannot submit to this goal.
    other = make_agent(brain, "Khác")
    with pytest.raises(NotFoundError):
        brain.goals.submit(gid, other, "x")


def test_draft_preview_route(state: AppState, client: TestClient, owner_secret: str) -> None:
    brain = state
    brain.init_vault()
    login(client, owner_secret)
    slug = make_agent(brain, "Xem trước")
    gid = brain.goals.create(slug, title="X", criteria=["ok"], actor="t").id
    receipt = brain.goals.submit(gid, slug, "Bản nháp xem trước")
    res = client.get(f"/api/goals/{gid}/drafts/{receipt['submission_id']}")
    assert res.status_code == 200, res.text
    assert res.json()["text"] == "Bản nháp xem trước"
    assert client.get(f"/api/goals/{gid}/drafts/sub_0000000000000000").status_code == 404
    assert client.get(f"/api/goals/{gid}/drafts/..%2Fx").status_code in (404, 422)


# -- chat framing ----------------------------------------------------------------------------


def test_goal_from_chat_needs_a_quote_and_can_be_updated(brain: AppState, owner_id: int) -> None:
    slug = make_agent(brain, "Khung")
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}")
    say(brain, conv.id, "Soạn kế hoạch đăng bài tuần sau, mỗi ngày một bài")
    tool = brain.tooling.hub.find("eve_goal")
    assert tool is not None
    ctx = ToolContext(actor="t", conversation_id=conv.id)
    with pytest.raises(Exception, match="relevant_quote"):
        asyncio.run(tool.handler({"title": "Kế hoạch", "criteria": ["đủ 7 bài"]}, ctx))
    asyncio.run(
        tool.handler(
            {
                "title": "Kế hoạch",
                "criteria": ["đủ 7 bài"],
                "relevant_quote": "kế hoạch đăng bài",
                "understanding": "Lịch 7 bài cho tuần sau",
                "constraints": ["mỗi ngày một bài"],
            },
            ctx,
        )
    )
    [goal] = brain.goals.all(slug)
    assert goal.frame["constraints"] == ["mỗi ngày một bài"]
    say(brain, conv.id, "Thêm: bài thứ bảy là video")
    out = asyncio.run(
        tool.handler(
            {
                "action": "update",
                "goal_id": goal.id,
                "relevant_quote": "bài thứ bảy là video",
                "constraints": [],
            },
            ctx,
        )
    )
    assert "#2" in getattr(out, "text", "")
    view = brain.goals.get(goal.id)
    assert view.revision == 2
    assert view.frame["constraints"] == ["mỗi ngày một bài"]


# -- reviewer (A5) ---------------------------------------------------------------------------

PASS = '{"verdict": "pass", "criteria": [{"index": 0, "ok": true}], "fixes": ""}'
CHANGES = (
    '{"verdict": "needs_changes", "criteria": [{"index": 0, "ok": false, "reason": "thiếu"}],'
    ' "fixes": "thêm giá sỉ"}'
)


def test_reviewer_pass_and_rounds(brain: AppState) -> None:
    provider = Script(["Bản có giá", PASS])
    brain.chat.registry.override("fake", lambda: provider)
    maker = make_agent(brain, "Người làm", provider="fake")
    reviewer = make_agent(brain, "Người duyệt", provider="fake")
    with pytest.raises(InvalidInputError):
        brain.goals.set_reviewer(maker, maker, actor="trung")
    brain.goals.set_reviewer(maker, reviewer, actor="trung")
    gid = brain.goals.create(
        maker, title="Báo giá", criteria=[code(must_contain=["giá"])], actor="t"
    ).id
    goal = brain.goals.get(gid)
    assert (goal.team, goal.reviewer, goal.budget) == ("active", reviewer, 8)
    asyncio.run(brain.goals.wake(gid))
    assert brain.goals.get(gid).wake_reason == "peer"
    assert asyncio.run(brain.goals.wake(gid)) == "succeeded"
    goal = brain.goals.get(gid)
    assert (goal.maker_used, goal.reviewer_used, goal.review_verdict) == (1, 1, "pass")
    assert "người review độc lập" in (provider.requests[1].system or "")

    # Three rounds of changes block the goal; "Bỏ yêu cầu review" lets it finish.
    answers = []
    for n in range(3):
        answers += [f"Bản {n} có giá", CHANGES]
    brain.chat.registry.override("fake", lambda: Script(answers))
    gid2 = brain.goals.create(
        maker, title="Báo giá 2", criteria=[code(must_contain=["giá"])], actor="t", budget=12
    ).id
    for _ in range(6):
        due_now(brain, gid2)
        asyncio.run(brain.goals.wake(gid2))
    goal = brain.goals.get(gid2)
    assert (goal.status, goal.block_reason, goal.review_rounds) == ("blocked", "review_rounds", 3)
    assert "review_exhausted" in reports(brain, maker)
    view = brain.goals.command(gid2, "detach_review", actor="trung")
    assert view.team == "detached"
    assert view.status == "open"
    assert asyncio.run(brain.goals.wake(gid2)) == "succeeded"


def test_missing_reviewer_blocks(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Bản có giá"]))
    maker = make_agent(brain, "Làm", provider="fake")
    reviewer = make_agent(brain, "Duyệt")
    brain.goals.set_reviewer(maker, reviewer, actor="trung")
    gid = brain.goals.create(maker, title="X", criteria=[code(must_contain=["giá"])], actor="t").id
    asyncio.run(brain.goals.wake(gid))
    brain.agents.delete(reviewer, actor="trung")
    asyncio.run(brain.goals.wake(gid))
    assert brain.goals.get(gid).block_reason == "reviewer_missing"


def test_deleted_assistant_stops_its_goals(brain: AppState) -> None:
    maker = make_agent(brain, "Sẽ xoá")
    reviewer = make_agent(brain, "Người duyệt")
    brain.goals.set_reviewer(maker, reviewer, actor="trung")
    gid = brain.goals.create(maker, title="X", criteria=["ok"], actor="t").id
    brain.agents.delete(maker, actor="trung")
    assert brain.goals.forget_agent(maker) == 1
    view = brain.goals.get(gid)
    assert view.status == "blocked"
    assert view.block_reason == "agent_deleted"
    assert brain.goals.reviewer_of(maker) == ""


# -- method lane (A3) ------------------------------------------------------------------------


def test_method_trial_wins_applies_and_reverts(brain: AppState) -> None:
    # Two stuck turns, then the trial: old method misses on the current case, the new one
    # meets it and keeps the earlier case; then the held redo.
    answers = [
        "thiếu",
        "vẫn thiếu",
        "cũ thiếu",
        "mới có giá",
        "cũ có giá",
        "mới có giá",
        "làm lại có giá",
    ]
    provider = Script(answers)
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Thử", provider="fake")
    gid = brain.goals.create(
        slug, title="Thực đơn", criteria=[code(must_contain=["giá"])], actor="t", budget=16
    ).id
    # An earlier understanding with the same code checks and other words (the holdout case).
    brain.goals.command(gid, "revise", actor="trung", title="Thực đơn tuần sau")
    for _ in range(2):
        due_now(brain, gid)
        asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert goal.wake_reason == "trial"
    assert goal.trial
    assert goal.trial.status == "pending"
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert goal.trial
    assert goal.trial.status == "won"
    assert (goal.method, goal.wake_reason, goal.held_calls) == ("work.checklist.v1", "method", 1)
    assert "method_changed" in reports(brain, slug)
    assert "không bỏ sót ý nào" in (provider.requests[3].messages[0].content or "")
    assert asyncio.run(brain.goals.wake(gid)) == "succeeded"
    assert "không bỏ sót ý nào" in (provider.requests[-1].messages[0].content or "")
    assert brain.goals.get(gid).method == "work.checklist.v1"


def test_method_lane_skips_without_a_whole_cycle(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["a", "b"]))
    slug = make_agent(brain, "Ít lượt", provider="fake")
    gid = brain.goals.create(slug, title="X", criteria=[code(must_contain=["giá"])], actor="t").id
    for _ in range(2):
        due_now(brain, gid)
        asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert goal.status == "waiting"
    assert goal.trial
    assert goal.trial.status == "skipped"
    with brain.db.session() as session:
        trial = session.query(MethodTrial).one()
        assert trial.reason == "budget"


def _at_trial(brain: AppState, answers: list[Any]) -> tuple[int, str]:
    """A goal whose next wake tries another method."""
    provider = Script(["thiếu", "vẫn thiếu", *answers])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Thử", provider="fake")
    gid = brain.goals.create(
        slug, title="Thực đơn", criteria=[code(must_contain=["giá"])], actor="t", budget=16
    ).id
    brain.goals.command(gid, "revise", actor="trung", title="Thực đơn tuần sau")
    for _ in range(2):
        due_now(brain, gid)
        asyncio.run(brain.goals.wake(gid))
    assert brain.goals.get(gid).wake_reason == "trial"
    return gid, slug


def test_a_trial_cut_off_by_a_restart_starts_again(brain: AppState) -> None:
    """DEV3-05: it stayed "running" for ever, its calls were lost and the goal went silent."""
    gid, _ = _at_trial(brain, ["cũ thiếu", "mới có giá", "cũ có giá", "mới có giá"])
    before = brain.goals.get(gid).calls_used
    plan = brain.goals._plan(gid)  # the server is killed right after this
    assert plan.step == "trial"
    assert brain.goals.get(gid).calls_used == before + 4
    brain.goals._trial_call(plan.trial["id"])  # one call had been made
    assert brain.goals.recover() == 1
    goal = brain.goals.get(gid)
    assert goal.trial
    assert (goal.status, goal.trial.status, goal.calls_used) == ("open", "pending", before + 1)
    assert goal.events[0].kind == "trial_interrupted"
    assert "hoàn lại 3 lượt" in goal.events[0].detail
    assert brain.goals.due() == gid
    assert brain.goals.recover() == 0
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert goal.trial
    assert goal.trial.status == "won"
    assert goal.calls_used == before + 5


def test_a_goal_an_older_version_left_with_a_running_trial(brain: AppState) -> None:
    gid, _ = _at_trial(brain, [])
    before = brain.goals.get(gid).calls_used
    brain.goals._plan(gid)
    with brain.db.session() as session:  # what the wake after a restart did up to v0.1.33
        row = session.get(Goal, gid)
        assert row is not None
        row.status, row.next_wake_at, row.block_reason = "waiting", None, "stuck"
    assert brain.goals.recover() == 1
    goal = brain.goals.get(gid)
    assert goal.trial
    assert (goal.trial.status, goal.trial.reason) == ("inconclusive", "interrupted")
    assert (goal.status, goal.calls_used) == ("waiting", before)


def test_a_trial_stopped_with_the_server_gives_its_calls_back(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    gid, _ = _at_trial(brain, [])
    before = brain.goals.get(gid).calls_used

    async def stop() -> None:
        asked = asyncio.Event()

        async def slow(*_: Any) -> tuple[str, str]:
            asked.set()
            await asyncio.sleep(60)
            return "", ""

        monkeypatch.setattr(brain.goals, "_maker_call", slow)
        task = asyncio.create_task(brain.goals.wake(gid))
        await asked.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(stop())
    goal = brain.goals.get(gid)
    assert goal.trial
    assert (goal.status, goal.trial.status, goal.calls_used) == ("open", "pending", before + 1)


def test_a_trial_whose_calls_break_is_reported(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    gid, slug = _at_trial(brain, [])

    async def broken(*_: Any) -> tuple[str, str]:
        raise RuntimeError("connection reset")

    monkeypatch.setattr(brain.goals, "_maker_call", broken)
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert goal.trial
    assert (goal.status, goal.trial.status) == ("waiting", "inconclusive")
    assert reports(brain, slug)[-1] == "update"


def test_a_trial_that_no_longer_fits_tells_the_owner(brain: AppState) -> None:
    gid, slug = _at_trial(brain, [])
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.calls_used = row.budget - 1
    said = len(reports(brain, slug))
    asyncio.run(brain.goals.wake(gid))
    goal = brain.goals.get(gid)
    assert (goal.status, goal.block_reason) == ("waiting", "stuck")
    assert len(reports(brain, slug)) == said + 1


def test_revert_method(brain: AppState) -> None:
    slug = make_agent(brain, "Quay lại")
    gid = brain.goals.create(slug, title="X", criteria=["ok"], actor="t").id
    with pytest.raises(ConflictError):
        brain.goals.command(gid, "revert_method", actor="t")
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.method, row.method_revision, row.held_calls = "work.checklist.v1", 1, 1
    view = brain.goals.command(gid, "revert_method", actor="t")
    assert (view.method, view.held_calls) == ("work.v1", 0)


# -- Auto opportunities ---------------------------------------------------------------------


def test_waiting_goal_is_raised_once_by_auto(brain: AppState) -> None:
    provider = Script(["[SILENT]", "[SILENT]"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Cơ hội", provider="fake")
    brain.auto.set_auto(slug, True, confirmed=True, actor="t")
    gid = brain.goals.create(slug, title="Bảng chấm công", criteria=["ok"], actor="t").id
    with brain.db.session() as session:
        row = session.get(Goal, gid)
        assert row is not None
        row.status, row.block_reason = "waiting", "stuck"
        row.updated_at = datetime.now(UTC) - timedelta(days=2)
    asyncio.run(brain.auto.wake(slug, "rhythm", []))
    assert "Bảng chấm công" in (provider.requests[0].messages[0].content or "")
    asyncio.run(brain.auto.wake(slug, "rhythm", []))
    assert "Bảng chấm công" not in (provider.requests[1].messages[0].content or "")
    with brain.db.session() as session:
        assert session.query(PulseOpportunity).one().consumed_at is not None


# -- "Theo đuổi tin này" and "Gán cho trợ lý" (bảng 2C B5) -------------------------------------

FRAMED = (
    '{"title": "Lịch đăng bài", "understanding": "Lịch 7 bài cho tuần sau", '
    '"relevant_quote": "lịch đăng bài tuần sau", "criteria": ["Đủ 7 bài", '
    '{"description": "Có chữ bài", "evaluator": "artifact_contract", '
    '"params": {"must_contain": ["bài"]}}]}'
)


def _said(brain: AppState, conversation_id: str, text: str, role: str = "user") -> int:
    with brain.db.session() as session:
        msg = ChatMessage(conversation_id=conversation_id, role=role, content=text)
        session.add(msg)
        session.flush()
        return int(msg.id)


def test_pursue_a_message_once(brain: AppState, owner_id: int) -> None:
    provider = Script([FRAMED, "không phải JSON"])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, "Theo đuổi", provider="fake")
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}")
    mid = _said(brain, conv.id, "Làm giúp lịch đăng bài tuần sau, mỗi ngày một bài")
    goal, created = asyncio.run(brain.goals.pursue_message(owner_id, conv.id, mid, actor="t"))
    assert created
    assert (goal.agent, goal.title, goal.source_message_id) == (slug, "Lịch đăng bài", mid)
    assert [c["evaluator"] for c in goal.criteria] == ["human_confirmation", "artifact_contract"]
    assert goal.frame["relevant_quote"] == "lịch đăng bài tuần sau"
    assert len(provider.requests) == 1
    assert "<tin_cua_chu>" in provider.requests[0].messages[0].content
    # The same message again: the same goal, no Model call.
    again, created = asyncio.run(brain.goals.pursue_message(owner_id, conv.id, mid, actor="t"))
    assert (again.id, created) == (goal.id, False)
    assert len(provider.requests) == 1
    # An answer of the assistant cannot be pursued; nor a chat outside an assistant.
    reply = _said(brain, conv.id, "Dạ", role="assistant")
    with pytest.raises(InvalidInputError):
        asyncio.run(brain.goals.pursue_message(owner_id, conv.id, reply, actor="t"))
    plain = brain.chat.create(owner_id)
    other = _said(brain, plain.id, "Việc khác")
    with pytest.raises(InvalidInputError):
        asyncio.run(brain.goals.pursue_message(owner_id, plain.id, other, actor="t"))
    with pytest.raises(NotFoundError):
        asyncio.run(brain.goals.pursue_message(owner_id, plain.id, mid, actor="t"))
    with pytest.raises(NotFoundError):
        asyncio.run(brain.goals.pursue_message(owner_id + 1, conv.id, mid, actor="t"))
    # A Model answer that is not a goal makes nothing.
    mid2 = _said(brain, conv.id, "Thêm một việc nữa")
    with pytest.raises(InvalidInputError):
        asyncio.run(brain.goals.pursue_message(owner_id, conv.id, mid2, actor="t"))
    assert len(brain.goals.all(slug)) == 1


def test_pursue_needs_the_owners_words(brain: AppState, owner_id: int) -> None:
    made_up = FRAMED.replace("lịch đăng bài tuần sau", "ý của trợ lý")
    brain.chat.registry.override("fake", lambda: Script([made_up]))
    slug = make_agent(brain, "Bám lời", provider="fake")
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}")
    mid = _said(brain, conv.id, "Làm giúp lịch đăng bài tuần sau")
    with pytest.raises(InvalidInputError, match="relevant_quote"):
        asyncio.run(brain.goals.pursue_message(owner_id, conv.id, mid, actor="t"))
    assert brain.goals.all(slug) == []


def test_message_of_another_assistants_goal_conflicts(brain: AppState, owner_id: int) -> None:
    brain.chat.registry.override("fake", lambda: Script([FRAMED]))
    a = make_agent(brain, "Một", provider="fake")
    b = make_agent(brain, "Hai", provider="fake")
    conv = brain.chat.create(owner_id, persona=f"agent:{a}")
    mid = _said(brain, conv.id, "Làm giúp lịch đăng bài tuần sau")
    goal, _ = asyncio.run(brain.goals.pursue_message(owner_id, conv.id, mid, actor="t"))
    with brain.db.session() as session:
        session.get(Goal, goal.id).agent = b  # type: ignore[union-attr]
    with pytest.raises(ConflictError):
        asyncio.run(brain.goals.pursue_message(owner_id, conv.id, mid, actor="t"))


def test_assign_a_goal_of_a_deleted_assistant(brain: AppState) -> None:
    gone = make_agent(brain, "Đã nghỉ")
    heir = make_agent(brain, "Người nhận")
    gid = brain.goals.create(gone, title="Việc dở", criteria=[code(min_chars=2)], actor="t").id
    with pytest.raises(ConflictError):  # its assistant is still here
        brain.goals.assign(gid, heir, 1, actor="trung")
    brain.agents.delete(gone, actor="trung")
    brain.goals.forget_agent(gone)
    assert brain.goals.get(gid).block_reason == "agent_deleted"
    with pytest.raises(ConflictError):  # stale revision
        brain.goals.assign(gid, heir, 2, actor="trung")
    with pytest.raises(NotFoundError):
        brain.goals.assign(gid, "khong-co", 1, actor="trung")
    view = brain.goals.assign(gid, heir, 1, actor="trung")
    assert (view.agent, view.status, view.block_reason, view.reviewer) == (heir, "open", "", "")
    assert any(e.kind == "assigned" for e in view.events)
    with pytest.raises(ConflictError):  # once
        brain.goals.assign(gid, heir, 1, actor="trung")


def test_goal_request_and_assign_routes(
    state: AppState, client: TestClient, owner_secret: str
) -> None:
    brain = state
    brain.init_vault()
    h = {"X-CSRF-Token": login(client, owner_secret)}
    brain.chat.registry.override("fake", lambda: Script([FRAMED]))
    slug = make_agent(brain, "Qua web", provider="fake")
    with brain.core.db.engine.connect() as conn:
        uid = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    conv = brain.chat.create(uid, persona=f"agent:{slug}")
    mid = _said(brain, conv.id, "Làm giúp lịch đăng bài tuần sau")
    body = {"conversation_id": conv.id, "message_id": mid}
    assert client.post("/api/goal-requests", json=body).status_code == 403  # no CSRF token
    res = client.post("/api/goal-requests", json=body, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["created"] is True
    gid = res.json()["goal"]["id"]
    assert res.json()["goal"]["source_message_id"] == mid
    res = client.post("/api/goal-requests", json=body, headers=h)
    assert (res.json()["created"], res.json()["goal"]["id"]) == (False, gid)
    seen = client.get(f"/api/reactions?conversation_id={conv.id}").json()
    assert seen["pursued"] == {str(mid): gid}
    bad = {"conversation_id": "x" * 32, "message_id": mid}
    assert client.post("/api/goal-requests", json=bad, headers=h).status_code == 422
    other = make_agent(brain, "Thay thế")
    res = client.post(
        f"/api/goals/{gid}/assign", json={"agent": other, "expected_revision": 1}, headers=h
    )
    assert res.status_code == 409
