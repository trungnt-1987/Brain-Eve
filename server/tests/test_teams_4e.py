# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Team 4E (v0.0.3 Đợt 4): acceptance of a team job ("Nghiệm thu"), like ma_nguon-mau's team
acceptance: criteria set by the owner only, the product checked when the team hands it in,
fix rounds, the owner's "Đạt" / "Chưa đạt" bound to what was checked, check commands in the
shared eve-sandbox on a copy (F1, S1-S3)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from eve.core.errors import ConflictError
from eve.providers.base import ProviderEvent, ProviderRequest
from eve.resonance import pulse
from eve.resonance.models import PulseSignal
from eve.sandbox.client import SandboxClient
from eve.state import AppState
from eve.teams import acceptance as acc
from eve.teams.models import (
    TeamAcceptance,
    TeamAcceptanceCheck,
    TeamAcceptanceDecision,
    TeamJob,
    TeamStep,
)
from eve.teams.quality import QualityError
from tests.conftest import login
from tests.test_agents import make_agent
from tests.test_chat import owner_id
from tests.test_sandbox_2f import agent
from tests.test_teams import Play, block, brain, drain

__all__ = ["agent", "brain", "owner_id"]


class Act(Play):
    """Like Play, but an answer may be a function: it runs when its turn comes (the member
    writing its file) and its return value is the answer."""

    def __init__(self, answers: list[Any]) -> None:
        super().__init__([])
        self.queue = answers

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        answer = self.queue.pop(0) if self.queue else "ok"
        self.answers = [answer() if callable(answer) else answer]
        async for event in super()._stream(request):
            yield event


def write(brain: AppState, rel: str, text: str) -> Callable[[], str]:
    def run() -> str:
        path = brain.brain.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return f"Đã ghi {rel}"

    return run


PLAN = "Kế hoạch.\n" + block("assign", agent="Viết bài", brief="Viết bài ra out/bai.md")


def setup(
    brain: AppState, answers: list[Any], criteria: list[dict[str, Any]], fix_rounds: int = 2
) -> tuple[str, int, list[str]]:
    provider = Act(answers)
    brain.chat.registry.override("fake", lambda: provider)

    async def quiet(turn_id: int, prompt: str) -> tuple[str | None, str]:
        return '{"decisions": []}', ""  # the 4D judge stays out of these answers

    brain.team_runner._judge_ask = quiet  # type: ignore[method-assign]
    slugs = [make_agent(brain, n, provider="fake") for n in ("Điều phối", "Viết bài")]
    team = brain.teams.create("Nội dung", purpose="", members=slugs, actor="t")
    posted = brain.teams.post(
        team.id, "Viết bài giới thiệu", client_msg_id="c-1", as_job=True, actor="t"
    )
    assert posted.job is not None
    brain.teams.acceptance.set(team.id, posted.job.id, criteria, fix_rounds, actor="trung")
    return team.id, posted.job.id, slugs


def job_row(brain: AppState, job_id: int) -> tuple[str, str]:
    with brain.db.session() as session:
        job = session.get(TeamJob, job_id)
        assert job is not None
        return job.status, job.blocked


# -- pure: criteria and checks -----------------------------------------------------------------


def test_criteria_are_checked_and_trimmed() -> None:
    got = acc.clean_criteria(
        [
            {
                "kind": "file_contains",
                "path": "out\\a.md",
                "min_chars": "5",
                "must_contain": ["x", ""],
            },
            {"kind": "owner_confirm"},
            {"kind": "command_ok", "command": "python3 check.py out/a.md", "label": " L "},
        ]
    )
    assert got[0] == {
        "kind": "file_contains",
        "label": "",
        "path": "out/a.md",
        "min_chars": 5,
        "must_contain": ["x"],
    }
    assert got[1]["target"] == "message"
    assert got[2]["label"] == "L"
    for bad in (
        [],
        [{"kind": "nope"}],
        [{"kind": "file_exists", "path": "../x"}],
        [{"kind": "file_exists", "path": "/etc/passwd"}],
        [{"kind": "file_exists", "path": "C:\\x"}],
        [{"kind": "json_keys", "path": "a.json", "keys": [""]}],
        [{"kind": "command_ok", "command": "  "}],
        [{"kind": "command_ok", "command": "echo 'x"}],
        [{"kind": "file_exists", "path": "a"}] * 13,
    ):
        with pytest.raises(acc.AcceptanceError):
            acc.clean_criteria(bad)
    assert acc.clean_fix_rounds(None) == 2
    assert acc.clean_fix_rounds(9) == 5
    with pytest.raises(acc.AcceptanceError):
        acc.clean_fix_rounds("x")


