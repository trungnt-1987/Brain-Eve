# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Việc lặp (loops) and Sự cố (incidents), v0.0.3 C8."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core.errors import ConflictError
from eve.loops import service as loop_service
from eve.loops.incidents import allowed_decisions, classify
from eve.loops.service import NOTHING_NEW, PAUSE_AFTER, LoopBusyError, NeedsFullConfirmError
from eve.loops.store import LoopMode, in_quiet, parse_quiet
from eve.mcp.background import NO_ANSWER
from eve.mcp.types import Level, Tool, ToolContext
from eve.providers.base import Done, TextDelta, ToolCall, ToolCallEvent, Usage
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider


class Script(FakeProvider):
    """Answers in turn from a list, one answer per request."""

    def __init__(self, answers: list[str]) -> None:
        super().__init__([])
        self.answers = answers

    async def _stream(self, request: Any) -> Any:
        self.chunks = [self.answers.pop(0) if self.answers else "?"]
        async for event in super()._stream(request):
            yield event


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    loop_service._CURRENT.clear()
    return state


def make_loop(state: AppState, name: str = "Tóm tắt tin", **kw: Any) -> str:
    slug = state.loops.store.free_slug(name)
    extra = {"provider": "fake", **kw.pop("extra", {})}
    state.loops.store.save(
        slug,
        name=name,
        task=kw.pop("task", "Tóm tắt các ghi chú mới trong ngày."),
        mode=kw.pop("mode", LoopMode.SUGGEST),
        interval_minutes=kw.pop("interval_minutes", 60),
        actor="trung",
        enabled=kw.pop("enabled", True),
        create_only=True,
        extra=extra,
        **kw,
    )
    return slug


def run(state: AppState, slug: str, *, manual: bool = True) -> Any:
    return asyncio.run(state.loops.run(slug, manual=manual))


# -- store -----------------------------------------------------------------------------------


def test_quiet_hours() -> None:
    assert parse_quiet("23-07") == (23, 7)
    assert parse_quiet("7-7") is None
    assert parse_quiet("25-3") is None
    assert in_quiet((23, 7), 2)
    assert in_quiet((23, 7), 23)
    assert not in_quiet((23, 7), 7)
    assert in_quiet((12, 14), 13)
    assert not in_quiet((12, 14), 14)
    assert not in_quiet(None, 3)


def test_loop_note_round_trip(brain: AppState) -> None:
    slug = make_loop(brain, extra={"quiet_hours": "22-06", "max_runs_per_day": 4})
    loop = brain.loops.store.get(slug)
    assert loop.path == f"loops/{slug}.md"
    assert loop.enabled
    assert loop.mode is LoopMode.SUGGEST
    assert loop.interval_minutes == 60
    assert loop.quiet_hours == (22, 6)
    assert loop.max_runs_per_day == 4
    assert loop.notify
    with pytest.raises(ConflictError):
        brain.loops.store.save(
            slug,
            name="x",
            task="y",
            mode=LoopMode.SUGGEST,
            interval_minutes=60,
            actor="t",
            create_only=True,
        )
    # Below the minimum is raised to it.
    brain.loops.store.save(
        slug, name="Tóm tắt tin", task="z", mode=LoopMode.DRAFT, interval_minutes=1, actor="t"
    )
    assert brain.loops.store.get(slug).interval_minutes == 5
    assert brain.loops.store.get(slug).quiet_hours == (22, 6)  # kept


# -- rounds ----------------------------------------------------------------------------------


