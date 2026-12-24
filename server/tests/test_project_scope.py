# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""An assistant never reads the notes of another project (v0.1.29, H5)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from eve.chat.models import Conversation
from eve.files.area import FileArea
from eve.jobs.models import KanbanCard, ScheduledJob
from eve.jobs.schedule import Schedule
from eve.jobs.service import JobAction
from eve.mcp.guard import SecretGuard
from eve.mcp.types import Mode, ToolContext, ToolError
from eve.meta.tools import PHOTO_EXTS, PHOTO_MAX, PageTools
from eve.projects.scope import (
    ALL_PROJECTS,
    NO_PROJECT,
    ProjectScope,
    ProjectView,
    scope_ref,
    work_ref,
)
from eve.providers.base import ToolCall
from eve.state import AppState
from eve.tools.brain import BrainTools
from eve.tools.files import FileTools
from tests.fakes import FakeProvider
from tests.test_chat import owner_id, reply
from tests.test_teams import Play, brain, drain, team_with

__all__ = ["brain", "owner_id"]

WORD = "maubimat"
LOG = "memory/conversations/2026-12-23.md"


def _same(provider: FakeProvider) -> FakeProvider:
    return provider


class Two:
    """Two projects with one note each, a common note and the daily chat log."""

    def __init__(self, state: AppState, owner: int) -> None:
        state.init_vault()
        self.state = state
        self.owner = owner
        self.a = state.projects.create(owner, name="Khách A", actor="t")
        self.b = state.projects.create(owner, name="Khách B", actor="t")
        self.note_a = f"projects/{self.a.folder}/memory/gia.md"
        self.note_b = f"projects/{self.b.folder}/memory/gia.md"
        for path in (self.note_a, self.note_b, "notes/chung.md"):
            state.brain.write(path, f"{WORD} nằm trong {path}", {"title": path}, actor="t")
        log = state.brain.root / LOG
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"## 09:00\n{WORD} chat của Khách B\n", encoding="utf-8")

    def chat(self, project: str | None = None, persona: str | None = None) -> ToolContext:
        cid = uuid.uuid4().hex
        with self.state.db.session() as session:
            session.add(
                Conversation(
                    id=cid, user_id=self.owner, title="t", project_id=project, persona=persona
                )
            )
        return ToolContext(actor="trung", user_id=self.owner, conversation_id=cid)

    def call(self, ctx: ToolContext, name: str, **args: Any) -> str:
        hub = self.state.tooling.hub
        return str(asyncio.run(hub.call(ToolCall("1", name, args), ctx, Mode.FULL, None)).text)

    def found(self, ctx: ToolContext, **args: Any) -> set[str]:
        text = self.call(ctx, "brain_search", query=WORD, limit=10, **args)
        return set() if text.startswith("No matching") else {r["path"] for r in json.loads(text)}


@pytest.fixture
def two(state: AppState, owner_id: int) -> Two:
    return Two(state, owner_id)


# -- the rule itself -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "hidden"),
    [
        ("notes/a.md", False),
        ("projects", False),
        ("projects/a-1/memory/x.md", False),
        ("projects/a-1", False),
        ("projects/b-2", True),
        ("projects/b-2/files/x.pdf", True),
        ("projects/./b-2/x.md", True),
        ("projects\\b-2\\x.md", True),
        ("Projects/b-2/x.md", True),
        ("projects/A-1/x.md", True),
        ("projects/loose.md", True),
        ("projects-old/b-2/x.md", False),
        ("notes/projects/b-2/x.md", False),
        ("memory/x.md", False),
        ("memory/conversations", True),
        ("Memory/Conversations/2026-12-23.md", True),
    ],
)
def test_what_a_project_chat_does_not_see(path: str, hidden: bool) -> None:
    assert ProjectView(folder="a-1").hides(path) is hidden
    assert ALL_PROJECTS.hides(path) is False


def test_a_project_in_the_trash_is_hidden_from_the_view_of_everything() -> None:
    view = ProjectView(everything=True, trashed=frozenset({"b-2"}))
    for path in (
        "projects/b-2/memory/x.md",
        "Projects/B-2/x.md",
        "projects/./b-2",
        "projects\\b-2\\x",
    ):
        assert view.hides(path)
    for path in ("projects/a-1/x.md", "projects", "notes/b-2/x.md", LOG):
        assert not view.hides(path)


