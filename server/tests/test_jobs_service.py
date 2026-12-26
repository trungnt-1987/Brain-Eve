# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Jobs service: CRUD, running reminders and prompts, scheduler bridge."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest

from eve.core.errors import NotFoundError
from eve.jobs.inbox import InboxKind, InboxView, Level
from eve.jobs.schedule import Schedule
from eve.jobs.service import (
    MAX_PAYLOAD,
    InvalidJobError,
    JobAction,
    JobNameRequiredError,
    JobTextLengthError,
    TooManyJobsError,
    UnknownProviderError,
)
from eve.mcp.background import MAX_ROUNDS, NO_ANSWER
from eve.providers.base import (
    Done,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
)
from eve.state import AppState
from tests.fakes import FakeProvider

TZ = "Asia/Ho_Chi_Minh"


def cron(expr: str = "0 8 * * *") -> Schedule:
    return Schedule.build("cron", timezone=TZ, cron=expr)


def test_create_computes_next_run_and_audits(state: AppState) -> None:
    jobs = state.jobs.jobs
    view = jobs.create("Uống nước", cron(), JobAction.REMIND, "Uống một cốc nước", actor="trung")
    assert view.enabled
    assert view.next_run_at is not None
    assert view.next_run_at > datetime.now(UTC)
    assert [j.id for j in jobs.all()] == [view.id]
    assert state.audit.recent(1)[0].action == "job.create"


def test_validation(state: AppState) -> None:
    jobs = state.jobs.jobs
    with pytest.raises(JobNameRequiredError):
        jobs.create("  ", cron(), JobAction.REMIND, "x")
    with pytest.raises(JobTextLengthError) as exc_info:
        jobs.create("a", cron(), JobAction.REMIND, "x" * (MAX_PAYLOAD + 1))
    assert exc_info.value.details == {"max": MAX_PAYLOAD}
    with pytest.raises(JobTextLengthError):
        jobs.create("a", cron(), JobAction.REMIND, "   ")
    with pytest.raises(UnknownProviderError):
        jobs.create("a", cron(), JobAction.PROMPT, "x", provider="nope")
    with pytest.raises(NotFoundError):
        jobs.get("missing")


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (JobNameRequiredError, "job_name_required"),
        (JobTextLengthError, "job_text_length"),
        (TooManyJobsError, "too_many_jobs"),
        (UnknownProviderError, "unknown_provider"),
    ],
)
def test_reasons_have_stable_codes(error: type[InvalidJobError], code: str) -> None:
    """The web UI translates these codes; changing one is an API change (finding N-2)."""
    assert error.code == code
    assert issubclass(error, InvalidJobError)


