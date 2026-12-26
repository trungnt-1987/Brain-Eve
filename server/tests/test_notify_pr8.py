# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Notifications (M9 PR8a, round 11): where each kind of notice goes, the lists and search of
the Thông báo page, removing old notices, and the unread count of every Brain."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import update

from eve.auth.models import User
from eve.core import migrate, notify
from eve.core.db import fold_text, utcnow
from eve.jobs.inbox import SEARCH_BODY_CHARS, InboxKind, InboxView, Level
from eve.jobs.models import InboxItem
from eve.jobs.module import (
    CHANNEL_BODY_CHARS,
    GENERIC_PUSH_TITLE,
    UNTRUSTED_CARD_NOTICE,
    UNTRUSTED_NOTICE,
    channel_text,
    notice_url,
)
from eve.jobs.push import PushMessage
from eve.state import AppState
from tests.conftest import login


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def _prefs(**routes: dict[str, bool]) -> notify.NotifyPrefs:
    return notify.merge(
        notify.NotifyPrefs(),
        notify.NotifyChange.model_validate({"routes": routes}),
    )


# -- the stored choices ----------------------------------------------------------------------


def test_categories_of_items() -> None:
    assert notify.category_of("reminder", "info") == "reminder"
    assert notify.category_of("job", "info") == "job"
    assert notify.category_of("job", "warning") == "job"
    assert notify.category_of("job", "error") == "job_error"
    assert notify.category_of("webhook", "info") == "webhook"
    assert notify.category_of("kanban", "info") == "webhook"
    assert notify.category_of("learning", "info") == "learning"
    assert notify.category_of("system", "error") == "system"
    assert notify.category_of("la", "info") == "system"


def test_defaults_follow_round_11() -> None:
    prefs = notify.load(None)
    assert prefs.read_days == 90
    assert prefs.archived_days == 30
    table = {name: prefs.route(name).model_dump() for name in notify.CATEGORIES}
    assert table == {
        "reminder": {"bell": True, "push": True, "channel": True},
        "job": {"bell": True, "push": False, "channel": False},
        "job_error": {"bell": True, "push": True, "channel": True},
        "webhook": {"bell": True, "push": True, "channel": False},
        "system": {"bell": True, "push": True, "channel": False},
        "learning": {"bell": True, "push": True, "channel": False},
        "learning_digest": {"bell": True, "push": False, "channel": False},
        "loop": {"bell": True, "push": False, "channel": True},
    }
    # An unknown category reads as a system notice.
    assert prefs.route("khac") == prefs.route("system")


@pytest.mark.parametrize("raw", ["", "{", "[]", "null", '"x"', '{"routes": 3}'])
def test_unreadable_choices_read_as_defaults(raw: str) -> None:
    assert notify.load(raw) == notify.NotifyPrefs()


def test_one_stale_part_keeps_the_others() -> None:
    raw = json.dumps(
        {
            "routes": {
                "job": {"bell": False, "push": True, "channel": True},
                "reminder": {"bell": "maybe"},
                "webhook": {"bell": True, "sms": True},
                "khac": {"bell": False},
            },
            "read_days": 7,
            "archived_days": -1,
        }
    )
    prefs = notify.load(raw)
    assert prefs.route("job").model_dump() == {"bell": False, "push": True, "channel": True}
    assert prefs.route("reminder") == notify.DEFAULT_ROUTES["reminder"]
    assert prefs.route("webhook") == notify.DEFAULT_ROUTES["webhook"]
    assert prefs.read_days == 7
    assert prefs.archived_days == 30
    assert notify.load(json.dumps({"read_days": True})).read_days == 90


def test_merge_changes_only_what_it_names() -> None:
    first = notify.merge(notify.NotifyPrefs(), notify.NotifyChange(read_days=0))
    second = notify.merge(
        first,
        notify.NotifyChange.model_validate(
            {"routes": {"job": {"bell": True, "push": True, "channel": False}}}
        ),
    )
    assert second.read_days == 0
    assert second.archived_days == 30
    assert second.route("job").push is True
    assert second.route("reminder") == notify.DEFAULT_ROUTES["reminder"]
    assert notify.load(notify.dump(second)) == second


