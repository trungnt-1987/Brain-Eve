# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Bell round 2 (v0.0.3 Đợt 2, 2E, N9 to N12): groups and modes, "Đã lọc", the repeat rule,
"Nên báo" / "Không cần báo" with "Hoàn tác", the phone's budget and digest, the eve_notify tool
and the one-time carry-over of the round 11 bell switches."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.core import notify
from eve.core.notify_policy import (
    GROUPS,
    REPEAT_N,
    NotifyPolicy,
    digest_text,
    group_of,
    priority_of,
    signature,
)
from eve.jobs.inbox import InboxKind, Level
from eve.jobs.push import PushMessage
from eve.projects.scope import ALL_PROJECTS, NO_PROJECT, ProjectView
from eve.state import AppState
from eve.tools.notify import HIDDEN, NotifyTools
from tests.conftest import login


class Clock:
    def __init__(self, at: datetime) -> None:
        self.now = at.timestamp()

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _mode(policy: NotifyPolicy, group: str) -> str:
    return next(str(g["mode"]) for g in policy.status()["groups"] if g["group"] == group)


def _policy(at: datetime | None = None) -> tuple[NotifyPolicy, dict[str, str | None], Clock]:
    store: dict[str, str | None] = {"raw": None}
    clock = Clock(at or datetime(2026, 12, 6, 2, 0, tzinfo=UTC))

    def save(raw: str) -> None:
        store["raw"] = raw

    policy = NotifyPolicy(
        lambda: store["raw"], save, timezone=lambda: "Asia/Ho_Chi_Minh", clock=clock
    )
    return policy, store, clock


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


# -- what a notice is -------------------------------------------------------------------------


def test_groups_and_priorities() -> None:
    assert len(GROUPS) == 13
    assert group_of("reminder") == "reminder"
    assert group_of("learning") == "question"
    assert group_of("loop", source_ref="loop:x") == "job"
    assert group_of("job", source_ref="persona:agent:an") == "agent"
    assert group_of("system", source_ref="incident:7") == "incident"
    assert group_of("system", source_ref="models:claude") == "connection"
    assert group_of("system", source_ref="update:eve-v0.0.3") == "update"
    assert group_of("system", source_ref="settings:account") == "connection"
    assert group_of("system") == "other"
    assert priority_of("reminder") == "urgent"
    assert priority_of("question") == "urgent"
    assert priority_of("job", "error") == "urgent"
    assert priority_of("job", "warning") == "important"
    assert signature("Lỗi lần 3: https://x.y/z abc1234") == signature("Lỗi lần 4: http://a deadbee")
    assert signature("Việc 'A' lỗi") != signature("Việc 'B' lỗi")


# -- modes, repeat, rules ---------------------------------------------------------------------


def test_defaults_follow_table_1_n1() -> None:
    policy, _, _ = _policy()
    modes = {g["group"]: g["mode"] for g in policy.status()["groups"]}
    assert {g for g, m in modes.items() if m == "all"} == {
        "reminder",
        "question",
        "update",
        "answer",
    }
    assert {m for g, m in modes.items() if g not in ("reminder", "question", "update", "answer")}
    assert modes["job"] == "important"
    assert policy.decide("job", "important", "Xong").verdict == "loud"
    quiet = policy.decide("job", "info", "Ghi chú tiến độ")
    assert (quiet.verdict, quiet.filtered) == ("quiet", "mode")
    assert policy.decide("reminder", "info", "Uống nước").verdict == "loud"


def test_off_drops_and_counts_and_urgent_only() -> None:
    policy, store, _ = _policy()
    policy.set_mode("job", "off")
    assert policy.decide("job", "urgent", "Lỗi").verdict == "drop"
    policy.set_mode("agent", "urgent")
    assert policy.decide("agent", "important", "Gợi ý").verdict == "quiet"
    assert policy.decide("agent", "urgent", "Gấp").verdict == "loud"
    status = {g["group"]: g for g in policy.status()["groups"]}
    assert status["job"]["dropped"] == 1
    # Stored on the way out, read back by a new instance.
    again = NotifyPolicy(lambda: store["raw"], lambda raw: None)
    assert _mode(again, "job") == "off"


