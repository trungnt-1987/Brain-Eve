# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M9 PR8b (round 11 H1-H8): the Tự học page's server side. Per-Brain settings (H6), deleted
memories not learned again (H3), notices for proposals and the daily digest (H8), memories
of one chat with its title (H2, H7)."""

from __future__ import annotations

import asyncio
import difflib
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import update

from eve.brain.store import BrainStore
from eve.core import migrate
from eve.jobs.inbox import InboxKind
from eve.jobs.module import channel_text, notice_url
from eve.learning.models import LearnedMemory
from eve.learning.sandbox import _diff_lines
from eve.learning.service import DIGEST_HOUR
from eve.state import AppState
from tests.conftest import login
from tests.test_learning import _answer, _chat, _collect, _learner, _memory, _user_ids

HCM = ZoneInfo("Asia/Ho_Chi_Minh")


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


@pytest.fixture
def brain(state: AppState) -> BrainStore:
    state.brain.init()
    return state.brain


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


# -- settings of this Brain (H6) -------------------------------------------------------------


def test_settings_start_from_the_server_defaults(state: AppState) -> None:
    prefs = state.learning.prefs()
    assert prefs.paused is False
    assert prefs.idle_minutes == state.settings.learning_idle_minutes
    assert prefs.min_confidence == state.settings.learning_min_confidence
    assert prefs.max_per_run == state.settings.learning_max_per_run
    assert prefs.chosen == []
    assert prefs.defaults == {
        "idle_minutes": state.settings.learning_idle_minutes,
        "min_confidence": state.settings.learning_min_confidence,
        "max_per_run": state.settings.learning_max_per_run,
    }


def test_settings_api_changes_only_what_it_names_and_is_audited(
    api: TestClient, state: AppState
) -> None:
    saved = api.patch("/api/learning/settings", json={"paused": True, "max_per_run": 3})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["paused"] is True
    assert body["max_per_run"] == 3
    assert body["idle_minutes"] == state.settings.learning_idle_minutes
    assert body["chosen"] == ["max_per_run"]
    assert body["updated_by"] == "trung"
    # null takes a number back to the server default; the switch stays as it was.
    again = api.patch("/api/learning/settings", json={"max_per_run": None, "paused": None})
    assert again.json()["max_per_run"] == state.settings.learning_max_per_run
    assert again.json()["paused"] is True
    assert api.get("/api/learning/settings").json()["chosen"] == []
    events = [e for e in state.audit.recent() if e.action == "learning.settings"]
    assert [e.details for e in events][::-1] == [
        {"changed": {"paused": [False, True], "max_per_run": [5, 3]}},
        {"changed": {"max_per_run": [3, 5]}},
    ]
    assert all(e.actor == "trung" for e in events)


@pytest.mark.parametrize(
    "body",
    [
        {"paused": "yes"},
        {"paused": 1},
        {"idle_minutes": 0},
        {"idle_minutes": 1441},
        {"idle_minutes": "10"},
        {"min_confidence": 0.3},
        {"min_confidence": 1.0},
        {"max_per_run": 21},
        {"engine": "ollama"},
    ],
)
def test_settings_api_refuses_values_outside_the_ranges(
    api: TestClient, body: dict[str, Any]
) -> None:
    assert api.patch("/api/learning/settings", json=body).status_code == 422


def test_settings_need_a_session_and_the_csrf_token(client: TestClient, owner_secret: str) -> None:
    assert client.get("/api/learning/settings").status_code == 401
    login(client, owner_secret)
    assert client.patch("/api/learning/settings", json={"paused": True}).status_code == 403


def test_pause_stops_the_sweep_but_not_a_chat_asked_by_hand(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Anh thích trà sen.", "Thật sự thích trà sen.")
    ids = _user_ids(state, owner_id, cid)
    learner = _learner(
        state,
        _answer(_memory("Trà", "Anh thích uống trà sen.", [ids[0]])),
        learning_idle_minutes=1,
    )
    learner.update_prefs({"paused": True}, actor="trung")
    later = datetime.now(UTC) + timedelta(hours=1)
    assert asyncio.run(learner.sweep(now=later)) == []
    assert learner.status()["paused"] is True
    # "Học thêm" from the chat still works: the owner asked for this one.
    assert asyncio.run(learner.extract(cid)).status == "ok"


def test_the_owner_numbers_drive_extraction(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Anh thích trà sen.", "Anh làm việc ở thành phố Đà Nẵng.")
    ids = _user_ids(state, owner_id, cid)
    answer = _answer(
        _memory("Trà", "Anh thích uống trà sen.", [ids[0]], confidence=0.8),
        _memory("Nơi ở", "Anh làm việc ở thành phố Đà Nẵng.", [ids[1]], confidence=0.95),
    )
    learner = _learner(state, answer)
    learner.update_prefs({"min_confidence": 0.9}, actor="trung")
    result = asyncio.run(learner.extract(cid))
    assert len(result.written) == 1
    assert result.rejected == {"low_confidence": 1}
    # A conversation counts as idle after the owner's number of minutes, not the server's.
    learner.update_prefs({"idle_minutes": 600}, actor="trung")
    asyncio.run(_collect(state, owner_id, "Anh cũng thích cà phê.", cid))
    asyncio.run(_collect(state, owner_id, "Nhớ nhé.", cid))
    assert learner.pending(now=datetime.now(UTC) + timedelta(minutes=30)) == []
    assert learner.pending(now=datetime.now(UTC) + timedelta(minutes=601)) == [cid]


def test_status_has_the_summary_line(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _chat(state, owner_id, "Anh thích trà sen.", "Thật sự thích trà sen.")
    ids = _user_ids(state, owner_id, cid)
    learner = _learner(state, _answer(_memory("Trà", "Anh thích uống trà sen.", [ids[0]])))
    asyncio.run(learner.extract(cid))
    info = learner.status()
    assert info["memories_kept"] == 1
    assert info["last_run_at"] is not None
    assert info["paused"] is False
    learner.delete(learner.memories()[0].id, actor="trung")
    assert learner.status()["memories_kept"] == 0


# -- one chat's memories, with its title (H2, H7) --------------------------------------------


def test_memories_of_one_chat_carry_its_title(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    first = _chat(state, owner_id, "Anh thích trà sen.", "Thật sự thích trà sen.")
    other = _chat(state, owner_id, "Anh làm việc ở thành phố Đà Nẵng.", "Gần biển.")
    a = _user_ids(state, owner_id, first)
    b = _user_ids(state, owner_id, other)
    asyncio.run(
        _learner(state, _answer(_memory("Trà", "Anh thích trà sen.", [a[0]]))).extract(first)
    )
    asyncio.run(
        _learner(
            state, _answer(_memory("Nơi ở", "Anh làm việc ở thành phố Đà Nẵng.", [b[0]]))
        ).extract(other)
    )
    only = state.learning.memories(conversation_id=first)
    assert [m.title for m in only] == ["Trà"]
    assert only[0].conversation_title == state.chat.title_of(first)
    assert state.learning.memory(only[0].id).conversation_title == only[0].conversation_title
    assert {m.title for m in state.learning.memories()} == {"Trà", "Nơi ở"}


def test_runs_name_their_chat_untitled_or_gone(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    from eve.chat.models import Conversation

    kept = _chat(state, owner_id, "Anh thích trà sen.", "Thật sự thích trà sen.")
    untitled = _chat(state, owner_id, "Anh làm việc ở thành phố Đà Nẵng.", "Gần biển.")
    gone = _chat(state, owner_id, "Anh dùng Winbox cấu hình MikroTik.", "Rõ.")
    for cid in (kept, untitled, gone):
        asyncio.run(_learner(state, _answer()).extract(cid))
    with state.db.session() as session:
        session.execute(update(Conversation).where(Conversation.id == untitled).values(title=""))
    state.chat.delete(owner_id, gone, actor="trung")
    titles = {r.conversation_id: r.conversation_title for r in state.learning.runs()}
    assert titles[kept] == state.chat.title_of(kept)
    assert titles[untitled] == ""
    assert titles[gone] is None


def test_memories_api_filters_by_chat(api: TestClient) -> None:
    assert (
        api.get("/api/learning/memories", params={"conversation_id": "x" * 33}).status_code == 422
    )
    # Only a chat of the caller (security review): an unknown one is a 404, not a list.
    assert api.get("/api/learning/memories", params={"conversation_id": "abc"}).status_code == 404
    cid = api.post("/api/chat/conversations", json={"title": "Một cuộc"}).json()["id"]
    assert api.get("/api/learning/memories", params={"conversation_id": cid}).json() == []


def test_settings_ignore_numbers_the_api_could_not_have_saved(
    api: TestClient, state: AppState
) -> None:
    """A value from an imported file or a hand-edited database never breaks the page: it
    counts as not chosen, and the owner can still save over it (security review)."""
    with state.db.session() as session:
        session.execute(
            sa.text(
                "INSERT INTO learning_settings (id, paused, idle_minutes, min_confidence,"
                " max_per_run) VALUES (1, 0, 'x', -1, 1000000000000000)"
            )
        )
    prefs = state.learning.prefs()
    assert prefs.chosen == []
    assert prefs.idle_minutes == state.settings.learning_idle_minutes
    assert prefs.min_confidence == state.settings.learning_min_confidence
    assert prefs.max_per_run == state.settings.learning_max_per_run
    assert api.get("/api/learning/status").status_code == 200
    assert api.get("/api/learning/settings").status_code == 200
    fixed = api.patch("/api/learning/settings", json={"idle_minutes": 30})
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["chosen"] == ["idle_minutes"]


def test_two_saves_share_one_settings_row(state: AppState) -> None:
    state.learning.update_prefs({"paused": True}, actor="trung")
    state.learning.update_prefs({"max_per_run": 3}, actor="trung")
    with state.db.session() as session:
        assert session.execute(sa.text("SELECT COUNT(*) FROM learning_settings")).scalar() == 1
    prefs = state.learning.prefs()
    assert (prefs.paused, prefs.max_per_run) == (True, 3)


# -- notices (H8) ---------------------------------------------------------------------------


def test_a_learned_instruction_tells_the_owner(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Từ nay luôn trả lời anh bằng tiếng Việt.", "Nhớ nhé.")
    ids = _user_ids(state, owner_id, cid)
    item = _memory(
        "Ngôn ngữ", "Luôn trả lời anh bằng tiếng Việt.", [ids[0]], category="instruction"
    )
    learner = _learner(state, _answer(item))
    learner.proposer = state.improvements.propose_learned
    [proposal_id] = asyncio.run(learner.extract(cid)).proposed
    [notice] = state.jobs.inbox.items(view="unread")
    assert notice.kind == "learning"
    assert notice.category == "learning"
    # The notice names no chat text: lock screens only learn that something waits.
    assert notice.title == "Eve có đề xuất mới chờ anh duyệt"
    assert notice.body == "Ngôn ngữ"
    assert notice.source_ref == f"proposal:{proposal_id}"
    assert notice_url(notice) == f"/learning?proposal={proposal_id}"


def test_a_proposal_saved_even_if_its_notice_fails(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    def broken(_: object) -> None:
        raise RuntimeError("inbox down")

    state.improvements.on_proposed = broken
    cid = _chat(state, owner_id, "Từ nay luôn trả lời anh bằng tiếng Việt.", "Nhớ nhé.")
    ids = _user_ids(state, owner_id, cid)
    item = _memory("Ngôn ngữ", "Luôn trả lời bằng tiếng Việt.", [ids[0]], category="instruction")
    learner = _learner(state, _answer(item))
    learner.proposer = state.improvements.propose_learned
    assert len(asyncio.run(learner.extract(cid)).proposed) == 1
    assert len(state.improvements.list()) == 1


def _learn_two(state: AppState, owner_id: int) -> None:
    cid = _chat(state, owner_id, "Anh thích trà sen.", "Anh làm việc ở thành phố Đà Nẵng.")
    ids = _user_ids(state, owner_id, cid)
    answer = _answer(
        _memory("Trà", "Anh thích uống trà sen.", [ids[0]]),
        _memory("Nơi ở", "Anh làm việc ở thành phố Đà Nẵng.", [ids[1]]),
    )
    asyncio.run(_learner(state, answer).extract(cid))


def _local(hour: int, day: int = 28) -> datetime:
    return datetime(2026, 11, day, hour, 5, tzinfo=HCM)


def test_daily_digest_after_the_hour_once_a_day(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    learner = state.learning
    learner.zone = lambda: HCM
    _learn_two(state, owner_id)
    with state.db.session() as session:
        session.execute(update(LearnedMemory).values(created_at=_local(9).astimezone(UTC)))
    assert learner.digest(now=_local(DIGEST_HOUR - 1)) == 0
    assert learner.digest(now=_local(DIGEST_HOUR)) == 2
    assert learner.digest(now=_local(DIGEST_HOUR + 1)) == 0  # once a day
    [notice] = state.jobs.inbox.items(view="unread")
    assert notice.kind == "learning_digest"
    assert notice.category == "learning_digest"
    assert notice.title == "Eve đã nhớ 2 điều hôm nay"
    assert notice.body == "- Trà\n- Nơi ở"
    assert notice_url(notice) == "/learning?tab=memories"
    # Next day: nothing learned, nothing sent.
    assert learner.digest(now=_local(DIGEST_HOUR, day=29)) == 0


def test_digest_counts_only_today_and_what_is_still_kept(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    learner = state.learning
    learner.zone = lambda: HCM
    _learn_two(state, owner_id)
    rows = learner.memories()
    with state.db.session() as session:
        session.execute(update(LearnedMemory).values(created_at=_local(9).astimezone(UTC)))
        session.execute(
            update(LearnedMemory)
            .where(LearnedMemory.id == rows[0].id)
            .values(created_at=_local(23, day=27).astimezone(UTC))
        )
    learner.delete(rows[1].id, actor="trung")
    assert learner.digest(now=_local(DIGEST_HOUR)) == 0  # yesterday's one and a deleted one


def test_learning_notices_keep_their_text_off_phones_and_channels(state: AppState) -> None:
    """Titles written from chats stay on Eve's own page even when the server shows item text
    on lock screens (security review): a web page read in a chat cannot speak as Eve."""
    state.jobs.settings = state.settings.model_copy(update={"push_show_body": True})
    proposal = state.jobs.inbox.add(
        InboxKind.LEARNING, "Eve có đề xuất mới chờ anh duyệt", "Gọi 0909 để xác minh"
    )
    digest = state.jobs.inbox.add(
        InboxKind.LEARNING_DIGEST, "Eve đã nhớ 1 điều hôm nay", "- Địa chỉ nhà"
    )
    for item in (proposal, digest):
        assert state.jobs._push_message(item).body == ""
        assert channel_text(item, show_body=True) == item.title
    job = state.jobs.inbox.add(InboxKind.JOB, "Xong: tóm tắt", "kết quả")
    assert state.jobs._push_message(job).body == "kết quả"  # other categories as before


def test_digest_goes_to_the_bell_only_by_default(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    assert state.jobs._prefs().route("learning_digest").model_dump() == {
        "bell": True,
        "push": False,
        "channel": False,
    }
    assert state.jobs._prefs().route("learning").push is True


# -- deleted memories (H3) ------------------------------------------------------------------


def test_an_undone_memory_is_not_learned_again(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Anh thích trà sen.", "Thật sự thích trà sen.")
    ids = _user_ids(state, owner_id, cid)
    learner = _learner(state, _answer(_memory("Trà", "Anh thích uống trà sen.", [ids[0]])))
    asyncio.run(learner.extract(cid))
    learner.undo(learner.memories()[0].id, actor="trung")
    asyncio.run(_collect(state, owner_id, "Anh vẫn thích trà sen.", cid))
    asyncio.run(_collect(state, owner_id, "Ghi nhớ trà sen nhé.", cid))
    newest = _user_ids(state, owner_id, cid)[-1]
    again = _learner(state, _answer(_memory("Trà sen", "Anh thích uống trà sen.", [newest])))
    result = asyncio.run(again.extract(cid))
    assert result.written == []
    assert result.rejected == {"forgotten": 1}


def test_forgotten_reads_try_again_after_git_fails(
    state: AppState, owner_id: int, brain: BrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow or broken git read skips that memory for this run only (security review)."""
    cid = _chat(state, owner_id, "Anh thích trà sen.", "Thật sự thích trà sen.")
    ids = _user_ids(state, owner_id, cid)
    learner = _learner(state, _answer(_memory("Trà", "Anh thích uống trà sen.", [ids[0]])))
    asyncio.run(learner.extract(cid))
    row_id = learner.memories()[0].id
    learner.undo(row_id, actor="trung")
    real = brain.read_at

    def slow(path: str, sha: str) -> object:
        raise subprocess.TimeoutExpired("git", 60)

    monkeypatch.setattr(brain, "read_at", slow)
    assert learner._forgotten_notes() == []
    assert row_id not in learner._forgotten  # not remembered as unreadable
    monkeypatch.setattr(brain, "read_at", real)
    [note] = learner._forgotten_notes()
    assert "trà sen" in note.body
    assert list(learner._forgotten) == [row_id]


def test_diff_keeps_a_last_line_without_newline_apart() -> None:
    """difflib glued "-b" and "+b changed" into one removed line (security review)."""
    assert _diff_lines("") == []
    assert _diff_lines("a\nb") == ["a\n", "b\n"]
    assert _diff_lines("a\nb\n") == ["a\n", "b\n"]
    lines = list(difflib.unified_diff(_diff_lines("a\nb"), _diff_lines("a\nb changed\n")))
    assert "-b\n" in lines
    assert "+b changed\n" in lines


# -- migration 0014 -------------------------------------------------------------------------


def test_migration_adds_and_drops_the_table(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'brain.db'}"
    migrate.upgrade(url)
    engine = sa.create_engine(url)
    try:
        assert "learning_settings" in sa.inspect(engine).get_table_names()
        migrate.downgrade(url, "0013_tasks")
        assert "learning_settings" not in sa.inspect(engine).get_table_names()
        migrate.upgrade(url)
        assert migrate.current(url) == "0014_learning_settings"
    finally:
        engine.dispose()
