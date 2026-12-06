# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The shared approval queue ("Phê duyệt", v0.0.3 Đợt 3, 3A)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.approvals.service import ApprovalView, InvalidApprovalError, fingerprint
from eve.core.db import utcnow
from eve.core.errors import ConflictError
from eve.state import AppState
from tests.conftest import login


def _ask(state: AppState, **kwargs: Any) -> ApprovalView:
    base: dict[str, Any] = {
        "summary": "Gửi tin cho khách",
        "ref": "bot1",
        "tool": "zalo_send",
        "arguments": {"thread_id": "123", "text": "Xin chào"},
    }
    base.update(kwargs)
    return state.approvals.request("chatbot", "action", "Gửi tin Zalo", **base)


def test_request_lists_and_dedupes(state: AppState) -> None:
    first = _ask(state)
    again = _ask(state)
    assert first.id == again.id
    assert state.approvals.pending_count() == 1
    assert first.fingerprint == fingerprint("zalo_send", {"text": "Xin chào", "thread_id": "123"})
    assert '"thread_id": "123"' in first.arguments_preview
    # The arguments are stored encrypted, never in clear.
    with state.db.session() as session:
        from eve.approvals.models import Approval

        row = session.get(Approval, first.id)
        assert row is not None
        assert "Xin chào" not in (row.arguments_enc or "")
    # The bell got one notice.
    items = state.jobs.inbox.items()
    assert any(i.title == "Cần bạn duyệt: Gửi tin Zalo" for i in items)


def test_action_needs_tool(state: AppState) -> None:
    with pytest.raises(InvalidApprovalError):
        state.approvals.request("chatbot", "action", "x")


def test_approve_runs_exactly_once(state: AppState) -> None:
    runs: list[dict[str, Any]] = []
    heard: list[str] = []

    async def execute(view: ApprovalView, args: dict[str, Any]) -> str:
        runs.append(args)
        return "sent"

    state.approvals.register(
        "chatbot", execute=execute, on_decided=lambda v: heard.append(v.status)
    )
    item = _ask(state)
    done = asyncio.run(
        state.approvals.decide(item.id, "approve", actor="trung", idempotency_key="click-1")
    )
    assert done.status == "done"
    assert done.result == "sent"
    assert runs == [{"thread_id": "123", "text": "Xin chào"}]
    assert heard == ["done"]
    # The same click again: same answer, nothing runs twice.
    again = asyncio.run(
        state.approvals.decide(item.id, "approve", actor="trung", idempotency_key="click-1")
    )
    assert again.status == "done"
    assert len(runs) == 1
    # Another click (another tab): refused.
    with pytest.raises(ConflictError):
        asyncio.run(
            state.approvals.decide(item.id, "approve", actor="trung", idempotency_key="click-2")
        )
    assert len(runs) == 1


def test_failed_action_and_changed_call(state: AppState) -> None:
    async def execute(view: ApprovalView, args: dict[str, Any]) -> str:
        raise RuntimeError("boom")

    state.approvals.register("chatbot", execute=execute)
    item = _ask(state)
    out = asyncio.run(
        state.approvals.decide(item.id, "approve", actor="t", idempotency_key="k1234567")
    )
    assert out.status == "failed"
    assert out.result == "RuntimeError"
    # A held call whose stored arguments no longer match the fingerprint never runs.
    calls: list[int] = []

    async def counting(view: ApprovalView, args: dict[str, Any]) -> str:
        calls.append(1)
        return "x"

    state.approvals.register("chatbot", execute=counting)
    other = _ask(state, arguments={"thread_id": "9", "text": "hi"})
    from eve.approvals.models import Approval

    with state.db.session() as session:
        row = session.get(Approval, other.id)
        assert row is not None
        row.arguments_enc = state.vault.encrypt('{"thread_id": "10", "text": "hi"}')
    out = asyncio.run(
        state.approvals.decide(other.id, "approve", actor="t", idempotency_key="k7654321")
    )
    assert out.status == "failed"
    assert calls == []


