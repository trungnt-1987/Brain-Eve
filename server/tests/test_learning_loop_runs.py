# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The improvement loop with a sealed verdict and "Cải tiến" a skill (v0.0.3 Đợt 5, 5G H7)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from eve.core.errors import ConflictError
from eve.learning import loop as lp
from eve.learning.skill_runs import SkillRunError, check, parse_examples, split_cases
from eve.state import AppState

RULE = "Luôn viết hoa tên thành phố."


def _cases(n_tuning: int = 4, n_sealed: int = 12) -> list[lp.Case]:
    out = [
        lp.Case(f"t{i}", f"ft{i}", "tuning", f"thanh pho so {i}", f"T{i}") for i in range(n_tuning)
    ]
    out += [
        lp.Case(f"q{i}", f"fq{i}", "qualification", f"kin {i}", f"Q{i}") for i in range(n_sealed)
    ]
    return out


async def _grade(case: lp.Case, output: str) -> lp.Grade:
    ok = output == str(case.answer)
    return lp.Grade(ok, 1.0 if ok else 0.0, "ok" if ok else "sai")


def test_sign_test_and_text_extraction() -> None:
    assert lp.sign_test(0, 0) == 1.0
    assert lp.sign_test(8, 0) == pytest.approx(0.0078, abs=1e-4)
    assert lp.extract_text("x <skill>\nMột kỹ năng đủ dài để dùng.\n</skill> y") == (
        "Một kỹ năng đủ dài để dùng."
    )
    with pytest.raises(ValueError, match="skill_not_returned"):
        lp.extract_text("không có thẻ")


def test_loop_helps_only_with_a_sealed_win_and_never_shows_sealed_cases() -> None:
    seen: list[str] = []

    async def solve(text: str, prompt: str) -> str:
        case = next(c for c in _cases() if c.prompt == prompt)
        return str(case.answer) if RULE in text else "sai"

    async def improve(instructions: str) -> str:
        seen.append(instructions)
        return f"<skill>Kỹ năng gốc dài đủ.\n{RULE}</skill>"

    result = asyncio.run(
        lp.Loop(_cases(), solve=solve, improve=improve, check=_grade).run("Kỹ năng gốc dài đủ.")
    )
    assert result.chosen != "base"
    assert result.report["verdict"] == "helped"
    assert result.report["outcomes"]["win"] == 12
    assert all("kin " not in text for text in seen)  # evidence boundary


def test_loop_keeps_the_baseline_without_a_tuning_gain_and_stops_on_outages() -> None:
    async def solve(text: str, prompt: str) -> str:
        return "sai"

    async def same(instructions: str) -> str:
        return "<skill>Kỹ năng gốc dài đủ.</skill>"

    kept = asyncio.run(
        lp.Loop(_cases(), solve=solve, improve=same, check=_grade).run("Kỹ năng gốc dài đủ.")
    )
    assert kept.chosen == "base"
    assert kept.report["verdict"] == "keep_base"

    async def down(text: str, prompt: str) -> str:
        raise RuntimeError("no Model")

    with pytest.raises(lp.EngineUnavailableError):
        asyncio.run(lp.Loop(_cases(), solve=down, improve=same, check=_grade).run("abc" * 10))
    with pytest.raises(ValueError, match="family_in_both_splits"):
        lp.Loop(
            [lp.Case("a", "f", "tuning", "p", 1), lp.Case("b", "f", "qualification", "p", 1)],
            solve=solve,
            improve=same,
            check=_grade,
        )


def test_regression_refuses_helped() -> None:
    base = [
        lp.Rollout("base", f"q{i}", 1, "", i == 0, 1.0 if i == 0 else 0.0, "", 0) for i in range(12)
    ]
    cand = [
        lp.Rollout("c1", f"q{i}", 1, "", i != 0, 0.0 if i == 0 else 1.0, "", 0) for i in range(12)
    ]
    report = lp.paired_report(base, cand)
    assert report["regressions"] == ["q0"]
    assert report["verdict"] == "regression"