def test_job_limit(state: AppState, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("eve.jobs.service.MAX_JOBS", 1)
    jobs = state.jobs.jobs
    jobs.create("a", cron(), JobAction.REMIND, "x")
    with pytest.raises(TooManyJobsError) as exc_info:
        jobs.create("b", cron(), JobAction.REMIND, "x")
    assert exc_info.value.details == {"max": 1}


def test_reminder_lands_in_inbox_and_notifies(state: AppState) -> None:
    seen: list[InboxView] = []
    state.jobs.inbox.listeners.append(seen.append)
    view = state.jobs.jobs.create("Họp", cron(), JobAction.REMIND, "Họp lúc 9h")
    after = asyncio.run(state.jobs.jobs.run_job(view.id))
    assert after.run_count == 1
    assert after.last_status == "ok"
    [item] = state.jobs.inbox.items()
    assert (item.kind, item.title, item.body) == ("reminder", "Họp", "Họp lúc 9h")
    assert seen
    assert seen[0].id == item.id


def test_repeating_reminder_rings_every_time_it_is_due(state: AppState) -> None:
    """QA3-001: the second and third run of a repeating reminder notify even though the first
    notice (same name, same text) is still unread."""
    jobs = state.jobs.jobs
    rung: list[int] = []
    state.jobs.inbox.listeners.append(lambda view: rung.append(view.id))
    view = jobs.create("Uống thuốc", cron("* * * * *"), JobAction.REMIND, "Uống thuốc sau ăn")
    for _ in range(3):
        asyncio.run(jobs.run_job(view.id))
    items = [i for i in state.jobs.inbox.items() if i.source_ref == f"job:{view.id}"]
    assert len(items) == 3
    assert len(rung) == 3
    assert state.jobs.inbox.unread_count() == 3
    # A repeated alarm (the same error from the same source) is still kept once.
    state.jobs.inbox.add(InboxKind.JOB, "Lỗi: X", "hỏng", level=Level.ERROR, source_ref="job:x")
    state.jobs.inbox.add(InboxKind.JOB, "Lỗi: X", "hỏng", level=Level.ERROR, source_ref="job:x")
    assert state.jobs.inbox.unread_count() == 4


def test_prompt_offers_only_readonly_tools(state: AppState) -> None:
    provider = FakeProvider(chunks=("Tóm ", "tắt"))
    state.chat.registry.override("fake", lambda: provider)
    view = state.jobs.jobs.create(
        "Bản tin", cron(), JobAction.PROMPT, "Tóm tắt việc hôm nay", provider="fake"
    )
    asyncio.run(state.jobs.jobs.run_job(view.id))
    [item] = state.jobs.inbox.items()
    assert (item.kind, item.body) == ("job", "Tóm tắt")
    [request] = provider.requests
    # v0.0.3 B4: nobody watches, so only readonly tools (look up, never change)
    names = {t.name for t in request.tools}
    assert {"brain_search", "brain_read", "web_fetch"} <= names
    assert not names & {"note_create", "note_delete", "task_create", "wiki_write"}
    assert request.messages[0].content == "Tóm tắt việc hôm nay"


def test_prompt_uses_readonly_tool_and_reports_refused(state: AppState) -> None:
    state.init_vault()
    state.brain.write("notes/kho.md", "Kho còn 12 máy", {"title": "Kho"}, actor="t")
    first = FakeProvider(chunks=("Đã tra.",), tool=ToolCall("t1", "brain_search", {"query": "kho"}))
    state.chat.registry.override("fake", lambda: first)
    view = state.jobs.jobs.create("Kho", cron(), JobAction.PROMPT, "Kho còn gì?", provider="fake")
    asyncio.run(state.jobs.jobs.run_job(view.id))
    second = first.requests[1]
    assert second.messages[-1].role is Role.TOOL
    assert "notes/kho.md" in second.messages[-1].content

    writer = FakeProvider(
        chunks=("Không ghi được.",), tool=ToolCall("t2", "note_create", {"title": "x"})
    )
    state.chat.registry.override("fake", lambda: writer)
    other = state.jobs.jobs.create("Ghi", cron(), JobAction.PROMPT, "Ghi chú lại", provider="fake")
    asyncio.run(state.jobs.jobs.run_job(other.id))
    assert not state.brain.exists("notes/x.md")
    warn = [i for i in state.jobs.inbox.items() if i.title == "Cần thêm quyền: Ghi"]
    assert warn
    assert "note_create" in warn[0].body
    assert warn[0].level == "warning"


class Quiet(FakeProvider):
    """Looks things up as long as it may and writes nothing; ``last`` answers when asked again."""

    def __init__(self, last: str) -> None:
        super().__init__(chunks=())
        self.last = last

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        self.requests.append(request)
        if request.tools:
            call = ToolCall(f"t{len(self.requests)}", "brain_search", {"query": "kho"})
            yield ToolCallEvent(call)
        elif not any(m.role is Role.TOOL for m in request.messages) and self.last:
            yield TextDelta(self.last)
        yield Done(stop_reason="end_turn", usage=Usage(), model="fake-1")


def test_a_run_without_a_word_is_asked_once_more_for_its_answer(state: AppState) -> None:
    """QA3-02: Gemini used every tool round and answered nothing."""
    state.init_vault()
    state.brain.write("notes/kho.md", "Kho còn 12 máy", {"title": "Kho"}, actor="t")
    quiet = Quiet("Kho còn 12 máy.")
    state.chat.registry.override("fake", lambda: quiet)
    view = state.jobs.jobs.create("Kho", cron(), JobAction.PROMPT, "Kho còn gì?", provider="fake")
    after = asyncio.run(state.jobs.jobs.run_job(view.id))
    assert after.last_status == "ok"
    assert len(quiet.requests) == MAX_ROUNDS + 2
    asked = quiet.requests[-1]
    assert not asked.tools
    [message] = asked.messages  # the question and what the tools said, in words
    assert message.content.startswith("Kho còn gì?")
    assert "notes/kho.md" in message.content
    [item] = state.jobs.inbox.items()
    assert item.body == "Kho còn 12 máy."


def test_a_run_that_stays_without_a_word_is_a_failed_run(state: AppState) -> None:
    state.init_vault()
    state.chat.registry.override("fake", lambda: FakeProvider(chunks=("Hôm qua: 12 máy",)))
    view = state.jobs.jobs.create(
        "Kho", cron(), JobAction.PROMPT, "Kho còn gì?", provider="fake", remember_last=True
    )
    asyncio.run(state.jobs.jobs.run_job(view.id))
    quiet = Quiet("")
    state.chat.registry.override("fake", lambda: quiet)
    after = asyncio.run(state.jobs.jobs.run_job(view.id))
    assert (after.last_status, after.last_error) == ("error", NO_ANSWER)
    assert not [i for i in state.jobs.inbox.items() if "(trống)" in i.body]
    # The next run still compares with the last real result.
    assert state.jobs.jobs._last_report(view.id) == "Hôm qua: 12 máy"
    # Without tools as well.
    state.jobs.jobs.background_tools = None
    after = asyncio.run(state.jobs.jobs.run_job(view.id))
    assert (after.last_status, after.last_error) == ("error", NO_ANSWER)


def test_failed_prompt_records_error(state: AppState) -> None:
    state.chat.registry.override("fake", lambda: FakeProvider(fail=True))
    view = state.jobs.jobs.create("Lỗi", cron(), JobAction.PROMPT, "x", provider="fake")
    after = asyncio.run(state.jobs.jobs.run_job(view.id))
    assert after.last_status == "error"
    assert after.last_error
    [item] = state.jobs.inbox.items()
    assert item.level == "error"


def test_one_off_disables_after_scheduled_run_but_not_manual(state: AppState) -> None:
    when = datetime.now(UTC) + timedelta(hours=1)
    once = Schedule.build("once", timezone=TZ, run_at=when)
    view = state.jobs.jobs.create("Một lần", once, JobAction.REMIND, "x")
    manual = asyncio.run(state.jobs.jobs.run_job(view.id, manual=True))
    assert manual.enabled
    final = asyncio.run(state.jobs.jobs.run_job(view.id))
    assert not final.enabled
    assert final.next_run_at is None


def test_update_pause_resume_and_delete(state: AppState) -> None:
    jobs = state.jobs.jobs
    view = jobs.create("A", cron(), JobAction.REMIND, "x")
    paused = jobs.update(view.id, enabled=False)
    assert not paused.enabled
    assert paused.next_run_at is None
    resumed = jobs.update(view.id, enabled=True, schedule=cron("30 6 * * 1-5"), name="B")
    assert resumed.enabled
    assert resumed.cron == "30 6 * * 1-5"
    assert resumed.name == "B"
    jobs.delete(view.id)
    assert jobs.all() == []


def test_scheduler_loads_and_syncs_enabled_jobs(state: AppState) -> None:
    jobs = state.jobs.jobs
    keep = jobs.create("keep", cron(), JobAction.REMIND, "x")
    off = jobs.create("off", cron(), JobAction.REMIND, "x")
    jobs.update(off.id, enabled=False)

    async def scenario() -> tuple[list[str], list[str], list[str]]:
        await state.jobs.start()
        loaded = jobs.scheduled_ids()
        jobs.update(off.id, enabled=True)
        both = jobs.scheduled_ids()
        jobs.delete(keep.id)
        left = jobs.scheduled_ids()
        state.jobs.shutdown()
        return loaded, both, left

    loaded, both, left = asyncio.run(scenario())
    assert loaded == [keep.id]
    assert both == sorted([keep.id, off.id])
    assert left == [off.id]
    assert not jobs.running


def test_scheduler_fires_due_job(state: AppState) -> None:
    jobs = state.jobs.jobs
    view = jobs.create(
        "soon",
        Schedule.build("once", timezone=TZ, run_at=datetime.now(UTC) + timedelta(milliseconds=300)),
        JobAction.REMIND,
        "ding",
    )

    async def scenario() -> None:
        await state.jobs.start()
        # The reminder reaches the inbox before the run is closed and the one-off job is
        # switched off. Wait for both: shutting down in between cancels the run, which a
        # slow CI runner hit (eve-dev run 133).
        for _ in range(100):
            await asyncio.sleep(0.05)
            if state.jobs.inbox.unread_count() and not jobs.get(view.id).enabled:
                break
        state.jobs.shutdown()

    asyncio.run(scenario())
    assert [i.body for i in state.jobs.inbox.items()] == ["ding"]
    assert not jobs.get(view.id).enabled
