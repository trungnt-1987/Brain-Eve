# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""PR8b table, C1: "Học ngay" shows Eve's suggestions with tick boxes. Nothing is written
until the owner chooses; what is not ticked is not learned; closing the list leaves the chat
as it was; a list expires after 15 minutes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from eve.brain.store import BrainStore
from eve.core.db import utcnow
from eve.learning.models import LearningRun
from eve.learning.service import (
    PREVIEW_TTL,
    InvalidChoiceError,
    LearningService,
    PreviewGoneError,
)
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeEngine
from tests.test_learning import _answer, _chat, _learner, _memory, _user_ids


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


@pytest.fixture
def brain(state: AppState) -> BrainStore:
    state.brain.init()
    return state.brain


def _three(state: AppState, owner_id: int) -> tuple[str, LearningService]:
    cid = _chat(
        state,
        owner_id,
        "Anh thích uống trà sen buổi sáng.",
        "Anh làm việc ở Đà Nẵng. Từ nay luôn trả lời anh bằng tiếng Việt.",
    )
    ids = _user_ids(state, owner_id, cid)
    learner = _learner(
        state,
        _answer(
            _memory("Trà", "Anh thích uống trà sen buổi sáng.", [ids[0]]),
            _memory("Nơi làm", "Anh làm việc ở Đà Nẵng.", [ids[1]], confidence=0.6),
            _memory(
                "Ngôn ngữ",
                "Luôn trả lời anh bằng tiếng Việt.",
                [ids[1]],
                category="instruction",
            ),
        ),
        learning_min_confidence=0.5,
    )
    learner.proposer = state.improvements.propose_learned
    return cid, learner


def _run_status(state: AppState, cid: str) -> str:
    with state.db.session() as session:
        run = (
            session.query(LearningRun)
            .filter(LearningRun.conversation_id == cid)
            .order_by(LearningRun.id.desc())
            .first()
        )
        assert run is not None
        return run.status


def _later(minutes: int = 60) -> datetime:
    return utcnow() + timedelta(minutes=minutes)


