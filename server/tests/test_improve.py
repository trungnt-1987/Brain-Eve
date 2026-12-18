# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_improve``: Eve changes its own files on the owner's word (v0.0.3 Đợt 5, H18, H19)."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from eve.learning import improve
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import reply

CTX = ToolContext(actor="trung", user_id=1, conversation_id="c1")
AGENT = "agents/tro-ly.md"
AGENT_TEXT = "---\nname: Trợ lý\n---\nBạn là trợ lý kế toán.\n"


@pytest.fixture
def owner(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    state.brain.init()
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


def call(state: AppState, args: dict[str, Any], ctx: ToolContext = CTX) -> Any:
    return asyncio.run(
        state.tooling.hub.call(ToolCall("1", "eve_improve", args), ctx, Mode.SAFE, None)
    )


def _text(path: str, state: AppState) -> str:
    return (state.brain.root / path).read_text(encoding="utf-8")


def test_level_and_refused_callers(state: AppState, owner: int) -> None:
    tools = {t.name: t for t in state.tooling.hub.tools(Mode.FULL)}
    assert tools["eve_improve"].level.value == "safe"
    assert tools["eve_improve"].guard_tainted
    out = call(state, {"op": "status"}, ToolContext(actor="chatbot:b1", user_id=None))
    assert out.status == "error"
    team = ToolContext(actor="team:t1", user_id=None, conversation_id="team:t1:job:j1")
    assert call(state, {"op": "status"}, team).status == "ok"
    for op in ("undo", "history", "report", "update"):
        assert call(state, {"op": op, "id": 1}, team).status == "error"
    status = call(state, {"op": "status"})
    assert status.status == "ok"
    assert "agents/<slug>.md" in status.text


def test_save_edit_history_and_undo(state: AppState, owner: int) -> None:
    created = call(
        state, {"op": "save", "path": AGENT, "content": AGENT_TEXT, "reason": "tạo trợ lý"}
    )
    assert created.status == "ok"
    assert "#1" in created.text
    assert _text(AGENT, state) == AGENT_TEXT
    edited = call(
        state,
        {
            "op": "save",
            "path": AGENT,
            "edits": [{"old": "kế toán", "new": "kế toán thuế"}],
            "reason": "rõ vai",
        },
    )
    assert "#2" in edited.text
    assert "kế toán thuế" in _text(AGENT, state)
    same = call(state, {"op": "save", "path": AGENT, "content": _text(AGENT, state)})
    assert "không đổi" in same.text
    history = call(state, {"op": "history"})
    assert history.text.splitlines()[0].startswith("#2")
    undone = call(state, {"op": "undo", "id": 2})
    assert "#3" in undone.text
    assert _text(AGENT, state) == AGENT_TEXT
    again = call(state, {"op": "undo", "id": 2})
    assert again.status == "error"
    assert "already undone" in again.text
    gone = call(state, {"op": "undo", "id": 1})
    assert gone.status == "ok"
    assert not (state.brain.root / AGENT).exists()


def test_paths_validation_and_secrets(state: AppState, owner: int) -> None:
    bad: list[dict[str, Any]] = [
        {"path": "notes/x.md", "content": "a"},
        {"path": "../x.md", "content": "a"},
        {"path": "agents/.x.md", "content": "a"},
        {"path": "skills/SKILL.md", "content": "a"},
        {"path": "skills/s/SKILL.md", "content": "---\nname: s\n---\nbody"},
        {"path": AGENT, "content": "   "},
        {"path": AGENT, "content": "---\nname: [x\n---\nb"},
        {"path": AGENT, "content": "key sk-ant-api03-" + "A" * 90},
        {"path": AGENT, "content": "a", "edits": [{"old": "a", "new": "b"}]},
        {"path": AGENT, "edits": [{"old": "a", "new": "b"}]},
    ]
    for args in bad:
        out = call(state, {"op": "save", **args})
        assert out.status == "error", args
    assert not list(state.brain.root.glob("agents/*.md"))
    ok = call(
        state,
        {
            "op": "save",
            "path": "skills/tom-tat/SKILL.md",
            "content": "---\nname: tom-tat\ndescription: Tóm tắt văn bản\n---\nLàm thế này.\n",
        },
    )
    assert ok.status == "ok"


def test_marks_kept_and_tainted_chat_marks_untrusted(state: AppState, owner: int) -> None:
    state.brain.apply(
        {"skills/web/SKILL.md": "---\nname: web\ndescription: d\nuntrusted: true\n---\nx\n"},
        message="seed",
    )
    out = call(
        state,
        {
            "op": "save",
            "path": "skills/web/SKILL.md",
            "content": "---\nname: web\ndescription: d\n---\ny\n",
        },
    )
    assert out.status == "ok"
    assert "untrusted: true" in _text("skills/web/SKILL.md", state)
    changes = improve.Improvements(state.brain, state.improve.ledger)
    changes.save(AGENT, content=AGENT_TEXT, edits=None, reason="", actor="trung", untrusted=True)
    assert "untrusted: true" in _text(AGENT, state)
    channel = ToolContext(actor="channel:tg1", user_id=1)
    assert improve.owner_turn(channel)
    assert not improve.owner_turn(ToolContext(actor="eve", user_id=1))
    assert not improve.owner_turn(ToolContext(actor="team:t", user_id=1))


def test_team_step_save_is_only_a_proposal(state: AppState, owner: int) -> None:
    team = ToolContext(actor="team:t1", user_id=None, conversation_id="team:t1:job:j1")
    out = call(
        state, {"op": "save", "path": AGENT, "content": AGENT_TEXT, "reason": "xưng hô"}, team
    )
    assert out.status == "ok"
    assert "Chờ duyệt" in out.text
    assert not (state.brain.root / AGENT).exists()
    proposals = state.improvements.list()
    assert len(proposals) == 1
    assert proposals[0].target_path == AGENT
    chatbot = ToolContext(actor="chatbot:b1", user_id=None)
    refused = call(state, {"op": "save", "path": AGENT, "content": AGENT_TEXT}, chatbot)
    assert refused.status == "error"
    assert len(state.improvements.list()) == 1


def test_unattended_save_makes_a_proposal(state: AppState, owner: int) -> None:
    alone = ToolContext(actor="eve", user_id=None, conversation_id="c9")
    out = call(state, {"op": "save", "path": AGENT, "content": AGENT_TEXT, "reason": "gọn"}, alone)
    assert out.status == "ok"
    assert "Chờ duyệt" in out.text
    assert not (state.brain.root / AGENT).exists()
    proposals = state.improvements.list()
    assert len(proposals) == 1
    assert proposals[0].target_path == AGENT
    loop = call(state, {"op": "save", "path": "loops/x.md", "content": "a"}, alone)
    assert "không sửa gì" in loop.text
    undo = call(state, {"op": "undo", "id": 1}, alone)
    assert "Chờ duyệt" in undo.text or "CHỦ" in undo.text


def test_report_link_and_update(state: AppState, owner: int) -> None:
    out = call(state, {"op": "report", "title": "Lỗi nút Lưu", "body": "Bấm Lưu không được."})
    assert out.status == "ok"
    url = next(w for w in out.text.split() if w.startswith("https://github.com/"))
    parsed = urlparse(url)
    assert parsed.path == "/trungnt-1987/Brain-Eve/issues/new"
    query = parse_qs(parsed.query)
    assert query["title"] == ["Lỗi nút Lưu"]
    assert query["body"][0].startswith("Bấm Lưu không được.")
    assert "Eve v" in query["body"][0]
    long = improve.report_url("o/r", "t", "Bước một rồi bước hai. " * 900)
    assert len(long) <= improve.REPORT_URL_MAX
    with pytest.raises(improve.ImproveError):
        improve.report_url("o/r", "t", "token ghp_" + "a" * 36)
    update = call(state, {"op": "update"})
    assert "KHÔNG có gì được cập nhật" in update.text


def test_receipt_undo_from_chat(client: TestClient, owner_secret: str, state: AppState) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    provider = FakeProvider(
        chunks=["Dạ, em đã sửa."],
        tool=ToolCall("t1", "eve_improve", {"op": "save", "path": AGENT, "content": AGENT_TEXT}),
    )
    state.chat.registry.override("fake", lambda: provider)
    with state.core.db.engine.connect() as conn:
        user_id = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    events = reply(state, user_id, "tạo trợ lý kế toán", provider="fake", actor="trung")
    receipt = next(e for e in events if e["type"] == "receipt")
    assert receipt["label"] == f"Eve đã sửa {AGENT} (#1)"
    conv = events[-1]["conversation_id"]
    answer = state.chat.messages(user_id, conv)[-1]
    assert (answer.meta or {})["receipts"][0]["undo"] == {"kind": "improve", "id": 1}
    url = f"/api/chat/conversations/{conv}/messages/{answer.id}/receipts/0/undo"
    assert client.post(url, headers=headers).status_code == 204
    assert not (state.brain.root / AGENT).exists()
    assert client.post(url, headers=headers).status_code == 409


def test_loops_stay_off_until_the_owner_switches_them_on(state: AppState, owner: int) -> None:
    """Security review 5F #1: an edit never switches a loop on (eve_loop_save saves it off)."""
    loop = "---\nname: Báo cáo\nenabled: true\nmode: draft\ninterval_minutes: 5\n---\nLàm.\n"
    assert call(state, {"op": "save", "path": "loops/bao-cao.md", "content": loop}).status == "ok"
    assert "enabled: false" in _text("loops/bao-cao.md", state)
    state.brain.apply({"loops/bao-cao.md": loop}, message="the owner switched it on")
    edited = loop.replace("Làm.", "Làm kỹ.").replace("enabled: true", "enabled: false")
    assert call(state, {"op": "save", "path": "loops/bao-cao.md", "content": edited}).status == "ok"
    text = _text("loops/bao-cao.md", state)
    assert "Làm kỹ." in text
    assert "enabled: true" in text  # the owner's switch is kept either way


def test_undo_refuses_when_the_file_changed_since(state: AppState, owner: int) -> None:
    """Security review 5F #5: later edits are never thrown away without asking again."""
    assert call(state, {"op": "save", "path": AGENT, "content": AGENT_TEXT}).status == "ok"
    state.brain.apply({AGENT: AGENT_TEXT + "Thêm dòng của người dùng.\n"}, message="owner edit")
    refused = call(state, {"op": "undo", "id": 1})
    assert refused.status == "error"
    assert "edited after change #1" in refused.text
    assert (state.brain.root / AGENT).exists()
    forced = call(state, {"op": "undo", "id": 1, "force": True})
    assert forced.status == "ok"
    assert not (state.brain.root / AGENT).exists()


def test_like_sample_scheduled_turns_and_any_text_file(state: AppState, owner: int) -> None:
    """5F keep/remove table F6: work the owner scheduled counts as the owner, and any text
    file of those folders can be changed (a skill's script), as in ma_nguon-mau."""
    job = ToolContext(actor="eve", user_id=None, conversation_id="job:j1:abc")
    assert improve.owner_turn(job)
    assert not improve.owner_turn(ToolContext(actor="eve", user_id=None, conversation_id="c1"))
    script = "skills/sao-luu/scripts/kiem-tra.py"
    out = call(state, {"op": "save", "path": script, "content": "print('ok')\n"}, job)
    assert out.status == "ok", out.text
    assert _text(script, state) == "print('ok')\n"
    assert call(state, {"op": "undo", "id": 1}, job).status == "ok"
    assert not (state.brain.root / script).exists()
    hidden = call(state, {"op": "save", "path": "skills/.x/a.py", "content": "x"}, job)
    assert hidden.status == "error"
