# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What Eve does in the background for one project stays in that project (v0.1.29, H5)."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncGenerator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select

from eve.brain.logs import is_log
from eve.chat.models import ChatMessage, Conversation
from eve.core.db import utcnow
from eve.jobs.models import JobRun, KanbanCard, ScheduledJob
from eve.jobs.schedule import Schedule
from eve.jobs.service import JobAction
from eve.mcp.guard import SecretGuard
from eve.mcp.types import ToolContext
from eve.projects.models import Project
from eve.projects.scope import ALL_PROJECTS, NO_PROJECT, ProjectScope, origin_of
from eve.providers.base import (
    Done,
    ProviderEvent,
    ProviderRequest,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
    UsageEvent,
)
from eve.resonance.models import AgentCheckback, Goal, GoalSubmission
from eve.state import AppState
from eve.teams.models import TeamJob, TeamMessage, TeamPeerFeedback
from eve.teams.runner import SAME_PROJECT_JOBS
from eve.workflows.store import Step
from tests.fakes import FakeProvider
from tests.test_agents import make_agent
from tests.test_chat import owner_id, reply
from tests.test_learning_l2 import LATER
from tests.test_project_scope import LOG, WORD, Two, two
from tests.test_teams import brain, drain

__all__ = ["brain", "owner_id", "two"]

SECRET = "ma kho BX-991"


class Seq(FakeProvider):
    """Gives its answers in turn, tool calls included, whatever the round."""

    def __init__(self, answers: list[str | ToolCall] | None = None) -> None:
        super().__init__([])
        self.answers = list(answers or [])

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else "ok"
        yield ToolCallEvent(answer) if isinstance(answer, ToolCall) else TextDelta(answer)
        yield UsageEvent(Usage(10, 2))
        yield Done(stop_reason="end_turn", usage=Usage(), model=str(request.model))

    def seen(self, start: int = 0) -> str:
        return "\n".join(
            "\n".join([r.system or "", *(str(m) for m in r.messages)])
            for r in self.requests[start:]
        )


def read(path: str) -> ToolCall:
    return ToolCall(id="r", name="brain_read", arguments={"path": path})


@pytest.fixture
def model(two: Two) -> Seq:
    provider = Seq()
    two.state.chat.registry.override("fake", lambda: provider)
    return provider


def says(state: AppState, ctx: ToolContext, text: str) -> None:
    with state.db.session() as session:
        session.add(
            ChatMessage(
                conversation_id=ctx.conversation_id, role="user", content=text, status="complete"
            )
        )


def written_in(state: AppState, project: str | None) -> str:
    """Everything an assistant wrote in the chats of one project (None: outside)."""
    with state.db.session() as session:
        rows = session.scalars(
            select(ChatMessage.content)
            .join(Conversation, Conversation.id == ChatMessage.conversation_id)
            .where(ChatMessage.role == "assistant", Conversation.project_id.is_(project))
            if project is None
            else select(ChatMessage.content)
            .join(Conversation, Conversation.id == ChatMessage.conversation_id)
            .where(ChatMessage.role == "assistant", Conversation.project_id == project)
        )
        return "\n".join(rows)


# -- logs --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "log"),
    [
        (LOG, True),
        ("loops/log/2026-12-23.md", True),
        ("memory/agents/ban-hang/runs/2026-12-23.md", True),
        ("Memory/Agents/ban-hang/Runs", True),
        ("memory/agents/ban-hang/MEMORY.md", False),
        ("loops/don-kho.md", False),
        ("memory/runs/x.md", False),
    ],
)
def test_the_logs_of_all_work(path: str, log: bool) -> None:
    assert is_log(path) is log