def test_each_kind_gives_pass_fail_or_unknown(tmp_path: Path) -> None:
    root = tmp_path / "brain"
    (root / "out").mkdir(parents=True)
    (root / "out" / "a.md").write_text("Xin chào khách hàng thân mến", encoding="utf-8")
    (root / "out" / "d.json").write_text(json.dumps({"a": 1}), encoding="utf-8")
    (root / "out" / "bin").write_bytes(b"\xff\xfe\x00")
    (tmp_path / "secret.txt").write_text("s")
    os.symlink(tmp_path / "secret.txt", root / "out" / "escape.md")
    since = 0.0

    def one(c: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return acc.check_one(acc.clean_criteria([c])[0], root, None, since)

    assert one({"kind": "file_exists", "path": "out/a.md"})[0] == "pass"
    assert one({"kind": "file_exists", "path": "out/none.md"})[0] == "fail"
    assert one({"kind": "file_exists", "path": "out/escape.md"}) == (
        "fail",
        {"path": "out/escape.md", "error": "ngoài Brain", "detail": "ngoài Brain"},
    )
    verdict, ev = one({"kind": "file_contains", "path": "out/a.md", "must_contain": ["KHÁCH"]})
    assert verdict == "pass"
    assert len(ev["sha256"]) == 64
    verdict, ev = one(
        {"kind": "file_contains", "path": "out/a.md", "min_chars": 500, "must_contain": ["giá"]}
    )
    assert verdict == "fail"
    assert "cần 500" in ev["detail"]
    assert "thiếu: giá" in ev["detail"]
    assert one({"kind": "file_contains", "path": "out/bin", "min_chars": 1})[0] == "unknown"
    assert one({"kind": "json_keys", "path": "out/d.json", "keys": ["a"]})[0] == "pass"
    assert one({"kind": "json_keys", "path": "out/d.json", "keys": ["a", "b"]})[1]["detail"] == (
        "thiếu khoá: b"
    )
    assert one({"kind": "json_keys", "path": "out/a.md", "keys": ["a"]})[0] == "fail"
    assert one({"kind": "owner_confirm", "path": "out/a.md"})[0] == "unknown"
    assert one({"kind": "owner_confirm", "path": "out/none.md"})[0] == "fail"
    assert one({"kind": "command_ok", "command": "true"})[0] == "unknown"  # no runner
    # A file from before the job is not this job's product: the owner decides.
    since = (root / "out" / "a.md").stat().st_mtime + 10
    assert one({"kind": "file_exists", "path": "out/a.md"})[0] == "unknown"
    assert acc.summarize([({}, "pass", {}), ({}, "unknown", {})]) == "review"
    assert acc.summarize([({}, "unknown", {}), ({}, "fail", {})]) == "fail"


def test_command_gets_only_what_it_needs_and_a_changed_checker_is_unknown(tmp_path: Path) -> None:
    root = tmp_path / "brain"
    for rel in ("team/x.md", "team/.env", "out/a.md", "check.py", "other/big.md"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(rel)
    criteria = acc.clean_criteria(
        [
            {"kind": "file_exists", "path": "out/a.md"},
            {"kind": "file_exists", "path": "team/x.md"},
            {"kind": "command_ok", "command": "python3 check.py out/a.md .env ../x -v"},
        ]
    )
    inputs = acc.command_inputs(root, criteria[2]["command"], criteria, "team")
    assert set(inputs) == {"brain/team", "brain/out/a.md", "brain/check.py"}
    seen: list[str] = []

    def run(command: str) -> dict[str, Any]:
        seen.append(command)
        (root / "check.py").write_text("changed")
        return {"ran": True, "exit": 0, "output": "ok"}

    verdict, ev = acc.check_one(criteria[2], root, run)
    assert verdict == "unknown"
    assert ev["detail"] == "bộ kiểm đã đổi trong lúc kiểm"

    def fails(command: str) -> dict[str, Any]:
        return {"ran": True, "exit": 2, "output": "x" * 9000}

    verdict, ev = acc.check_one(criteria[2], root, fails)
    assert verdict == "fail"
    assert ev["exit"] == 2
    assert len(ev["output"]) == acc.OUTPUT_TAIL
    assert ev["script"] == "check.py"
    assert ev["detail"] == "mã thoát 2"
    verdict, ev = acc.check_one(criteria[2], root, lambda c: {"ran": False, "error": "tắt"})
    assert (verdict, ev["detail"]) == ("unknown", "tắt")


# -- the job flow ------------------------------------------------------------------------------


def test_a_passing_product_closes_the_job(brain: AppState) -> None:
    crit = [{"kind": "file_contains", "path": "out/bai.md", "must_contain": ["Eve"]}]
    answers: list[Any] = [PLAN, None, "Tổng hợp: bài ở out/bai.md"]
    tid, job_id, _ = setup(brain, answers, crit)
    answers[1] = write(brain, "out/bai.md", "Giới thiệu Eve")
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["status"], view["round"], view["stale"]) == ("passed", 1, [])
    assert view["last"][0]["verdict"] == "pass"
    assert brain.teams.job(tid, job_id).result == "Tổng hợp: bài ở out/bai.md"
    texts = [m.text for m in brain.teams.messages(tid)]
    assert any(t.startswith("Nghiệm thu đạt:") for t in texts)
    assert any("nghiệm thu đạt" in i.title for i in brain.jobs.inbox.items())
    # Changed after it passed: the page shows it, the job stays done.
    (brain.brain.root / "out" / "bai.md").write_text("khác")
    assert brain.teams.acceptance.view(tid, job_id)["stale"] == ["out/bai.md"]  # type: ignore[index]


def test_a_failed_check_gets_a_fix_round_then_passes(brain: AppState) -> None:
    crit = [{"kind": "file_contains", "path": "out/bai.md", "min_chars": 20}]
    answers: list[Any] = [PLAN, None, "Tổng hợp 1", None, "Tổng hợp 2"]
    tid, job_id, slugs = setup(brain, answers, crit)
    answers[1] = write(brain, "out/bai.md", "ngắn")
    answers[3] = write(brain, "out/bai.md", "Một bài viết đủ dài cho khách hàng")
    provider = cast(Act, brain.chat.registry.get("fake"))
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")
    steps = sorted(brain.teams.job(tid, job_id).step_list, key=lambda s: s.id)
    assert [(s.kind, s.status) for s in steps] == [
        ("plan", "done"),
        ("work", "continued"),
        ("synthesize", "continued"),
        ("work", "done"),
        ("synthesize", "done"),
    ]
    # QA3-10: who made the product repairs it, with tools; then the result is handed in again.
    assert [s.agent for s in steps[3:]] == [slugs[1], slugs[0]]
    for step in steps[3:]:
        assert "NGHIỆM THU CHƯA ĐẠT (vòng sửa 1/2)" in step.brief
        assert "chỉ có 4 ký tự, cần 20" in step.brief
    assert steps[3].brief.startswith("Viết bài ra out/bai.md\n")
    assert "Đã ghi out/bai.md" in steps[3].brief
    assert "Tổng hợp 1" in steps[4].brief
    assert provider.requests[3].tools
    assert "vòng sửa 1/2" in provider.requests[3].messages[-1].content
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["status"], view["rounds_used"], [h["verdict"] for h in view["history"]]) == (
        "passed",
        1,
        ["fail", "pass"],
    )
    assert brain.teams.job(tid, job_id).result == "Tổng hợp 2"


