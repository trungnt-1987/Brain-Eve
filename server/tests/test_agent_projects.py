# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""An assistant's chats inside the Brain's projects (#15): move, list, search and prompt."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth.models import User
from eve.chat.models import Conversation
from eve.chat.service import AGENT_IN_PROJECT_NOTE, InvalidChatError
from eve.core.errors import NotFoundError
from eve.mcp.types import Mode
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_agents import make_agent
from tests.test_chat import owner_id, reply
from tests.test_projects import next_code

__all__ = ["owner_id"]


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


def _say(state: AppState, user_id: int, conv: str, text: str) -> None:
    """A question and an answer stored without a model."""
    state.chat._begin_turn(user_id, conv, text, None, None)


def test_agent_chat_moves_into_and_out_of_a_project(brain: AppState, owner_id: int) -> None:
    slug = make_agent(brain)
    p = brain.projects.create(owner_id, name="Website", actor="t")
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}").id
    moved = brain.chat.update(owner_id, conv, project_id=p.id)
    assert moved.project_id == p.id
    assert moved.persona == f"agent:{slug}"
    assert brain.chat.update(owner_id, conv, project_id=None).project_id is None
    # Created inside a project straight away; the main list never shows it.
    made = brain.chat.create(owner_id, persona=f"agent:{slug}", project_id=p.id)
    assert made.project_id == p.id
    assert brain.chat.conversations(owner_id, project_id=p.id) == []
    # A workflow or Eve Core chat stays outside projects.
    assert brain.chat.create(owner_id, persona="core", project_id=p.id).project_id is None


def test_agent_chat_keeps_its_own_model_in_a_project(brain: AppState, owner_id: int) -> None:
    brain.chat.registry.override("fake", FakeProvider)
    slug = make_agent(brain)
    p = brain.projects.create(owner_id, name="Website", actor="t")
    brain.projects.update(owner_id, p.id, {"provider": "fake"}, actor="t")
    made = brain.chat.create(owner_id, persona=f"agent:{slug}", project_id=p.id)
    assert made.provider is None
    assert brain.chat.create(owner_id, project_id=p.id).provider == "fake"


def test_agent_chat_refuses_a_trashed_or_unknown_project(brain: AppState, owner_id: int) -> None:
    slug = make_agent(brain)
    p = brain.projects.create(owner_id, name="Cũ", actor="t")
    brain.projects.trash(owner_id, p.id, actor="t")
    conv = brain.chat.create(owner_id, persona=f"agent:{slug}").id
    with pytest.raises(NotFoundError):
        brain.chat.update(owner_id, conv, project_id=p.id)
    with pytest.raises(NotFoundError):
        brain.chat.update(owner_id, conv, project_id="0" * 32)
    with pytest.raises(NotFoundError):
        brain.chat.create(owner_id, persona=f"agent:{slug}", project_id=p.id)


def test_list_filters_one_assistant_by_project(brain: AppState, owner_id: int) -> None:
    slug = make_agent(brain)
    other = make_agent(brain, "Kế toán")
    p = brain.projects.create(owner_id, name="Website", actor="t")
    inside = brain.chat.create(owner_id, persona=f"agent:{slug}", project_id=p.id).id
    outside = brain.chat.create(owner_id, persona=f"agent:{slug}").id
    brain.chat.create(owner_id, persona=f"agent:{other}", project_id=p.id)
    brain.chat.create(owner_id, project_id=p.id)  # a main chat of the same project
    persona = f"agent:{slug}"

    def ids(**kw: Any) -> list[str]:
        return [c.id for c in brain.chat.conversations(owner_id, persona=persona, **kw)]

    assert ids(project_id=p.id) == [inside]
    assert ids(outside_projects=True) == [outside]
    assert set(ids()) == {inside, outside}
    # A trashed project hides its chats, also on the Trợ lý page.
    brain.projects.trash(owner_id, p.id, actor="t")
    assert ids() == [outside]


