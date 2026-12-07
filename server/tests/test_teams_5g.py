# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Team lessons and teammates' notes (v0.0.3 Đợt 5, 5G H6, like ma_nguon-mau)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from eve.core.db import utcnow
from eve.state import AppState
from eve.teams.models import TeamPeerFeedback
from eve.teams.peers import PEER_HEADER, PEER_HINT
from tests.test_chat import owner_id
from tests.test_teams import Play, block, brain, drain, no_auto_jobs, team_with

__all__ = ["brain", "owner_id"]


def _agent_messages(brain: AppState, tid: str, slug: str) -> list[int]:
    return [m.id for m in brain.teams.messages(tid) if m.author == f"agent:{slug}"]


def test_team_turn_lessons_go_to_the_team_scope_and_leave_the_answer(brain: AppState) -> None:
    provider = Play(["Đã rõ.\nEVE_LESSON: Tóm tắt yêu cầu trước khi chia việc.\nEVE_RULE: Gọn."])
    tid, slugs = team_with(brain, provider, "Điều phối", "Viết bài")
    no_auto_jobs(brain, tid)
    brain.teams.post(tid, "Chào team", client_msg_id="c-5g00001", actor="t")
    drain(brain)
    said = [m.text for m in brain.teams.messages(tid) if m.author == f"agent:{slugs[0]}"]
    assert said == ["Đã rõ."]
    lessons = brain.lessons.listing(slugs[0])
    assert {(v.text, v.scope) for v in lessons} == {
        ("Tóm tắt yêu cầu trước khi chia việc.", f"team:{tid}"),
        ("Gọn.", f"team:{tid}"),
    }
    assert all(v.source == "self" for v in lessons)
    system = provider.requests[0].system or ""
    assert "Tự học trong nhóm" in system
    assert PEER_HINT in system


def test_no_team_lessons_while_learning_is_paused(brain: AppState) -> None:
    provider = Play(["Ok.\nEVE_LESSON: Một bài học."])
    tid, slugs = team_with(brain, provider, "Điều phối")
    no_auto_jobs(brain, tid)
    brain.persona.learning_on = lambda: False
    brain.teams.post(tid, "Chào", client_msg_id="c-5g00002", actor="t")
    drain(brain)
    assert brain.lessons.listing(slugs[0]) == []
    assert [m.text for m in brain.teams.messages(tid) if m.author.startswith("agent:")] == ["Ok."]
    assert "Tự học trong nhóm" not in (provider.requests[0].system or "")


def test_peer_feedback_is_shown_once_in_the_receivers_next_turn(brain: AppState) -> None:
    provider = Play(["Bản nháp của mình."])
    tid, slugs = team_with(brain, provider, "Điều phối", "Viết bài")
    no_auto_jobs(brain, tid)
    brain.teams.post(tid, "Chào team", client_msg_id="c-5g00003", actor="t")
    drain(brain)
    target = _agent_messages(brain, tid, slugs[0])[0]
    provider.answers = [
        "Góp ý xong."
        + block("peer_feedback", message_id=target, note="Nên  ngắn\nhơn một chút.")
        + block("peer_feedback", message_id=target + 1, note="tin của chính mình")
    ]
    brain.teams.post(tid, "@Viết bài xem giúp", client_msg_id="c-5g00004", actor="t")
    drain(brain)
    with brain.db.session() as session:
        rows = session.query(TeamPeerFeedback).all()
        assert [(r.receiver, r.author, r.author_role, r.note) for r in rows] == [
            (slugs[0], slugs[1], "teammate", "Nên ngắn hơn một chút.")
        ]
    own = [m for m in brain.teams.messages(tid) if m.author == f"agent:{slugs[1]}"][-1]
    assert own.text == "Góp ý xong."
    assert any("không phải tin của đồng đội" in n for n in (own.meta or {}).get("notes", []))
    provider.answers = ["Cảm ơn.", "Lần hai."]
    brain.teams.post(tid, "Sửa lại nhé", client_msg_id="c-5g00005", actor="t")
    drain(brain)
    seen = provider.requests[-1].system or ""
    assert PEER_HEADER in seen
    assert "Nên ngắn hơn một chút." in seen
    assert "(đồng đội)" in seen
    brain.teams.post(tid, "Thêm nữa", client_msg_id="c-5g00006", actor="t")
    drain(brain)
    assert PEER_HEADER not in (provider.requests[-1].system or "")
    with brain.db.session() as session:
        row = session.query(TeamPeerFeedback).one()
        assert row.delivered_turn.startswith("turn:")


