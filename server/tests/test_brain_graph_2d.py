# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The graph extras of v0.0.3 2D: when each note came in (timelapse) and the on/off switch."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

from eve.auth import display
from eve.brain.store import BrainStore
from eve.state import AppState
from tests.conftest import login


def test_created_times_follow_the_commit_that_added_the_note(tmp_path: Path) -> None:
    store = BrainStore(tmp_path / "vault")
    store.init()
    store.write("notes/a.md", "A", {}, actor="t")
    store.write("notes/b.md", "B", {}, actor="t")
    store.write("notes/a.md", "A sửa", {}, actor="t")
    times = store.created_times()
    assert set(times) >= {"notes/a.md", "notes/b.md", "README.md"}
    assert times["notes/a.md"] <= times["notes/b.md"]
    # Cached until the next commit, then read again.
    first = store._created
    assert store.created_times() == times
    assert store._created is first
    store.write("notes/c.md", "C", {}, actor="t")
    assert "notes/c.md" in store.created_times()
    # A note git does not know (written outside Eve) falls back to its file time.
    loose = store.root / "notes" / "ngoai.md"
    loose.write_text("x", encoding="utf-8")
    os.utime(loose, (1_700_000_000, 1_700_000_000))
    assert store.created_times()["notes/ngoai.md"] == 1_700_000_000


def test_timeline_route(client: TestClient, owner_secret: str, state: AppState) -> None:
    state.brain.init()
    assert client.get("/api/brain/graph/timeline").status_code == 401
    login(client, owner_secret)
    state.brain.write("notes/x.md", "x", {}, actor="t")
    res = client.get("/api/brain/graph/timeline")
    assert res.status_code == 200, res.text
    assert isinstance(res.json()["notes/x.md"], int)


def test_graph_switch_is_a_display_choice() -> None:
    off = display.merge(display.DisplayPrefs(), display.DisplayPrefs(graph=False))
    assert display.load(display.dump(off)).graph is False
    back = display.merge(off, display.DisplayPrefs.model_validate({"graph": None}))
    assert back.graph is None
    assert display.load('{"graph": [1]}').graph is None


def test_frontmatter_aliases_are_refused_not_expanded() -> None:
    from eve.brain.notes import split_frontmatter

    bomb = "---\na: &a [x, x, x, x, x, x, x, x, x]\n" + "".join(
        f"{c}: &{c} [*{p}, *{p}, *{p}, *{p}, *{p}, *{p}, *{p}, *{p}, *{p}]\n"
        for p, c in zip("abcdefgh", "bcdefghi", strict=True)
    )
    meta, _ = split_frontmatter(bomb + "---\nBody\n")
    assert meta == {}
    assert split_frontmatter("---\ntitle: A\ntags: [x]\n---\nB")[0] == {"title": "A", "tags": ["x"]}


def test_git_paths_are_names_not_patterns(tmp_path: Path) -> None:
    store = BrainStore(tmp_path / "vault")
    store.init()
    store.write("notes/Ma.md", "một", {}, actor="t")
    store.write("notes/M[ab].md", "hai", {}, actor="t")
    (store.root / "notes" / "Ma.md").write_text("đổi ngoài Eve", encoding="utf-8")
    store.delete("notes/M[ab].md", actor="t")
    changed = store.repo.run("show", "--name-only", "--format=", "HEAD").split()
    assert changed == ["notes/M[ab].md"]
