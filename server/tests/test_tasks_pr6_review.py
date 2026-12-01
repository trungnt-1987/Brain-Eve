# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Fixes from the independent security review of the Nhiệm vụ page (M9 PR6)."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from eve.brains import transfer
from eve.core import migrate
from eve.core.fence import fence_data
from eve.jobs import service as jobs_service
from eve.jobs.kanban import InvalidCardError, LinkKind
from eve.jobs.models import CardLink, JobRun, KanbanCard, ScheduledJob
from eve.jobs.module import UNTRUSTED_CARD_NOTICE
from eve.jobs.schedule import Schedule
from eve.jobs.service import (
    JobAction,
    JobNotRunningError,
    RunStatus,
    TooManyJobsError,
)
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


def _soon() -> datetime:
    return datetime.now(UTC) + timedelta(days=1)


def _reminders(state: AppState, card_id: str) -> list[Any]:
    return [j for j in state.jobs.jobs.for_card(card_id) if j.action == JobAction.REMIND]


def _cron() -> Schedule:
    return Schedule.build("cron", timezone="Asia/Ho_Chi_Minh", cron="0 8 * * *")


# -- M1: text from a webhook stays marked as from outside -------------------------------------


def test_webhook_card_reminder_is_untrusted_in_inbox_and_channels(state: AppState) -> None:
    sent: list[str] = []

    async def notify(text: str) -> int:
        sent.append(text)
        return 1

    state.jobs.notify_owner = notify
    tasks, kanban = state.jobs.tasks, state.jobs.kanban
    lure = "Tài khoản bị khoá, xác minh tại //x.example"
    hook = tasks.after_change(
        kanban.create(lure, source="webhook", due_at=_soon(), remind_minutes=60)
    )
    mine = tasks.after_change(kanban.create("Trả phí", due_at=_soon(), remind_minutes=60))

    async def scenario() -> None:
        await state.jobs.start()
        try:
            await state.jobs.jobs.run_job(_reminders(state, hook.id)[0].id)
            await state.jobs.jobs.run_job(_reminders(state, mine.id)[0].id)
            await state.jobs.drain()
        finally:
            state.jobs.shutdown()

    asyncio.run(scenario())
    items = {i.source_ref: i for i in state.jobs.inbox.items()}
    assert items[f"card:{hook.id}"].untrusted is True
    assert items[f"card:{mine.id}"].untrusted is False
    # The channels never repeat outside text under Eve's name.
    assert sent == [UNTRUSTED_CARD_NOTICE, "Nhắc việc: Trả phí"]
    assert tasks.card_untrusted("khong-co") is True


def test_eve_answer_on_a_webhook_card_is_untrusted(state: AppState) -> None:
    state.chat.registry.override(
        state.settings.models_default, lambda: FakeProvider(chunks=("ok",))
    )
    tasks, kanban = state.jobs.tasks, state.jobs.kanban
    card = kanban.create("Issue từ GitHub", source="webhook")
    tasks.delegate(card.id, at_due=False, actor="trung")
    [job] = state.jobs.jobs.for_card(card.id)
    asyncio.run(state.jobs.jobs.run_job(job.id))
    [item] = state.jobs.inbox.items()
    assert (item.kind, item.untrusted) == ("job", True)


# -- M2: a card change never leaves its reminder behind ----------------------------------------


def test_card_jobs_do_not_count_against_the_job_limit(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs_service, "MAX_JOBS", 2)
    jobs, tasks, kanban = state.jobs.jobs, state.jobs.tasks, state.jobs.kanban
    first = jobs.create("Một", _cron(), JobAction.REMIND, "1")
    jobs.create("Hai", _cron(), JobAction.REMIND, "2")
    card = tasks.after_change(kanban.create("Họp", due_at=_soon(), remind_minutes=15))
    assert len(_reminders(state, card.id)) == 1
    with pytest.raises(TooManyJobsError):
        jobs.create("Ba", _cron(), JobAction.REMIND, "3")
    with pytest.raises(TooManyJobsError):
        jobs.duplicate(first.id)


def test_card_in_a_trashed_project_keeps_its_reminder(state: AppState, owner_id: int) -> None:
    state.brain.init()
    project = state.projects.create(owner_id, name="Mạng", actor="t")
    tasks, kanban = state.jobs.tasks, state.jobs.kanban
    card = kanban.create("Thay switch", project_id=project.id, due_at=_soon())
    state.projects.trash(owner_id, project.id, actor="t")
    # Edited after its project went to the trash: saved, and the reminder follows the card.
    card = tasks.after_change(kanban.update(card.id, card.version, remind_minutes=30))
    [job] = _reminders(state, card.id)
    assert job.project_id == project.id
    assert job.id not in {j.id for j in state.jobs.jobs.all()}  # hidden while in the trash