def test_examples_split_and_check() -> None:
    items = [{"prompt": f"p{i}", "expected": {"a": i, "b": [1, 2]}} for i in range(16)]
    cases = split_cases(parse_examples(items))
    assert sum(c.split == "tuning" for c in cases) == 4
    assert sum(c.split == "qualification" for c in cases) == 12
    assert {c.family for c in cases if c.split == "tuning"}.isdisjoint(
        {c.family for c in cases if c.split == "qualification"}
    )
    case = lp.Case("q", "f", "qualification", "p", {"a": 1, "b": [1, 2]})
    assert check(case, 'Đây: ```json\n{"a": 1, "b": [2, 1]}\n```').passed
    half = check(case, '{"a": 2, "b": [1, 2]}')
    assert (half.passed, half.score) == (False, 0.5)
    assert check(lp.Case("x", "f", "tuning", "p", "Hà Nội"), " hà nội ").passed
    with pytest.raises(SkillRunError):
        parse_examples(items[:5])
    with pytest.raises(SkillRunError):
        parse_examples([{"prompt": "x"}] * 13)


def _run_skill(state: AppState, monkeypatch: pytest.MonkeyPatch, *, good: bool) -> dict[str, Any]:
    runs = state.skill_runs
    state.skills.save(
        "dat-ten",
        name="Đặt tên",
        description="Đặt tên thành phố cho đúng chuẩn khi chủ hỏi.",
        body="Kỹ năng gốc dài đủ.",
        actor="t",
    )
    items = [{"prompt": f"thanh pho {i}", "expected": f"T{i}"} for i in range(16)]
    runs.save_examples("dat-ten", items, actor="t")
    monkeypatch.setattr(runs.registry, "route", lambda **kw: ["x"])
    monkeypatch.setattr(runs.registry, "background", lambda *a, **kw: ["x"])

    async def solve(text: str, prompt: str) -> str:
        n = prompt.rsplit(" ", 1)[1]
        return f"T{n}" if RULE in text else "sai"

    async def improve(instructions: str) -> str:
        assert "---" not in instructions.split("## Current skill", 1)[1][:30]
        return f"<skill>Kỹ năng gốc dài đủ.\n{RULE if good else 'Không đổi gì nhiều.'}</skill>"

    monkeypatch.setattr(runs, "_solve", solve)
    monkeypatch.setattr(runs, "_improve", improve)

    async def go() -> dict[str, Any]:
        started = runs.start("dat-ten", actor="t")
        await runs.drain()
        return started

    started = asyncio.run(go())
    return runs.get(started["run_id"])


def test_skill_run_applies_only_a_helped_result_and_undoes(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    state.init_vault()
    run = _run_skill(state, monkeypatch, good=True)
    assert run["state"] == "done"
    assert run["result"]["report"]["verdict"] == "helped"
    status = state.skill_runs.status("dat-ten")
    assert status["runs"][0]["verdict"] == "helped"
    assert "expected" not in json.dumps(status)
    out = state.skill_runs.apply(run["run_id"], actor="t")
    assert out["applied"]
    text = (state.brain.root / "skills/dat-ten/SKILL.md").read_text(encoding="utf-8")
    assert RULE in text
    assert text.startswith("---\n")
    assert "Đặt tên thành phố" in text  # the frontmatter is the skill's own
    state.skill_runs.undo(run["run_id"], actor="t")
    assert RULE not in (state.brain.root / "skills/dat-ten/SKILL.md").read_text(encoding="utf-8")
    # applying again after the undo never claims success without writing
    with pytest.raises(SkillRunError):
        state.skill_runs.apply(run["run_id"], actor="t")


def test_skill_run_without_gain_has_nothing_to_apply_and_one_run_at_a_time(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    state.init_vault()
    run = _run_skill(state, monkeypatch, good=False)
    assert run["result"]["chosen"] == "base"
    with pytest.raises(SkillRunError):
        state.skill_runs.apply(run["run_id"], actor="t")
    state.skills.save(
        "khong-vi-du",
        name="Không ví dụ",
        description="Một kỹ năng chưa có tệp ví dụ để chạy thử.",
        body="Nội dung đủ dài.",
        actor="t",
    )
    with pytest.raises(SkillRunError, match=r"examples\.json"):
        state.skill_runs.start("khong-vi-du", actor="t")
    busy = dict(run, run_id="ilr_" + "0" * 24, state="running")
    state.skill_runs._live.add(busy["run_id"])
    state.skill_runs._save(busy)
    with pytest.raises(ConflictError):
        state.skill_runs.start("dat-ten", actor="t")