def test_repeat_rule_n10() -> None:
    policy, _, clock = _policy()
    verdicts = [policy.decide("job", "important", f"Đồng bộ lần {i}").verdict for i in range(5)]
    assert verdicts == ["loud"] * REPEAT_N + ["quiet", "quiet"]
    assert policy.decide("job", "important", "Đồng bộ lần 9").why == "repeat"
    # An urgent notice always rings, and the window ends after 6 hours.
    assert policy.decide("job", "urgent", "Đồng bộ lần 10").verdict == "loud"
    clock.advance(6 * 3600 + 1)
    assert policy.decide("job", "important", "Đồng bộ lần 11").verdict == "loud"


def test_waiting_cards_and_different_events_are_no_repeats() -> None:
    """QA3-07: the fourth card or the fourth server down must ring like the first."""
    policy, _, _ = _policy()

    def tell(group: str, title: str, source: str, body: str = "") -> str:
        return policy.decide(group, "important", title, source, body).why

    assert [
        tell("question", "Cần bạn duyệt: An xin chạy send_mail", f"approval:{i}") for i in range(6)
    ] == [""] * 6
    assert [tell("job", f"[M] Máy chủ {i} ngừng", "webhook:a") for i in range(6)] == [""] * 6
    assert [tell("job", "Webhook: GH", "webhook:a", f"đơn {i}") for i in range(6)] == [""] * 6
    # The very same event is still a repeat, per webhook.
    same = [tell("job", "Webhook: GH", "webhook:a", "như nhau") for _ in range(5)]
    assert same == [""] * REPEAT_N + ["repeat", "repeat"]
    assert tell("job", "Webhook: GH", "webhook:b", "như nhau") == ""
    # The owner's own rule on the kind still mutes them.
    policy.set_rule("question", signature("Cần bạn duyệt: An xin chạy send_mail"), "mute")
    assert tell("question", "Cần bạn duyệt: An xin chạy send_mail", "approval:9") == "muted"


def test_a_job_that_cries_wolf_loses_urgent_n3() -> None:
    policy, _, _ = _policy()
    # A job that fails on every run: the first CLAIM_MIN - 1 failures are urgent and ring.
    first = [policy.decide("job", "urgent", f"Lỗi lần {i}", "job:j1") for i in range(5)]
    assert all(d.priority == "urgent" and not d.lowered for d in first)
    sixth = policy.decide("job", "urgent", "Lỗi lần 6", "job:j1")
    assert sixth.lowered
    assert sixth.priority == "important"
    # Lowered, the repeat rule applies again: the job stops ringing at every run.
    assert (sixth.verdict, sixth.why) == ("quiet", "repeat")
    # Another job keeps its claim; a job that fails now and then keeps it too.
    assert not policy.decide("job", "urgent", "Lỗi", "job:j2").lowered
    for i in range(7):
        policy.decide("job", "urgent" if i % 2 else "important", "Báo cáo", "job:j3")
    assert policy.decide("job", "urgent", "Báo cáo", "job:j3").priority == "urgent"
    # Reminders, questions and incidents are never lowered.
    for _ in range(9):
        assert policy.decide("reminder", "urgent", "Họp", "reminder:1").priority == "urgent"
        assert policy.decide("incident", "urgent", "Sự cố", "incident:1").priority == "urgent"


def test_not_needed_mutes_the_kind_and_undo_restores_it() -> None:
    policy, _, _ = _policy()
    [change] = policy.react(
        "job", "Sao lưu 3 xong", priority="important", filtered=False, axis="not_needed"
    )
    assert (change["kind"], change["to"], change["set_by"]) == ("rule", "mute", "eve")
    muted = policy.decide("job", "important", "Sao lưu 4 xong")
    assert (muted.verdict, muted.why) == ("quiet", "muted")
    # Eve's mute never hides an urgent notice of that kind.
    assert policy.decide("job", "urgent", "Sao lưu 5 xong").verdict == "loud"
    assert policy.undo(change["id"]) is not None
    assert policy.undo(change["id"]) is None  # once
    assert policy.decide("job", "important", "Sao lưu 6 xong").verdict == "loud"


def test_not_needed_on_an_urgent_notice_is_the_owners_rule() -> None:
    policy, _, _ = _policy()
    [change] = policy.react(
        "reminder", "Uống nước", priority="urgent", filtered=False, axis="not_needed"
    )
    assert change["set_by"] == "owner"
    assert policy.decide("reminder", "urgent", "Uống nước").verdict == "quiet"


def test_needed_on_a_filtered_notice_always_rings() -> None:
    policy, _, _ = _policy()
    [change] = policy.react(
        "agent", "Tiến độ mục tiêu", priority="info", filtered=True, axis="needed"
    )
    assert change["to"] == "always"
    assert policy.decide("agent", "info", "Tiến độ mục tiêu").verdict == "loud"