def test_fix_rounds_are_counted_and_only_the_last_note_is_kept(brain: AppState) -> None:
    crit = [{"kind": "file_exists", "path": "out/bai.md"}]
    plan = PLAN + block("assign", agent="Điều phối", brief="Đăng ký lịch")
    tid, job_id, slugs = setup(brain, [plan, "chưa ghi file", "lịch xong"], crit, fix_rounds=2)
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.FAILED)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["rounds_used"], view["round"]) == (2, 3)
    steps = sorted(brain.teams.job(tid, job_id).step_list, key=lambda s: s.id)
    fixes = [s for s in steps if s.kind == "work" and "NGHIỆM THU" in s.brief]
    # The part that names the missing file, not simply the last one; each round has one fix.
    assert [(s.agent, s.status) for s in fixes] == [(slugs[1], "continued"), (slugs[1], "done")]
    assert "vòng sửa 2/2" in fixes[1].brief
    assert "vòng sửa 1/2" not in fixes[1].brief
    assert fixes[1].brief.count("Viết bài ra out/bai.md") == 1


def test_a_restart_in_the_middle_of_a_fix_round_goes_on(brain: AppState) -> None:
    crit = [{"kind": "file_exists", "path": "out/bai.md"}]
    answers: list[Any] = [PLAN, "chưa ghi file", "Tổng hợp 1", None, None, "Tổng hợp 2"]
    tid, job_id, _ = setup(brain, answers, crit, fix_rounds=1)
    answers[3] = lambda: (_ for _ in ()).throw(asyncio.CancelledError())
    answers[4] = write(brain, "out/bai.md", "bài")
    drain(brain)  # stopped while the fix step was at work
    steps = brain.teams.job(tid, job_id).step_list
    assert [s.status for s in steps if s.kind == "work"] == ["continued", "running"]
    assert brain.team_runner.recover()["resumed"] == 1
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["status"], view["rounds_used"], view["round"]) == ("passed", 1, 2)
    kinds = [s.kind for s in brain.teams.job(tid, job_id).step_list]
    assert (kinds.count("work"), kinds.count("synthesize")) == (2, 2)


def test_no_round_left_stops_the_job_and_new_criteria_check_it_again(brain: AppState) -> None:
    crit = [{"kind": "file_contains", "path": "out/bai.md", "min_chars": 50}]
    answers: list[Any] = [PLAN, None, "Tổng hợp"]
    tid, job_id, _ = setup(brain, answers, crit, fix_rounds=0)
    answers[1] = write(brain, "out/bai.md", "bài ngắn")
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.FAILED)
    assert any("chưa đạt nghiệm thu" in i.title for i in brain.jobs.inbox.items())
    view = brain.teams.acceptance.set(
        tid, job_id, [{"kind": "file_exists", "path": "out/bai.md"}], 0, actor="trung"
    )
    assert view is not None
    assert view["status"] == "checking"
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")
    assert brain.teams.acceptance.view(tid, job_id)["round"] == 2  # type: ignore[index]


def test_retry_after_failing_checks_the_same_product_again(brain: AppState) -> None:
    crit = [{"kind": "file_contains", "path": "out/bai.md", "min_chars": 50}]
    answers: list[Any] = [PLAN, None, "Tổng hợp"]
    tid, job_id, _ = setup(brain, answers, crit, fix_rounds=0)
    answers[1] = write(brain, "out/bai.md", "bài ngắn")
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.FAILED)
    (brain.brain.root / "out" / "bai.md").write_text("x" * 60)  # the owner fixed it by hand
    brain.teams.command(tid, job_id, "retry", actor="t")
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")