def test_a_project_chat_reads_no_log_of_other_work(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Tóm tắt", provider="fake")
    model.answers = [read(two.note_b), f"Tóm tắt {WORD}: {SECRET}"]
    state.workflows.save(
        "tt", name="TT", description="", group="", actor="t",
        steps=[Step(agent=slug, task="tóm tắt")], agent_exists=state.agents.exists,
    )  # fmt: skip

    async def run() -> None:
        async for _ in state.workflow_runner.run(state.workflows.get("tt"), "", user_id=two.owner):
            pass

    asyncio.run(run())
    state.loops.store.append_log("2026-12-23", f"{WORD} vòng lặp: {SECRET}")
    inside = two.found(two.chat(two.a.id))
    assert inside == {two.note_a, "notes/chung.md"}
    outside = two.found(two.chat())
    assert any("/runs/" in p for p in outside)
    assert any(p.startswith("loops/log/") for p in outside)


def test_eve_improve_never_touches_a_log(two: Two) -> None:
    for ctx in (two.chat(two.a.id), two.chat()):
        answers = {
            two.call(ctx, "eve_improve", op="save", path=LOG, edits=[{"old": guess, "new": "x"}])
            for guess in ("Khách B", "không có chữ này")
        }
        assert len(answers) == 1  # the answer does not tell which guess was right
        assert "log" in answers.pop()
    assert "Khách B" in (two.state.brain.root / LOG).read_text(encoding="utf-8")


def test_a_raw_log_is_no_memory(two: Two) -> None:
    state = two.state
    slug = make_agent(state, "Bán hàng", provider="fake")
    state.agents.log_run(slug, "báo giá", f"báo giá {SECRET}")
    [log] = (state.brain.root / "memory" / "agents" / slug / "runs").glob("*.md")
    before = log.read_text(encoding="utf-8")
    link = f"agents/{slug}/runs/{log.stem}"
    index = "# Ghi nhớ\n\n- [Nhật ký](" + link + ".md) - cũ\n- Dòng chủ tự viết\n"
    (state.brain.root / "memory" / "MEMORY.md").write_text(index, encoding="utf-8")
    for ctx in (two.chat(two.a.id), two.chat()):
        for op in ({"op": "read"}, {"op": "edit", "text": "đã ghi đè"}, {"op": "forget"}):
            assert "no memory" in two.call(ctx, "eve_memory", slug=link, **op)
        assert log.stem not in two.call(ctx, "eve_memory", op="list")
    assert log.read_text(encoding="utf-8") == before
    pack = state.context_runtime.build("báo giá", can_load=False)
    assert SECRET not in pack.render()
    assert "runs/" not in pack.index
    assert "Dòng chủ tự viết" in pack.index


def test_a_document_pinned_to_an_assistant_stays_in_its_project(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Bán hàng", provider="fake")
    state.brain.write("notes/quy-dinh.md", "Quy định chung", {"title": "Quy định"}, actor="t")
    for path in (two.note_b, LOG, "notes/quy-dinh.md"):
        state.agents.add_file(slug, path, actor="t")
        state.agents.pin_asset(slug, "file", path, True, actor="t")

    def prompt(project: str | None) -> str:
        start = len(model.requests)
        reply(state, two.owner, "chào", project_id=project, persona=f"agent:{slug}")
        return model.seen(start)

    inside = prompt(two.a.id)
    assert "Quy định chung" in inside
    assert two.note_b not in inside
    assert LOG not in inside
    assert "Khách B" not in inside
    for project in (two.b.id, None):
        assert two.note_b in prompt(project)


# -- teams -------------------------------------------------------------------------------------


def _team(two: Two) -> str:
    slug = make_agent(two.state, "Đối chứng", provider="fake")
    return two.state.teams.create("Marketing", purpose="x", members=[slug], actor="t").id


def _give(two: Two, ctx: ToolContext, tid: str, objective: str) -> str:
    out = two.call(ctx, "eve_team", op="dispatch", team=tid, objective=objective)
    found = re.search(r"Job: #(\d+)", out)
    assert found is not None, out
    drain(two.state)
    return found.group(1)


def test_a_team_job_of_another_project_is_a_job_that_does_not_exist(two: Two, model: Seq) -> None:
    tid = _team(two)
    model.answers = ["ok", read(two.note_b), f"Giá: {SECRET}", f"Tổng kết: {SECRET}"]
    given = two.chat(two.b.id)
    job = _give(two, given, tid, "Báo giá mật cho Khách B")

    def ask(ctx: ToolContext, ref: str) -> str:
        return two.call(ctx, "eve_team", op="job", team=tid, job=ref)

    assert SECRET in ask(given, job)
    assert SECRET in ask(two.chat(two.b.id), job)
    assert SECRET in ask(two.chat(), job)
    assert ask(two.chat(two.a.id), job) == ask(two.chat(two.a.id), "9999")


def test_a_team_step_hears_nothing_of_another_project(two: Two, model: Seq) -> None:
    tid = _team(two)
    model.answers = ["ok", read(two.note_b), f"Giá: {SECRET}", f"Tổng kết: {SECRET}"]
    _give(two, two.chat(two.b.id), tid, "Báo giá mật cho Khách B")

    def heard(ctx: ToolContext, objective: str) -> str:
        start = len(model.requests)
        _give(two, ctx, tid, objective)
        return model.seen(start)

    a = heard(two.chat(two.a.id), "Báo giá Khách A")
    assert "Báo giá Khách A" in a
    assert SECRET not in a
    assert "Báo giá mật" not in a
    assert SECRET in heard(two.chat(two.b.id), "Gửi lại báo giá")
    assert SECRET in heard(two.chat(), "Tổng hợp các báo giá")


def test_what_a_team_learns_in_a_project_stays_there(two: Two, model: Seq) -> None:
    state = two.state
    tid = _team(two)
    model.answers = ["ok", f"Xong.\nEVE_LESSON: Bài học {SECRET}", "Tổng kết"]
    _give(two, two.chat(two.b.id), tid, "Báo giá Khách B")
    [lesson] = state.lessons.overview(where="project")
    assert lesson.scope == f"project:{two.b.id}"
    assert SECRET in lesson.text

    def loaded(ctx: ToolContext) -> bool:
        start = len(model.requests)
        _give(two, ctx, tid, f"Việc {start}")
        return SECRET in model.seen(start)

    assert not loaded(two.chat(two.a.id))
    assert loaded(two.chat(two.b.id))


def test_notes_of_teammates_on_another_project_are_kept_back(two: Two, model: Seq) -> None:
    state = two.state
    runner = state.team_runner
    tid = _team(two)
    [slug] = [m.slug for m in state.teams.get(tid).members]
    a, b = (int(_give(two, two.chat(p.id), tid, f"Báo giá {p.name}")) for p in (two.a, two.b))
    with state.db.session() as session:
        for job in (None, a, b):
            runner.peers.record(
                session, team_id=tid, receiver=slug, author="x", author_role="teammate",
                message_id=1, job_id=job, note=f"góp ý {job}", nonce=str(job), turn_ref="x",
                untrusted=False,
            )  # fmt: skip

    def notes(jobs_of: set[int] | None) -> list[str]:
        return re.findall(r'"(góp ý \w+)"', runner.peers.block(tid, slug, str, jobs_of)[0])

    view = ProjectScope(state.db).of_project(two.a.id)
    assert notes(runner._same_project(tid, view, a)) == [f"góp ý {a}"]
    assert notes(None) == ["góp ý None", f"góp ý {a}", f"góp ý {b}"]


def test_feedback_on_the_work_of_another_project_is_dropped(two: Two, model: Seq) -> None:
    state = two.state
    x, y = (make_agent(state, name, provider="fake") for name in ("Xuân", "Yến"))
    tid = state.teams.create("Marketing", purpose="x", members=[x, y], leader=x, actor="t").id

    def command(**op: Any) -> str:
        return "<!-- EVE_TEAM: " + json.dumps(op, ensure_ascii=False) + " -->"

    def give(project: str, first: str) -> str:
        start = len(model.requests)
        assign = command(op="assign", agent=y, brief="viết báo giá")
        model.answers = [first + assign, "Phần việc", "Tổng kết"]
        _give(two, two.chat(project), tid, f"Báo giá {start}")
        return model.seen(start)

    give(two.a.id, "")
    with state.db.session() as session:
        of_y = select(TeamMessage.id).where(TeamMessage.author == f"agent:{y}")
        about = session.scalars(of_y).first()
    give(two.b.id, command(op="peer_feedback", message_id=about, note=f"Nhớ {SECRET}"))
    # The owner's own turn on the Team page reads every job: it may not hand B to A either.
    page = command(op="peer_feedback", message_id=about, note=f"Như {SECRET}")
    model.answers = ["Đã góp ý. " + page]
    state.teams.post(tid, "nhận xét giúp tôi", client_msg_id=None, actor="t")
    drain(state)
    with state.db.session() as session:
        assert session.scalars(select(TeamPeerFeedback)).all() == []
    assert SECRET not in give(two.a.id, "")
    give(two.a.id, command(op="peer_feedback", message_id=about, note="Ngắn hơn"))
    with state.db.session() as session:
        assert [row.note for row in session.scalars(select(TeamPeerFeedback))] == ["Ngắn hơn"]


def test_a_team_job_keeps_the_project_it_was_given_in(two: Two, model: Seq) -> None:
    state = two.state
    tid = _team(two)
    giver = two.chat(two.b.id)
    model.answers = ["ok", f"Giá: {SECRET}", f"Tổng kết: {SECRET}"]
    job = _give(two, giver, tid, "Báo giá Khách B")
    with state.db.session() as session:
        chat = session.get(Conversation, giver.conversation_id)
        assert chat is not None
        chat.project_id = two.a.id
    start = len(model.requests)
    _give(two, two.chat(two.a.id), tid, "Báo giá Khách A")
    assert SECRET not in model.seen(start)
    assert "job not found" in two.call(two.chat(two.a.id), "eve_team", op="job", team=tid, job=job)
    # The chat that gave it still follows it.
    assert SECRET in two.call(giver, "eve_team", op="job", team=tid, job=job)


def test_a_team_document_of_another_project_is_not_told(two: Two, model: Seq) -> None:
    state = two.state
    tid = _team(two)
    docs = state.team_runner.docs
    assert docs is not None
    docs.add_path(tid, two.note_b, actor="t")
    docs.add_path(tid, "projects", actor="t")
    docs.set_folder(tid, f"projects/{two.b.folder}")
    for project, told in ((two.a.id, False), (two.b.id, True), (None, True)):
        start = len(model.requests)
        _give(two, two.chat(project), tid, "Làm báo giá")
        seen = model.seen(start)
        assert (f"{WORD} nằm trong {two.note_b}" in seen) is told
        assert (two.b.folder in seen) is told


def test_a_team_document_of_a_project_in_the_trash_is_not_told(two: Two, model: Seq) -> None:
    """QA2-09: neither a job given outside projects nor a word in the team's chat."""
    state = two.state
    tid = _team(two)
    docs = state.team_runner.docs
    assert docs is not None
    docs.add_path(tid, two.note_b, actor="t")

    def told() -> list[bool]:
        seen = []
        start = len(model.requests)
        _give(two, two.chat(), tid, "Làm báo giá")
        seen.append(two.note_b in model.seen(start))
        start = len(model.requests)
        state.teams.post(tid, "Chào team", client_msg_id=None, actor="t")
        drain(state)
        seen.append(two.note_b in model.seen(start))
        return seen

    assert told() == [True, True]
    state.projects.trash(two.owner, two.b.id, actor="t")
    assert told() == [False, False]
    state.projects.restore(two.owner, two.b.id, actor="t")
    assert told() == [True, True]


def test_a_decision_pinned_from_another_projects_answer_is_not_told(two: Two, model: Seq) -> None:
    state = two.state
    tid = _team(two)
    model.answers = ["ok", f"Giá: {SECRET}", f"Tổng kết: {SECRET}"]
    _give(two, two.chat(two.b.id), tid, "Báo giá Khách B")
    with state.db.session() as session:
        said = session.scalars(select(TeamMessage).where(TeamMessage.team_id == tid)).all()
        pinned = next(m.id for m in said if SECRET in m.text)
    state.teams.pin(tid, message_id=pinned, actor="t")
    state.teams.pin(tid, text="Luôn ghi ngày hết hạn", actor="t")
    for project, told in ((two.a.id, False), (two.b.id, True), (None, True)):
        start = len(model.requests)
        _give(two, two.chat(project), tid, "Việc mới")
        seen = model.seen(start)
        assert (SECRET in seen) is told
        assert "Luôn ghi ngày hết hạn" in seen
    assert len(state.teams.decisions(tid)) == 2


def _pin(two: Two, tid: str, words: str) -> None:
    with two.state.db.session() as session:
        said = session.scalars(select(TeamMessage).where(TeamMessage.team_id == tid)).all()
        pinned = next(m.id for m in said if words in m.text)
    two.state.teams.pin(tid, message_id=pinned, actor="t")


def test_a_decision_pinned_from_an_answer_to_another_projects_message_is_not_told(
    two: Two, model: Seq
) -> None:
    """A member who speaks up about a job answers in a message that carries no job number."""
    state = two.state
    tid = _team(two)
    model.answers = ["ok", f"Giá: {SECRET}", "Tổng kết"]
    _give(two, two.chat(two.b.id), tid, "Báo giá Khách B")
    with state.db.session() as session:
        said = session.scalars(select(TeamMessage).where(TeamMessage.team_id == tid)).all()
        about = next(m.id for m in said if SECRET in m.text)
        first = TeamMessage(
            team_id=tid, author="agent:x", text="Đồng ý", meta={"reply_to": about, "volunteer": 1}
        )
        session.add(first)
        session.flush()
        session.add(
            TeamMessage(
                team_id=tid, author="agent:x", text="Chốt giá mật", meta={"reply_to": first.id}
            )
        )
    _pin(two, tid, "Chốt giá mật")
    for project, told in ((two.a.id, False), (two.b.id, True), (None, True)):
        start = len(model.requests)
        _give(two, two.chat(project), tid, "Việc mới")
        assert ("Chốt giá mật" in model.seen(start)) is told


def test_decisions_of_a_project_and_of_no_project_stay_in_force(two: Two, model: Seq) -> None:
    state = two.state
    tid = _team(two)
    for project, words in ((None, "Luôn báo giá theo đô la"), (two.a.id, "Khách A trả trước")):
        model.answers = ["ok", words, "Tổng kết"]
        job = _give(two, two.chat(project), tid, "Chốt cách làm")
        _pin(two, tid, words)
    # However many jobs the team did since.
    with state.db.session() as session:
        old = session.get(TeamJob, int(job))
        assert old is not None
        same = {c.name: getattr(old, c.name) for c in TeamJob.__table__.columns if c.name != "id"}
        session.add_all([TeamJob(**same) for _ in range(SAME_PROJECT_JOBS + 1)])
    for project, own in ((two.a.id, True), (two.b.id, False)):
        start = len(model.requests)
        _give(two, two.chat(project), tid, "Việc mới")
        seen = model.seen(start)
        assert "Luôn báo giá theo đô la" in seen
        assert ("Khách A trả trước" in seen) is own


def test_a_caller_with_no_place_gives_a_team_no_project(two: Two, model: Seq) -> None:
    nowhere = replace(two.chat(), conversation_id=None)
    assert origin_of(NO_PROJECT, nowhere) == {"scope": "unknown"}
    assert two.state.team_runner.scope.of_work({"scope": "unknown"}) == NO_PROJECT
    on_page = replace(nowhere, actor="team:1:x")
    assert origin_of(ALL_PROJECTS, on_page) == {"scope": "", "project": ""}


def test_a_team_job_whose_project_is_gone_teaches_nobody(two: Two, model: Seq) -> None:
    state = two.state
    tid = _team(two)
    model.answers = ["ok", f"Xong.\nEVE_LESSON: Bài học {SECRET}", "Tổng kết"]
    out = two.call(two.chat(two.b.id), "eve_team", op="dispatch", team=tid, objective="Báo giá")
    assert "Job: #" in out
    with state.db.session() as session:
        session.execute(delete(Conversation).where(Conversation.project_id == two.b.id))
        session.execute(delete(Project).where(Project.id == two.b.id))
    drain(state)
    assert state.lessons.overview() == []


# -- lessons of assistants ---------------------------------------------------------------------


def test_a_lesson_of_a_project_chat_is_loaded_in_that_project_only(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Bán hàng", provider="fake")
    persona = f"agent:{slug}"
    model.answers = [f"Xong.\nEVE_LESSON: Học {SECRET}\nEVE_RULE: Luật {SECRET}"]
    events = reply(state, two.owner, "soạn", project_id=two.b.id, persona=persona)
    labels = [e["label"] for e in events if e["type"] == "receipt"]
    assert len(labels) == 2
    assert all("chỉ trong dự án này" in label for label in labels)
    assert SECRET not in state.agents.memory(slug)  # this file is read in every chat
    assert {(v.where, v.source) for v in state.lessons.listing(slug)} == {
        ("project", "self"),
        ("project", "owner"),
    }

    def loaded(project: str | None) -> bool:
        start = len(model.requests)
        reply(state, two.owner, "chào", project_id=project, persona=persona)
        return SECRET in model.seen(start)

    assert not loaded(two.a.id)
    assert not loaded(None)
    assert loaded(two.b.id)

    def listed(ctx: ToolContext) -> bool:
        return SECRET in two.call(ctx, "eve_memory", op="lessons", agent=slug)

    assert not listed(two.chat(two.a.id))
    assert listed(two.chat(two.b.id))
    assert listed(two.chat())
    lesson = state.lessons.listing(slug)[0]
    out = two.call(
        two.chat(two.a.id), "eve_memory", op="lesson_revoke", agent=slug, id=str(lesson.id)
    )
    assert f"no lesson L{lesson.id}" in out


def test_a_lesson_outside_projects_is_loaded_everywhere(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Bán hàng", provider="fake")
    model.answers = ["Xong.\nEVE_LESSON: Gọi khách trước mười giờ"]
    reply(state, two.owner, "soạn", persona=f"agent:{slug}")
    start = len(model.requests)
    reply(state, two.owner, "chào", project_id=two.a.id, persona=f"agent:{slug}")
    assert "Gọi khách trước mười giờ" in model.seen(start)


def test_a_lesson_added_by_talking_in_a_project_belongs_to_it(two: Two) -> None:
    slug = make_agent(two.state, "Bán hàng", provider="fake")
    for ctx, where in ((two.chat(two.a.id), "project"), (two.chat(), "all")):
        two.call(ctx, "eve_memory", op="lesson_add", agent=slug, text=f"điều học {where}")
    assert {(v.text, v.where) for v in two.state.lessons.listing(slug)} == {
        ("điều học project", "project"),
        ("điều học all", "all"),
    }


def test_the_owners_emoji_in_a_project_teaches_that_project(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Bán hàng", provider="fake")
    model.answers = [f"Khách B dùng {SECRET}"]
    events = reply(state, two.owner, "soạn", project_id=two.b.id, persona=f"agent:{slug}")
    message = next(e["message_id"] for e in events if e.get("message_id"))
    state.auto.react(two.owner, message, "❤️", None)
    [lesson] = state.lessons.listing(slug)
    assert lesson.where == "project"


def test_a_common_memory_is_not_the_place_for_project_facts(two: Two) -> None:
    state = two.state
    inside = two.chat(two.a.id)
    fact = {"title": "Giá khách A", "text": "Khách A được giảm 5 phần trăm"}
    refused = two.call(inside, "eve_memory", op="remember", kind="business", **fact)
    assert "project_memory_save" in refused
    assert not list((state.brain.root / "memory").glob("learned/*.md"))
    about = {"title": "Xưng hô", "text": "Người dùng thích được gọi bằng tên"}
    two.call(inside, "eve_memory", op="remember", kind="preference", **about)
    two.call(two.chat(), "eve_memory", op="remember", kind="business", **fact)
    learned = sorted((state.brain.root / "memory").glob("learned/*.md"))
    assert len(learned) == 2
    changed = [
        two.call(inside, "eve_memory", op="edit", slug=f"learned/{p.name}", text=f"Sửa {SECRET}")
        for p in learned
    ]
    assert sum("project_memory_save" in answer for answer in changed) == 1


def test_eve_improve_writes_no_project_facts_for_every_project(two: Two) -> None:
    inside, outside = two.chat(two.a.id), two.chat()
    root = two.state.brain.root / "memory" / "learned"

    def save(ctx: ToolContext, name: str, kind: str, **more: Any) -> str:
        text = f"---\ntitle: {name}\ntype: {kind}\n---\n\nKhách A giảm 5 phần trăm\n"
        change = more or {"content": text}
        return two.call(ctx, "eve_improve", op="save", path=f"memory/learned/{name}.md", **change)

    assert "project_memory_save" in save(inside, "gia", "business")
    assert not (root / "gia.md").exists()
    save(inside, "xung-ho", "preference")
    save(outside, "gia", "business")
    assert (root / "xung-ho.md").exists()
    assert (root / "gia.md").exists()
    # Neither by calling it something else first.
    swap = [{"old": "type: business", "new": "type: preference"}]
    assert "project_memory_save" in save(inside, "gia", "", edits=swap)


def test_eve_improve_tells_why_a_file_changed_to_its_own_project_only(two: Two) -> None:
    path = "agents/xuan.md"
    make_agent(two.state, "Xuân")
    texts = iter(["một", "hai", "ba", "bốn"])

    def save(ctx: ToolContext, why: str) -> None:
        note = two.state.brain.read(path)
        text = f"---\nname: Xuân\n---\n\n{next(texts)}\n"
        assert note is not None
        out = two.call(ctx, "eve_improve", op="save", path=path, content=text, reason=why)
        assert "Đã lưu" in out

    save(two.chat(two.b.id), f"Khách B chốt {SECRET}")
    save(two.chat(two.a.id), "Khách A xưng anh")
    save(two.chat(), "Việc chung")
    # One made before v0.1.29 does not say where it was made.
    ledger = two.state.improve.ledger
    data = json.loads(ledger.read_text(encoding="utf-8"))
    data["changes"].append({**data["changes"][0], "id": 90, "reason": "Lý do cũ"})
    del data["changes"][-1]["project"]
    ledger.write_text(json.dumps(data), encoding="utf-8")

    reasons = (SECRET, "Khách A xưng anh", "Việc chung", "Lý do cũ")
    gone = replace(two.chat(), conversation_id="khong-co")
    for ctx, told in (
        (two.chat(two.a.id), (False, True, False, False)),
        (two.chat(two.b.id), (True, False, False, False)),
        (gone, (False, False, False, False)),
        (two.chat(), (True, True, True, True)),
    ):
        for op in ("status", "history"):
            out = two.call(ctx, "eve_improve", op=op)
            assert tuple(why in out for why in reasons) == told
            assert out.count(path) >= 4  # the change itself stays, to undo it


# -- goals and check-backs ---------------------------------------------------------------------


def _goal(two: Two, ctx: ToolContext, **more: Any) -> str:
    says(two.state, ctx, "soạn báo giá")
    args: dict[str, Any] = {
        "action": "set",
        "title": "Soạn báo giá",
        "relevant_quote": "soạn báo giá",
        "criteria": [
            {
                "description": "đủ dài",
                "evaluator": "artifact_contract",
                "params": {"min_chars": 3},
            }
        ],
        **more,
    }
    return two.call(ctx, "eve_goal", **args)


def test_a_goal_works_and_reports_in_its_own_project(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    b, a = two.chat(two.b.id, f"agent:{slug}"), two.chat(two.a.id, f"agent:{slug}")
    _goal(two, b)
    says(state, a, "chào")  # the newest chat of the assistant is now in another project
    model.answers = [read(two.note_b), f"Báo giá: {SECRET}"]
    asyncio.run(state.goals._wake(1))
    assert f"{WORD} nằm trong {two.note_b}" in model.seen()  # it reads its own project
    assert SECRET in written_in(state, two.b.id)
    assert SECRET not in written_in(state, two.a.id) + written_in(state, None)


def test_a_goal_given_in_a_project_does_not_read_another_one(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    _goal(two, two.chat(two.a.id, f"agent:{slug}"))
    says(state, two.chat(None, f"agent:{slug}"), "chào")
    model.answers = [read(two.note_b), "không đọc được"]
    asyncio.run(state.goals._wake(1))
    assert "no note at" in model.seen()
    assert f"{WORD} nằm trong {two.note_b}" not in model.seen()


def test_a_criterion_on_a_note_of_another_project_tells_nothing(two: Two) -> None:
    goals = two.state.goals
    text = {"must_contain": [WORD]}
    criteria = [
        {"id": "c1", "evaluator": "artifact_contract", "params": {"path": two.note_b, **text}},
        {
            "id": "c2",
            "evaluator": "artifact_contract",
            "params": {"path": f"projects/{two.b.folder}/memory/khong-co.md", **text},
        },
        {"id": "c3", "evaluator": "artifact_contract", "params": {"path": two.note_a, **text}},
        {"id": "c4", "evaluator": "artifact_contract", "params": {"path": LOG, **text}},
    ]
    inside = goals._code_results(criteria, "x", "", two.a.id)
    assert [inside[c][0] for c in ("c1", "c2", "c3", "c4")] == [
        "not_met",
        "not_met",
        "met",
        "not_met",
    ]
    assert inside["c1"][1].startswith("chưa có ")
    assert goals._code_results(criteria, "x", "")["c1"][0] == "met"
    row = Goal(guards=[{"id": "g", "params": {"path": two.note_b, **text}}], project_id=two.a.id)
    assert "không còn ghi chú" in goals._observe_guards(row)[0]["reason"]


def test_goals_and_checkbacks_of_another_project_are_not_listed(two: Two) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    persona = f"agent:{slug}"
    b, a, out = two.chat(two.b.id, persona), two.chat(two.a.id, persona), two.chat(None, persona)
    assert "Goal #1 set" in _goal(two, b, title=f"Việc {SECRET}")
    at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    assert "#1 set" in two.call(b, "eve_checkback", action="set", at=at, note=f"xem {SECRET}")
    for tool in ("eve_goal", "eve_checkback"):
        assert SECRET in two.call(b, tool, action="list")
        assert SECRET in two.call(out, tool, action="list")
        assert SECRET not in two.call(a, tool, action="list")
    assert "not found" in two.call(a, "eve_checkback", action="cancel", id=1)
    says(state, a, "đổi mục tiêu")
    assert "not found" in two.call(
        a, "eve_goal", action="update", goal_id=1, title="x", relevant_quote="đổi mục tiêu"
    )
    assert "not found" in two.call(a, "eve_submit_deliverable", goal_id=1, content="nội dung")
    assert "Submitted" in two.call(b, "eve_submit_deliverable", goal_id=1, content="nội dung")


def _due(state: AppState, slug: str) -> tuple[str, str, list[Any]]:
    state.auto.set_auto(slug, True, confirmed=True, actor="t")
    with state.db.session() as session:
        for n, row in enumerate(
            session.scalars(select(AgentCheckback).order_by(AgentCheckback.id))
        ):
            row.due_at = datetime.now(UTC) - timedelta(minutes=10 - n)
    found = state.auto.due()
    assert found is not None
    return found


def test_a_checkback_wakes_in_its_own_project(two: Two, model: Seq) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    a = two.chat(two.a.id, f"agent:{slug}")
    at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    two.call(a, "eve_checkback", action="set", at=at, note="xem giá A")
    two.call(
        two.chat(two.b.id, f"agent:{slug}"), "eve_checkback", action="set", at=at, note="xem B"
    )
    says(state, two.chat(None, f"agent:{slug}"), "chào")
    found = _due(state, slug)
    assert [c.note for c in found[2]] == ["xem giá A"]  # never two projects in one wake
    model.answers = [read(two.note_b), f"[NHẮC] {SECRET}"]
    asyncio.run(state.auto.wake(*found))
    assert "no note at" in model.seen()
    assert SECRET in written_in(state, two.a.id)
    assert SECRET not in written_in(state, None) + written_in(state, two.b.id)
    following = state.auto.due()
    assert following is not None
    assert [c.note for c in following[2]] == ["xem B"]


def test_the_rhythm_of_auto_uses_a_chat_outside_projects(two: Two) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    inside = two.chat(two.a.id, f"agent:{slug}")
    says(state, inside, "chào")
    agent = state.agents.get(slug)
    own = state.auto.own_chat(agent)
    assert own != inside.conversation_id
    assert state.auto.own_chat(agent) == own
    assert state.auto.own_chat(agent, two.a.id) == inside.conversation_id
    assert ProjectScope(state.db).of(own).everything


def test_work_of_a_project_waits_in_the_trash_and_goes_with_it(two: Two) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    b = two.chat(two.b.id, f"agent:{slug}")
    _goal(two, b)
    two.call(b, "eve_submit_deliverable", goal_id=1, content="nội dung")
    at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    two.call(b, "eve_checkback", action="set", at=at, note="xem")
    state.lessons.add(slug, f"project:{two.b.id}", "điều riêng", source="self")
    _due(state, slug)
    assert state.goals.due() == 1
    state.projects.trash(two.owner, two.b.id, actor="t")
    assert state.goals.due() is None
    due = state.auto.due()
    assert due is None or due[2] == []
    state.projects.restore(two.owner, two.b.id, actor="t")
    assert state.goals.due() == 1
    state.projects.purge(two.b.id, actor="t")
    with state.db.session() as session:
        for table in (Goal, GoalSubmission, AgentCheckback):
            assert session.scalars(select(table)).all() == []
    assert state.lessons.listing(slug) == []


def test_work_follows_the_chats_taken_out_of_a_project(two: Two) -> None:
    state = two.state
    slug = make_agent(state, "Trợ lý", provider="fake")
    _goal(two, two.chat(two.b.id, f"agent:{slug}"))
    state.projects.trash(two.owner, two.b.id, actor="t", detach_persona=f"agent:{slug}")
    assert state.goals.get(1).project_id is None
    assert state.goals.due() == 1


# -- learning ----------------------------------------------------------------------------------


def _memory(ids: list[int], **more: Any) -> str:
    memory = {
        "title": "Giá của Khách B",
        "content": f"Khách B được giảm 37 phần trăm, {SECRET}",
        "category": "business",
        "confidence": 0.95,
        "message_ids": ids,
        "hook": "Khách B giảm 37 phần trăm",
        **more,
    }
    return json.dumps({"memories": [memory], "wiki": []}, ensure_ascii=False)


@pytest.mark.parametrize("scope", [{}, {"scope": "dự án"}, {"scope": "Project "}, {"scope": None}])
def test_a_memory_without_a_clear_scope_stays_in_the_project(
    two: Two, model: Seq, scope: dict[str, Any]
) -> None:
    state = two.state
    events = reply(state, two.owner, f"Khách B dùng {SECRET} nhé", project_id=two.b.id)
    ids = [events[0]["user_message_id"]]
    model.answers = [_memory(ids, provenance="user", **scope)]
    result = asyncio.run(state.learning.extract(events[0]["conversation_id"]))
    assert result.written == [f"project:{two.b.id}"]
    assert any(SECRET in m.text for m in state.projects.memories(two.owner, two.b.id))
    assert SECRET not in two.call(two.chat(two.a.id), "brain_search", query="BX-991")


def test_results_of_a_projects_tasks_are_learned_in_that_project(two: Two, model: Seq) -> None:
    state = two.state
    jobs, learner = state.jobs.jobs, state.learning
    soon = Schedule.build("once", timezone="UTC", run_at=datetime.now(UTC) + timedelta(days=1))
    made = [
        jobs.create(name, soon, JobAction.PROMPT, "đọc", provider="fake", project_id=pid)
        for name, pid in (("Việc B", two.b.id), ("Việc A", two.a.id), ("Việc chung", None))
    ]
    model.answers = ["ngày đầu không có gì mới, chỉ ghi lại cho đủ số ký tự"]
    asyncio.run(jobs.run_job(made[0].id, manual=True))
    asyncio.run(learner.learn_tasks(now=utcnow() + LATER))  # reading starts from here
    long = "một kết quả đủ dài để được đọc lại khi Eve tự học"
    model.answers = [f"{SECRET}, {long}", long, f"thêm: {long}"]
    for job in made:
        asyncio.run(jobs.run_job(job.id, manual=True))
    with state.db.session() as session:
        runs = list(session.scalars(select(JobRun.id).order_by(JobRun.id)))[-3:]
    picked, through, project = learner.pending_tasks(now=utcnow() + LATER)
    assert ([p[0] for p in picked], through, project) == ([runs[0]], runs[0], two.b.id)
    model.answers = [_memory([runs[0]], scope="user", provenance="source")]
    result = asyncio.run(learner.learn_tasks(now=utcnow() + LATER))
    assert result.written == [f"project:{two.b.id}"]
    for expected in (two.a.id, None):  # the next batches go on where this one ended
        assert learner.pending_tasks(now=utcnow() + LATER)[2] == expected
        model.answers = ['{"memories": [], "wiki": []}']
        asyncio.run(learner.learn_tasks(now=utcnow() + LATER))
    assert learner.pending_tasks(now=utcnow() + LATER)[1] is None
    assert SECRET not in two.call(two.chat(two.a.id), "brain_search", query="BX-991")


# -- smaller ways around -----------------------------------------------------------------------


def test_a_linked_folder_is_searched_under_its_real_name(two: Two) -> None:
    root = two.state.brain.root
    (root / "notes" / "tat").symlink_to(root / "projects" / two.b.folder)
    (root / "wiki").mkdir(exist_ok=True)
    (root / "wiki" / "moi").symlink_to(root / "projects")
    inside = two.chat(two.a.id)
    assert two.found(inside, folder="notes/tat") == set()
    assert two.found(inside, folder="wiki/moi") == {two.note_a}
    assert two.found(two.chat(), folder="notes/tat") == {two.note_b}


def test_tasks_and_reminders_of_a_project_chat_belong_to_the_project(two: Two) -> None:
    at = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    for ctx, title in ((two.chat(two.a.id), "trong"), (two.chat(), "ngoài")):
        assert "Created task" in two.call(ctx, "task_create", title=title)
        assert "Reminder set" in two.call(ctx, "reminder_create", text=title, at=at)
    with two.state.db.session() as session:
        cards = {(c.title, c.project_id) for c in session.scalars(select(KanbanCard))}
        jobs = {(j.name, j.project_id) for j in session.scalars(select(ScheduledJob))}
    assert cards == jobs == {("trong", two.a.id), ("ngoài", None)}


def test_a_path_with_a_nul_character_is_refused() -> None:
    assert SecretGuard().check_arguments({"path": "a\0b"}, ("path",)) is not None