def test_no_project_keeps_the_common_notes() -> None:
    assert NO_PROJECT.hides("projects/a-1/x.md")
    assert not NO_PROJECT.hides("notes/a.md")
    assert not NO_PROJECT.hides("wiki/a.md")


# -- chats -----------------------------------------------------------------------------------


@pytest.mark.parametrize("persona", [None, "agent:tro-ly"])
def test_a_project_chat_reads_common_notes_and_its_own_project(
    two: Two, persona: str | None
) -> None:
    ctx = two.chat(two.a.id, persona)
    assert two.found(ctx) == {two.note_a, "notes/chung.md"}
    assert two.found(ctx, folder="projects") == {two.note_a}
    assert two.found(ctx, folder=f"projects/{two.b.folder}") == set()
    assert two.found(ctx, folder="memory/conversations") == set()
    assert WORD in two.call(ctx, "brain_read", path=two.note_a)
    assert WORD in two.call(ctx, "brain_read", path="notes/chung.md")


def test_a_hidden_note_answers_like_a_missing_one(two: Two) -> None:
    ctx = two.chat(two.a.id)
    for path in (two.note_b, LOG, two.note_b.removesuffix(".md")):
        shown = path if path.endswith(".md") else f"{path}.md"
        assert two.call(ctx, "brain_read", path=path).endswith(f"no note at {shown}")
    missing = f"projects/{two.b.folder}/memory/khong-co.md"
    assert two.call(ctx, "brain_read", path=missing).endswith(f"no note at {missing}")


def test_a_chat_outside_projects_reads_them_all(two: Two) -> None:
    for persona in (None, "agent:tro-ly"):
        ctx = two.chat(persona=persona)
        assert two.found(ctx) == {two.note_a, two.note_b, "notes/chung.md"}
        assert WORD in two.call(ctx, "brain_read", path=two.note_b)


def test_a_project_in_the_trash_is_read_by_nobody_outside_it(two: Two) -> None:
    """QA2-09: its notes stay on the disk for 30 days, and come back with the project."""
    outside = [
        two.chat(),
        two.chat(persona="agent:tro-ly"),
        ToolContext(actor="team:x", user_id=two.owner),
        ToolContext(actor="loop", user_id=two.owner, scope_ref="loop:x"),
    ]
    two.state.projects.trash(two.owner, two.b.id, actor="t")
    for ctx in outside:
        assert two.found(ctx) == {two.note_a, "notes/chung.md"}
        missing = two.call(ctx, "brain_read", path="notes/khong-co.md")
        hidden = two.call(ctx, "brain_read", path=two.note_b)
        assert hidden == missing.replace("notes/khong-co.md", two.note_b)
    two.state.projects.restore(two.owner, two.b.id, actor="t")
    for ctx in outside:
        assert two.found(ctx) == {two.note_a, two.note_b, "notes/chung.md"}


def test_moving_a_chat_changes_what_it_reads(two: Two) -> None:
    ctx = two.chat(two.a.id)
    with two.state.db.session() as session:
        row = session.get(Conversation, ctx.conversation_id)
        assert row is not None
        row.project_id = two.b.id
    assert two.found(ctx) == {two.note_b, "notes/chung.md"}


def test_the_model_of_a_project_chat_gets_nothing_of_the_other_project(
    two: Two, owner_id: int
) -> None:
    """The whole way: a question, the Model's tool call, the answer the Model gets back."""
    chat = two.state.chat
    for project, allowed in ((two.a.id, False), (two.b.id, True), (None, True)):
        provider = FakeProvider(tool=ToolCall("1", "brain_read", {"path": two.note_b}))
        chat.registry.override("fake", partial(_same, provider))
        events = reply(two.state, owner_id, "đọc giá", project_id=project, tool_mode=Mode.READONLY)
        assert events[-1]["type"] == "done", events
        seen = "\n".join(str(m) for m in provider.requests[-1].messages)
        assert (f"{WORD} nằm trong {two.note_b}" in seen) is allowed


# -- work outside a chat ---------------------------------------------------------------------


