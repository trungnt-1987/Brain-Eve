# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/brain`` endpoints."""

from __future__ import annotations

from typing import Any

import pytest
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
    gone = client.delete("/api/brain/notes/notes/b.md", headers=headers)
    assert gone.status_code == 200
    # QA3-004: the answer names the commit and undoing it brings the note back.
    assert client.get("/api/brain/notes/notes/b.md").status_code == 404
    undone = client.post("/api/brain/revert", json={"sha": gone.json()["commit"]}, headers=headers)
    assert undone.status_code == 200, undone.text
    assert client.get("/api/brain/notes/notes/b.md").status_code == 200
    assert client.delete("/api/brain/notes/notes/b.md", headers=headers).status_code == 200
    assert client.get("/api/brain/notes/notes/b.md").status_code == 404

    bad = client.put("/api/brain/notes/..%2Fx.md", json={"body": "x"}, headers=headers)
    assert bad.status_code in {400, 404}
    assert (
        client.put("/api/brain/notes/x.txt", json={"body": "x"}, headers=headers).status_code == 400
    )

    with state.core.db.session() as session:
        actions = {e.action for e in session.query(AuditEvent).all()}
    assert {"brain.note.write", "brain.note.delete", "brain.revert"} <= actions


def test_editor_session_history_and_restore(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    """Round 9 N1 and N4: autosaves become one history entry; an old version can be read
    and restored as a new save."""
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    url = "/api/brain/notes/notes/s.md"
    first = client.put(url, json={"body": "bản 1", "frontmatter": {"tags": ["a"]}}, headers=headers)
    old_sha = first.json()["commit"]
    base = first.json()["note"]["content_hash"]
    writes = []
    for text in ("bản 2", "bản 3"):
        saved = client.put(
            url, json={"body": text, "base_hash": base, "session": True}, headers=headers
        ).json()
        base = saved["note"]["content_hash"]
        writes.append(saved["merged"])
    assert writes == [False, True]
    history = client.get("/api/brain/history", params={"path": "notes/s.md"}).json()
    assert [h["message"] for h in history] == [
        "eve: edit notes/s.md (trung)",
        "eve: save notes/s.md (trung)",
    ]

    old = client.get("/api/brain/history/version", params={"path": "notes/s.md", "sha": old_sha})
    assert old.status_code == 200
    assert old.json()["body"].strip() == "bản 1"
    assert old.json()["frontmatter"] == {"tags": ["a"]}
    for bad in ({"path": "notes/s.md", "sha": "--help"}, {"path": "../x.md", "sha": old_sha}):
        assert client.get("/api/brain/history/version", params=bad).status_code in {400, 422}
    missing = client.get(
        "/api/brain/history/version", params={"path": "notes/x.md", "sha": old_sha}
    )
    assert missing.status_code == 404

    restored = client.put(
        url,
        json={"body": old.json()["body"], "frontmatter": old.json()["frontmatter"],
              "base_hash": base, "session": True, "restored_from": old_sha},
        headers=headers,
    )  # fmt: skip
    assert restored.status_code == 200
    assert restored.json()["merged"] is False
    history = client.get("/api/brain/history", params={"path": "notes/s.md"}).json()
    assert history[0]["message"] == f"eve: restore notes/s.md from {old_sha[:7]} (trung)"
    with state.core.db.session() as session:
        rows = session.query(AuditEvent).filter(AuditEvent.action == "brain.note.write").all()
        mine = [r for r in rows if r.target == "notes/s.md"]
        # Every write is audited, the one folded into the session's commit too.
        assert len(mine) == 4
        assert [bool((r.details or {}).get("merged")) for r in mine].count(True) == 1

    # A restore names a version of this note that is in its history.
    fake_sha = "0" * 40
    bad_restore = client.put(
        url,
        json={"body": "x", "base_hash": restored.json()["note"]["content_hash"],
              "restored_from": fake_sha},
        headers=headers,
    )  # fmt: skip
    assert bad_restore.status_code == 404

    # "Ghi chú mới" never replaces a note that exists already.
    taken = client.put(url, json={"body": "", "create": True}, headers=headers)
    assert taken.status_code == 409
    fresh = client.put("/api/brain/notes/notes/moi.md", json={"body": "", "create": True},
                       headers=headers)  # fmt: skip
    assert fresh.status_code == 200


def test_undo_says_why_it_is_not_possible(client: TestClient, owner_secret: str) -> None:
    """QA2-09: it answered 500 with git's own words ("error: could not revert ... hint: ...")."""
    headers = {"X-CSRF-Token": login(client, owner_secret)}

    def write(text: str) -> str:
        done = client.put("/api/brain/notes/notes/undo.md", json={"body": text}, headers=headers)
        assert done.status_code == 200, done.text
        return str(done.json()["commit"])

    def undo(sha: str) -> Any:
        return client.post("/api/brain/revert", json={"sha": sha}, headers=headers)

    first, _, last = write("một"), write("hai"), write("ba")
    changed = undo(first)
    assert (changed.status_code, changed.json()["error"]["code"]) == (409, "conflict")
    unknown = undo("0000000")
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (404, "not_found")
    for answer in (changed, unknown):
        assert "details" not in answer.json()["error"]
        assert "git" not in answer.text
    # The vault is clean after both, so the newest change can still be undone; not twice.
    assert undo(last).status_code == 200
    assert client.get("/api/brain/notes/notes/undo.md").json()["body"].strip() == "hai"
    assert undo(last).status_code == 409


@pytest.mark.parametrize("outside", ["new", "changed", "many"])
def test_undo_twice_with_files_changed_outside_eve(
    client: TestClient, owner_secret: str, state: AppState, outside: str
) -> None:
    """RQA2-05: git words "nothing to undo" in another way then, after a list of the files."""
    headers = {"X-CSRF-Token": login(client, owner_secret)}

    def write(name: str, text: str) -> str:
        url = f"/api/brain/notes/notes/{name}.md"
        return str(client.put(url, json={"body": text}, headers=headers).json()["commit"])

    write("khac", "một")
    write("undo", "một")
    last = write("undo", "hai")
    notes = state.brain.root / "notes"
    if outside == "changed":
        (notes / "khac.md").write_text("sửa bằng Obsidian", encoding="utf-8")
    for number in range({"new": 1, "changed": 0, "many": 40}[outside]):
        (notes / f"ghi chú viết bằng ứng dụng khác {number}.md").write_text("x", encoding="utf-8")
    answers = [
        client.post("/api/brain/revert", json={"sha": last}, headers=headers) for _ in range(2)
    ]
    assert [a.status_code for a in answers] == [200, 409]
    assert client.get("/api/brain/notes/notes/undo.md").json()["body"].strip() == "một"
    if outside == "changed":
        assert (notes / "khac.md").read_text(encoding="utf-8") == "sửa bằng Obsidian"


def test_chat_context_hook_uses_vault(state: AppState) -> None:
    hook = state.chat.context_hook
    assert hook is not None
    empty = hook("anything", can_load=False)
    assert isinstance(empty, ContextUsed)
    assert empty.text == ""
    assert empty.items == []
    # With tools every switched-on skill is named (v0.0.3 A8), nothing is loaded.
    named = hook("anything")
    assert isinstance(named, ContextUsed)
    assert "eve_use_skill" in named.text
    assert named.items == []
    state.brain.init()
    state.brain.write("memory/me.md", "Gọi chủ là anh.", {"pinned": True}, actor="t")
    used = hook("xin chào", can_load=False)
    assert isinstance(used, ContextUsed)
    # v0.0.3 Đợt 5 (H14): the memory index comes first, then the pinned memory itself
    assert used.text.startswith("\n\n## Bộ nhớ dài hạn (chỉ mục)")
    assert "\n\n## Ký ức (memory)" in used.text
    assert "Gọi chủ là anh." in used.text
    # The chat learns which notes were used, never their text.
    memories = [i for i in used.items if i["path"] == "memory/me.md"]
    assert [(i["kind"], i["learned"]) for i in memories] == [("memory", False)]
    assert set(memories[0]) == {"kind", "path", "title", "learned"}


def nested(levels: int) -> str:
    return "[" * levels + "]" * levels


@pytest.mark.parametrize(
    "value",
    [
        *(nested(n) for n in (50, 51, 300, 500)),
        "{b: " * 400 + "1" + "}" * 400,
        "0x" + "F" * 5000,  # Python writes no number this long
        "!!binary /wAB",
        '"\\ud800"',
        ".nan",
        ".inf",
        "2026",
    ],
    ids=lambda value: value[:12] + str(len(value)),
)
def test_one_odd_note_breaks_no_screen(
    client: TestClient, owner_secret: str, state: AppState, value: str
) -> None:
    """RSEC-01: a frontmatter nested about 500 deep made every list of notes answer 500."""
    login(client, owner_secret)
    keys = ("a", "title", "tags", "skills", "links", "steps", "assets", "interval_minutes")
    text = "---\n" + "\n".join(f"{key}: {value}" for key in keys) + "\n---\nxin chào\n"
    files = ("notes/x.md", "agents/x.md", "loops/x.md", "workflows/x.md", "skills/x/SKILL.md")
    for name in files:
        full = state.brain.root / name
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")
    screens = ["notes", "graph", "search?q=xin", "mdindex", *(f"notes/{name}" for name in files)]
    screens = [f"/api/brain/{screen}" for screen in screens]
    screens += [f"/api/{name}" for name in ("agents", "agents/x", "skills", "loops", "workflows")]
    assert {url: client.get(url).status_code for url in screens} == dict.fromkeys(screens, 200)


def test_a_frontmatter_eve_could_not_read_back_is_refused(
    client: TestClient, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    for levels, status in ((50, 200), (51, 400), (400, 400)):
        saved = client.put(
            f"/api/brain/notes/notes/d{levels}.md",
            content='{"body": "x", "frontmatter": {"a": ' + nested(levels) + "}}",
            headers={"X-CSRF-Token": csrf, "Content-Type": "application/json"},
        )
        assert saved.status_code == status, saved.text