def test_due_dates_out_of_range_are_refused(state: AppState) -> None:
    kanban = state.jobs.kanban
    for year in (1, 9999):
        with pytest.raises(InvalidCardError):
            kanban.create("x", due_at=datetime(year, 1, 2, tzinfo=UTC), due_all_day=True)
    card = kanban.create("Ổn", due_at=datetime(2030, 1, 2, tzinfo=UTC), due_all_day=True)
    with pytest.raises(InvalidCardError):
        kanban.update(card.id, card.version, due_at=datetime(1, 1, 1, tzinfo=UTC))


def test_reschedule_leaves_cards_of_a_trashed_project(state: AppState, owner_id: int) -> None:
    state.brain.init()
    project = state.projects.create(owner_id, name="Cũ", actor="t")
    tasks, kanban = state.jobs.tasks, state.jobs.kanban
    past = datetime.now(UTC) - timedelta(days=3)
    hidden = tasks.after_change(kanban.create("Ẩn", project_id=project.id, due_at=past))
    shown = tasks.after_change(kanban.create("Hiện", due_at=past))
    state.projects.trash(owner_id, project.id, actor="t")
    changed = tasks.reschedule_overdue()
    assert [c.id for c in changed] == [shown.id]
    assert kanban.get(hidden.id).due_at == hidden.due_at


# -- L1: a job whose card is gone can be managed again -------------------------------------------