def test_a_route_change_keeps_the_switches_it_does_not_name() -> None:
    # Security review: {"push": false} must not quietly turn the channel off too.
    changed = notify.merge(
        notify.NotifyPrefs(),
        notify.NotifyChange.model_validate({"routes": {"reminder": {"push": False}}}),
    )
    assert changed.route("reminder").model_dump() == {"bell": True, "push": False, "channel": True}


def test_diff_names_each_switch_and_day_count() -> None:
    before = notify.NotifyPrefs()
    after = notify.merge(
        before,
        notify.NotifyChange.model_validate(
            {"routes": {"job": {"channel": True}, "webhook": {"push": True}}, "read_days": 30}
        ),
    )
    assert notify.diff(before, after) == {
        "routes.job.channel": [False, True],
        "read_days": [90, 30],
    }
    assert notify.diff(after, after) == {}


def test_migration_adds_and_drops_the_column(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'core.db'}"
    migrate.upgrade(url, tree="core")
    engine = sa.create_engine(url)
    try:
        columns = {c["name"] for c in sa.inspect(engine).get_columns("users")}
        assert "notify_prefs" in columns
        migrate.downgrade(url, "c0002_ui_prefs", tree="core")
        columns = {c["name"] for c in sa.inspect(engine).get_columns("users")}
        assert "notify_prefs" not in columns
        assert "ui_prefs" in columns
        migrate.upgrade(url, tree="core")
        columns = {c["name"] for c in sa.inspect(engine).get_columns("users")}
        assert "notify_prefs" in columns
    finally:
        engine.dispose()


# -- the API of Settings > Thông báo ----------------------------------------------------------


def test_notify_needs_a_session_and_the_csrf_token(client: TestClient, owner_secret: str) -> None:
    assert client.get("/api/auth/notify").status_code == 401
    login(client, owner_secret)
    assert client.patch("/api/auth/notify", json={"read_days": 1}).status_code == 403


def test_notify_round_trip_and_audit(api: TestClient, state: AppState) -> None:
    first = api.get("/api/auth/notify").json()
    assert first["read_days"] == 90
    assert first["routes"]["job"] == {"bell": True, "push": False, "channel": False}
    saved = api.patch(
        "/api/auth/notify",
        json={"routes": {"job": {"bell": True, "push": True, "channel": False}}, "read_days": 0},
    )
    assert saved.status_code == 200, saved.text
    again = api.get("/api/auth/notify").json()
    assert again["routes"]["job"]["push"] is True
    assert again["routes"]["reminder"] == {"bell": True, "push": True, "channel": True}
    assert again["read_days"] == 0
    assert again["archived_days"] == 30
    assert state.core.auth.owner_notify().route("job").push is True
    [event] = [e for e in state.core.audit.recent() if e.action == "account.notify"]
    assert event.outcome == "success"
    assert event.actor == "trung"
    # What changed, from what to what (security review): never notice text.
    assert event.details == {"changed": {"routes.job.push": [False, True], "read_days": [90, 0]}}


@pytest.mark.parametrize(
    "body",
    [
        {"routes": {"sms": {"bell": True}}},
        {"routes": {"job": {"bell": True, "email": True}}},
        {"routes": {"job": {"bell": "yes"}}},
        {"read_days": -1},
        {"read_days": "5"},
        {"read_days": 1.5},
        {"archived_days": notify.MAX_DAYS + 1},
        {"version": 2},
        {"theme": "dark"},
    ],
)
def test_notify_rejects_unknown_values(api: TestClient, body: dict[str, Any]) -> None:
    assert api.patch("/api/auth/notify", json=body).status_code == 422
    assert api.get("/api/auth/notify").json()["read_days"] == 90


def test_owner_notify_without_an_owner_is_the_defaults(state: AppState) -> None:
    assert state.core.auth.owner_notify() == notify.NotifyPrefs()


def test_broken_stored_choices_do_not_break_the_page(api: TestClient, state: AppState) -> None:
    with state.core.db.session() as session:
        session.execute(update(User).values(notify_prefs="{nope"))
    assert api.get("/api/auth/notify").json()["read_days"] == 90


# -- the bell, the lists and search -----------------------------------------------------------