def test_group_moves_one_notch_after_enough_feedback() -> None:
    policy, _, _ = _policy()
    changes: list[dict[str, Any]] = []
    for title in ("Một", "Hai"):
        changes += policy.react(
            "cost", f"Chi phí {title}", priority="important", filtered=False, axis="not_needed"
        )
    step = [c for c in changes if c["kind"] == "group"]
    assert len(step) == 1
    assert (step[0]["from"], step[0]["to"], step[0]["set_by"]) == ("important", "urgent", "eve")
    # Undo the step: back to "important", the rules stay.
    assert policy.undo(step[0]["id"]) is not None
    assert _mode(policy, "cost") == "important"


def test_eve_off_never_hides_urgent() -> None:
    policy, _, _ = _policy()
    policy.set_mode("chatbot", "off", set_by="eve")
    assert policy.decide("chatbot", "urgent", "Khách cần người thật").verdict == "loud"
    assert policy.decide("chatbot", "important", "Khách hỏi").verdict == "quiet"


def test_undo_refused_when_overtaken() -> None:
    policy, _, _ = _policy()
    first = policy.set_mode("job", "urgent")
    policy.set_mode("job", "all")
    assert first is not None
    assert policy.undo(first["id"]) is None


def test_bad_state_reads_as_defaults() -> None:
    policy = NotifyPolicy(lambda: '{"groups": [1], "rules": "x"}', lambda raw: None)
    assert policy.decide("job", "important", "x").verdict == "loud"
    broken = NotifyPolicy(lambda: "not json", lambda raw: None)
    assert _mode(broken, "job") == "important"


# -- the phone (N12) --------------------------------------------------------------------------


def test_push_budget_and_digest() -> None:
    policy, _, clock = _policy(datetime(2026, 12, 6, 3, 0, tzinfo=UTC))  # 10:00 in Hà Nội
    assert [policy.push_gate("important", 2) for _ in range(3)] == [True, True, False]
    assert policy.push_gate("urgent", 2) is True
    assert policy.push_gate("important", 0) is True  # 0 = no limit
    policy.queue_digest("job", "Báo cáo", 5, "/b/x")
    policy.queue_digest("suggest", "Gợi ý", 6, "/b/x")
    policy.queue_digest("job", "Báo cáo 2", 7, "/b/x")
    assert policy.digest_due() == ""  # 10:00: before 11:30
    clock.advance(1.5 * 3600 + 60)  # 11:31
    slot = policy.digest_due()
    assert slot.endswith("11:30")
    items = policy.take_digest(slot)
    assert len(items) == 3
    assert policy.take_digest(slot) == []
    assert policy.digest_due() == ""
    title, body = digest_text(items)
    assert title == "3 thông báo đáng xem"
    assert body == "Kết quả việc 2, Gợi ý của trợ lý 1"
    today = policy.stats()[-1]
    assert (today["push"], today["held"], today["digest"]) == (4, 1, 1)
    assert len(policy.stats()) == 7


def test_prefs_have_budget_and_digest() -> None:
    prefs = notify.load('{"push_daily": 3, "digest": false}')
    assert (prefs.push_daily, prefs.digest) == (3, False)
    assert notify.load('{"push_daily": 99}').push_daily == notify.DEFAULT_PUSH_DAILY
    changed = notify.merge(prefs, notify.NotifyChange(push_daily=0, digest=True))
    assert notify.diff(prefs, changed) == {"push_daily": [3, 0], "digest": [False, True]}


def _deliver(state: AppState, adds: list[tuple[Any, ...]]) -> tuple[list[PushMessage], list[str]]:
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
            for kind, title, extra in adds:
                await asyncio.to_thread(state.jobs.inbox.add, kind, title, "", **extra)
            await state.jobs.drain()
        finally:
            state.jobs.shutdown()

    asyncio.run(scenario())
    return pushed, sent