def test_reject_request_changes_revoke(state: AppState) -> None:
    plan = state.approvals.request("team", "plan", "Kế hoạch tuần", summary="3 bước")
    with pytest.raises(InvalidApprovalError):
        asyncio.run(state.approvals.decide(plan.id, "request_changes", actor="t"))
    out = asyncio.run(
        state.approvals.decide(plan.id, "request_changes", actor="t", note="Bỏ bước 2")
    )
    assert out.status == "changes_requested"
    assert out.note == "Bỏ bước 2"
    q = state.approvals.request("team", "question", "Chọn A hay B?")
    out = asyncio.run(state.approvals.decide(q.id, "approve", actor="t"))
    assert out.status == "approved"  # no executor: the source uses it later
    assert state.approvals.consume(q.id, "") is True
    assert state.approvals.consume(q.id, "") is False  # once
    r = state.approvals.request("team", "plan", "Khác")
    asyncio.run(state.approvals.decide(r.id, "approve", actor="t"))
    out = asyncio.run(state.approvals.decide(r.id, "revoke", actor="t"))
    assert out.status == "revoked"
    s = _ask(state, ref="bot2")
    out = asyncio.run(state.approvals.decide(s.id, "reject", actor="t", note="Không gửi"))
    assert out.status == "rejected"


def test_supersede_cancel_expire_recover(state: AppState) -> None:
    a = state.approvals.request(
        "team", "action", "s1", tool="t", binding="team:1:job:2:step:3", rev=1, arguments={"v": 1}
    )
    b = state.approvals.request(
        "team", "action", "s1b", tool="t", binding="team:1:job:2:step:3", rev=2, arguments={"v": 2}
    )
    assert state.approvals.supersede("team", "team:1:job:2:step:3", 2) == 1
    assert state.approvals.get(a.id).status == "superseded"
    assert state.approvals.get(b.id).status == "pending"
    assert state.approvals.cancel("team", "") == 1
    c = _ask(state, ref="bot9")
    assert state.approvals.expire(utcnow() + timedelta(days=4)) >= 1
    assert state.approvals.get(c.id).status == "expired"
    d = _ask(state, ref="bot10")
    from eve.approvals.models import Approval

    with state.db.session() as session:
        row = session.get(Approval, d.id)
        assert row is not None
        row.status = "running"
    assert state.approvals.recover() == 1
    assert state.approvals.get(d.id).status == "failed"
    assert state.approvals.forget("chatbot", "bot10") == 1


def test_routes_owner_only_and_decide(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    ran: list[str] = []

    async def execute(view: ApprovalView, args: dict[str, Any]) -> str:
        ran.append(view.id)
        return "ok"

    state.approvals.register("chatbot", execute=execute, label="Chatbot")
    item = _ask(state)
    count = client.get("/api/approvals/count")
    assert count.status_code == 200
    assert count.json() == {"pending": 1}
    listed = client.get("/api/approvals").json()
    assert listed["pending"] == 1
    assert listed["items"][0]["source_label"] == "Chatbot"
    assert "arguments_enc" not in listed["items"][0]
    bad = client.post(
        f"/api/approvals/{item.id}/decide",
        json={"decision": "approve", "idempotency_key": "abcdefgh"},
    )
    assert bad.status_code == 403  # no CSRF token
    ok = client.post(
        f"/api/approvals/{item.id}/decide",
        json={"decision": "approve", "idempotency_key": "abcdefgh"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "done"
    twice = client.post(
        f"/api/approvals/{item.id}/decide",
        json={"decision": "approve", "idempotency_key": "zzzzzzzz"},
        headers={"X-CSRF-Token": csrf},
    )
    assert twice.status_code == 409
    assert ran == [item.id]
    done = client.get("/api/approvals", params={"which": "done"}).json()
    assert done["items"][0]["status"] == "done"