def test_review_card_accept_is_bound_and_idempotent(brain: AppState) -> None:
    crit = [{"kind": "file_exists", "path": "out/bai.md"}, {"kind": "owner_confirm"}]
    answers: list[Any] = [PLAN, None, "Tổng hợp"]
    tid, job_id, _ = setup(brain, answers, crit)
    answers[1] = write(brain, "out/bai.md", "bài")
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert view["waiting"]
    assert not view["editable"]
    assert brain.teams.get(tid).approvals == 1  # counted on the tab that shows it (QA3-11)
    assert brain.teams.approvals(tid) == []
    card = [m for m in brain.teams.messages(tid) if m.meta.get("acceptance")][-1]
    assert card.meta["acceptance"] == {
        "job": job_id,
        "revision": 1,
        "round": 1,
        "contract_version": 1,
        "manifest_hash": view["manifest_hash"],
        "decided": "",
    }
    with pytest.raises(Exception, match="decide on the card first"):
        brain.teams.acceptance.set(tid, job_id, crit, 1, actor="trung")
    with pytest.raises(Exception, match="waits for acceptance"):
        brain.teams.command(tid, job_id, "retry", actor="t")
    svc = brain.teams.acceptance
    assert svc.decide(tid, job_id, "accept", round_=9, decision_key="k-000001", actor="trung") == {
        "ok": False,
        "error": "stale_card",
    }
    (brain.brain.root / "out" / "bai.md").write_text("đổi sau khi kiểm")
    got = svc.decide(tid, job_id, "accept", round_=1, decision_key="k-000002", actor="trung")
    assert got == {"ok": False, "error": "product_changed", "path": "out/bai.md"}
    (brain.brain.root / "out" / "bai.md").write_text("bài")
    got = svc.decide(
        tid, job_id, "accept", revision=1, round_=1, decision_key="k-000003", actor="trung"
    )
    assert got["ok"]
    assert got["decision"] == "accept"
    assert job_row(brain, job_id) == ("done", "")
    again = svc.decide(
        tid, job_id, "accept", revision=1, round_=1, decision_key="k-000003", actor="trung"
    )
    assert again == got
    assert brain.teams.get(tid).approvals == 0
    other = svc.decide(tid, job_id, "reject", note="x", decision_key="k-000003", actor="trung")
    assert other == {"ok": False, "error": "decision_key_conflict"}
    view = svc.view(tid, job_id)
    assert view is not None
    assert view["status"] == "accepted"
    assert view["confirmed_by"] == "trung"
    card = [m for m in brain.teams.messages(tid) if m.meta.get("acceptance")][-1]
    assert card.meta["acceptance"]["decided"] == "accept"
    with brain.db.session() as session:
        assert session.query(TeamAcceptanceDecision).count() == 1


def test_reject_sends_the_product_back_with_the_note(brain: AppState) -> None:
    crit = [{"kind": "owner_confirm", "path": "out/bai.md"}]
    answers: list[Any] = [PLAN, None, "Tổng hợp", "Đã sửa", "Tổng hợp mới"]
    tid, job_id, slugs = setup(brain, answers, crit)
    answers[1] = write(brain, "out/bai.md", "bài")
    drain(brain)
    svc = brain.teams.acceptance
    assert svc.decide(tid, job_id, "reject", decision_key="k-000010", actor="trung") == {
        "ok": False,
        "error": "note_required",
    }
    got = svc.decide(tid, job_id, "reject", note="Thêm giá", decision_key="k-000011", actor="trung")
    assert got["ok"]
    steps = sorted(brain.teams.job(tid, job_id).step_list, key=lambda s: s.id)
    assert [(s.kind, s.agent, s.status) for s in steps[1:]] == [
        ("work", slugs[1], "continued"),
        ("synthesize", slugs[0], "continued"),
        ("work", slugs[1], "pending"),
        ("synthesize", slugs[0], "pending"),
    ]
    for step in steps[-2:]:
        assert "TRƯỞNG NHÓM CHƯA NGHIỆM THU: Thêm giá" in step.brief
    drain(brain)
    # Checked again after the fix: it waits for the owner again, rounds not used.
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    view = svc.view(tid, job_id)
    assert view is not None
    assert (view["round"], view["rounds_used"]) == (2, 0)


def test_an_edited_request_voids_the_card(brain: AppState) -> None:
    crit = [{"kind": "owner_confirm"}]
    answers: list[Any] = [PLAN, "viết", "Tổng hợp", PLAN, "viết lại", "Tổng hợp 2"]
    tid, job_id, _ = setup(brain, answers, crit)
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    brain.teams.command(tid, job_id, "edit", actor="t", brief="Viết bài mới")
    got = brain.teams.acceptance.decide(
        tid, job_id, "accept", revision=1, round_=1, decision_key="k-000020", actor="trung"
    )
    assert got == {"ok": False, "error": "not_waiting"}
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["revision"], view["round"]) == (2, 2)
    cards = [m.meta["acceptance"] for m in brain.teams.messages(tid) if m.meta.get("acceptance")]
    assert [c["decided"] for c in cards] == ["stale", ""]


