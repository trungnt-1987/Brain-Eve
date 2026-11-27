# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/brain`` endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from eve.chat.service import ContextUsed
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import login


def test_requires_session(client: TestClient) -> None:
    assert client.get("/api/brain/notes").status_code == 401
    assert client.get("/api/brain/graph").status_code == 401


def test_note_lifecycle(client: TestClient, owner_secret: str, state: AppState) -> None:
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    assert client.put("/api/brain/notes/notes/a.md", json={"body": "x"}).status_code == 403

    saved = client.put(
        "/api/brain/notes/notes/a.md",
        json={"body": "Link [[b]]", "frontmatter": {"tags": ["t"]}},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    commit = saved.json()["commit"]
    assert commit
    client.put("/api/brain/notes/notes/b.md", json={"body": "back"}, headers=headers)

    listed = client.get("/api/brain/notes").json()
    assert {n["path"] for n in listed} >= {"notes/a.md", "notes/b.md", "README.md"}
    assert [n["path"] for n in client.get("/api/brain/notes?folder=notes").json()] == [
        "notes/a.md",
        "notes/b.md",
    ]
    assert len(client.get("/api/brain/notes?folder=../x").json()) == len(listed)

    note_b = client.get("/api/brain/notes/notes/b.md").json()
    assert note_b["backlinks"] == ["notes/a.md"]

    stale = client.put(
        "/api/brain/notes/notes/b.md",
        json={"body": "new", "base_hash": "0" * 64},
        headers=headers,
    )
    assert stale.status_code == 409
    fresh = client.put(
        "/api/brain/notes/notes/b.md",
        json={"body": "new", "base_hash": note_b["content_hash"]},
        headers=headers,
    )
    assert fresh.status_code == 200

    assert client.get("/api/brain/search", params={"q": "link"}).json()[0]["path"] == "notes/a.md"
    graph = client.get("/api/brain/graph").json()
    assert {"source": "notes/a.md", "target": "notes/b.md"} in graph["edges"]
    history = client.get("/api/brain/history", params={"path": "notes/b.md"}).json()
    assert len(history) == 2

    assert (
        client.post("/api/brain/revert", json={"sha": commit}, headers=headers).status_code == 200
    )
    assert client.get("/api/brain/notes/notes/a.md").status_code == 404
    assert client.delete("/api/brain/notes/notes/b.md", headers=headers).status_code == 204
    assert client.get("/api/brain/notes/notes/b.md").status_code == 404

    bad = client.put("/api/brain/notes/..%2Fx.md", json={"body": "x"}, headers=headers)
    assert bad.status_code in {400, 404}
    assert (
        client.put("/api/brain/notes/x.txt", json={"body": "x"}, headers=headers).status_code == 400
    )

    with state.core.db.session() as session:
        actions = {e.action for e in session.query(AuditEvent).all()}
    assert {"brain.note.write", "brain.note.delete", "brain.revert"} <= actions


def test_chat_context_hook_uses_vault(state: AppState) -> None:
    hook = state.chat.context_hook
    assert hook is not None
    empty = hook("anything")
    assert isinstance(empty, ContextUsed)
    assert empty.text == ""
    assert empty.items == []
    state.brain.init()
    state.brain.write("memory/me.md", "Gọi chủ là anh.", {"pinned": True}, actor="t")
    used = hook("xin chào")
    assert isinstance(used, ContextUsed)
    assert used.text.startswith("\n\n## Ký ức (memory)")
    assert "Gọi chủ là anh." in used.text
    # The chat learns which notes were used, never their text.
    assert [(i["kind"], i["path"], i["learned"]) for i in used.items] == [
        ("memory", "memory/me.md", False)
    ]
    assert set(used.items[0]) == {"kind", "path", "title", "learned"}