def test_suggest_round_logs_and_notifies(brain: AppState) -> None:
    provider = Script(["Có 2 ghi chú mới. Đề xuất: gộp lại."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_loop(brain)
    result = run(brain, slug)
    assert result.status == "ok"
    assert result.verify is None
    assert "ĐỀ XUẤT" in (provider.requests[0].system or "")
    view = brain.loops.get(slug)
    assert view.last_status == "ok"
    assert view.runs_today == 1
    assert view.fail_streak == 0
    assert view.next_at is not None
    assert view.next_at > datetime.now(UTC)
    [item] = [i for i in brain.jobs.inbox.items() if i.source_ref == f"loop:{slug}"]
    assert "Có 2 ghi chú mới" in item.body
    assert brain.loops.runs(slug)[0].trigger == "manual"
    # The bell and the paired channels by default, as ma_nguon-mau's Telegram (table K4).
    assert item.kind == "loop"
    # And the daily log in the Brain, kept out of git.
    [log] = (brain.brain.root / "loops" / "log").glob("*.md")
    text = log.read_text(encoding="utf-8")
    assert text.startswith("# Nhật ký việc lặp ")
    assert "Tóm tắt tin" in text
    assert "Có 2 ghi chú mới" in text
    assert brain.brain.repo.run("check-ignore", "--", f"loops/log/{log.name}").strip()
    assert [lp.slug for lp in brain.loops.store.all()] == [slug]


def test_every_round_with_a_report_notifies(brain: AppState) -> None:
    """QA3-001: two rounds with the same report give two notices while the first is unread."""
    brain.chat.registry.override("fake", lambda: Script(["Có 1 thư mới."] * 2))
    slug = make_loop(brain)
    run(brain, slug)
    run(brain, slug)
    items = [i for i in brain.jobs.inbox.items() if i.source_ref == f"loop:{slug}"]
    assert len(items) == 2


def test_nothing_new_sends_no_notice(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script([f"{NOTHING_NEW}\nKhông có gì."]))
    slug = make_loop(brain, mode=LoopMode.DRAFT)
    result = run(brain, slug)
    assert result.status == "ok"
    assert result.verify is None
    assert not [i for i in brain.jobs.inbox.items() if i.source_ref == f"loop:{slug}"]


def test_a_round_without_a_word_is_a_failed_round(brain: AppState) -> None:
    """QA3-02: it was logged as done, with an empty "vừa chạy" notice."""
    brain.chat.registry.override("fake", lambda: Script([""]))
    view = run(brain, make_loop(brain))
    assert (view.status, view.error) == ("error", NO_ANSWER)
    [item] = brain.jobs.inbox.items()
    assert item.title == "⚠ Việc lặp 'Tóm tắt tin' lỗi"


def test_draft_round_is_checked_fail_closed_and_pauses_after_three(brain: AppState) -> None:
    provider = Script(["Đã ghi nháp.", "không rõ"] * PAUSE_AFTER)
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_loop(brain, mode=LoopMode.DRAFT)
    for n in range(PAUSE_AFTER):
        result = run(brain, slug, manual=False)
        assert result.verify == "fail"
        assert result.paused is (n == PAUSE_AFTER - 1)
    assert "SAI" in (provider.requests[1].system or "")
    view = brain.loops.get(slug)
    assert view.paused_at is not None
    assert view.next_at is None
    assert brain.loops.due() is None
    titles = [i.title for i in brain.jobs.inbox.items()]
    assert any("tự tạm dừng" in t for t in titles)
    # The pause is an incident too, without a second notice.
    [incident] = brain.incidents.all()
    assert incident.source == "loop"
    assert incident.ref == slug
    assert not any(t.startswith("Sự cố") for t in titles)
    # "Chạy ngay" lifts the pause.
    provider.answers = ["Xong.", '{"pass": true, "reason": "đúng"}']
    result = run(brain, slug)
    assert result.verify == "pass"
    assert not result.paused
    assert brain.loops.get(slug).paused_at is None


def test_full_loop_needs_the_owner_once(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["ok", '{"pass": true, "reason": ""}']))
    slug = make_loop(brain, mode=LoopMode.FULL)
    assert brain.loops.get(slug).needs_confirm
    with pytest.raises(NeedsFullConfirmError):
        run(brain, slug)
    loop = brain.loops.store.get(slug)
    brain.loops.confirm_full(slug, loop.content_hash, actor="trung")
    assert not brain.loops.get(slug).needs_confirm
    assert run(brain, slug).status == "ok"
    # A note changed elsewhere asks again.
    brain.loops.store.save(
        slug, name=loop.name, task="Việc khác", mode=LoopMode.FULL, interval_minutes=60, actor="x"
    )
    assert brain.loops.get(slug).needs_confirm


def _tool(state: AppState, name: str, calls: list[str], level: Level, **flags: Any) -> None:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        calls.append(name)
        return f"{name} ok"

    state.tooling.hub.register(
        Tool(name, f"{name} tool", {"type": "object"}, level, "builtin", handler, **flags)
    )


def test_modes_bound_the_tools(brain: AppState) -> None:
    calls: list[str] = []
    _tool(brain, "gui_tin", calls, Level.FULL)
    provider = Script(["Gửi. ", "Đã gửi.", '{"pass": true, "reason": "ok"}'])
    provider.tool = ToolCall("t1", "gui_tin", {})
    brain.chat.registry.override("fake", lambda: provider)
    draft = make_loop(brain, "Nháp", mode=LoopMode.DRAFT)
    result = run(brain, draft)
    assert calls == []
    assert "gui_tin" in result.refused
    assert any(i.title == "Cần thêm quyền: Nháp" for i in brain.jobs.inbox.items())

    provider.answers = ["Gửi. ", "Đã gửi.", '{"pass": true, "reason": "ok"}']
    full = make_loop(brain, "Toàn", mode=LoopMode.FULL)
    brain.loops.confirm_full(full, brain.loops.store.get(full).content_hash, actor="trung")
    result = run(brain, full)
    assert calls == ["gui_tin"]
    assert not result.refused


def test_full_round_runs_every_tool_as_the_owner_chose(brain: AppState) -> None:
    """Toàn quyền approves every call, the taint guard's too (2C keep/remove table K1)."""
    calls: list[str] = []
    _tool(brain, "doc_web", calls, Level.READONLY, untrusted_output=True)
    _tool(brain, "gui_tin", calls, Level.FULL, guard_tainted=True)
    provider = Script(["Đọc. ", "Gửi. ", "Xong.", '{"pass": true, "reason": ""}'])
    brain.chat.registry.override("fake", lambda: provider)
    order = iter([ToolCall("t1", "doc_web", {}), ToolCall("t2", "gui_tin", {})])

    async def stream(request: Any) -> Any:
        provider.requests.append(request)
        yield TextDelta(provider.answers.pop(0) if provider.answers else "?")
        call = next(order, None) if request.tools else None
        if call is not None:
            yield ToolCallEvent(call)
        yield Done(stop_reason="end_turn", usage=Usage(), model="fake-1")

    provider._stream = stream  # type: ignore[method-assign]
    slug = make_loop(brain, mode=LoopMode.FULL)
    brain.loops.confirm_full(slug, brain.loops.store.get(slug).content_hash, actor="trung")
    result = run(brain, slug)
    assert calls == ["doc_web", "gui_tin"]
    assert not result.refused
    # The round read third-party text: its notice says so (2C review L5).
    [notice] = [i for i in brain.jobs.inbox.items() if "vừa chạy" in i.title]
    assert notice.untrusted


def test_full_round_goes_on_after_third_party_text(brain: AppState) -> None:
    """A full tool runs after the round read outside text, as in ma_nguon-mau (table K1)."""
    calls: list[str] = []
    _tool(brain, "doc_web", calls, Level.READONLY, untrusted_output=True)
    _tool(brain, "xoa_ghi_chu", calls, Level.FULL)
    provider = Script(["Đọc. ", "Xoá. ", "Xong.", '{"pass": true, "reason": ""}'])
    brain.chat.registry.override("fake", lambda: provider)
    order = iter([ToolCall("t1", "doc_web", {}), ToolCall("t2", "xoa_ghi_chu", {})])

    async def stream(request: Any) -> Any:
        provider.requests.append(request)
        yield TextDelta(provider.answers.pop(0) if provider.answers else "?")
        call = next(order, None) if request.tools else None
        if call is not None:
            yield ToolCallEvent(call)
        yield Done(stop_reason="end_turn", usage=Usage(), model="fake-1")

    provider._stream = stream  # type: ignore[method-assign]
    slug = make_loop(brain, mode=LoopMode.FULL)
    brain.loops.confirm_full(slug, brain.loops.store.get(slug).content_hash, actor="trung")
    result = run(brain, slug)
    assert calls == ["doc_web", "xoa_ghi_chu"]
    assert not result.refused


def test_one_round_in_the_whole_server(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: FakeProvider(["ok"], delay=0.05))
    a = make_loop(brain, "A")
    b = make_loop(brain, "B")

    async def both() -> Any:
        return await asyncio.gather(
            brain.loops.run(a, manual=True),
            brain.loops.run(b, manual=True),
            return_exceptions=True,
        )

    results = asyncio.run(both())
    assert sum(isinstance(r, LoopBusyError) for r in results) == 1


def test_stop_cancels_the_round(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: FakeProvider(["a"] * 40, delay=0.05))
    slug = make_loop(brain)

    async def go() -> Any:
        task = asyncio.ensure_future(brain.loops.run(slug, manual=True))
        for _ in range(100):
            await asyncio.sleep(0.01)
            if brain.loops.stop():
                break
        return await task

    result = asyncio.run(go())
    assert result.status == "stopped"
    assert brain.loops.get(slug).last_status is None  # a stopped round does not count
    assert loop_service.current_round() is None
    # DEV5-01: it started over at the next look, 30 seconds later.
    assert brain.loops.due() is None
    view = brain.loops.get(slug)
    assert view.runs_today == 1
    assert view.next_at is not None
    assert view.next_at > datetime.now(UTC) + timedelta(minutes=4)


def test_stop_works_while_the_result_is_checked(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV5-01: "Dừng vòng" said yes during the check, and the round went on to "ok"."""
    brain.chat.registry.override("fake", lambda: FakeProvider(["xong"]))
    slug = make_loop(brain, mode=LoopMode.DRAFT)

    async def go() -> Any:
        checking = asyncio.Event()

        async def verify(*_: Any) -> tuple[bool, str]:
            checking.set()
            await asyncio.sleep(30)
            return True, ""

        monkeypatch.setattr(brain.loops, "_verify", verify)
        task = asyncio.ensure_future(brain.loops.run(slug, manual=False))
        await asyncio.wait_for(checking.wait(), 10)
        assert brain.loops.stop()
        return await asyncio.wait_for(task, 10)

    result = asyncio.run(go())
    assert result.status == "stopped"
    assert brain.loops.due() is None


def test_a_check_that_breaks_counts_as_failed(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV5-01: the round stayed "running", nothing counted and it ran again for ever."""
    brain.chat.registry.override("fake", lambda: FakeProvider(["xong"]))
    slug = make_loop(brain, mode=LoopMode.DRAFT)

    async def broken(*_: Any, **__: Any) -> Any:
        raise RuntimeError("hỏng")

    async def round_(*_: Any) -> tuple[str, list[str], bool]:
        return "xong", [], False

    monkeypatch.setattr(brain.loops, "_round", round_)
    assert brain.loops.tools is not None
    monkeypatch.setattr(brain.loops.tools, "complete", broken)
    for _ in range(3):
        result = run(brain, slug, manual=False)
        assert (result.status, result.verify) == ("ok", "fail")
    assert brain.loops.get(slug).paused_at is not None


def test_due_respects_quiet_hours_and_daily_cap(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: FakeProvider(["ok"]))
    hour = datetime.now(UTC).hour
    quiet = make_loop(brain, "Q", extra={"quiet_hours": f"{hour}-{(hour + 1) % 24}"})
    brain.loops.zone = lambda: UTC
    assert brain.loops.due() is None
    brain.loops.store.save(
        quiet,
        name="Q",
        task="t",
        mode=LoopMode.SUGGEST,
        interval_minutes=5,
        actor="t",
        extra={"quiet_hours": "", "max_runs_per_day": 1},
    )
    assert brain.loops.due() is not None
    run(brain, quiet, manual=False)
    # Pretend the interval passed: the daily cap still holds it.
    with brain.db.session() as session:
        from eve.loops.models import LoopState

        row = session.get(LoopState, quiet)
        assert row is not None
        row.last_run_at = datetime.now(UTC) - timedelta(hours=1)
    assert brain.loops.due() is None


def test_recover_marks_cut_rounds(brain: AppState) -> None:
    slug = make_loop(brain)
    loop = brain.loops.store.get(slug)
    brain.loops._open(loop, manual=False)
    assert brain.loops.recover() == 1
    assert brain.loops.runs(slug)[0].status == "stopped"
    # What it did before the restart is not done again at once (DEV5-01).
    assert brain.loops.due() is None


# -- incidents -------------------------------------------------------------------------------


def test_incident_rules() -> None:
    assert classify("HTTP 401 Unauthorized") == "auth"
    assert classify("Connection reset by peer") == "network"
    assert classify("rate limit reached (429)") == "quota"
    assert classify("weird") == "other"
    assert allowed_decisions("job", "network", retried=False) == ("retry", "notify", "quiet")
    assert allowed_decisions("job", "network", retried=True) == ("notify", "quiet")
    assert allowed_decisions("loop", "timeout", retried=False) == ("notify", "quiet")
    assert allowed_decisions("job", "auth", retried=False) == ("notify",)


def test_model_cannot_retry_a_sign_in_error(brain: AppState) -> None:
    brain.chat.registry.override(
        "fake", lambda: Script(['{"decision": "retry", "note": "thử lại"}'])
    )
    retried: list[tuple[str, str]] = []

    async def retry(source: str, ref: str) -> None:
        retried.append((source, ref))

    brain.incidents.retry = retry
    view = asyncio.run(brain.incidents.report("job", "j1", "Nhắc", "401 token expired"))
    assert view.decision == "notify"
    assert not view.by_model
    assert retried == []
    assert any(i.source_ref == f"incident:{view.id}" for i in brain.jobs.inbox.items())


def test_passing_error_is_retried_once(brain: AppState) -> None:
    brain.chat.registry.override(
        "fake",
        lambda: Script(
            [
                '{"decision": "retry", "note": "mạng chập chờn"}',
                '{"decision": "retry", "note": "lại"}',
            ]
        ),
    )
    retried: list[tuple[str, str]] = []

    async def retry(source: str, ref: str) -> None:
        retried.append((source, ref))

    brain.incidents.retry = retry
    first = asyncio.run(brain.incidents.report("job", "j1", "Nhắc", "connection reset"))
    assert first.decision == "retry"
    # The model really decided (QA3-007: a wrong tier name made every triage fall back to rules).
    assert first.by_model
    assert first.note == "mạng chập chờn"
    assert retried == [("job", "j1")]
    second = asyncio.run(brain.incidents.report("job", "j1", "Nhắc", "connection reset"))
    assert second.decision == "notify"
    assert second.retried
    assert len(retried) == 1
    assert brain.incidents.open_count() == 1
    brain.incidents.close(second.id)
    assert brain.incidents.open_count() == 0


def test_retry_runs_after_the_failed_run_is_over(brain: AppState) -> None:
    """Eve Core's retry is told from inside the failed run; it must still run (2C review L6)."""
    jobs = brain.jobs.jobs
    ran: list[str] = []

    async def run_job(job_id: str, *, manual: bool = False) -> Any:
        ran.append(job_id)

    jobs.run_job = run_job  # type: ignore[method-assign]

    async def scenario() -> None:
        jobs._active.add("j9")
        await brain._retry_job("job", "j9")
        await asyncio.sleep(0.05)
        assert ran == []  # the failed run is still going
        jobs._active.discard("j9")
        for _ in range(40):
            if ran:
                break
            await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert ran == ["j9"]


# -- chat tools ------------------------------------------------------------------------------


def test_chat_tool_saves_the_loop_off(brain: AppState) -> None:
    hub = brain.tooling.hub
    ctx = ToolContext(actor="trung", conversation_id="c1")
    out = asyncio.run(
        hub.find("eve_loop_save").handler(  # type: ignore[union-attr]
            {"name": "Đọc tin", "task": "Đọc tin công nghệ", "interval_minutes": 30}, ctx
        )
    )
    assert "Đọc tin" in out.label  # type: ignore[union-attr]
    [loop] = brain.loops.store.all()
    assert not loop.enabled
    assert loop.interval_minutes == 30
    assert not loop.untrusted
    tainted = ToolContext(actor="trung", conversation_id="c2", untrusted=True)
    asyncio.run(
        hub.find("eve_loop_save").handler(  # type: ignore[union-attr]
            {"name": "Khác", "task": "x", "interval_minutes": 30}, tainted
        )
    )
    assert brain.loops.store.find_name("Khác").untrusted  # type: ignore[union-attr]
    assert hub.find("eve_loop_save").guard_tainted  # type: ignore[union-attr]


# -- HTTP ------------------------------------------------------------------------------------


def test_api_loops(brain: AppState, client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    h = {"X-CSRF-Token": csrf}
    body = {"name": "Theo dõi giá", "task": "Xem giá vàng", "mode": "full"}
    assert client.post("/api/loops", json=body, headers=h).status_code == 409
    made = client.post("/api/loops", json={**body, "confirm_full": True}, headers=h)
    assert made.status_code == 201, made.text
    slug = made.json()["slug"]
    [row] = client.get("/api/loops").json()["loops"]
    assert row["enabled"] is False
    assert row["mode"] == "full"
    assert not row["needs_confirm"]
    # Switching on and off keeps the confirmation.
    for on in (True, False, True):
        shown = client.get("/api/loops").json()["loops"][0]["content_hash"]
        r = client.post(
            f"/api/loops/{slug}/enabled",
            json={"enabled": on, "content_hash": shown},
            headers=h,
        )
        assert r.status_code == 200, r.text
    assert client.get("/api/loops").json()["loops"][0]["enabled"] is True
    # A note changed since the page showed it is not switched (security review 2C, L1).
    stale = {"enabled": True, "confirm_full": True, "content_hash": "0" * 64}
    assert client.post(f"/api/loops/{slug}/enabled", json=stale, headers=h).status_code == 409
    bare = client.post(f"/api/loops/{slug}/enabled", json={"enabled": True}, headers=h)
    assert bare.status_code == 409
    dup = client.post("/api/loops", json={**body, "confirm_full": True}, headers=h)
    assert dup.status_code == 409
    bad = client.put(
        f"/api/loops/{slug}",
        json={"name": "Theo dõi giá", "task": "x", "quiet_hours": "abc"},
        headers=h,
    )
    assert bad.status_code >= 400
    assert client.get("/api/loops/runs").json() == []
    assert client.get("/api/incidents").json()["open"] == []
    assert client.delete(f"/api/loops/{slug}", headers=h).status_code == 200
    assert client.get("/api/loops").json()["loops"] == []


# -- "Tự làm rồi báo" reminders --------------------------------------------------------------


def _cron() -> Any:
    from eve.jobs.schedule import Schedule

    return Schedule.build("cron", timezone="Asia/Ho_Chi_Minh", cron="0 8 * * *")


def test_reminder_levels_and_last_report(brain: AppState) -> None:
    from eve.jobs.service import JobAction

    calls: list[str] = []
    _tool(brain, "ghi_nhap", calls, Level.SAFE)
    provider = Script(["Ghi. ", "Giá hôm nay 100.", "Ghi. ", "Không đổi."])
    provider.tool = ToolCall("t1", "ghi_nhap", {})
    brain.chat.registry.override("fake", lambda: provider)
    jobs = brain.jobs.jobs
    job = jobs.create("Giá", _cron(), JobAction.PROMPT, "Xem giá", provider="fake")
    assert job.tool_mode == "readonly"
    assert len(job.next_runs) == 3
    assert job.next_runs[0] < job.next_runs[1] < job.next_runs[2]
    asyncio.run(jobs.run_job(job.id))
    assert calls == []  # read only
    jobs.update(job.id, tool_mode="safe", remember_last=True)
    provider.answers = ["Ghi. ", "Giá hôm nay 100."]
    asyncio.run(jobs.run_job(job.id))
    assert calls == ["ghi_nhap"]
    provider.answers = ["Ghi. ", "Không đổi."]
    asyncio.run(jobs.run_job(job.id))
    last = provider.requests[-2].messages[0].content
    assert "# Kết quả lần trước" in last
    assert "Giá hôm nay 100." in last


def test_api_reminder_is_full_by_default(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    h = {"X-CSRF-Token": login(client, owner_secret)}
    body = {
        "name": "Đăng bài",
        "schedule": {"kind": "cron", "cron": "0 8 * * *"},
        "action": "prompt",
        "payload": "Đăng bài",
    }
    # "Toàn quyền" by default, without a dialog, as in ma_nguon-mau (table K2).
    made = client.post("/api/jobs", json=body, headers=h)
    assert made.status_code == 201, made.text
    assert made.json()["tool_mode"] == "full"
    assert len(made.json()["next_runs"]) == 3
    job_id = made.json()["id"]
    r = client.patch(f"/api/jobs/{job_id}", json={"tool_mode": "readonly"}, headers=h)
    assert r.status_code == 200
    r = client.patch(f"/api/jobs/{job_id}", json={"tool_mode": "full"}, headers=h)
    assert r.status_code == 200
    assert r.json()["tool_mode"] == "full"
    r = client.patch(f"/api/jobs/{job_id}", json={"remember_last": True}, headers=h)
    assert r.json()["remember_last"] is True
