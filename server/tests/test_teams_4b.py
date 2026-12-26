# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Team 4B (v0.0.3 Đợt 4): cards on the shared "Phê duyệt" queue, and teams managed and given
jobs by talking (``eve_team``), with the result reported back to the chat that gave the job."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from eve.chat.models import ChatMessage, Conversation
from eve.core.db import utcnow
from eve.core.errors import ConflictError
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import (
    Done,
    ProviderEvent,
    ProviderRequest,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
)
from eve.state import AppState
from eve.teams.models import TeamApproval, TeamJob
from eve.teams.tools import chat_reporter
from tests.test_chat import owner_id
from tests.test_teams import Play, brain, decide, drain, sent_tool, team_with

__all__ = ["brain", "owner_id"]


class Calls(Play):
    """Like ``Play``, but a tool call can come in any round of a step (several per step)."""

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else "ok"
        if isinstance(answer, ToolCall) and request.tools:
            yield ToolCallEvent(answer)
        else:
            yield TextDelta(str(answer))
        yield Done(stop_reason="end_turn", usage=Usage(), model=str(request.model))


def held_job(brain: AppState, calls: list[dict[str, Any]], *answers: Any) -> tuple[str, int]:
    sent_tool(brain, calls)
    provider = Calls(list(answers))
    tid, _ = team_with(brain, provider, "Bán hàng")
    job = brain.teams.post(
        tid, "Gửi mail", client_msg_id=f"c-{uuid.uuid4().hex[:12]}", as_job=True, actor="t"
    ).job
    assert job is not None
    drain(brain)
    return tid, job.id


def two_calls() -> list[Any]:
    return [
        "ok",
        ToolCall(id="a", name="send_mail", arguments={"to": "a@example.com"}),
        ToolCall(id="b", name="send_mail", arguments={"to": "b@example.com"}),
        "chờ duyệt",
    ]


def test_each_held_call_is_one_item_in_the_shared_queue(brain: AppState) -> None:
    calls: list[dict[str, Any]] = []
    tid, job_id = held_job(brain, calls, *two_calls(), "Đã gửi cả hai.", "Tổng kết.")
    cards = brain.teams.approvals(tid)
    assert len(cards) == 2
    items = brain.approvals.listing("pending")
    assert {i.source for i in items} == {"team"}
    assert sorted(i.tool or "" for i in items) == ["send_mail", "send_mail"]
    assert {c.queue_id for c in cards} == {i.id for i in items}
    assert all(i.context["team_id"] == tid and i.context["job_id"] == job_id for i in items)
    # The owner decides in "Phê duyệt" (the shared button), not on the team page.
    for item in items:
        asyncio.run(
            brain.approvals.decide(
                item.id, "approve", actor="trung", idempotency_key=f"k-{item.id[:12]}"
            )
        )
    drain(brain)
    assert sorted(c["to"] for c in calls) == ["a@example.com", "b@example.com"]
    assert brain.teams.job(tid, job_id).status == "done"
    assert {brain.approvals.get(i.id).status for i in items} == {"done"}
    with brain.db.session() as session:
        statuses = {r.status for r in session.query(TeamApproval).all()}
    assert statuses == {"consumed"}