def test_preview_writes_nothing_and_keep_writes_only_the_ticked(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid, learner = _three(state, owner_id)
    shown = asyncio.run(learner.preview(cid, actor="trung"))
    assert shown.status == "review"
    assert shown.preview_id
    assert [(i.index, i.title, i.category) for i in shown.items] == [
        (0, "Trà", "preference"),
        (1, "Nơi làm", "preference"),
        (2, "Ngôn ngữ", "instruction"),
    ]
    assert shown.items[1].confidence == 0.6
    assert shown.expires_at is not None
    # Nothing in the vault yet, no proposal, and the background sweep leaves the chat alone.
    assert learner.memories() == []
    assert state.improvements.list() == []
    assert _run_status(state, cid) == "review"
    assert cid in learner.pending(now=_later(60))  # the hold is over
    assert cid not in learner.pending(now=_later(12))  # still held
    assert asyncio.run(learner.extract(cid)).status == "busy"

    kept = asyncio.run(learner.keep(shown.preview_id, [2, 0, 0], actor="trung"))
    assert kept.status == "ok"
    assert [m.title for m in learner.memories()] == ["Trà"]
    assert len(kept.proposed) == 1  # the instruction still waits for approval
    assert kept.rejected == {"not_chosen": 1}
    assert _run_status(state, cid) == "ok"
    # Read up to the same message: "Nơi làm", not ticked, does not come back by itself.
    assert cid not in learner.pending(now=_later())
    with pytest.raises(PreviewGoneError):
        asyncio.run(learner.keep(shown.preview_id, [1], actor="trung"))


def test_ticking_nothing_keeps_nothing_and_marks_the_chat_read(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid, learner = _three(state, owner_id)
    shown = asyncio.run(learner.preview(cid, actor="trung"))
    assert shown.preview_id
    kept = asyncio.run(learner.keep(shown.preview_id, [], actor="trung"))
    assert kept.status == "empty"
    assert kept.rejected == {"not_chosen": 3}
    assert learner.memories() == []
    assert cid not in learner.pending(now=_later())
    events = [e for e in state.audit.recent() if e.action == "learning.extract"]
    details = events[0].details or {}
    assert details["chosen"] == 0
    assert details["preview"] is True


def test_closing_the_list_leaves_the_chat_as_it_was(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid, learner = _three(state, owner_id)
    shown = asyncio.run(learner.preview(cid, actor="trung"))
    assert shown.preview_id
    learner.cancel_preview(shown.preview_id, actor="someone-else")  # not theirs: ignored
    assert _run_status(state, cid) == "review"
    learner.cancel_preview(shown.preview_id, actor="trung")
    assert _run_status(state, cid) == "cancelled"
    assert learner.memories() == []
    assert cid in learner.pending(now=_later())
    with pytest.raises(PreviewGoneError):
        asyncio.run(learner.keep(shown.preview_id, [0], actor="trung"))
    learner.cancel_preview(shown.preview_id, actor="trung")  # twice is fine


def test_a_list_expires_after_fifteen_minutes(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid, learner = _three(state, owner_id)
    shown = asyncio.run(learner.preview(cid, actor="trung"))
    assert shown.preview_id
    learner.reset_stale_runs(now=utcnow() + PREVIEW_TTL + timedelta(seconds=1))
    assert _run_status(state, cid) == "expired"
    with pytest.raises(PreviewGoneError):
        asyncio.run(learner.keep(shown.preview_id, [0], actor="trung"))
    assert cid in learner.pending(now=_later())


def test_a_new_ask_replaces_the_open_list(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid, learner = _three(state, owner_id)
    first = asyncio.run(learner.preview(cid, actor="trung"))
    second = asyncio.run(learner.preview(cid, actor="trung"))
    assert first.preview_id
    assert second.preview_id
    assert first.preview_id != second.preview_id
    with pytest.raises(PreviewGoneError):
        asyncio.run(learner.keep(first.preview_id, [0], actor="trung"))
    with pytest.raises(InvalidChoiceError):
        asyncio.run(learner.keep(second.preview_id, [3], actor="trung"))
    with pytest.raises(PreviewGoneError):
        asyncio.run(learner.keep(second.preview_id, [0], actor="someone-else"))
    kept = asyncio.run(learner.keep(second.preview_id, [0], actor="trung"))
    assert kept.written


def test_the_list_leaves_out_what_eve_knows_or_was_told_to_forget(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid, learner = _three(state, owner_id)
    shown = asyncio.run(learner.preview(cid, actor="trung"))
    assert shown.preview_id
    asyncio.run(learner.keep(shown.preview_id, [0, 1], actor="trung"))
    work = next(m for m in learner.memories() if m.title == "Nơi làm")
    learner.delete(work.id, actor="trung")
    # Another chat says both things again: one is known, the other was deleted (H3).
    cid2 = _chat(state, owner_id, "Anh thích uống trà sen buổi sáng.", "Anh làm ở Đà Nẵng.")
    ids = _user_ids(state, owner_id, cid2)
    again = _learner(
        state,
        _answer(
            _memory("Trà sen", "Anh thích uống trà sen buổi sáng.", [ids[0]]),
            _memory("Nơi làm", "Anh làm việc ở Đà Nẵng.", [ids[1]]),
        ),
    )
    result = asyncio.run(again.preview(cid2, actor="trung"))
    assert result.status == "empty"
    assert result.preview_id is None
    assert result.rejected == {"duplicate": 1, "forgotten": 1}
    assert _run_status(state, cid2) == "empty"


def test_preview_api(client: TestClient, owner_secret: str, state: AppState) -> None:
    state.brain.init()
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    with state.core.db.engine.connect() as conn:
        owner = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    cid = _chat(state, owner, "Anh dùng Proxmox 9 cho lab.", "Anh dùng MikroTik ở nhà.")
    first, second = _user_ids(state, owner, cid)
    state.chat.registry.override(
        "fake",
        lambda: FakeEngine(
            chunks=[
                _answer(
                    _memory("Lab", "Lab của anh chạy Proxmox 9.", [first], category="profile"),
                    _memory("Router", "Anh dùng MikroTik ở nhà.", [second], category="profile"),
                )
            ]
        ),
    )
    url = f"/api/learning/extract/{cid}/preview"
    assert client.post(url).status_code == 403  # no CSRF
    missing = "/api/learning/extract/" + "0" * 32 + "/preview"
    assert client.post(missing, headers=headers).status_code == 404
    shown = client.post(url, headers=headers)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["status"] == "review"
    assert [i["title"] for i in body["items"]] == ["Lab", "Router"]
    assert client.get("/api/learning/memories").json() == []
    keep = f"/api/learning/previews/{body['preview_id']}"
    assert client.post(keep, json={"chosen": [0]}).status_code == 403  # no CSRF
    for bad in ({"chosen": ["0"]}, {"chosen": [True]}, {"chosen": [-1]}, {"chosen": [20]},
                {"chosen": list(range(21))}, {"chosen": [0], "extra": 1}, {}):  # fmt: skip
        assert client.post(keep, json=bad, headers=headers).status_code == 422, bad
    out_of_list = client.post(keep, json={"chosen": [5]}, headers=headers)
    assert out_of_list.status_code == 422
    assert out_of_list.json()["error"]["code"] == "invalid_choice"
    done = client.post(keep, json={"chosen": [1]}, headers=headers)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "ok"
    assert done.json()["rejected"] == {"not_chosen": 1}
    assert [m["title"] for m in client.get("/api/learning/memories").json()] == ["Router"]
    gone = client.post(keep, json={"chosen": [0]}, headers=headers)
    assert gone.status_code == 410
    assert gone.json()["error"]["code"] == "preview_expired"
    assert (
        client.post("/api/learning/previews/x", json={"chosen": []}, headers=headers).status_code
        == 422
    )
    assert client.delete(keep).status_code == 403  # no CSRF
    assert client.delete(keep, headers=headers).status_code == 204  # gone already: fine