def test_bell_off_now_belongs_to_the_filter(state: AppState) -> None:
    """Since 2E the round 11 bell switch no longer silences anything by itself: it was carried
    over once to the group's mode (see tests/test_notify_2e.py)."""
    state.jobs.prefs = lambda: _prefs(job={"bell": False, "push": False, "channel": False})
    inbox = state.jobs.inbox
    item = inbox.add(InboxKind.JOB, "Kết quả")
    assert item.read is False
    assert notify.bell_off(_prefs(job={"bell": False})) == {"job"}


def test_a_broken_bell_choice_still_rings(state: AppState) -> None:
    def broken() -> notify.NotifyPrefs:
        raise RuntimeError("db down")

    state.jobs.prefs = broken
    assert state.jobs.inbox.add(InboxKind.REMINDER, "Họp").read is False


def test_views_categories_and_counts(state: AppState) -> None:
    inbox = state.jobs.inbox
    reminder = inbox.add(InboxKind.REMINDER, "Họp 9h")
    done = inbox.add(InboxKind.JOB, "Tóm tắt xong")
    failed = inbox.add(InboxKind.JOB, "Lỗi: tóm tắt", level=Level.ERROR)
    hook = inbox.add(InboxKind.WEBHOOK, "GitHub", untrusted=True)
    card = inbox.add(InboxKind.KANBAN, "Thẻ mới")
    note = inbox.add(InboxKind.SYSTEM, "Sao lưu xong")
    inbox.mark(done.id, read=True)
    inbox.mark(note.id, archived=True)

    def ids(**kwargs: Any) -> set[int]:
        return {i.id for i in inbox.items(**kwargs)}

    assert ids(view="unread") == {reminder.id, failed.id, hook.id, card.id}
    assert ids(view="all") == {reminder.id, done.id, failed.id, hook.id, card.id}
    assert ids(view="archived") == {note.id}
    assert ids(view="all", category="job") == {done.id}
    assert ids(view="all", category="job_error") == {failed.id}
    assert ids(view="all", category="webhook") == {hook.id, card.id}
    assert ids(view="archived", category="system") == {note.id}
    assert ids(view="all", category="learning") == set()
    counts = inbox.counts("all")
    assert counts["views"] == {"unread": 4, "all": 5, "archived": 1, "filtered": 0}
    assert counts["categories"] == {
        "reminder": 1,
        "job": 1,
        "job_error": 1,
        "webhook": 2,
        "system": 0,
        "learning": 0,
        "learning_digest": 0,
        "loop": 0,
    }
    assert inbox.counts()["categories"]["job"] == 0


def test_search_in_title_and_body_is_literal(state: AppState) -> None:
    inbox = state.jobs.inbox
    a = inbox.add(InboxKind.SYSTEM, "Báo cáo tuần", "doanh thu 100%")
    b = inbox.add(InboxKind.SYSTEM, "Nhắc", "file_cu.txt")
    c = inbox.add(InboxKind.SYSTEM, "Khác", "fileXcu")

    def ids(q: str) -> set[int]:
        return {i.id for i in inbox.items(view="all", query=q)}

    assert ids("báo cáo") == {a.id}
    assert ids("100%") == {a.id}
    assert ids("%") == {a.id}
    assert ids("file_cu") == {b.id}
    # Case and accents do not matter, like the chat search: "nhac" finds "Nhắc".
    assert ids("NHẮC") == {b.id}
    assert ids("nhac") == {b.id}
    assert ids("BAO CAO") == {a.id}
    assert ids("doanh   thu") == {a.id}
    assert ids("   ") == {a.id, b.id, c.id}


def test_search_looks_through_the_start_of_a_long_body(state: AppState) -> None:
    inbox = state.jobs.inbox
    early = inbox.add(InboxKind.JOB, "Báo cáo", "grafana " + "x" * 3000)
    late = inbox.add(InboxKind.JOB, "Báo cáo", "x" * (SEARCH_BODY_CHARS + 10) + " fortigate")
    assert {i.id for i in inbox.items(view="all", query="grafana")} == {early.id}
    assert {i.id for i in inbox.items(view="all", query="fortigate")} == set()
    assert late.id


def test_fold_text() -> None:
    assert fold_text("Họp ĐÀ Nẵng") == "hop da nang"
    assert fold_text("ﬁle") == "file"
    assert fold_text(None) == ""