def view(state: AppState, **ctx: Any) -> ProjectView:
    return ProjectScope(state.db).view(ToolContext(**ctx))


def test_callers_that_are_not_a_chat(two: Two) -> None:
    state = two.state
    for ref in ("loop:b:quet:1", "loop-check:b:quet", "run:7"):
        assert view(state, actor="eve", conversation_id=ref) == ALL_PROJECTS
    # A customer bot, also after the owner approved its call.
    for bot in ("chatbot:b:1:c:x", "chatbot-approved:9", two.chat().conversation_id):
        assert view(state, actor="chatbot:1", conversation_id=bot) == NO_PROJECT
    # Nobody Eve can place: common notes only.
    for lost in ("c1", "", None, "job:khong-co:1"):
        assert view(state, actor="eve", conversation_id=lost) == NO_PROJECT


def test_a_job_reads_the_project_it_belongs_to(two: Two) -> None:
    state = two.state
    schedule = Schedule.build("once", timezone="UTC", run_at=datetime.now(UTC) + timedelta(days=1))
    jobs = state.jobs.jobs
    own = jobs.create("a", schedule, JobAction.PROMPT, "x", actor="t", project_id=two.a.id)
    free = jobs.create("b", schedule, JobAction.PROMPT, "x", actor="t")
    assert view(state, conversation_id=f"job:{own.id}:1") == ProjectView(
        folder=two.a.folder, project_id=two.a.id
    )
    assert view(state, conversation_id=f"job:{free.id}:1") == ALL_PROJECTS
    # Work on a card of a project follows the card when the job itself names none.
    with state.db.session() as session:
        session.add(KanbanCard(id="the", title="t", column="todo", project_id=two.b.id))
        row = session.get(ScheduledJob, free.id)
        assert row is not None
        row.card_id = "the"
    assert view(state, conversation_id=f"job:{free.id}:1") == ProjectView(
        folder=two.b.folder, project_id=two.b.id
    )


def test_a_scheduled_prompt_does_not_read_another_project(two: Two) -> None:
    state = two.state
    schedule = Schedule.build("once", timezone="UTC", run_at=datetime.now(UTC) + timedelta(days=1))
    for project, allowed in ((two.a.id, False), (two.b.id, True)):
        provider = FakeProvider(tool=ToolCall("1", "brain_read", {"path": two.note_b}))
        state.chat.registry.override("fake", partial(_same, provider))
        job = state.jobs.jobs.create(
            "giá", schedule, JobAction.PROMPT, "đọc giá", actor="t", provider="fake",
            project_id=project,
        )  # fmt: skip
        asyncio.run(state.jobs.jobs._run_prompt(job))
        seen = "\n".join(str(m) for m in provider.requests[-1].messages)
        assert (f"{WORD} nằm trong {two.note_b}" in seen) is allowed


def test_a_team_reads_what_the_chat_that_gave_the_job_may_read(
    brain: AppState, owner_id: int
) -> None:
    two = Two(brain, owner_id)
    read = ToolCall(id="r", name="brain_read", arguments={"path": two.note_b})

    def run(give: Any) -> str:
        provider = Play(["ok", read, "xong", "Tổng kết."])
        tid, _ = team_with(brain, provider, f"Đội {uuid.uuid4().hex[:6]}")
        give(tid)
        drain(brain)
        return "\n".join(str(m) for r in provider.requests for m in r.messages)

    def from_chat(ctx: ToolContext) -> Any:
        return lambda tid: two.call(ctx, "eve_team", op="dispatch", team=tid, objective="đọc giá")

    secret = f"{WORD} nằm trong {two.note_b}"
    assert secret not in run(from_chat(two.chat(two.a.id)))
    assert secret in run(from_chat(two.chat(two.b.id)))
    assert secret in run(from_chat(two.chat()))
    # Work the owner gives on the Team's own page belongs to no project.
    assert secret in run(
        lambda tid: brain.teams.post(tid, "đọc", client_msg_id="c-1", as_job=True, actor="t")
    )