def test_commands_run_through_the_wired_runner(brain: AppState) -> None:
    crit = [{"kind": "command_ok", "command": "python3 check.py out/bai.md"}]
    answers: list[Any] = [PLAN, None, "Tổng hợp", "sửa", "Tổng hợp 2"]
    _tid, job_id, _ = setup(brain, answers, crit)
    answers[1] = write(brain, "out/bai.md", "bài")
    (brain.brain.root / "check.py").write_text("print(1)")
    calls: list[tuple[str, set[str]]] = []

    def run(command: str, inputs: dict[str, Path]) -> dict[str, Any]:
        calls.append((command, set(inputs)))
        return {"ran": True, "exit": 1 if len(calls) == 1 else 0, "output": "lỗi dòng 3"}

    brain.teams.acceptance.run_command = run
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")
    assert calls[0] == ("python3 check.py out/bai.md", {"brain/check.py", "brain/out/bai.md"})
    with brain.db.session() as session:
        rows = session.query(TeamAcceptanceCheck).filter_by(job_id=job_id).all()
        assert [(r.round, r.verdict, r.evidence["exit"]) for r in rows] == [
            (1, "fail", 1),
            (2, "pass", 0),
        ]
        assert rows[0].evidence["output"] == "lỗi dòng 3"


def test_a_real_sandbox_runs_the_check_on_a_copy(brain: AppState, agent: SandboxClient) -> None:
    brain.core.sandbox = agent
    root = brain.brain.root
    (root / "out").mkdir(exist_ok=True)
    (root / "out" / "bai.md").write_text("Eve")
    (root / "check.py").write_text(
        "import sys, pathlib\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "p.write_text('đã sửa trong bản sao')\n"
        "print('kiem', p.read_text())\n"
    )
    inputs = acc.command_inputs(root, "python3 check.py out/bai.md", [], None)
    got = brain._team_check("python3 check.py out/bai.md", inputs)
    assert got["ran"]
    assert got["exit"] == 0
    assert "kiem" in got["output"]
    assert (root / "out" / "bai.md").read_text() == "Eve"  # only the copy changed
    assert brain._team_check("echo 'x", {}) == {"ran": False, "error": "lệnh không đọc được"}


def test_no_sandbox_leaves_the_command_unknown(brain: AppState, tmp_path: Path) -> None:
    brain.core.sandbox = SandboxClient(tmp_path / "none.sock")
    got = brain._team_check("true", {})
    assert not got["ran"]


def test_a_broken_check_stops_the_job_instead_of_looping(brain: AppState) -> None:
    crit = [{"kind": "file_exists", "path": "out/bai.md"}]
    _tid, job_id, _ = setup(brain, [PLAN, "viết", "Tổng hợp"], crit)

    def boom(snap: acc.Snapshot) -> list[Any]:
        raise RuntimeError("x")

    brain.teams.acceptance.run = boom  # type: ignore[method-assign]
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", "error")


