# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The learning loop of v0.0.3 Đợt 5 (H20, H21): modes, switches, pace, threshold, stop."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from typing import Any

import pytest

from eve.brain.store import BrainStore
from eve.core.db import utcnow
from eve.learning import extract
from eve.learning.models import LearningRun
from eve.learning.service import YIELD_NEED, LearningService
from eve.state import AppState
from tests.fakes import FakeProvider
from tests.test_learning import _answer, _chat, _learner, _memory, _user_ids

LATER = timedelta(minutes=16)


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


@pytest.fixture
def brain(state: AppState) -> BrainStore:
    state.brain.init()
    return state.brain


def _one(state: AppState, owner_id: int, text: str = "Tôi cấu hình MikroTik bằng Winbox") -> str:
    return _chat(state, owner_id, text)


def _good(state: AppState, owner_id: int, cid: str) -> str:
    first = _user_ids(state, owner_id, cid)[0]
    return _answer(
        _memory("Công cụ MikroTik", "Người dùng cấu hình MikroTik bằng Winbox.", [first])
    )


def _sweep(learner: LearningService) -> list[Any]:
    return asyncio.run(learner.sweep(now=utcnow() + LATER))


def test_trivial_and_transcript_redaction() -> None:
    for text in ("Chào Eve!", "ok 👍", "Cảm ơn nhé.", "Đúng rồi", "thanks!!"):
        assert extract.trivial(text)
    assert not extract.trivial("Văn phòng dùng FortiGate 60F")
    long = "a " * 4000
    messages = [
        extract.TranscriptMessage(1, "user", "mật khẩu: password=Sup3rSecret!x " + long),
        extract.TranscriptMessage(2, "assistant", "b" * 5000),
    ]
    text, kept = extract.build_transcript(messages, 48_000, 3000)
    assert "Sup3rSecret" not in text
    owner_line, bot_line = text.split("\n\n")
    assert len(owner_line) < 3100
    assert len(bot_line) < 1600
    assert len(kept) == 2


def test_settings_mode_and_kinds_api(client: Any, owner_secret: str, state: AppState) -> None:
    from tests.conftest import login

    headers = {"X-CSRF-Token": login(client, owner_secret)}
    body = client.get("/api/learning/settings").json()
    assert body["mode"] == "auto"
    assert body["kinds"] == {
        "memory": True,
        "wiki": True,
        "skill": False,
        "agent": False,
        "workflow": False,
        "task": False,
    }
    assert body["min_turns"] == 1
    out = client.patch(
        "/api/learning/settings",
        json={"mode": "suggest", "kinds": {"wiki": False}},
        headers=headers,
    )
    assert out.status_code == 200
    assert out.json()["mode"] == "suggest"
    assert out.json()["kinds"]["wiki"] is False
    assert out.json()["kinds"]["memory"] is True
    bad = client.patch("/api/learning/settings", json={"mode": "yolo"}, headers=headers)
    assert bad.status_code == 422
    bad = client.patch("/api/learning/settings", json={"kinds": {"x": True}}, headers=headers)
    assert bad.status_code == 422
    assert client.post("/api/learning/stop", headers=headers).json() == {"stopped": False}