def test_search_keeps_to_one_assistant(brain: AppState, owner_id: int) -> None:
    slug = make_agent(brain)
    other = make_agent(brain, "Kế toán")
    mine = brain.chat.create(owner_id, persona=f"agent:{slug}", title="Kế hoạch ra mắt").id
    _say(brain, owner_id, mine, "bảng giá phượng hoàng")
    by_message = brain.chat.create(owner_id, persona=f"agent:{slug}").id
    _say(brain, owner_id, by_message, "nói về phượng hoàng lửa")
    theirs = brain.chat.create(owner_id, persona=f"agent:{other}").id
    _say(brain, owner_id, theirs, "phượng hoàng của kế toán")
    main = brain.chat.create(owner_id).id
    _say(brain, owner_id, main, "phượng hoàng ở chat chính")
    persona = f"agent:{slug}"
    found = brain.chat.search(owner_id, "phượng", persona=persona)
    assert {h.conversation_id for h in found} == {mine, by_message}
    titled = brain.chat.search(owner_id, "ra mắt", persona=persona)
    assert [h.conversation_id for h in titled] == [mine]
    assert titled[0].role == "title"
    assert ("mắt", True) in titled[0].snippet
    assert brain.chat.search(owner_id, "kế toán", persona=persona) == []
    # Without a persona the search is as before: every chat.
    every = {h.conversation_id for h in brain.chat.search(owner_id, "phượng")}
    assert {mine, by_message, theirs, main} <= every
    # The LIKE fallback (other databases) keeps the same scope.
    like = brain.chat._search_like(owner_id, "phượng", 20, persona)
    assert {h.conversation_id for h in like} == {mine, by_message}