def test_routes_owner_only_and_errors(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    brain = state
    brain.init_vault()
    crit = [{"kind": "owner_confirm"}]
    tid, job_id, _ = setup(brain, [PLAN, "viết", "Tổng hợp"], crit)
    url = f"/api/teams/{tid}/jobs/{job_id}/acceptance"
    assert client.get(url).status_code == 401
    h = {"X-CSRF-Token": login(client, owner_secret)}
    for _ in range(200):  # the app's own team loop runs the job
        if job_row(brain, job_id) == ("blocked", acc.REVIEW):
            break
        time.sleep(0.05)
    view = client.get(url).json()["acceptance"]
    assert view["criteria"][0]["kind"] == "owner_confirm"
    assert view["waiting"]
    body: dict[str, Any] = {"criteria": [{"kind": "file_exists", "path": "../x"}]}
    assert client.put(url, json=body, headers=h).status_code == 422
    body = {"criteria": [{"kind": "command_ok", "command": "pytest -q"}], "fix_rounds": 1}
    assert client.put(url, json=body).status_code in (401, 403)  # no CSRF header
    assert client.put(url, json=body, headers=h).status_code == 409  # decide on the card first
    dec: dict[str, Any] = {"decision": "accept", "round": 7, "decision_key": "k-00000099"}
    res = client.post(url + "/decide", json=dec, headers=h)
    assert res.status_code == 409
    assert res.json()["error"]["details"]["error"] == "stale_card"
    dec["round"] = 1
    assert client.post(url + "/decide", json=dec).status_code in (401, 403)
    res = client.post(url + "/decide", json=dec, headers=h)
    assert res.status_code == 200
    assert res.json()["acceptance"]["status"] == "accepted"
    assert client.put(url, json=body, headers=h).status_code == 409  # the job is finished
    assert client.get(f"/api/teams/{tid}/jobs/99/acceptance").status_code == 404


def test_deleting_the_team_forgets_its_acceptance(brain: AppState) -> None:
    crit = [{"kind": "owner_confirm"}]
    tid, _job_id, _ = setup(brain, [PLAN, "viết", "Tổng hợp"], crit)
    drain(brain)
    brain.teams.archive(tid, True, actor="t")
    brain.teams.delete(tid, confirm=True, actor="t")
    with brain.db.session() as session:
        assert session.query(TeamAcceptance).count() == 0
        assert session.query(TeamAcceptanceCheck).count() == 0
        assert session.query(TeamStep).count() == 0


# -- security review fixes ---------------------------------------------------------------------


def test_files_inside_the_brain_are_checked_like_the_sample(tmp_path: Path) -> None:
    """Owner table 7 E3 (like ma_nguon-mau): any file inside the Brain is checked and sent,
    names like ``.env`` included; links still never leave the Brain."""
    root = tmp_path / "brain"
    (root / "team").mkdir(parents=True)
    (root / ".env").write_text("TOKEN=1")
    os.symlink(root / ".env", root / "team" / "out.md")
    (tmp_path / "outside.txt").write_text("x")
    os.symlink(tmp_path / "outside.txt", root / "team" / "away.md")
    crit = acc.clean_criteria(
        [
            {"kind": "file_contains", "path": "team/out.md", "must_contain": ["TOKEN"]},
            {"kind": "command_ok", "command": "cat team/away.md team/out.md"},
        ]
    )
    verdict, ev = acc.check_one(crit[0], root)
    assert verdict == "pass"
    assert ev["sha256"]
    sent = acc.command_inputs(root, crit[1]["command"], crit, None)
    assert sent == {"brain/.env": (root / ".env").resolve()}


def test_a_checker_changed_after_the_owner_set_it_is_unknown(brain: AppState) -> None:
    (brain.brain.root / "check.py").write_text("print('owner')")
    crit = [{"kind": "command_ok", "command": "python3 check.py"}]
    tid, job_id, _ = setup(brain, [PLAN, "viết", "Tổng hợp"], crit)
    saved = brain.teams.acceptance.view(tid, job_id)
    assert saved is not None
    assert saved["criteria"][0]["checker_sha256"]
    (brain.brain.root / "check.py").write_text("raise SystemExit(0)")  # rewritten by someone
    brain.teams.acceptance.run_command = lambda c, i: {"ran": True, "exit": 0, "output": ""}
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert view["last"][0]["evidence"]["detail"] == "bộ kiểm khác lúc Trưởng nhóm đặt tiêu chí"


def test_a_cancel_while_deciding_wins(brain: AppState, monkeypatch: pytest.MonkeyPatch) -> None:
    crit = [{"kind": "owner_confirm"}]
    tid, job_id, _ = setup(brain, [PLAN, "viết", "Tổng hợp"], crit)
    drain(brain)
    real = acc.manifest_changes

    def slow(*args: Any) -> list[str]:
        brain.teams.command(tid, job_id, "cancel", actor="t")  # the owner cancels meanwhile
        return real(*args)

    monkeypatch.setattr(acc, "manifest_changes", slow)
    got = brain.teams.acceptance.decide(
        tid, job_id, "accept", revision=1, round_=1, decision_key="k-000030", actor="trung"
    )
    assert got == {"ok": False, "error": "not_waiting"}
    assert job_row(brain, job_id)[0] == "cancelled"
    cards = [m.meta["acceptance"] for m in brain.teams.messages(tid) if m.meta.get("acceptance")]
    assert cards[-1]["decided"] == "stale"


def test_command_inputs_are_bound_and_big_products_by_size(tmp_path: Path) -> None:
    root = tmp_path / "brain"
    root.mkdir()
    (root / "r.md").write_text("a")
    results: list[acc.Result] = [
        ({"kind": "command_ok"}, "unknown", {"inputs": {"r.md": acc.sha256_file(root / "r.md")}}),
        ({"kind": "file_exists"}, "unknown", {"path": "big.bin", "size": 1, "mtime": 1.0}),
        ({"kind": "owner_confirm"}, "unknown", acc.message_evidence(None)),
    ]
    manifest = acc.output_manifest(results)
    (root / "big.bin").write_bytes(b"x")
    os.utime(root / "big.bin", (1.0, 1.0))
    assert acc.manifest_changes(manifest, root, None) == []
    (root / "r.md").write_text("b")
    assert acc.manifest_changes(manifest, root, None) == ["r.md"]


# -- owner table 7: E4 quality policy and template, E5 reward signal ---------------------------


def team_only(brain: AppState, answers: list[Any]) -> tuple[str, list[str]]:
    provider = Act(answers)
    brain.chat.registry.override("fake", lambda: provider)

    async def quiet(turn_id: int, prompt: str) -> tuple[str | None, str]:
        return '{"decisions": []}', ""

    brain.team_runner._judge_ask = quiet  # type: ignore[method-assign]
    slugs = [make_agent(brain, n, provider="fake") for n in ("Điều phối", "Viết bài")]
    team = brain.teams.create("Nội dung", purpose="", members=slugs, actor="t")
    return team.id, slugs


def give(brain: AppState, tid: str, text: str = "Viết bài giới thiệu") -> int:
    posted = brain.teams.post(tid, text, client_msg_id=f"c-{text[:8]}", as_job=True, actor="t")
    assert posted.job is not None
    return posted.job.id


def signals(brain: AppState) -> list[tuple[str, str, float, float]]:
    with brain.db.session() as session:
        rows = session.query(PulseSignal).order_by(PulseSignal.id).all()
        return [(r.agent, r.source_ref, r.value, round(r.weight, 4)) for r in rows]


def test_quality_policy_gives_every_job_a_bound_contract(brain: AppState) -> None:
    tid, _slugs = team_only(brain, [PLAN, "viết", "Tổng hợp"])
    q = brain.teams.quality
    assert q.policy(tid)["enabled"] is False
    with pytest.raises(QualityError):
        q.set_policy(tid, {"enabled": True}, actor="trung")  # the limit choice comes first
    with pytest.raises(QualityError):
        q.set_policy(tid, {"reference_usd": -1}, actor="trung")
    got = q.set_policy(
        tid, {"enabled": True, "limit_migration": "retain", "reference_usd": 2.5}, actor="trung"
    )
    assert (got["enabled"], got["cost_behavior"], got["reference_usd"]) == (
        True,
        "observe_only",
        2.5,
    )
    job_id = give(brain, tid)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["origin"], view["contract_version"]) == ("fallback", 1)
    assert view["criteria"] == [{"kind": "owner_confirm", "label": "", "target": "message"}]
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    svc = brain.teams.acceptance
    view = svc.view(tid, job_id)
    assert view is not None
    assert view["editable"]  # amending the contract while it waits is allowed with the policy
    bare = svc.decide(tid, job_id, "accept", revision=1, round_=1, decision_key="q-0001", actor="t")
    assert bare == {"ok": False, "error": "snapshot_required"}
    full: dict[str, Any] = {
        "revision": 1,
        "round_": 1,
        "contract_version": 1,
        "manifest_hash": view["manifest_hash"],
    }
    stale_full: dict[str, Any] = dict(full, contract_version=0)
    old = svc.decide(tid, job_id, "accept", **stale_full, decision_key="q-0002", actor="t")
    assert old == {"ok": False, "error": "stale_card"}
    got = svc.decide(tid, job_id, "accept", **full, decision_key="q-0003", actor="trung")
    assert got["ok"]
    view = svc.view(tid, job_id)
    assert view is not None
    assert (view["status"], view["verification"], view["completion_valid"]) == (
        "accepted",
        "verified",
        True,
    )
    usage = q.usage(tid, job_id)
    assert usage["requests"] >= 2
    assert usage["money"]["reported_usd"] is None
    assert usage["reference_usd"] == 2.5


