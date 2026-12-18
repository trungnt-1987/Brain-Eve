# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""An assistant's chats inside the Brain's projects (#15): move, list, search and prompt."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.chat.service import AGENT_IN_PROJECT_NOTE, InvalidChatError
from eve.core.errors import NotFoundError
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_agents import make_agent
from tests.test_chat import owner_id, reply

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