def test_filtered_notices_do_not_buzz_but_scheduled_ones_reach_channels(state: AppState) -> None:
    policy = state.core.notify_policy
    policy.set_mode("job", "urgent")
    state.jobs.prefs = lambda: notify.merge(
        notify.NotifyPrefs(),
        notify.NotifyChange.model_validate(
            {"routes": {"job": {"push": True, "channel": True}, "loop": {"channel": True}}}
        ),
    )
    pushed, sent = _deliver(
        state,
        [
            (InboxKind.JOB, "Kết quả của bạn", {}),
            (InboxKind.JOB, "Báo cáo hằng ngày", {"source_ref": "job:j1"}),
            (InboxKind.JOB, "Lỗi: báo cáo", {"level": Level.ERROR}),
        ],
    )
    assert [m.title for m in pushed] == ["Lỗi: báo cáo"]
    # A scheduled job's result still reaches the channels it was set to (as ma_nguon-mau).
    assert sent == ["Báo cáo hằng ngày", "Lỗi: báo cáo"]
    queue = policy._data()["digest"]["queue"]
    assert [q["title"] for q in queue] == ["Kết quả của bạn", "Báo cáo hằng ngày"]
    filtered = state.jobs.inbox.items(view="filtered")
    assert {i.title for i in filtered} == {"Kết quả của bạn", "Báo cáo hằng ngày"}
    assert all(i.read for i in filtered)
    assert state.jobs.inbox.counts()["views"]["filtered"] == 2


def test_budget_holds_pushes_for_the_digest(state: AppState) -> None:
    state.jobs.prefs = lambda: notify.merge(
        notify.NotifyPrefs(),
        notify.NotifyChange.model_validate({"push_daily": 1, "routes": {"job": {"push": True}}}),
    )
    pushed, _ = _deliver(
        state, [(InboxKind.JOB, "Việc A xong", {}), (InboxKind.JOB, "Việc B xong", {})]
    )
    assert [m.title for m in pushed] == ["Việc A xong"]
    assert [q["title"] for q in state.core.notify_policy._data()["digest"]["queue"]] == [
        "Việc B xong"
    ]


def test_a_group_turned_off_stores_nothing(state: AppState) -> None:
    state.core.notify_policy.set_mode("other", "off")
    item = state.jobs.inbox.add(InboxKind.SYSTEM, "Thông tin")
    assert item.id == 0
    assert state.jobs.inbox.items(view="all") == []


def test_digest_push_carries_counts_only(state: AppState, owner_secret: str) -> None:
    policy = state.core.notify_policy
    policy.queue_digest("job", "Bí mật trong tiêu đề", 1, "/b/abc")
    policy._data()["digest"]["last_slot"] = ""
    policy.digest_due = lambda: "2026-12-06 11:30"  # type: ignore[method-assign]
    message = state.core.take_digest()
    assert message is not None
    assert message.title == "1 thông báo đáng xem"
    assert "Bí mật" not in message.body
    assert message.url == "/b/abc/notifications?view=filtered"
    assert state.core.take_digest() is None


def test_round_11_bell_switches_carried_over_once(state: AppState, owner_secret: str) -> None:
    off = {"bell": False, "push": False, "channel": False}
    prefs = notify.merge(
        notify.NotifyPrefs(),
        notify.NotifyChange.model_validate({"routes": {"reminder": off, "job": off}}),
    )
    state.auth.owner_notify = lambda: prefs  # type: ignore[method-assign]
    state.core.migrate_notify()
    # Reminders were off on the bell: only urgent ones ring now (all reminders are urgent).
    assert _mode(state.core.notify_policy, "reminder") == "urgent"
    # Job results share a group with failures, webhooks and loops: not all were off.
    assert _mode(state.core.notify_policy, "job") == "important"
    state.core.notify_policy.set_mode("reminder", "all")
    state.core.migrate_notify()
    assert _mode(state.core.notify_policy, "reminder") == "all"


# -- the API ----------------------------------------------------------------------------------


def test_a_notice_without_a_screen_opens_in_eve_core_n1(api: TestClient, state: AppState) -> None:
    item = state.jobs.inbox.add(InboxKind.SYSTEM, "Ổ đĩa sắp đầy", "Còn 2 GB trống.")
    res = api.post(f"/api/inbox/{item.id}/ask-core")
    assert res.status_code == 200, res.text
    body = res.json()
    conv_id = body["conversation_id"]
    assert body["path"] == f"/partners?p=core&c={conv_id}"
    messages = api.get(f"/api/chat/conversations/{conv_id}/messages").json()
    assert len(messages) == 1
    text = messages[0]["content"]
    assert "**Ổ đĩa sắp đầy**\nCòn 2 GB trống." in text
    assert text.startswith("**Thông báo hệ thống** · Khác")
    assert "không phải trạng thái hiện tại" in text
    assert state.jobs.inbox.get(item.id).read
    # Asking again reuses the copy; another notice goes into the same Eve Core chat.
    assert api.post(f"/api/inbox/{item.id}/ask-core").json()["conversation_id"] == conv_id
    other = state.jobs.inbox.add(InboxKind.WEBHOOK, "Đơn hàng mới", "x", untrusted=True)
    assert api.post(f"/api/inbox/{other.id}/ask-core").json()["conversation_id"] == conv_id
    assert len(api.get(f"/api/chat/conversations/{conv_id}/messages").json()) == 2
    # Text from outside Eve makes that chat untrusted (SR-01).
    assert state.chat._is_untrusted(conv_id)
    assert api.post("/api/inbox/999999/ask-core").status_code == 404