def test_peer_feedback_on_a_cancelled_job_is_evidence_and_old_notes_wait_out(
    brain: AppState,
) -> None:
    provider = Play(["Ok."])
    tid, slugs = team_with(brain, provider, "Điều phối", "Viết bài")
    peers = brain.team_runner.peers
    with brain.db.session() as session:
        for i, when in enumerate((utcnow(), utcnow() - timedelta(days=40))):
            session.add(
                TeamPeerFeedback(
                    team_id=tid,
                    receiver=slugs[0],
                    author=slugs[1],
                    author_role="teammate",
                    message_id=1,
                    job_id=None,
                    note=f"ghi chú {i}",
                    nonce=f"n{i}",
                    created_at=when,
                )
            )
        session.add(
            TeamPeerFeedback(
                team_id=tid,
                receiver=slugs[0],
                author=slugs[1],
                message_id=1,
                job_id=999,
                note="việc đã mất",
                nonce="n9",
                untrusted=True,
            )
        )
    text, ids = peers.block(tid, slugs[0], lambda s: s)
    assert "ghi chú 0" in text
    assert "ghi chú 1" not in text
    assert "việc đã mất" not in text
    assert len(ids) == 1
    with brain.db.session() as session:
        gone = session.query(TeamPeerFeedback).filter_by(nonce="n9").one()
        assert (gone.status, gone.evidence_reason) == ("evidence", "late_cancelled")
    brain.lessons.record_self(slugs[0], f"team:{tid}", ["Bài học của team này."], [])
    assert brain.lessons.listing(slugs[0])
    brain.teams.delete(tid, confirm=True, actor="t")
    with brain.db.session() as session:
        assert session.query(TeamPeerFeedback).count() == 0
    assert not [v for v in brain.lessons.listing(slugs[0]) if v.scope == f"team:{tid}"]


def test_lessons_table_lists_every_assistant_with_team_names(
    client: Any, owner_secret: str, state: AppState
) -> None:
    from tests.conftest import login

    state.init_vault()
    brain = state
    provider = Play(["Ok."])
    tid, slugs = team_with(brain, provider, "Điều phối", "Viết bài")
    brain.lessons.add(slugs[0], f"team:{tid}", "Chia việc rõ ràng.", source="self")
    brain.lessons.add(slugs[1], f"dm:{slugs[1]}", "Viết ngắn.", source="self")
    brain.lessons.add(slugs[1], "*", "Luôn ghi nguồn.", source="owner")
    login(client, owner_secret)
    rows = client.get("/api/learning/lessons").json()
    assert {(r["agent_name"], r["where"], r["team_name"], r["text"]) for r in rows} == {
        ("Điều phối", "team", "Marketing", "Chia việc rõ ràng."),
        ("Viết bài", "dm", "", "Viết ngắn."),
        ("Viết bài", "all", "", "Luôn ghi nguồn."),
    }
    only = client.get("/api/learning/lessons", params={"where": "team"}).json()
    assert [r["text"] for r in only] == ["Chia việc rõ ràng."]
    mine = client.get("/api/learning/lessons", params={"agent": slugs[1]}).json()
    assert len(mine) == 2
    assert client.get("/api/learning/lessons", params={"where": "x"}).status_code == 422


def test_team_lessons_are_kept_from_turns_that_read_outside_text(brain: AppState) -> None:
    # Like ma_nguon-mau (table 5G, G3): the owner revokes a bad one in Tự học > Bài học.
    provider = Play(["Đã rõ."])
    tid, slugs = team_with(brain, provider, "Điều phối", "Viết bài")
    brain.team_runner._keep_lessons(tid, slugs[0], ["Đọc kỹ tệp khách gửi."], [], True)
    assert [v.text for v in brain.lessons.listing(slugs[0])] == ["Đọc kỹ tệp khách gửi."]