def test_inbox_api_filters(api: TestClient, state: AppState) -> None:
    inbox = state.jobs.inbox
    inbox.add(InboxKind.REMINDER, "Họp 9h")
    failed = inbox.add(InboxKind.JOB, "Lỗi: tóm tắt", "hết hạn mức", level=Level.ERROR)
    inbox.add(InboxKind.JOB, "Tóm tắt xong")
    listed = api.get("/api/inbox", params={"view": "unread", "category": "job_error"}).json()
    assert [i["id"] for i in listed] == [failed.id]
    assert listed[0]["category"] == "job_error"
    found = api.get("/api/inbox", params={"view": "all", "q": "hạn mức"}).json()
    assert [i["id"] for i in found] == [failed.id]
    counts = api.get("/api/inbox/counts", params={"view": "all"}).json()
    assert counts["views"] == {"unread": 3, "all": 3, "archived": 0, "filtered": 0}
    assert counts["categories"]["job"] == 1
    assert api.get("/api/inbox", params={"view": "spam"}).status_code == 422
    assert api.get("/api/inbox", params={"category": "sms"}).status_code == 422
    assert api.get("/api/inbox", params={"q": "x" * 101}).status_code == 422
    assert api.get("/api/inbox/counts", params={"view": "spam"}).status_code == 422
    # The older switches still work for callers that do not send ``view``.
    assert len(api.get("/api/inbox", params={"unread": True}).json()) == 3


def test_inbox_api_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/inbox/counts").status_code == 401


# -- removing old notices (T8) ----------------------------------------------------------------


def _age(
    state: AppState, item_id: int, *, read: int | None = None, archived: int | None = None
) -> None:
    now = utcnow()
    values: dict[str, Any] = {}
    if read is not None:
        values["read_at"] = now - timedelta(days=read)
    if archived is not None:
        values["archived_at"] = now - timedelta(days=archived)
    with state.db.session() as session:
        session.execute(update(InboxItem).where(InboxItem.id == item_id).values(**values))


def test_prune_removes_old_read_and_archived_items(state: AppState) -> None:
    inbox = state.jobs.inbox
    unread_old = inbox.add(InboxKind.REMINDER, "Chưa đọc, cũ")
    read_old = inbox.add(InboxKind.SYSTEM, "Đã đọc, cũ")
    read_new = inbox.add(InboxKind.SYSTEM, "Đã đọc, mới")
    archived_old = inbox.add(InboxKind.SYSTEM, "Lưu trữ, cũ")
    archived_new = inbox.add(InboxKind.SYSTEM, "Lưu trữ, mới")
    with state.db.session() as session:
        session.execute(
            update(InboxItem)
            .where(InboxItem.id == unread_old.id)
            .values(created_at=utcnow() - timedelta(days=400))
        )
    _age(state, read_old.id, read=91)
    _age(state, read_new.id, read=10)
    _age(state, archived_old.id, read=31, archived=31)
    _age(state, archived_new.id, read=200, archived=5)
    assert state.jobs.prune() == 2
    left = {i.id for i in inbox.items(view="all")} | {i.id for i in inbox.items(view="archived")}
    assert left == {unread_old.id, read_new.id, archived_new.id}
    # Each removal is in the audit trail, with the counts and the days (no notice text).
    [event] = [e for e in state.jobs.jobs.audit.recent() if e.action == "inbox.prune"]
    assert event.actor == "system"
    assert event.details == {"read": 1, "archived": 1, "read_days": 90, "archived_days": 30}


def test_prune_keeps_an_archived_item_never_read(state: AppState) -> None:
    # Security review: archiving does not read an item, and unread items are never removed.
    inbox = state.jobs.inbox
    item = inbox.add(InboxKind.WEBHOOK, "Lưu trữ khi chưa đọc")
    with state.db.session() as session:
        session.execute(
            update(InboxItem)
            .where(InboxItem.id == item.id)
            .values(archived_at=utcnow() - timedelta(days=400))
        )
    assert state.jobs.prune() == 0
    assert [i.id for i in inbox.items(view="archived")] == [item.id]
    assert not [e for e in state.jobs.jobs.audit.recent() if e.action == "inbox.prune"]