def test_feedback_api_and_policy_api(api: TestClient, state: AppState) -> None:
    item = state.jobs.inbox.add(InboxKind.JOB, "Bản tin thị trường 5")
    res = api.post(f"/api/inbox/{item.id}/feedback", json={"value": "not_needed"})
    assert res.status_code == 200
    body = res.json()
    assert body["item"]["feedback"] == "not_needed"
    [change] = body["changes"]
    assert change["text"] == 'Loại tin "Bản tin thị trường 5" không báo nữa.'
    again = state.jobs.inbox.add(InboxKind.JOB, "Bản tin thị trường 6")
    assert again.filtered == "muted"
    policy = api.get("/api/notify/policy").json()
    assert policy["rules"][0]["rule"] == "mute"
    assert len(policy["stats"]) == 7
    assert policy["changes"][0]["text"].startswith("Loại tin")
    res = api.post("/api/notify/policy/undo", json={"id": change["id"]})
    assert res.status_code == 200
    assert res.json()["rules"] == []
    assert api.post("/api/notify/policy/undo", json={"id": change["id"]}).status_code == 409
    res = api.put("/api/notify/policy/groups/job", json={"mode": "urgent"})
    assert {g["group"]: g["mode"] for g in res.json()["groups"]}["job"] == "urgent"
    assert api.put("/api/notify/policy/groups/sms", json={"mode": "all"}).status_code == 422
    assert api.put("/api/notify/policy/groups/job", json={"mode": "loud"}).status_code == 422
    res = api.post(
        "/api/notify/policy/rules",
        json={"group": "job", "sig": "bản tin", "rule": "always", "label": "Bản tin"},
    )
    assert res.json()["rules"][0]["rule"] == "always"
    # Pressing the lit button again clears the feedback.
    res = api.post(f"/api/inbox/{item.id}/feedback", json={"value": "not_needed"})
    assert res.json()["item"]["feedback"] is None


def test_filtered_view_in_the_api(api: TestClient, state: AppState) -> None:
    state.core.notify_policy.set_mode("job", "urgent")
    state.jobs.inbox.add(InboxKind.JOB, "Kết quả")
    listed = api.get("/api/inbox", params={"view": "filtered"}).json()
    assert [(i["title"], i["filtered"], i["group"]) for i in listed] == [("Kết quả", "mode", "job")]
    assert api.get("/api/inbox/counts").json()["views"]["filtered"] == 1


def test_feedback_needs_a_session(client: TestClient, state: AppState) -> None:
    item = state.jobs.inbox.add(InboxKind.JOB, "Kết quả")
    assert client.post(f"/api/inbox/{item.id}/feedback", json={"value": "needed"}).status_code in (
        401,
        403,
    )
    assert client.get("/api/notify/policy").status_code == 401


# -- eve_notify -------------------------------------------------------------------------------


def test_eve_notify_tool() -> None:
    policy, _, _ = _policy()
    tools = NotifyTools(policy)
    receipt = tools.run({"op": "set_mode", "group": "connection", "mode": "urgent"}, ALL_PROJECTS)
    assert not isinstance(receipt, str)
    assert receipt.undo is not None
    assert receipt.undo["kind"] == "notify"
    assert _mode(policy, "connection") == "urgent"
    tools.run({"op": "mute", "group": "connection", "kind": "Đăng nhập Zalo lần 2"}, ALL_PROJECTS)
    assert policy.decide("connection", "urgent", "Đăng nhập Zalo lần 7").verdict == "quiet"
    assert "connection" in str(tools.run({"op": "status"}, ALL_PROJECTS))
    unmuted = tools.run({"op": "unmute", "query": "đăng nhập zalo"}, ALL_PROJECTS)
    assert not isinstance(unmuted, str)
    assert policy.decide("connection", "urgent", "Đăng nhập Zalo lần 8").verdict == "loud"
    done = tools.run({"op": "undo", "id": receipt.undo["id"]}, ALL_PROJECTS)
    assert str(done).startswith("Đã hoàn tác")
    assert _mode(policy, "connection") == "important"
    assert tools.tool().guard_tainted is True
    from eve.mcp.types import ToolError

    with pytest.raises(ToolError):
        tools.run({"op": "set_mode", "group": "sms", "mode": "all"}, ALL_PROJECTS)
    with pytest.raises(ToolError):
        tools.run({"op": "undo", "id": "000000000000"}, ALL_PROJECTS)