def test_agent_chat_in_a_project_gets_the_project_and_keeps_its_role(
    brain: AppState, owner_id: int
) -> None:
    provider = FakeProvider(["Đây."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, provider="fake")
    p = brain.projects.create(owner_id, name="Website", actor="t")
    brain.projects.save_instructions(owner_id, p.id, "Luôn trả lời bằng bảng.", "", actor="t")
    brain.projects.add_memory(owner_id, p.id, "Tên miền chính là eveos.vn.", actor="t")
    events = reply(brain, owner_id, "Viết email", persona=f"agent:{slug}", project_id=p.id)
    assert events[0]["project_id"] == p.id
    system = provider.requests[-1].system or ""
    assert "Viết ngắn, thân mật." in system  # the assistant's own instructions
    assert "Luôn trả lời bằng bảng." in system  # the project's instructions
    assert "eveos.vn" in system  # and its memory
    assert system.index("Viết ngắn, thân mật.") < system.index("Luôn trả lời bằng bảng.")
    conv = events[0]["conversation_id"]
    assert brain.chat.get(owner_id, conv).persona == f"agent:{slug}"
    # Moved out of the project, the next answer no longer sees it.
    brain.chat.update(owner_id, conv, project_id=None)
    reply(brain, owner_id, "tiếp", conversation_id=conv)
    assert "Luôn trả lời bằng bảng." not in (provider.requests[-1].system or "")


def test_agent_keeps_its_role_over_project_instructions(brain: AppState, owner_id: int) -> None:
    """QA S1: an assistant's chat in a project says the project never replaces its role; a main
    chat in the same project does not get that line."""
    provider = FakeProvider(["Đây.", "Đây."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, provider="fake")
    p = brain.projects.create(owner_id, name="Website", actor="t")
    brain.projects.save_instructions(owner_id, p.id, "Bạn là luật sư.", "", actor="t")
    reply(brain, owner_id, "Viết email", persona=f"agent:{slug}", project_id=p.id)
    system = provider.requests[-1].system or ""
    assert AGENT_IN_PROJECT_NOTE.strip() in system
    assert system.index("Bạn là luật sư.") < system.index("giữ nguyên tên và vai trò")
    reply(brain, owner_id, "Viết email", provider="fake", project_id=p.id)
    main = provider.requests[-1].system or ""
    assert "Bạn là luật sư." in main
    assert "giữ nguyên tên và vai trò" not in main


def test_workflow_or_core_chat_cannot_be_moved_into_a_project(
    brain: AppState, owner_id: int
) -> None:
    """QA S9: PATCH project_id follows the same rule as create: only main and agent chats."""
    p = brain.projects.create(owner_id, name="Website", actor="t")
    core = brain.chat.create(owner_id, persona="core").id
    with pytest.raises(InvalidChatError):
        brain.chat.update(owner_id, core, project_id=p.id)
    assert brain.chat.get(owner_id, core).project_id is None
    # Moving out (a no-op here) is never refused.
    assert brain.chat.update(owner_id, core, project_id=None).project_id is None


def test_title_search_ignores_case_and_vietnamese_marks(brain: AppState, owner_id: int) -> None:
    """QA S8: "kế hoạch", "KẾ HOẠCH" and "ke hoach" all find the same titles."""
    slug = make_agent(brain)
    persona = f"agent:{slug}"
    lower = brain.chat.create(owner_id, persona=persona, title="kế hoạch quý một").id
    upper = brain.chat.create(owner_id, persona=persona, title="KẾ HOẠCH RA MẮT").id
    plain = brain.chat.create(owner_id, persona=persona, title="Ke hoach du phong").id
    brain.chat.create(owner_id, persona=persona, title="Bảng lương")
    every = {lower, upper, plain}
    for query in ("kế hoạch", "KẾ HOẠCH", "ke hoach", "Kế Hoạch"):
        hits = brain.chat.search(owner_id, query, persona=persona)
        assert {h.conversation_id for h in hits} == every, query
        assert all(h.role == "title" for h in hits)
    marked = next(
        h for h in brain.chat.search(owner_id, "ke", persona=persona) if h.conversation_id == upper
    )
    assert ("KẾ", True) in marked.snippet
    # A chat with no message yet is a title hit with no message to jump to.
    assert all(h.message_id == 0 for h in brain.chat.search(owner_id, "hoach", persona=persona))


# -- API -------------------------------------------------------------------------------------


def test_api_needs_a_session(client: TestClient, state: AppState) -> None:
    pid = "a" * 32
    assert client.get("/api/chat/search?q=x&persona=agent:a").status_code == 401
    assert client.get("/api/chat/persona-projects?persona=agent:a").status_code == 401
    trash = client.post(
        f"/api/projects/{pid}/trash", json={"code": "1", "detach_persona": "agent:a"}
    )
    assert trash.status_code in (401, 403)
    listed = client.get(f"/api/chat/conversations?persona=agent:a&project_id={pid}")
    assert listed.status_code == 401
    assert client.patch("/api/chat/conversations/c1", json={"project_id": None}).status_code in (
        401,
        403,
    )
    assert client.post("/api/chat/conversations", json={"persona": "agent:a"}).status_code in (
        401,
        403,
    )


def test_api_moves_lists_and_searches(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    csrf = login(client, owner_secret)
    h = {"X-CSRF-Token": csrf}
    state.init_vault()
    slug = make_agent(state)
    persona = f"agent:{slug}"
    pid = client.post("/api/projects", json={"name": "Website"}, headers=h).json()["id"]
    made = client.post(
        "/api/chat/conversations", json={"persona": persona, "title": "Kế hoạch"}, headers=h
    )
    assert made.status_code == 201, made.text
    cid = made.json()["id"]
    # A write without the CSRF token is refused.
    no_csrf = client.patch(f"/api/chat/conversations/{cid}", json={"project_id": pid})
    assert no_csrf.status_code == 403
    moved = client.patch(f"/api/chat/conversations/{cid}", json={"project_id": pid}, headers=h)
    assert moved.status_code == 200, moved.text
    assert moved.json()["project_id"] == pid

    def listed(query: str) -> list[str]:
        got = client.get(f"/api/chat/conversations?persona={persona}{query}")
        assert got.status_code == 200, got.text
        return [c["id"] for c in got.json()]

    assert listed(f"&project_id={pid}") == [cid]
    assert listed("&outside_projects=true") == []
    hits: Any = client.get(f"/api/chat/search?q=hoạch&persona={persona}").json()
    assert [x["conversation_id"] for x in hits] == [cid]
    assert hits[0]["project_id"] == pid
    assert client.get("/api/chat/search?q=hoạch&persona=agent:khac").json() == []
    # Validation: odd ids and personas are refused before the service.
    assert client.get("/api/chat/search?q=x&persona=agent:../x").status_code == 422
    assert client.get("/api/chat/search?q=" + "x" * 201 + f"&persona={persona}").status_code == 422
    bad = client.patch(f"/api/chat/conversations/{cid}", json={"project_id": "nope"}, headers=h)
    assert bad.status_code == 422
    gone = client.patch(f"/api/chat/conversations/{cid}", json={"project_id": "0" * 32}, headers=h)
    assert gone.status_code == 404
    out = client.patch(f"/api/chat/conversations/{cid}", json={"project_id": None}, headers=h)
    assert out.json()["project_id"] is None
    assert listed("&outside_projects=true") == [cid]


def owner_id_of(state: AppState) -> int:
    with state.core.db.session() as session:
        return int(session.query(User).one().id)


def test_api_trash_detaches_the_assistants_chats_only_with_the_right_code(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    """QA W1: the step-up code is checked first; then every chat of that assistant in the
    project (more than one page, archived ones too) leaves it in the same transaction."""
    csrf = login(client, owner_secret)
    h = {"X-CSRF-Token": csrf}
    state.init_vault()
    uid = owner_id_of(state)
    slug = make_agent(state)
    other = make_agent(state, "Kế toán")
    persona = f"agent:{slug}"
    pid = client.post("/api/projects", json={"name": "Website"}, headers=h).json()["id"]
    mine = [state.chat.create(uid, persona=persona, project_id=pid).id for _ in range(105)]
    state.chat.update(uid, mine[0], archived=True)
    theirs = state.chat.create(uid, persona=f"agent:{other}", project_id=pid).id
    main = state.chat.create(uid, project_id=pid).id
    url = f"/api/projects/{pid}/trash"
    wrong = client.post(url, json={"code": "000000", "detach_persona": persona}, headers=h)
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "wrong_code"
    # Nothing moved and the project is still there.
    assert all(state.chat.get(uid, c).project_id == pid for c in mine)
    assert client.get(f"/api/projects/{pid}").status_code == 200
    bad = client.post(url, json={"code": "000000", "detach_persona": "core"}, headers=h)
    assert bad.status_code == 422
    ok = client.post(
        url, json={"code": next_code(owner_secret), "detach_persona": persona}, headers=h
    )
    assert ok.status_code == 200, ok.text
    assert all(state.chat.get(uid, c).project_id is None for c in mine)
    # The other assistant's chat and the main chat go to the trash with the project.
    with pytest.raises(NotFoundError):
        state.chat.get(uid, theirs)
    with pytest.raises(NotFoundError):
        state.chat.get(uid, main)


def test_api_persona_projects_counts_every_chat(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    """QA W4: the menu counts come from the server over all the assistant's chats, not the
    newest page; archived chats and trashed projects are kept apart."""
    csrf = login(client, owner_secret)
    h = {"X-CSRF-Token": csrf}
    state.init_vault()
    uid = owner_id_of(state)
    slug = make_agent(state)
    persona = f"agent:{slug}"
    a = client.post("/api/projects", json={"name": "A"}, headers=h).json()["id"]
    gone = client.post("/api/projects", json={"name": "B"}, headers=h).json()["id"]
    in_a = [state.chat.create(uid, persona=persona, project_id=a).id for _ in range(120)]
    state.chat.update(uid, in_a[0], unread=True)
    state.chat.update(uid, in_a[1], archived=True)
    state.chat.update(uid, in_a[2], archived=True, unread=True)  # archived: no dot
    outside = state.chat.create(uid, persona=persona).id
    state.chat.update(uid, outside, unread=True)
    state.chat.create(uid, persona=persona, project_id=gone)
    state.chat.create(uid, project_id=a)  # a main chat of the same project
    state.chat.create(uid, persona=f"agent:{make_agent(state, 'Khác')}", project_id=a)
    state.projects.trash(uid, gone, actor="t")
    got = client.get(f"/api/chat/persona-projects?persona={persona}")
    assert got.status_code == 200, got.text
    rows = {r["project_id"]: r for r in got.json()}
    assert rows == {
        a: {"project_id": a, "count": 118, "unread": 1, "archived": 2},
        None: {"project_id": None, "count": 1, "unread": 1, "archived": 0},
    }
    assert client.get("/api/chat/persona-projects?persona=agent:../x").status_code == 422
    assert client.get("/api/chat/persona-projects").status_code == 422


def test_agent_chat_keeps_the_tool_mode_it_started_with(
    brain: AppState, owner_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QA W3 (#14): the mode sent with an assistant's first question is stored on the chat; a
    later question that sends none runs with it, not with the server default."""
    provider = FakeProvider(["Một.", "Hai.", "Ba.", "Bốn."])
    brain.chat.registry.override("fake", lambda: provider)
    slug = make_agent(brain, provider="fake")
    assert brain.chat.hub is not None
    seen: list[Mode] = []
    real = brain.chat.hub.specs

    def specs(mode: Mode, *args: Any, **kw: Any) -> Any:
        seen.append(mode)
        return real(mode, *args, **kw)

    monkeypatch.setattr(brain.chat.hub, "specs", specs)
    events = reply(brain, owner_id, "Chào", persona=f"agent:{slug}", tool_mode=Mode.READONLY)
    conv = events[0]["conversation_id"]
    assert brain.chat.get(owner_id, conv).tool_mode == "readonly"
    reply(brain, owner_id, "tiếp", conversation_id=conv)
    assert seen[-1] is Mode.READONLY
    assert brain.chat.get(owner_id, conv).tool_mode == "readonly"
    # A mode picked in the chat becomes the chat's own.
    reply(brain, owner_id, "nữa", conversation_id=conv, tool_mode=Mode.OFF)
    assert brain.chat.get(owner_id, conv).tool_mode == "off"
    # A turn from a channel runs at the channel's mode but does not become the chat's (QA).
    reply(brain, owner_id, "kênh", conversation_id=conv, tool_mode=Mode.SAFE, actor="channel:tg")
    assert seen[-1] == Mode.SAFE  # type: ignore[comparison-overlap]  # narrowed above
    assert brain.chat.get(owner_id, conv).tool_mode == "off"
    # A main chat stores nothing.
    main = reply(brain, owner_id, "x", provider="fake", tool_mode=Mode.SAFE)[0]["conversation_id"]
    assert brain.chat.get(owner_id, main).tool_mode is None


def test_api_conversation_shows_its_tool_mode(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    login(client, owner_secret)
    state.init_vault()
    uid = owner_id_of(state)
    slug = make_agent(state)
    cid = state.chat.create(uid, persona=f"agent:{slug}").id
    assert client.get(f"/api/chat/conversations/{cid}").json()["tool_mode"] is None
    with state.db.session() as session:
        session.get(Conversation, cid).meta = {"tool_mode": "safe"}  # type: ignore[union-attr]
    assert client.get(f"/api/chat/conversations/{cid}").json()["tool_mode"] == "safe"
    listed = client.get(f"/api/chat/conversations?persona=agent:{slug}").json()
    assert listed[0]["tool_mode"] == "safe"