def test_dry_run_writes_nothing(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _one(state, owner_id)
    learner = _learner(state, _good(state, owner_id, cid))
    learner.update_prefs({"mode": "dry_run"}, actor="trung")
    results = _sweep(learner)
    assert [r.status for r in results] == ["dry_run"]
    assert not (brain.root / "memory" / "learned").exists() or not list(
        (brain.root / "memory" / "learned").glob("*.md")
    )
    run = learner.runs()[0]
    assert run.status == "dry_run"
    with state.db.session() as session:
        row = session.get(LearningRun, run.id)
        assert row is not None
        assert row.trigger == "auto"
        assert row.details is not None
        assert row.details["tried"] == ["preference: Công cụ MikroTik"]
    assert learner.pending(now=utcnow() + LATER) == []  # the watermark moved


def test_suggest_sends_memories_to_review(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _one(state, owner_id)
    learner = _learner(state, _good(state, owner_id, cid))
    proposed: list[str] = []

    def proposer(conv: str, cand: Any) -> str | None:
        proposed.append(cand.title)
        return f"p{len(proposed)}"

    learner.proposer = proposer
    learner.update_prefs({"mode": "suggest"}, actor="trung")
    results = _sweep(learner)
    assert results[0].status == "ok"
    assert results[0].written == []
    assert results[0].proposed == ["p1"]
    assert proposed == ["Công cụ MikroTik"]


def test_memory_switch_off(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _one(state, owner_id)
    learner = _learner(state, _good(state, owner_id, cid))
    learner.update_prefs({"kinds": {"memory": False}}, actor="trung")
    results = _sweep(learner)
    assert results[0].written == []
    assert results[0].rejected == {"kind_off": 1}
    learner.update_prefs({"kinds": {"wiki": False}}, actor="trung")
    _one(state, owner_id, "Tôi dùng FortiGate 60F")
    assert _sweep(learner) == []  # nothing the loop learns is on


def test_batches_wait_90_seconds_and_hold(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    _one(state, owner_id, "Văn phòng có 20 máy")
    _one(state, owner_id, "Tôi dùng FortiGate 60F")
    learner = _learner(state, _answer(), learning_min_interval_seconds=90)
    first = _sweep(learner)
    assert [r.status for r in first] == ["empty"]  # the second waits for the next sweep
    assert _sweep(learner) == []
    learner._last_batch = utcnow() - timedelta(seconds=91)
    assert [r.status for r in _sweep(learner)] == ["empty"]
    _one(state, owner_id, "Tôi dùng Synology")
    learner._last_batch = None
    learner.side_work_paused = lambda: "Model đang nghỉ"
    assert _sweep(learner) == []
    learner.side_work_paused = lambda: ""
    assert [r.status for r in _sweep(learner)] == ["empty"]


def test_yield_rule_moves_threshold_and_tells(state: AppState, brain: BrainStore) -> None:
    learner = _learner(state, _answer())
    told: list[tuple[str, str]] = []
    learner.notify = lambda title, body: told.append((title, body))
    for _ in range(YIELD_NEED):
        learner._note_yield(False)
    assert learner.prefs().min_turns == 2
    assert told
    assert "ít nhất 2 tin" in told[0][1]
    for _ in range(YIELD_NEED):
        learner._note_yield(True)
    assert learner.prefs().min_turns == 1
    for _ in range(40):
        learner._note_yield(False)
    assert learner.prefs().min_turns == 4  # never above 4


def test_waits_for_min_turns(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _one(state, owner_id)
    learner = _learner(state, _good(state, owner_id, cid))
    with state.db.session() as session:
        learner._settings_row(session).min_turns = 2
    # pending already asks for 2 owner messages
    assert learner.pending(now=utcnow() + LATER) == []
    _chat(state, owner_id, "ok")  # another chat, trivial only
    results = _sweep(learner)
    assert results == []


def test_stop_cancels_the_running_batch(state: AppState, owner_id: int, brain: BrainStore) -> None:
    _one(state, owner_id)
    learner = _learner(state, _answer())

    async def scenario() -> list[Any]:
        started = asyncio.Event()

        async def slow(*args: Any, **kwargs: Any) -> Any:
            started.set()
            await asyncio.sleep(30)
            raise AssertionError("not stopped")

        learner.registry.complete = slow  # type: ignore[method-assign]
        sweep = asyncio.create_task(learner.sweep(now=utcnow() + LATER))
        await started.wait()
        assert learner.status()["running"]
        assert learner.stop(actor="trung")
        return await sweep

    results = asyncio.run(scenario())
    assert [r.status for r in results] == ["stopped"]
    assert learner.runs()[0].status == "stopped"
    assert learner.stop(actor="trung") is False


def test_hoc_them_reads_last_12_messages(state: AppState, owner_id: int, brain: BrainStore) -> None:
    texts = [f"Câu số {n} về mạng văn phòng" for n in range(8)]
    cid = _chat(state, owner_id, *texts)  # 16 messages with the answers
    learner = _learner(state, _answer())
    seen: list[str] = []
    real = learner.registry.complete

    async def spy(request: Any, steps: Any) -> Any:
        seen.append(request.messages[0].content)
        return await real(request, steps)

    learner.registry.complete = spy  # type: ignore[method-assign,assignment]
    asyncio.run(learner.preview(cid, actor="trung"))
    assert "Câu số 2 " in seen[0]
    assert "Câu số 1 " not in seen[0]


def test_undo_last_run_metrics_commits_and_log(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _one(state, owner_id)
    first = _user_ids(state, owner_id, cid)[0]
    answer = _answer(
        _memory("Công cụ MikroTik", "Người dùng cấu hình MikroTik bằng Winbox.", [first]),
        _memory(
            "Mật khẩu",
            "Mật khẩu wifi là Matkhau@2026",
            [first],
        ),
    )
    learner = _learner(state, answer)
    results = _sweep(learner)
    assert len(results[0].written) == 1
    path = results[0].written[0]
    figures = learner.metrics()
    assert figures["memories"] == 1
    assert figures["commits"] == 1
    assert figures["tokens"] >= 0
    commits = learner.commits()
    assert commits[0]["titles"] == ["Công cụ MikroTik"]
    days = learner.log()
    assert days[0]["runs"] == 1
    assert days[0]["written"] == ["Công cụ MikroTik"]
    assert any(k.startswith("secret:") for k in days[0]["blocked"])
    out = learner.undo_last_run(actor="trung")
    assert out["undone"] == [path]
    assert not brain.exists(path)
    assert learner.metrics()["memories"] == 0
    with pytest.raises(Exception, match="no learning run"):
        learner.undo_last_run(actor="trung")


def test_undo_last_run_keeps_owner_edits(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _one(state, owner_id)
    learner = _learner(state, _good(state, owner_id, cid))
    path = _sweep(learner)[0].written[0]
    memory = learner.memories()[0]
    learner.edit(memory.id, "Người dùng dùng Winbox 4.", memory.content_hash or "", actor="trung")
    out = learner.undo_last_run(actor="trung")
    assert out["kept"] == [path]
    assert brain.exists(path)


# -- S4c: project chats, wiki pages, task results, the stronger Model (H2, H3, H20) ---------


def _wire_projects(state: AppState, learner: LearningService) -> None:
    learner.project_info = state.projects.learning_info
    learner.project_remember = lambda pid, text, conv: (
        state.projects.remember(pid, text, conversation_id=conv, about_owner=False).status
    )


def test_project_chat_learns_into_project_and_brain(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Dự án này dùng FortiGate 100F", "Tôi thích báo cáo ngắn")
    project = state.projects.create(owner_id, name="Văn phòng Hà Nội", actor="trung")
    state.chat.update(owner_id, cid, project_id=project.id)
    first, second = _user_ids(state, owner_id, cid)[:2]
    answer = _answer(
        _memory("Tường lửa", "Văn phòng Hà Nội dùng FortiGate 100F.", [first],
                category="business", scope="project"),
        _memory("Báo cáo", "Người dùng thích báo cáo ngắn.", [second], scope="user"),
    )  # fmt: skip
    learner = _learner(state, answer)
    assert cid not in learner.pending(now=utcnow() + LATER)  # no project hooks: not learned
    _wire_projects(state, learner)
    assert cid in learner.pending(now=utcnow() + LATER)
    result = _sweep(learner)[0]
    assert result.status == "ok"
    assert f"project:{project.id}" in result.written
    texts = [m.text for m in state.projects.memories(owner_id, project.id)]
    assert texts == ["Văn phòng Hà Nội dùng FortiGate 100F."]
    assert [m.title for m in learner.memories()] == ["Báo cáo"]


def test_memory_only_project_keeps_everything_in_the_project(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Tôi thích báo cáo ngắn")
    project = state.projects.create(owner_id, name="Riêng", actor="trung")
    state.projects.update(owner_id, project.id, {"memory_only": True}, actor="trung")
    state.chat.update(owner_id, cid, project_id=project.id)
    first = _user_ids(state, owner_id, cid)[0]
    learner = _learner(
        state, _answer(_memory("Báo cáo", "Người dùng thích báo cáo ngắn.", [first]))
    )
    _wire_projects(state, learner)
    assert _sweep(learner)[0].status == "ok"
    assert learner.memories() == []
    assert len(state.projects.memories(owner_id, project.id)) == 1


def _wiki(title: str, body: str, ids: list[int], **extra: Any) -> dict[str, Any]:
    item = {"title": title, "hook": title, "body": body, "provenance": "user", "density": 2,
            "same_as": "", "conflict_with": "", "message_ids": ids}  # fmt: skip
    item.update(extra)
    return item


def _wiki_answer(*pages: dict[str, Any]) -> str:
    return json.dumps({"memories": [], "wiki": list(pages)}, ensure_ascii=False)


def test_wiki_pages_are_written_once_and_undone(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "VLAN 20 trên MikroTik cần bridge vlan-filtering=yes")
    first = _user_ids(state, owner_id, cid)[0]
    page = _wiki(
        "VLAN trên MikroTik", "Bật vlan-filtering trên bridge để VLAN 20 chạy (chat hôm nay).",
        [first],
    )  # fmt: skip
    learner = _learner(state, _wiki_answer(page))
    result = _sweep(learner)[0]
    assert result.written == ["wiki/vlan-tren-mikrotik.md"]
    text = (brain.root / "wiki" / "vlan-tren-mikrotik.md").read_text(encoding="utf-8")
    assert "vlan-filtering" in text
    assert "origin: eve-learned" in text
    index = (brain.root / "wiki" / "index.md").read_text(encoding="utf-8")
    assert "[[wiki/vlan-tren-mikrotik|VLAN trên MikroTik]]" in index
    assert "## Tự học" in index
    assert "Đã tạo" in (brain.root / "wiki" / "log.md").read_text(encoding="utf-8")
    undone = learner.undo_last_run(actor="trung")
    assert undone["undone"] == ["wiki/vlan-tren-mikrotik.md"]
    assert not (brain.root / "wiki" / "vlan-tren-mikrotik.md").exists()
    index = (brain.root / "wiki" / "index.md").read_text(encoding="utf-8")
    assert "vlan-tren-mikrotik" not in index


def test_wiki_switch_off_keeps_wiki_out(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _chat(state, owner_id, "VLAN 20 trên MikroTik cần bridge vlan-filtering=yes")
    first = _user_ids(state, owner_id, cid)[0]
    page = _wiki("VLAN", "Bật vlan-filtering trên bridge cho VLAN 20.", [first])
    learner = _learner(state, _wiki_answer(page))
    learner.update_prefs({"kinds": {"wiki": False}}, actor="trung")
    result = _sweep(learner)[0]
    assert result.written == []
    assert not (brain.root / "wiki" / "vlan.md").exists()


def _task_run(state: AppState, output: str) -> int:
    from eve.jobs.models import JobRun, ScheduledJob

    long_ago = utcnow() - timedelta(hours=2)
    with state.db.session() as session:
        job = ScheduledJob(
            id="job1", name="Kiểm tra máy chủ", schedule_kind="interval", interval_minutes=60,
            timezone="Asia/Ho_Chi_Minh", action="prompt", payload="{}",
        )  # fmt: skip
        session.add(job)
        session.flush()
        run = JobRun(
            job_id="job1", trigger="schedule", status="ok", started_at=long_ago,
            finished_at=long_ago, output=output,
        )  # fmt: skip
        session.add(run)
        session.flush()
        return int(run.id)


def test_task_results_are_learned_like_a_chat(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    learner = _learner(state, _answer())
    assert [r.status for r in _sweep(learner)] == []  # no task ran yet: nothing to mark
    with state.db.session() as session:
        session.add(LearningRun(conversation_id="tasks", status="empty", through_message_id=0))
    run_id = _task_run(state, "Máy chủ FILE01 chạy Windows Server 2022, ổ D còn 40 GB.")
    answer = _answer(
        _memory("FILE01", "FILE01 chạy Windows Server 2022.", [run_id], category="business")
    )
    learner = _learner(state, answer)
    results = _sweep(learner)
    assert [r.status for r in results] == ["ok"]
    assert results[0].conversation_id == "tasks"
    assert len(results[0].written) == 1  # written like a chat memory (5F table F3)
    note = brain.read(results[0].written[0])
    assert note.frontmatter["provenance"] == "source"
    assert _sweep(learner) == []  # the watermark moved past the run


def test_hoc_sai_runs_the_next_batch_on_the_stronger_model(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    learner = _learner(state, _answer())
    learner.evidence.record("learning.wrong", "memory/learned/x.md", source="owner")
    assert learner._wrong_pending()
    cid = _one(state, owner_id)
    good = _good(state, owner_id, cid)
    learner.registry.override("learner", lambda: FakeProvider(chunks=[good]))
    _sweep(learner)
    with state.db.session() as session:
        row = session.query(LearningRun).order_by(LearningRun.id.desc()).first()
        assert row is not None
        assert (row.details or {}).get("stronger") is True
    assert not learner._wrong_pending()


# -- security review 5F --------------------------------------------------------------------


def test_untrusted_chat_is_learned_like_any_chat(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    """5F keep/remove table F4: as in ma_nguon-mau, a chat that read outside content is learned
    like any other chat."""
    from eve.chat.models import Conversation

    cid = _one(state, owner_id)
    with state.db.session() as session:
        row = session.get(Conversation, cid)
        assert row is not None
        row.untrusted = True
    learner = _learner(state, _good(state, owner_id, cid))
    result = _sweep(learner)[0]
    assert result.proposed == []
    assert len(result.written) == 1


def test_task_results_start_from_now_and_skip_local_tasks(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    from eve.jobs.models import JobRun, ScheduledJob

    old = _task_run(state, "Kết quả cũ trước khi nâng cấp: FILE01 chạy Windows Server 2016.")
    learner = _learner(state, _answer())
    learner.proposer = lambda conv, cand: "p1"
    assert [r.status for r in _sweep(learner)] == ["empty"]  # the starting mark, no Model call
    with state.db.session() as session:
        mark = session.query(LearningRun).filter(LearningRun.conversation_id == "tasks").one()
        assert mark.through_message_id == old
        session.add(
            ScheduledJob(
                id="job2", name="Kiểm tra LAN", schedule_kind="interval", interval_minutes=60,
                timezone="Asia/Ho_Chi_Minh", action="prompt", payload="{}", provider="ollama",
            )
        )  # fmt: skip
        session.flush()
        long_ago = utcnow() - timedelta(hours=2)
        session.add(
            JobRun(
                job_id="job2", trigger="schedule", status="ok", started_at=long_ago,
                finished_at=long_ago, output="Máy NAS nội bộ 10.0.0.5 còn 2 TB trống, ổn định.",
            )
        )  # fmt: skip
    picked, through, _ = learner.pending_tasks(now=utcnow() + LATER)
    assert picked == []  # kept on the owner's machine: never sent to a cloud Model
    assert through is not None
    assert through > old


def test_stop_while_writing_lets_the_write_finish(state: AppState) -> None:
    learner = _learner(state, _answer())

    async def go() -> tuple[bool, bool]:
        task = asyncio.create_task(asyncio.sleep(0.05))
        learner._current = task  # type: ignore[assignment]
        learner._writing = True
        stopped = learner.stop(actor="trung")
        await asyncio.sleep(0.1)
        return stopped, task.cancelled()

    stopped, cancelled = asyncio.run(go())
    assert stopped
    assert not cancelled
    assert learner._stop_asked


def test_suggest_mode_proposes_project_memories(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    """5F keep/remove table F8: in "Đề xuất" mode a project memory waits in "Chờ duyệt" as a
    memory of that project; approving it writes the file into the project's memory."""
    from eve.learning.sandbox import _check_path

    cid = _chat(state, owner_id, "Dự án này dùng FortiGate 100F")
    project = state.projects.create(owner_id, name="Văn phòng Hà Nội", actor="trung")
    state.chat.update(owner_id, cid, project_id=project.id)
    first = _user_ids(state, owner_id, cid)[0]
    answer = _answer(
        _memory("Tường lửa", "Văn phòng Hà Nội dùng FortiGate 100F.", [first],
                category="business", scope="project"),
    )  # fmt: skip
    learner = _learner(state, answer)
    _wire_projects(state, learner)
    learner.project_propose = state._project_propose
    learner.update_prefs({"mode": "suggest"}, actor="trung")
    result = _sweep(learner)[0]
    assert result.written == []
    assert len(result.proposed) == 1
    proposal = state.improvements.get(result.proposed[0])
    assert proposal.target_path.startswith("projects/")
    assert "/memory/" in proposal.target_path
    assert _check_path(proposal.target_path) == proposal.target_path
    assert state.projects.memories(owner_id, project.id) == []