def test_template_is_versioned_and_jobs_take_its_contract(brain: AppState) -> None:
    tid, _slugs = team_only(brain, [PLAN, "viết", "Tổng hợp"])
    root = brain.brain.root
    (root / "nguon.md").write_text("bảng giá")
    q = brain.teams.quality
    body: dict[str, Any] = {
        "expected_version": 0,
        "criteria": [
            {"kind": "command_ok", "command": "pytest -q"},
            {"kind": "owner_confirm"},
        ],
        "fix_rounds": 1,
        "expected_outputs": [{"target": "message"}],
        "source_refs": [{"path": "nguon.md", "sha256": "f" * 64}],
    }
    saved = q.set_template(tid, body, actor="trung")
    assert saved["version"] == 1
    assert "sha256" not in saved["source_refs"][0]  # never typed in
    with pytest.raises(ConflictError):
        q.set_template(tid, body, actor="trung")  # an old version was being edited
    q.set_policy(tid, {"enabled": True, "limit_migration": "observe"}, actor="trung")
    job_id = give(brain, tid)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert (view["origin"], view["template_version"], view["fix_rounds"]) == ("template", 1, 1)
    cmd = view["criteria"][0]
    # No script file to pin: like the sample, "unavailable", so it never passes on its own.
    assert cmd["requires_isolated_checker"]
    assert cmd["checker_sha256"] == "unavailable"
    assert view["source_refs"][0]["sha256"] == acc.sha256_file(root / "nguon.md")
    (root / "nguon.md").write_text("bảng giá mới")
    drain(brain)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    kinds = {r["kind"]: r["verdict"] for r in view["last"]}
    assert kinds == {
        "command_ok": "unknown",
        "owner_confirm": "unknown",
        "expected_message": "pass",
        "source_snapshot": "unknown",
    }


def test_policy_on_lets_the_owner_amend_a_waiting_contract(brain: AppState) -> None:
    tid, _slugs = team_only(brain, [PLAN, "viết", "Tổng hợp"])
    brain.teams.quality.set_policy(
        tid, {"enabled": True, "limit_migration": "retain"}, actor="trung"
    )
    job_id = give(brain, tid)
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    write(brain, "out/bai.md", "Giới thiệu Eve")()
    crit = [{"kind": "file_contains", "path": "out/bai.md", "must_contain": ["Eve"]}]
    view = brain.teams.acceptance.set(tid, job_id, crit, 2, actor="trung")
    assert view is not None
    assert (view["origin"], view["contract_version"]) == ("owner", 2)
    assert view["criteria"][0]["kind"] == "file_contains"
    assert job_row(brain, job_id) == ("blocked", acc.CHECKING)
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")


