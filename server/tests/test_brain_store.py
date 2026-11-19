# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Vault store: paths, git commits, conflicts, graph, search and prompt context."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from eve.brain.context import BrainContext
from eve.brain.git import GitRepo, is_sha
from eve.brain.graph import build_graph
from eve.brain.search import search, snippet
from eve.brain.store import BrainStore, InvalidPathError, normalize_path
from eve.core.errors import ConfigurationError, ConflictError, EveError, NotFoundError


@pytest.fixture
def store(tmp_path: Path) -> BrainStore:
    brain = BrainStore(tmp_path / "vault")
    assert brain.init() is True
    return brain


@pytest.mark.parametrize(
    "bad",
    ["", "/etc/x.md", "../x.md", "a/../../x.md", ".git/config.md", "a/.obsidian/x.md", "x.txt",
     "a\x00b.md", "a/b:c.md"],
)  # fmt: skip
def test_normalize_rejects_bad_paths(bad: str) -> None:
    with pytest.raises(InvalidPathError):
        normalize_path(bad)


def test_normalize_accepts_backslashes() -> None:
    assert normalize_path("notes\\Ý tưởng.md") == "notes/Ý tưởng.md"


def test_init_is_idempotent_and_creates_layout(store: BrainStore) -> None:
    assert store.is_git()
    assert (store.root / "memory" / ".gitkeep").exists()
    assert store.init() is False
    assert [c.message for c in store.history()] == ["eve: initialise vault"]
    assert oct(store.root.stat().st_mode & 0o777) == "0o700"


def test_write_read_commit_delete(store: BrainStore) -> None:
    result = store.write("notes/a.md", "Hello [[b]]", {"title": "A"}, actor="trung")
    assert result.commit
    assert is_sha(result.commit)
    assert store.read("notes/a.md").links == ["b"]
    same = store.write("notes/a.md", "Hello [[b]]", {"title": "A"}, actor="trung")
    assert same.commit is None
    assert [n.path for n in store.notes()] == ["README.md", "notes/a.md"]
    assert store.exists("notes/a.md")
    store.delete("notes/a.md", actor="trung")
    assert not store.exists("notes/a.md")
    messages = [c.message for c in store.history()]
    assert messages[0] == "eve: delete notes/a.md (trung)"
    assert len(store.history("notes/a.md")) == 2
    with pytest.raises(NotFoundError):
        store.read("notes/a.md")
    with pytest.raises(NotFoundError):
        store.delete("notes/a.md", actor="trung")


def test_conflict_detection(store: BrainStore) -> None:
    first = store.write("notes/c.md", "v1", actor="t").note
    (store.root / "notes" / "c.md").write_text("edited in obsidian\n", encoding="utf-8")
    with pytest.raises(ConflictError):
        store.write("notes/c.md", "v2", actor="t", base_hash=first.content_hash)
    current = store.read("notes/c.md").content_hash
    assert store.write("notes/c.md", "v2", actor="t", base_hash=current).commit
    with pytest.raises(ConflictError):
        store.write("notes/new.md", "x", actor="t", base_hash="0" * 64)


def test_size_limit(store: BrainStore) -> None:
    with pytest.raises(EveError):
        store.write("notes/big.md", "x" * 1_000_001, actor="t")


def test_revert_undoes_a_commit(store: BrainStore) -> None:
    sha = store.write("memory/m.md", "wrong memory", actor="eve").commit
    assert sha
    store.revert(sha)
    assert not store.exists("memory/m.md")
    with pytest.raises(EveError):
        store.revert("not-a-sha")
    head = store.history(limit=1)[0].sha
    with pytest.raises(EveError):
        store.revert("abcdef1")  # unknown commit
    assert store.history(limit=1)[0].sha == head


def test_symlink_refused(store: BrainStore, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "s.md").write_text("secret", encoding="utf-8")
    os.symlink(outside, store.root / "link")
    with pytest.raises(InvalidPathError):
        store.read("link/s.md")
    os.symlink(outside / "s.md", store.root / "notes" / "s.md")
    assert "notes/s.md" not in list(store.iter_paths())


def test_missing_git_is_configuration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("eve.brain.git.find_git", lambda: None)
    with pytest.raises(ConfigurationError):
        GitRepo(tmp_path)


def test_empty_vault_dir(tmp_path: Path) -> None:
    brain = BrainStore(tmp_path / "none")
    assert brain.notes() == []
    assert not brain.is_git()
    assert BrainContext(brain).sections("anything") == []


def test_graph_resolution(store: BrainStore) -> None:
    store.write("notes/Alpha.md", "[[Beta]] [[notes/gamma]] [[Missing note]] [[Alpha]]", actor="t")
    store.write("skills/beta.md", "[[alpha]]", actor="t")
    store.write("notes/gamma.md", "plain", actor="t")
    graph = build_graph(store.notes())
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("notes/Alpha.md", "skills/beta.md") in edges
    assert ("notes/Alpha.md", "notes/gamma.md") in edges
    assert ("notes/Alpha.md", "missing:missing note") in edges
    assert ("skills/beta.md", "notes/Alpha.md") in edges
    assert ("notes/Alpha.md", "notes/Alpha.md") not in edges
    missing = [n for n in graph.nodes if n.missing]
    assert [n.title for n in missing] == ["Missing note"]
    assert graph.backlinks("notes/Alpha.md") == ["skills/beta.md"]


def test_search_ranks_and_folds(store: BrainStore) -> None:
    store.write("notes/backup.md", "Quy trình sao lưu Synology hằng ngày", {"title": "Sao lưu"},
                actor="t")  # fmt: skip
    store.write("notes/other.md", "Nói về sao Hỏa và luu niệm", actor="t")
    store.write("notes/none.md", "Không liên quan", actor="t")
    hits = search(store.notes(), "sao luu")
    assert [h.path for h in hits][:2] == ["notes/backup.md", "notes/other.md"]
    assert "Synology" in hits[0].snippet
    assert search(store.notes(), "the and") == []
    assert snippet("a " * 200 + "target word", ["target"], width=20).startswith("…")


def test_context_sections(store: BrainStore) -> None:
    store.write("memory/me.md", "Anh Trung làm IT, gọi là anh.", {"pinned": True}, actor="t")
    store.write("memory/vm.md", "VM test chạy Ubuntu 26.04", actor="t")
    store.write("memory/off.md", "ubuntu disabled", {"enabled": False}, actor="t")
    store.write(
        "skills/backup.md",
        "Các bước kiểm tra Hyper Backup",
        {"triggers": ["sao lưu", "backup"], "description": "Sao lưu Synology"},
        actor="t",
    )
    store.write("skills/fortigate.md", "Policy", {"triggers": "fortigate"}, actor="t")
    store.write("skills/empty.md", "", {"triggers": ["ubuntu"]}, actor="t")
    context = BrainContext(store)
    sections = context.sections("Hãy sao lưu máy Ubuntu")
    assert [(s.kind, s.path) for s in sections] == [
        ("memory", "memory/me.md"),
        ("memory", "memory/vm.md"),
        ("skill", "skills/backup.md"),
    ]
    rendered = BrainContext.render(sections)
    assert "## Ký ức (memory)" in rendered
    assert "## Kỹ năng (skills)" in rendered
    trimmed = context.sections("sao lưu ubuntu", max_chars=20)
    assert len(trimmed) == 1
    assert trimmed[0].text.endswith("…")
    assert context.skills("") == []
    assert [s.path for s in context.sections("fortigate")] == [
        "memory/me.md",
        "skills/fortigate.md",
    ]
    assert BrainContext.render([]) == ""