def test_where_a_team_job_comes_from() -> None:
    assert work_ref(None) is None
    assert work_ref({"report_to": "conv:abc", "scope": "abc"}) == "abc"
    assert work_ref({"report_to": "", "scope": "job:1:2"}) == "job:1:2"
    assert work_ref({"report_to": "", "scope": ""}) is None  # handed on by a team on its own page
    # Given before v0.1.29: the chat it reports to, else (a schedule, a loop) as it was then.
    assert work_ref({"report_to": "conv:abc"}) == "abc"
    assert work_ref({"report_to": "", "channel": "", "via": "eve"}) is None
    # Since then every job says where it came from: a caller nobody can place is not "as it was".
    assert work_ref({"report_to": "", "scope": "unknown"}) == "unknown"


def test_a_team_that_hands_work_on_keeps_the_first_chat() -> None:
    assert scope_ref(ToolContext(actor="trung", conversation_id="abc")) == "abc"
    assert scope_ref(ToolContext(actor="team:1", conversation_id="x", scope_ref="abc")) == "abc"
    assert scope_ref(ToolContext(actor="team:1", conversation_id="x")) == ""


# -- tools that take a path ------------------------------------------------------------------


def test_file_tools_leave_other_projects_out(two: Two) -> None:
    root = two.state.brain.root
    (root / "notes" / "loi-tat.md").symlink_to(root / two.note_b)
    files = FileTools([root], SecretGuard())
    scope = ProjectScope(two.state.db)
    files.hidden_for = lambda ctx: scope.hides_file(ctx, root)
    inside, outside = two.chat(two.a.id), two.chat()

    listed = files.list_dir("projects", inside)
    assert two.a.folder in listed
    assert two.b.folder not in listed
    assert "loi-tat" not in files.list_dir("notes", inside)
    assert "conversations" not in files.list_dir("memory", inside)
    assert WORD in files.read(two.note_a, 0, 100, inside)
    for path in (two.note_b, "notes/loi-tat.md", LOG, f"projects/{two.b.folder}/khong-co.md"):
        with pytest.raises(ToolError, match=r"^not a file$"):
            files.read(path, 0, 100, inside)
    with pytest.raises(ToolError, match=r"^not a folder$"):
        files.list_dir(f"projects/{two.b.folder}", inside)

    assert two.b.folder in files.list_dir("projects", outside)
    assert WORD in files.read(two.note_b, 0, 100, outside)


def test_file_tools_are_wired(two: Two) -> None:
    hidden_for = two.state.tooling.files.hidden_for
    assert hidden_for is not None
    path = two.state.brain.root.resolve() / two.note_b
    assert hidden_for(two.chat(two.a.id))(path)
    assert not hidden_for(two.chat())(path)
    assert not hidden_for(two.chat(two.a.id))(Path("/srv/tai-lieu/a.md"))


def test_page_tools_publish_only_from_the_own_project(two: Two) -> None:
    state = two.state
    for project in (two.a, two.b):
        folder = state.brain.root / "projects" / project.folder / "files"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "anh.png").write_bytes(b"\x89PNG")
    tools = PageTools(state.meta.pages, FileArea(state.brain), lambda: UTC)  # type: ignore[arg-type,return-value]
    view = ProjectView(folder=two.a.folder)
    assert tools._media(f"projects/{two.a.folder}/files/anh.png", PHOTO_EXTS, PHOTO_MAX, view).size
    other = f"projects/{two.b.folder}/files/anh.png"
    link = f"projects/{two.b.folder}/files/lien-ket.png"
    (state.brain.root / link).symlink_to(state.brain.root / other)
    # One answer for a file, a link and nothing at all, whatever the disk would say to each.
    for hidden in (other, link, f"projects/{two.b.folder}/files/khong-co.txt"):
        with pytest.raises(ToolError, match=r"^no such file in the Brain: "):
            tools._media(hidden, PHOTO_EXTS, PHOTO_MAX, view)
    assert tools._media(other, PHOTO_EXTS, PHOTO_MAX, ALL_PROJECTS).size


def test_a_tool_nobody_wired_shows_no_project(two: Two) -> None:
    tools = BrainTools(two.state.brain)
    with pytest.raises(ToolError, match="no note at"):
        tools.read({"path": two.note_a}, two.chat())
    assert WORD in tools.read({"path": "notes/chung.md"}, two.chat()).text