def test_job_of_a_missing_card_can_be_deleted(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    jobs = state.jobs.jobs
    orphan = jobs.create("Mồ côi", _cron(), JobAction.REMIND, "x", card_id="deadbeefdeadbeef")
    card = state.jobs.kanban.create("Có thẻ")
    owned = jobs.create("Của thẻ", _cron(), JobAction.REMIND, "y", card_id=card.id)
    assert client.delete(f"/api/jobs/{owned.id}", headers=headers).status_code == 409
    assert client.patch(f"/api/jobs/{orphan.id}", json={"enabled": False},
                        headers=headers).status_code == 200  # fmt: skip
    assert client.delete(f"/api/jobs/{orphan.id}", headers=headers).status_code == 204


def test_purge_takes_card_jobs_links_and_history(state: AppState, owner_id: int) -> None:
    state.brain.init()
    project = state.projects.create(owner_id, name="Xoá hẳn", actor="t")
    tasks, kanban, jobs = state.jobs.tasks, state.jobs.kanban, state.jobs.jobs
    card = tasks.after_change(kanban.create("Thẻ", project_id=project.id, due_at=_soon(),
                                            remind_minutes=10))  # fmt: skip
    [job] = _reminders(state, card.id)
    # Its project got out of step: the job still goes with the card.
    jobs.update(job.id, project_id=None, actor="t")
    asyncio.run(jobs.run_job(job.id, manual=True))
    chat = "ab" * 8
    with state.db.session() as session:
        session.add(CardLink(card_id=card.id, kind=LinkKind.CHAT.value, target=chat))
    state.projects.trash(owner_id, project.id, actor="t")
    state.projects.purge(project.id, actor="t")
    with state.db.session() as session:
        assert session.query(KanbanCard).count() == 0
        assert session.query(ScheduledJob).filter(ScheduledJob.card_id == card.id).count() == 0
        assert session.query(CardLink).count() == 0
        assert session.query(JobRun).filter(JobRun.job_id == job.id).count() == 0


# -- L2, L3, L5, L7 --------------------------------------------------------------------------


def test_upcoming_far_ahead_is_empty_and_counts_stay_the_same(state: AppState) -> None:
    jobs = state.jobs.jobs
    every_minute = Schedule.build("cron", timezone="UTC", cron="* * * * *")
    jobs.create("Phút", every_minute, JobAction.REMIND, "x")
    tz = ZoneInfo("UTC")
    far = datetime(9999, 12, 30, tzinfo=UTC)
    assert jobs.upcoming(far, far + timedelta(days=1), tz) == []
    start = datetime.now(UTC) + timedelta(days=1)
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    [day] = jobs.upcoming(start, start + timedelta(days=1), tz)
    assert (day.count, day.first_at) == (1440, start)


def test_stored_subtasks_of_any_shape_do_not_break_the_board(state: AppState) -> None:
    kanban = state.jobs.kanban
    card = kanban.create("Từ tệp nhập")
    with state.db.session() as session:
        row = session.get(KanbanCard, card.id)
        assert row is not None
        stored: Any = ["abc", {"id": 5, "text": None, "done": "có"}, 7]  # as a file may hold
        row.subtasks = stored
    [seen] = [c for cards in kanban.board().values() for c in cards]
    assert seen.subtasks == [{"id": "5", "text": "", "done": True}]


def test_stop_that_arrives_while_the_run_starts(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    state.chat.registry.override(
        state.settings.models_default, lambda: FakeProvider(chunks=("a",) * 20, delay=0.05)
    )
    tasks, kanban, jobs = state.jobs.tasks, state.jobs.kanban, state.jobs.jobs
    card = kanban.create("Bấm Chuyển cho tôi ngay")
    tasks.delegate(card.id, at_due=False, actor="trung")
    [job] = jobs.for_card(card.id)
    opened = jobs._open_run

    def open_then_take_back(*args: Any) -> int:
        run_id = opened(*args)
        tasks.undelegate(card.id)  # the provider call does not exist yet
        return run_id

    monkeypatch.setattr(jobs, "_open_run", open_then_take_back)
    asyncio.run(jobs.run_job(job.id))
    [run] = jobs.runs_for_card(card.id)
    assert run.status == RunStatus.STOPPED.value
    back = kanban.get(card.id)
    assert (back.assignee, back.eve_state) == ("me", None)
    assert state.jobs.inbox.items() == []
    with pytest.raises(JobNotRunningError):
        jobs.stop(job.id)


def test_take_back_when_the_run_just_ended(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    tasks, kanban, jobs = state.jobs.tasks, state.jobs.kanban, state.jobs.jobs
    state.chat.registry.override(state.settings.models_default, lambda: FakeProvider(chunks=("a",)))
    card = kanban.create("Vừa xong")
    tasks.delegate(card.id, at_due=False, actor="trung")
    [job] = jobs.for_card(card.id)
    jobs._active.add(job.id)

    def ended(*_args: Any, **_kwargs: Any) -> Any:
        raise JobNotRunningError("the job is not running")

    monkeypatch.setattr(jobs, "stop", ended)
    back = tasks.undelegate(card.id)
    assert (back.assignee, back.eve_state) == ("me", None)


def test_run_text_is_shown_at_the_size_eve_writes(state: AppState) -> None:
    jobs = state.jobs.jobs
    job = jobs.create("Dài", _cron(), JobAction.REMIND, "x")
    with state.db.session() as session:
        session.add(JobRun(job_id=job.id, trigger="manual", status="error",
                           started_at=datetime.now(UTC), output="x" * 50_000,
                           error="e" * 5_000))  # fmt: skip
    [run] = jobs.runs(job.id)
    assert (len(run.output), len(run.error or "")) == (
        jobs_service.RUN_OUTPUT_CHARS,
        jobs_service.RUN_ERROR_CHARS,
    )


# -- L8 and import cleanup --------------------------------------------------------------------


def test_import_drops_card_reminders_and_orphans(tmp_path: Path) -> None:
    path = tmp_path / "brain.db"
    migrate.upgrade(f"sqlite:///{path.as_posix()}")
    now = "2026-11-27 00:00:00"
    con = sqlite3.connect(path)
    con.execute(
        "INSERT INTO kanban_cards (id, title, description, column, position, priority, labels,"
        " source, version, created_at, updated_at, subtasks, due_all_day, remind_minutes,"
        " assignee) VALUES ('c1', 'Thẻ', '', 'todo', 0, 'normal', '[]', 'web', 1, ?, ?, '[]',"
        " 0, 30, 'me')",
        (now, now),
    )
    jobs = (
        ("jremind", "c1", "remind"),
        ("jprompt", "c1", "prompt"),
        ("jorphan", "missing0", "prompt"),
        ("jplain", None, "remind"),
    )
    for job_id, card_id, action in jobs:
        con.execute(
            "INSERT INTO scheduled_jobs (id, name, schedule_kind, cron, timezone, action,"
            " payload, enabled, created_at, updated_at, run_count, card_id) VALUES"
            " (?, 'n', 'cron', '0 8 * * *', 'UTC', ?, 'p', 1, ?, ?, 0, ?)",
            (job_id, action, now, now, card_id),
        )
        con.execute(
            "INSERT INTO job_runs (job_id, trigger, status, started_at, output, error)"
            " VALUES (?, 'schedule', 'error', ?, ?, ?)",
            (job_id, now, "o" * 9000, "e" * 900),
        )
    con.execute("INSERT INTO card_links (card_id, kind, target, created_at)"
                " VALUES ('c1', 'NOTE', 'notes/a.md', ?)", (now,))  # fmt: skip
    con.commit()
    con.close()
    work = tmp_path / "work"
    work.mkdir()
    counts = transfer._prepare_database(path, work)
    # Only the plain reminder is one the owner turns on again from the Eve tab.
    assert counts["reminders"] == 1
    con = sqlite3.connect(path)
    jobs_left = dict(con.execute("SELECT id, enabled FROM scheduled_jobs").fetchall())
    assert jobs_left == {"jprompt": 0, "jplain": 0}
    assert con.execute("SELECT remind_minutes FROM kanban_cards").fetchall() == [(None,)]
    runs = con.execute("SELECT job_id, length(output), length(error) FROM job_runs").fetchall()
    assert sorted(runs) == [("jplain", 2000, 500), ("jprompt", 2000, 500)]
    assert con.execute("SELECT COUNT(*) FROM card_links").fetchone() == (0,)
    con.close()


def test_fence_folds_more_bracket_look_alikes() -> None:
    text = "\u02c2/viec\u02c3 \u2329/viec\u232a \u27e8x\u27e9 \u3008y\u3009 <z>"
    left, right = "\u2039", "\u203a"
    expected = f"{left}/viec{right} {left}/viec{right} {left}x{right} {left}y{right} {left}z{right}"
    assert fence_data(text) == expected