def test_observe_lets_owner_jobs_run_past_the_old_turn_limit(brain: AppState) -> None:
    tid, _slugs = team_only(brain, [PLAN, "viết", "Tổng hợp"])
    team = brain.teams.get(tid)
    brain.teams.update(tid, team.rev, caps={"task_turns": 1}, actor="trung")
    q = brain.teams.quality
    q.set_policy(tid, {"enabled": True, "limit_migration": "observe"}, actor="trung")
    job_id = give(brain, tid)
    with brain.db.session() as session:
        job = session.get(TeamJob, job_id)
        assert job is not None
        assert q.job_caps(session, job, {"task_turns": 1})["task_turns"] is None
        job.opened_by = "agent:x"  # a coordinator's own job keeps the limit
        assert q.job_caps(session, job, {"task_turns": 1})["task_turns"] == 1
    team = brain.teams.get(tid)
    brain.teams.update(tid, team.rev, name="Khác", caps=dict(team.caps), actor="trung")
    assert q.policy(tid)["explicit_caps"] == []  # the dialog sends every limit unchanged
    team = brain.teams.get(tid)
    brain.teams.update(tid, team.rev, caps={"task_turns": 3}, actor="trung")
    assert q.policy(tid)["explicit_caps"] == ["task_turns"]
    with brain.db.session() as session:
        job = session.get(TeamJob, job_id)
        assert job is not None
        assert q.job_caps(session, job, {"task_turns": 3})["task_turns"] == 3


def test_acceptance_writes_the_reward_signal_once(brain: AppState) -> None:
    crit = [{"kind": "file_exists", "path": "out/bai.md"}]
    answers: list[Any] = [PLAN, None, "Tổng hợp"]
    _tid, job_id, slugs = setup(brain, answers, crit)
    answers[1] = write(brain, "out/bai.md", "bài")
    drain(brain)
    assert job_row(brain, job_id) == ("done", "")
    ref = f"acceptance:{_tid}:{job_id}:1:objective_pass"
    # 0.8 to the parts (capped 0.6), the rest to who wrote the summary; value +0.5, w 0.8.
    assert signals(brain) == [(slugs[1], ref, 0.5, 0.48), (slugs[0], ref, 0.5, 0.32)]


def test_a_final_failure_and_an_owner_accept_are_signals_too(brain: AppState) -> None:
    crit = [{"kind": "file_exists", "path": "out/khong-co.md"}]
    tid, job_id, slugs = setup(brain, [PLAN, "viết", "Tổng hợp"], crit, fix_rounds=0)
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.FAILED)
    assert [s[1] for s in signals(brain)] == [f"acceptance:{tid}:{job_id}:1:objective_fail"] * 2
    assert all(s[2] == -0.5 for s in signals(brain))
    assert pulse.attribute("L", ["a", "b"]) == {"a": 0.4, "b": 0.4, "L": 0.2}
    crit2 = [{"kind": "owner_confirm"}]
    brain.teams.acceptance.set(tid, job_id, crit2, 0, actor="trung")
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    got = brain.teams.acceptance.decide(
        tid, job_id, "accept", revision=1, round_=2, decision_key="s-000001", actor="trung"
    )
    assert got["ok"]
    accepted = [s for s in signals(brain) if s[1].endswith(":accept")]
    assert {s[0] for s in accepted} == set(slugs)
    assert all(s[2] == 0.6 for s in accepted)


def test_quality_routes_are_owner_only(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    state.init_vault()
    tid, _slugs = team_only(state, [PLAN, "viết", "Tổng hợp"])
    url = f"/api/teams/{tid}/quality"
    assert client.get(url).status_code == 401
    h = {"X-CSRF-Token": login(client, owner_secret)}
    got = client.get(url).json()
    assert got["policy"]["enabled"] is False
    assert got["template"] is None
    pol = f"/api/teams/{tid}/quality-policy"
    assert client.put(pol, json={"enabled": True}).status_code in (401, 403)
    res = client.put(pol, json={"enabled": True}, headers=h)
    assert res.status_code == 422
    assert res.json()["error"]["details"]["error"] == "limit_migration_required"
    res = client.put(pol, json={"enabled": True, "limit_migration": "observe"}, headers=h)
    assert res.status_code == 200
    assert res.json()["policy"]["limit_migration"] == "observe"
    tpl = f"/api/teams/{tid}/acceptance-template"
    body: dict[str, Any] = {"expected_version": 0, "criteria": [{"kind": "owner_confirm"}]}
    assert client.put(tpl, json=body, headers=h).json()["template"]["version"] == 1
    res = client.put(tpl, json=body, headers=h)
    assert res.status_code == 409
    bad = {"expected_version": 1, "criteria": [{"kind": "file_exists", "path": "/etc/x"}]}
    assert client.put(tpl, json=bad, headers=h).status_code == 422
    assert client.get(f"/api/teams/{tid}/jobs/99/usage").status_code == 404


def test_amending_a_review_without_a_result_message_checks_again(brain: AppState) -> None:
    tid, _slugs = team_only(brain, [PLAN, "viết", "Tổng hợp"])
    brain.teams.quality.set_policy(
        tid, {"enabled": True, "limit_migration": "retain"}, actor="trung"
    )
    job_id = give(brain, tid)
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    with brain.db.session() as session:
        row = session.get(TeamAcceptance, job_id)
        assert row is not None
        row.result_message_id = None  # review M2: a result of an edited-away revision
    brain.teams.acceptance.set(tid, job_id, [{"kind": "owner_confirm"}], 1, actor="trung")
    assert job_row(brain, job_id) == ("blocked", acc.CHECKING)
    drain(brain)
    assert job_row(brain, job_id) == ("blocked", acc.REVIEW)
    view = brain.teams.acceptance.view(tid, job_id)
    assert view is not None
    assert view["waiting"]