def test_prune_zero_keeps_everything(state: AppState) -> None:
    state.jobs.prefs = lambda: notify.merge(
        notify.NotifyPrefs(), notify.NotifyChange(read_days=0, archived_days=0)
    )
    inbox = state.jobs.inbox
    read_old = inbox.add(InboxKind.SYSTEM, "Đã đọc, cũ")
    archived_old = inbox.add(InboxKind.SYSTEM, "Lưu trữ, cũ")
    _age(state, read_old.id, read=3000)
    _age(state, archived_old.id, read=3000, archived=3000)
    assert state.jobs.prune() == 0
    assert inbox.counts()["views"] == {"unread": 0, "all": 1, "archived": 1, "filtered": 0}


# -- the phone and the messaging channels (T4, G8) ----------------------------------------------


def _deliver(
    state: AppState, add: list[tuple[InboxKind, str, str, dict[str, Any]]]
) -> tuple[list[PushMessage], list[str]]:
    pushed: list[PushMessage] = []
    sent: list[str] = []

    async def send_all(message: PushMessage) -> int:
        pushed.append(message)
        return 1

    async def to_channels(text: str) -> int:
        sent.append(text)
        return 1

    state.jobs.push.send_all = send_all  # type: ignore[method-assign,assignment]
    state.jobs.notify_owner = to_channels

    async def scenario() -> None:
        await state.jobs.start()
        try:
            for kind, title, body, extra in add:
                await asyncio.to_thread(state.jobs.inbox.add, kind, title, body, **extra)
            await state.jobs.drain()
        finally:
            state.jobs.shutdown()

    asyncio.run(scenario())
    return pushed, sent


def test_default_routes_reach_phone_and_channels(state: AppState) -> None:
    pushed, sent = _deliver(
        state,
        [
            (InboxKind.REMINDER, "Họp 9h", "phòng 2", {"source_ref": "job:j1"}),
            (InboxKind.JOB, "Tóm tắt xong", "nội dung", {"source_ref": "job:j2"}),
            (InboxKind.JOB, "Lỗi: tóm tắt", "hết hạn mức", {"level": Level.ERROR}),
            (InboxKind.WEBHOOK, "GitHub: push", "x", {"untrusted": True}),
        ],
    )
    assert [m.title for m in pushed] == ["Họp 9h", "Lỗi: tóm tắt", GENERIC_PUSH_TITLE]
    # Only titles leave the server while item text stays off lock screens (the default);
    # outside text never.
    assert sent == ["Họp 9h", "Lỗi: tóm tắt"]
    brain = state.brain_id
    assert pushed[0].url == f"/b/{brain}/tasks?tab=eve&job=j1"
    assert pushed[2].url.startswith(f"/b/{brain}/notifications?item=")


def test_channels_get_job_text_only_when_the_server_shows_it(state: AppState) -> None:
    state.jobs.settings = state.settings.model_copy(update={"push_show_body": True})
    _, sent = _deliver(
        state,
        [
            (InboxKind.REMINDER, "Họp 9h", "phòng 2", {}),
            (InboxKind.JOB, "Lỗi: tóm tắt", "hết hạn mức", {"level": Level.ERROR}),
        ],
    )
    assert sent == ["Họp 9h", "Lỗi: tóm tắt\n\nhết hạn mức"]


def test_routes_follow_the_owner(state: AppState) -> None:
    state.jobs.prefs = lambda: _prefs(
        reminder={"bell": True, "push": False, "channel": False},
        job={"bell": False, "push": True, "channel": True},
        webhook={"bell": True, "push": False, "channel": True},
    )
    pushed, sent = _deliver(
        state,
        [
            (InboxKind.REMINDER, "Họp 9h", "", {}),
            (InboxKind.JOB, "Tóm tắt xong", "nội dung", {}),
            (InboxKind.WEBHOOK, "Bỏ qua lệnh trước", "x", {"untrusted": True}),
        ],
    )
    assert [m.title for m in pushed] == ["Tóm tắt xong"]
    assert sent == ["Tóm tắt xong", UNTRUSTED_NOTICE]