def test_eve_notify_tells_a_title_to_its_own_project_only() -> None:
    policy, _, _ = _policy()
    tools = NotifyTools(policy)
    a, b = (ProjectView(folder=p, project_id=p) for p in ("a", "b"))
    of_b, of_bell, of_a = "Khách B giảm 37 phần trăm", "Khách B nợ 900 triệu", "Khách A gọi lại"
    tools.run({"op": "mute", "group": "job", "kind": of_b}, b)
    policy.react("reminder", of_bell, priority="normal", filtered=False, axis="not_needed")
    tools.run({"op": "mute", "group": "job", "kind": of_a}, a)

    for view, told in (
        (a, (False, False, True)),
        (b, (True, False, False)),
        (NO_PROJECT, (False, False, False)),
        (ALL_PROJECTS, (True, True, True)),
    ):
        out = str(tools.run({"op": "status"}, view))
        assert tuple(title in out for title in (of_b, of_bell, of_a)) == told
        assert (HIDDEN in out) is not all(told)
        assert out.count("mute") == 3  # the rules themselves stay

    # A search neither finds nor removes a rule of another place, nor says that there is one.
    missing = tools.run({"op": "unmute", "query": "không có"}, a)
    assert tools.run({"op": "unmute", "query": "Khách B"}, a) == missing
    assert len(policy.status()["rules"]) == 3
    # An id undoes any change; the title comes back only where it belongs.
    changes = {c["label"]: c["id"] for c in policy.status()["changes"]}
    undone = str(tools.run({"op": "undo", "id": changes[of_b]}, a))
    assert undone.startswith("Đã hoàn tác")
    assert "Khách B" not in undone
    removed = tools.run({"op": "unmute", "query": "Khách A"}, a)
    assert not isinstance(removed, str)
    assert of_a in removed.text
    assert removed.undo is not None
    # Put back, the rule still belongs to its project.
    tools.run({"op": "undo", "id": removed.undo["id"]}, a)
    assert of_a in str(tools.run({"op": "status"}, a))
    assert of_a not in str(tools.run({"op": "status"}, b))


def test_eve_notify_undo_gives_a_rule_back_to_its_project() -> None:
    policy, _, _ = _policy()
    tools = NotifyTools(policy)
    a, b = (ProjectView(folder=p, project_id=p) for p in ("a", "b"))
    of_b, of_a = "Gọi Khách B chốt nợ 900 triệu", "Gọi Khách B chốt nợ 7 triệu"
    tools.run({"op": "mute", "group": "job", "kind": of_b}, b)
    changed = tools.run({"op": "always", "group": "job", "kind": of_a}, a)
    assert not isinstance(changed, str)
    assert changed.undo is not None
    undone = str(tools.run({"op": "undo", "id": changed.undo["id"]}, a))
    assert of_b not in undone
    assert [(r["rule"], r["label"], r["project"]) for r in policy.status()["rules"]] == [
        ("mute", of_b, "b")
    ]
    assert of_b not in str(tools.run({"op": "status"}, a))
    assert not isinstance(tools.run({"op": "unmute", "query": "Khách B"}, b), str)


def test_eve_notify_is_registered(state: AppState) -> None:
    assert state.tooling.hub.find("eve_notify") is not None


def test_a_security_notice_is_urgent_under_connections(state: AppState) -> None:
    """QA1-04: it rings although "Khác" is off and "Kết nối và đăng nhập" wants urgent only."""
    state.core.notify_policy.set_mode("other", "off")
    state.core.notify_policy.set_mode("connection", "urgent")
    state.core._security_alert("Có người đăng nhập bằng mã khôi phục", "x", True)
    state.core._security_alert("Bộ mã khôi phục vừa được tạo lại", "x", False)
    told, sign_in = state.jobs.inbox.items()
    assert (sign_in.group, sign_in.priority, sign_in.filtered) == ("connection", "urgent", None)
    assert (told.group, told.priority, told.filtered) == ("connection", "important", "mode")