def test_an_error_on_one_card_keeps_the_call_of_the_other(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV5-10: approved calls are handed out one at a time. The second card cannot be read:
    the first still ran, the job stops, and "Thử lại" runs the second, once."""
    calls: list[dict[str, Any]] = []
    tid, job_id = held_job(brain, calls, *two_calls(), "Đã gửi cả hai.", "Tổng kết.")
    for item in brain.approvals.listing("pending"):
        asyncio.run(
            brain.approvals.decide(
                item.id, "approve", actor="trung", idempotency_key=f"k-{item.id[:12]}"
            )
        )
    real = brain.teams.take_approved
    asked = []

    def take(*args: Any) -> bool:
        asked.append(args)
        if len(asked) == 2:
            raise OperationalError("x", None, Exception("database is locked"))
        return real(*args)

    monkeypatch.setattr(brain.teams, "take_approved", take)
    drain(brain)
    assert len(calls) == 1
    job = brain.teams.job(tid, job_id)
    assert (job.status, job.blocked) == ("blocked", "error")
    brain.teams.command(tid, job_id, "retry", actor="t")
    drain(brain)
    assert sorted(c["to"] for c in calls) == ["a@example.com", "b@example.com"]
    assert brain.teams.job(tid, job_id).status == "done"


def test_revoked_or_expired_item_never_runs(brain: AppState) -> None:
    calls: list[dict[str, Any]] = []
    tid, job_id = held_job(brain, calls, *two_calls(), "Phần còn lại xong.", "Tổng kết.")
    first, _ = brain.approvals.listing("pending")
    asyncio.run(brain.approvals.decide(first.id, "approve", actor="t", idempotency_key="k-0000001"))
    asyncio.run(brain.approvals.decide(first.id, "revoke", actor="t", idempotency_key="k-0000002"))
    # The other card waits past the queue's time limit.
    brain.approvals.expire(utcnow() + timedelta(days=365 * 60))
    assert brain.teams.sync_queue() == 1
    job = brain.teams.job(tid, job_id)
    assert (job.status, job.blocked) == ("blocked", "approval_expired")
    drain(brain)
    assert calls == []
    # "Thử lại" asks again.
    brain.teams.command(tid, job_id, "retry", actor="t")
    assert brain.teams.job(tid, job_id).status == "queued"


def test_team_tab_decides_through_the_queue_once(brain: AppState) -> None:
    calls: list[dict[str, Any]] = []
    tid, _ = held_job(
        brain,
        calls,
        "ok",
        ToolCall(id="a", name="send_mail", arguments={"to": "a@example.com"}),
        "chờ",
        "xong",
        "Tổng kết.",
    )
    [card] = brain.teams.approvals(tid)
    decide(brain, tid, card.id, "approve", actor="t", key="k-00000011")
    # The same click again: the same answer; another click: refused by the queue.
    decide(brain, tid, card.id, "approve", actor="t", key="k-00000011")
    with pytest.raises(ConflictError):
        decide(brain, tid, card.id, "reject", actor="t", key="k-00000012")
    with pytest.raises(ConflictError):
        brain.teams.decide(tid, card.id, "reject", actor="t", key="k-00000013")
    drain(brain)
    assert calls == [{"to": "a@example.com"}]


def test_edit_and_delete_void_the_shared_items(brain: AppState) -> None:
    calls: list[dict[str, Any]] = []
    tid, job_id = held_job(
        brain, calls, "ok", ToolCall(id="a", name="send_mail", arguments={"to": "x"}), "chờ"
    )
    [item] = brain.approvals.listing("pending")
    brain.teams.command(tid, job_id, "edit", actor="t", brief="Gửi mail khác")
    assert brain.approvals.get(item.id).status == "superseded"
    brain.teams.archive(tid, True, actor="t")
    brain.teams.delete(tid, confirm=True, actor="t")
    assert brain.approvals.listing("pending") + brain.approvals.listing("done") == []


# -- eve_team ---------------------------------------------------------------------------------


def call(brain: AppState, ctx: ToolContext, **args: Any) -> str:
    outcome = asyncio.run(
        brain.tooling.hub.call(ToolCall(id="c1", name="eve_team", arguments=args), ctx, Mode.SAFE)
    )
    return outcome.text


def conversation(brain: AppState, user_id: int) -> str:
    cid = uuid.uuid4().hex
    with brain.db.session() as session:
        session.add(Conversation(id=cid, user_id=user_id, title="Chat"))
    return cid


def test_tool_refuses_teams_and_chatbots(brain: AppState, owner_id: int) -> None:
    for actor in ("team:abc", "chatbot:x"):
        text = call(brain, ToolContext(actor=actor, user_id=owner_id), op="list")
        assert "cannot manage teams" in text
    assert "only the owner" in call(brain, ToolContext(actor="stranger"), op="list")


def test_create_manage_and_confirmations(brain: AppState, owner_id: int) -> None:
    ctx = ToolContext(
        actor="trung", user_id=owner_id, conversation_id=conversation(brain, owner_id)
    )
    text = call(
        brain,
        ctx,
        op="create",
        name="Phòng nội dung",
        new_agents=[{"name": "Viết bài", "role": "viết"}, {"name": "Thiết kế"}],
        leader="Viết bài",
    )
    assert "Created the team" in text
    team = brain.teams.find("phong noi dung")
    assert [m.name for m in team.members] == ["Viết bài", "Thiết kế"]
    assert "removing" in call(brain, ctx, op="remove_member", team=team.name, member="Thiết kế")
    assert len(brain.teams.get(team.id).members) == 2
    assert "Removed" in call(
        brain, ctx, op="remove_member", team=team.name, member="Thiết kế", confirm=True
    )
    assert "archive the team" in call(brain, ctx, op="delete", team=team.id, confirm=True)
    assert "needs" not in call(brain, ctx, op="archive", team=team.id)
    assert "Not done" in call(brain, ctx, op="delete", team=team.id)
    assert "Deleted" in call(brain, ctx, op="delete", team=team.id, confirm=True)


def test_dispatch_once_and_report_back_to_the_chat(brain: AppState, owner_id: int) -> None:
    provider = Play(["Kế hoạch: tự làm.", "Đã viết xong.", "Tổng kết: đã viết 3 bài."])
    tid, _ = team_with(brain, provider, "Viết bài")
    chat = conversation(brain, owner_id)
    ctx = ToolContext(actor="trung", user_id=owner_id, conversation_id=chat)
    first = call(brain, ctx, op="dispatch", team="Marketing", objective="Viết 3 bài")
    again = call(brain, ctx, op="dispatch", team="Marketing", objective="Viết 3 bài")
    assert "Gave the job" in first
    assert "no second job" in again
    [job] = brain.teams.jobs(tid)
    drain(brain)
    assert brain.teams.job(tid, job.id).status == "done"
    assert brain.team_runner.report is not None
    asyncio.run(brain.team_runner.report())
    asyncio.run(brain.team_runner.report())  # once per state
    with brain.db.session() as session:
        said = session.query(ChatMessage).filter(ChatMessage.conversation_id == chat).all()
        row = session.get(TeamJob, job.id)
        assert row is not None
        assert row.origin is not None
        assert row.origin["closed"] is True
    assert len(said) == 1
    assert "Team Marketing báo về việc" in said[0].content
    assert "đã viết 3 bài" in said[0].content
    status = call(brain, ctx, op="job", team=tid, job=str(job.id))
    assert "done" in status


def test_channel_gives_jobs_and_hears_only_the_state(brain: AppState, owner_id: int) -> None:
    provider = Play(["Kế hoạch.", "Xong phần.", "Tổng kết: bài A."])
    tid, slugs = team_with(brain, provider, "Viết bài")
    chat = conversation(brain, owner_id)
    sent: list[tuple[str, str]] = []

    async def send_owner(channel: str, text: str) -> bool:
        sent.append((channel, text))
        return True

    brain.team_runner.report = chat_reporter(brain.teams, brain.db, send_owner)
    ctx = ToolContext(actor="channel:telegram", user_id=owner_id, conversation_id=chat)
    # Like ma_nguon-mau (table 4 P1): a channel manages teams too.
    assert "Marketing" in call(brain, ctx, op="list")
    assert "Khác" in call(brain, ctx, op="create", name="Khác", members=slugs)
    assert "Gave the job" in call(
        brain, ctx, op="dispatch", team="Marketing", objective="Viết bài A bí mật"
    )
    [job] = brain.teams.jobs(tid)
    with brain.db.session() as session:
        row = session.get(TeamJob, job.id)
        assert row is not None
        assert row.untrusted is True  # tainted before it can run
        assert row.origin is not None
        assert row.origin["channel"] == "telegram"
    drain(brain)
    assert brain.teams.job(tid, job.id).status == "done"
    assert brain.team_runner.report is not None
    asyncio.run(brain.team_runner.report())
    asyncio.run(brain.team_runner.report())
    assert len(sent) == 1
    assert sent[0][0] == "telegram"
    assert f"việc #{job.id} đã xong" in sent[0][1]
    assert "bí mật" not in sent[0][1]
    assert "bài A" not in sent[0][1]
    with brain.db.session() as session:
        convo = session.get(Conversation, chat)
        assert convo is not None
        assert convo.untrusted is True
        said = session.query(ChatMessage).filter(ChatMessage.conversation_id == chat).all()
    assert len(said) == 1
    # That chat goes back to the model on the next channel turn: the state line only.
    assert "bí mật" not in said[0].content
    # Reading a job from a channel gives its state, never its text.
    status = call(brain, ctx, op="job", team=tid, job=str(job.id))
    assert "done" in status
    assert "bài A" not in status


def test_many_jobs_from_one_chat_like_the_sample(brain: AppState, owner_id: int) -> None:
    tid, _ = team_with(brain, Play([]), "Viết bài")
    chat = conversation(brain, owner_id)
    ctx = ToolContext(actor="trung", user_id=owner_id, conversation_id=chat)
    for n in range(5):
        assert "Gave the job" in call(brain, ctx, op="dispatch", team=tid, objective=f"Việc {n}")
    assert "no second job" in call(brain, ctx, op="dispatch", team=tid, objective="Việc 0")
    assert len(brain.teams.jobs(tid)) == 5


def test_auto_team_runs_a_channel_job_like_the_sample(brain: AppState, owner_id: int) -> None:
    calls: list[dict[str, Any]] = []
    sent_tool(brain, calls)
    provider = Calls(
        [
            "Kế hoạch: tự làm.",
            ToolCall(id="a", name="send_mail", arguments={"to": "x@example.com"}),
            "Đã gửi.",
            "Tổng kết.",
        ]
    )
    tid, _ = team_with(brain, provider, "Viết bài")
    team = brain.teams.get(tid)
    brain.teams.update(tid, team.rev, actor="t", approval="auto", confirm=True)
    ctx = ToolContext(
        actor="channel:telegram", user_id=owner_id, conversation_id=conversation(brain, owner_id)
    )
    assert "Gave the job" in call(brain, ctx, op="dispatch", team=tid, objective="gửi thư")
    drain(brain)
    # The owner chose "act without asking" for this team (table 4 P3): it runs as set.
    assert calls == [{"to": "x@example.com"}]
    assert brain.approvals.listing("pending") == []


def test_scheduled_work_only_reads_and_gives_jobs(brain: AppState, owner_id: int) -> None:
    tid, _ = team_with(brain, Play([]), "Viết bài")
    ctx = ToolContext(actor="eve", conversation_id="loop:x:y:z")
    assert "scheduled work" in call(brain, ctx, op="archive", team=tid)
    assert "scheduled work" in call(brain, ctx, op="create", name="X", members=["writer"])
    assert "Marketing" in call(brain, ctx, op="list")
    assert "Gave the job" in call(brain, ctx, op="dispatch", team=tid, objective="V 1")
    assert len(brain.teams.jobs(tid)) == 1


def test_request_id_is_scoped_to_the_chat(brain: AppState, owner_id: int) -> None:
    tid, _ = team_with(brain, Play([]), "Viết bài")
    for objective in ("A", "B"):
        chat = conversation(brain, owner_id)
        ctx = ToolContext(actor="trung", user_id=owner_id, conversation_id=chat)
        out = call(brain, ctx, op="dispatch", team=tid, objective=objective, request_id="r1")
        assert "Gave the job" in out
    assert len(brain.teams.jobs(tid)) == 2


def test_same_call_in_two_jobs_is_two_queue_items(brain: AppState, owner_id: int) -> None:
    calls: list[dict[str, Any]] = []
    sent_tool(brain, calls)
    mail = ToolCall(id="a", name="send_mail", arguments={"to": "a@example.com"})
    provider = Calls(["Kế hoạch.", mail, "Chờ.", "Kế hoạch.", mail, "Chờ."])
    tid, _ = team_with(brain, provider, "Viết bài")
    brain.teams.post(tid, "Việc 1", client_msg_id="m-1", as_job=True, actor="t")
    brain.teams.post(tid, "Việc 2", client_msg_id="m-2", as_job=True, actor="t")
    drain(brain)
    items = brain.approvals.listing("pending")
    assert len(items) == 2
    assert len({item.id for item in items}) == 2


def test_decision_missed_by_the_team_is_applied_later(brain: AppState, owner_id: int) -> None:
    calls: list[dict[str, Any]] = []
    sent_tool(brain, calls)
    provider = Calls(
        [
            "Kế hoạch.",
            ToolCall(id="a", name="send_mail", arguments={"to": "a@example.com"}),
            "Chờ.",
            "Đã gửi.",
            "Tổng kết.",
        ]
    )
    tid, _ = team_with(brain, provider, "Viết bài")
    brain.teams.post(tid, "Gửi thư", client_msg_id="m-1", as_job=True, actor="t")
    drain(brain)
    [item] = brain.approvals.listing("pending")
    real = brain.teams.on_queue_decided

    def broken(_: Any) -> None:
        raise RuntimeError("boom")

    brain.teams.on_queue_decided = broken  # type: ignore[method-assign, assignment]
    brain.approvals.register("team", on_decided=broken, label="Team")
    asyncio.run(brain.approvals.decide(item.id, "approve", actor="trung", idempotency_key="k1"))
    brain.teams.on_queue_decided = real  # type: ignore[method-assign]
    brain.approvals.register("team", on_decided=real, label="Team")
    assert brain.teams.sync_queue() == 0
    drain(brain)
    assert calls == [{"to": "a@example.com"}]