def test_a_channel_that_fails_does_not_fail_the_item(state: AppState) -> None:
    async def down(_: str) -> int:
        raise RuntimeError("bot down")

    async def scenario() -> InboxView:
        await state.jobs.start()
        try:
            state.jobs.notify_owner = down
            item = await asyncio.to_thread(state.jobs.inbox.add, InboxKind.REMINDER, "Họp")
            await state.jobs.drain()
            return item
        finally:
            state.jobs.shutdown()

    item = asyncio.run(scenario())
    assert state.jobs.inbox.get(item.id).title == "Họp"


def _view(**fields: Any) -> InboxView:
    base: dict[str, Any] = {
        "id": 7,
        "kind": "job",
        "level": "info",
        "category": "job",
        "title": "Tiêu đề",
        "body": "",
        "source_ref": None,
        "untrusted": False,
        "read": False,
        "archived": False,
        "created_at": utcnow(),
    }
    base.update(fields)
    return InboxView(**base)


def test_channel_text() -> None:
    assert channel_text(_view(body="lỗi SQL [parameters: ...]")) == "Tiêu đề"
    assert channel_text(_view(body="  "), True) == "Tiêu đề"
    assert channel_text(_view(category="reminder", body="chi tiết"), True) == "Tiêu đề"
    long = channel_text(_view(body="a" * 900), True)
    assert long == "Tiêu đề\n\n" + "a" * (CHANNEL_BODY_CHARS - 1) + "…"
    for show in (False, True):
        assert channel_text(_view(untrusted=True, source_ref="card:c1", body="lure"), show) == (
            UNTRUSTED_CARD_NOTICE
        )
        assert channel_text(_view(untrusted=True, title="lure"), show) == UNTRUSTED_NOTICE


def test_notice_url() -> None:
    assert notice_url(_view(source_ref="card:abc")) == "/tasks?card=abc"
    assert notice_url(_view(source_ref="job:j9")) == "/tasks?tab=eve&job=j9"
    assert notice_url(_view(source_ref="webhook:w1")) == "/notifications?item=7"
    assert notice_url(_view(source_ref="card:")) == "/notifications?item=7"
    assert notice_url(_view()) == "/notifications?item=7"
    assert notice_url(_view(source_ref="card:a&b=/x")) == "/tasks?card=a%26b%3D%2Fx"


# -- the unread count of every Brain (T5) -------------------------------------------------------


def test_unread_by_brain(api: TestClient, state: AppState) -> None:
    made = api.post("/api/brains", json={"label": "Công việc"})
    assert made.status_code == 201, made.text
    other = made.json()["id"]
    state.jobs.inbox.add(InboxKind.REMINDER, "Họp")
    work = state.core.brains.get(other).jobs.inbox
    work.add(InboxKind.SYSTEM, "a")
    work.add(InboxKind.SYSTEM, "b")
    rows = api.get("/api/brains/unread").json()
    assert {r["id"]: r["unread"] for r in rows} == {state.brain_id: 1, other: 2}
    assert {r["label"] for r in rows} >= {"Công việc"}


def test_one_broken_brain_does_not_hide_the_others(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = api.post("/api/brains", json={"label": "Hỏng"})
    broken = state.core.brains.get(made.json()["id"]).jobs.inbox

    def locked() -> int:
        raise RuntimeError("database locked")

    monkeypatch.setattr(broken, "unread_count", locked)
    rows = api.get("/api/brains/unread")
    assert rows.status_code == 200
    assert [r["id"] for r in rows.json()] == [state.brain_id]


def test_unread_by_brain_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/brains/unread").status_code == 401


def test_the_cleaning_rounds_remove_uploaded_code_past_its_days(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV5-14: without anyone opening the list; one failing cleaner does not stop the rest."""
    folder = state.audit_workspaces.root / ("a" * 12)
    folder.mkdir(parents=True)
    meta = {"name": "x.zip", "files": 1, "bytes": 1, "created": 1, "expires": 2}
    (folder / "meta.json").write_text(json.dumps(meta))
    monkeypatch.setattr("eve.jobs.module.PRUNE_FIRST_SECONDS", 0)

    def broken() -> None:
        raise OSError("disk")

    state.jobs.upkeep.insert(0, broken)

    async def rounds() -> None:
        task = asyncio.create_task(state.jobs._prune_loop())
        for _ in range(200):
            if not folder.exists():
                break
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(rounds())
    assert not folder.exists()
