# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Vault store: paths, git commits, conflicts, graph, search and prompt context."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from eve.brain.context import BrainContext
from eve.brain.git import GitRepo, is_sha
from eve.brain.graph import build_graph
from eve.brain.notes import Note, parse_note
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
    if os.name == "posix":  # Windows: the folder says who may open it
        assert oct(store.root.stat().st_mode & 0o777) == "0o700"


def test_write_read_commit_delete(store: BrainStore) -> None:
    result = store.write("notes/a.md", "Hello [[b]]", {"title": "A"}, actor="trung")
    assert result.commit
    assert is_sha(result.commit)
    assert store.read("notes/a.md").links == ["b"]
    same = store.write("notes/a.md", "Hello [[b]]", {"title": "A"}, actor="trung")
    assert same.commit is None
    assert [n.path for n in store.notes()] == [
        "00 - Dashboard/Dashboard.md",
        "README.md",
        "notes/a.md",
    ]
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


def test_links_find_a_note_by_its_title(store: BrainStore) -> None:
    """QA3-003: "Ghi chú mới" stores "Dự án Alpha" as notes/du-an-alpha.md with the name as the
    title; [[Dự án Alpha]] is that note, not a missing one. A file name still wins a title."""
    store.write("notes/du-an-alpha.md", "x", {"title": "Dự án Alpha"}, actor="t")
    store.write("notes/Thư mục/hop-nhom.md", "x", {"title": "😀 họp nhóm"}, actor="t")
    store.write(
        "notes/bien-ban.md", "[[Dự án Alpha]] [[😀 Họp nhóm]] ![[ảnh/pixel.png]]", actor="t"
    )
    store.write("notes/khac.md", "x", {"title": "bien-ban"}, actor="t")
    store.write("notes/tro.md", "[[bien-ban]]", actor="t")
    graph = build_graph(store.notes())
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("notes/bien-ban.md", "notes/du-an-alpha.md") in edges
    assert ("notes/bien-ban.md", "notes/Thư mục/hop-nhom.md") in edges
    assert ("notes/tro.md", "notes/bien-ban.md") in edges
    assert not [n for n in graph.nodes if n.missing]


def test_search_finds_a_word_typed_half_way(store: BrainStore) -> None:
    """QA3-014: "Nguy" finds "Đường Nguyễn Huệ"; the whole word still ranks first."""
    store.write("notes/dia-chi.md", "Văn phòng ở Đường Nguyễn Huệ", actor="t")
    store.write("notes/nguy.md", "Mức nguy hiểm: nguy cơ cháy", actor="t")
    store.write("notes/khac.md", "Không liên quan", actor="t")
    hits = search(store.notes(), "Nguy")
    assert [h.path for h in hits] == ["notes/nguy.md", "notes/dia-chi.md"]
    assert "Nguyễn" in hits[1].snippet
    assert search(store.notes(), "ng") == []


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


# ---------------------------------------------------------- editing sessions (round 9, N1)
def _edits(store: BrainStore, path: str) -> list[str]:
    return [c.message for c in store.history(path, limit=50)]


def test_autosaves_of_one_session_become_one_commit(store: BrainStore) -> None:
    first = store.write("notes/a.md", "v0", actor="trung")
    base = first.note.content_hash
    one = store.write("notes/a.md", "v1", actor="trung", base_hash=base, session=True)
    assert one.commit
    assert not one.merged
    two = store.write(
        "notes/a.md", "v2", actor="trung", base_hash=one.note.content_hash, session=True
    )
    assert two.merged
    assert two.commit
    assert two.commit != one.commit
    assert store.read("notes/a.md").body.strip() == "v2"
    assert _edits(store, "notes/a.md") == [
        "eve: edit notes/a.md (trung)",
        "eve: save notes/a.md (trung)",
    ]
    assert store.repo.run("status", "--porcelain").strip() == ""


def test_session_ends_after_the_window_or_another_change(
    store: BrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    note = store.write("notes/a.md", "v0", actor="trung").note
    note = store.write(
        "notes/a.md", "v1", actor="trung", base_hash=note.content_hash, session=True
    ).note
    # Later than 10 minutes after the session started: a new entry.
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 601)
    late = store.write("notes/a.md", "v2", actor="trung", base_hash=note.content_hash, session=True)
    assert not late.merged
    monkeypatch.undo()
    # Eve (or anything else) wrote in between: the session does not reach over it.
    store.write("memory/b.md", "x", actor="eve")
    after = store.write(
        "notes/a.md", "v3", actor="trung", base_hash=late.note.content_hash, session=True
    )
    assert not after.merged
    # Another person (or a pushed commit) starts a new entry too.
    other = store.write(
        "notes/a.md", "v4", actor="khach", base_hash=after.note.content_hash, session=True
    )
    assert not other.merged
    store.repo.run("update-ref", "refs/remotes/origin/main", "HEAD")
    pushed = store.write(
        "notes/a.md", "v5", actor="khach", base_hash=other.note.content_hash, session=True
    )
    assert not pushed.merged
    assert len(_edits(store, "notes/a.md")) == 6


def test_session_that_cancels_out_leaves_no_entry(store: BrainStore) -> None:
    note = store.write("notes/a.md", "v0", actor="trung").note
    one = store.write("notes/a.md", "v1", actor="trung", base_hash=note.content_hash, session=True)
    back = store.write(
        "notes/a.md", "v0", actor="trung", base_hash=one.note.content_hash, session=True
    )
    assert back.merged
    assert back.commit is None
    assert _edits(store, "notes/a.md") == ["eve: save notes/a.md (trung)"]
    assert store.repo.run("status", "--porcelain").strip() == ""


def test_only_the_login_session_that_started_it_adds_to_an_edit(store: BrainStore) -> None:
    note = store.write("notes/a.md", "v0", actor="trung").note
    one = store.write(
        "notes/a.md", "v1", actor="trung", base_hash=note.content_hash, session=True,
        session_key="s1",
    )  # fmt: skip
    # Same user name, another login session (another device, or a stolen cookie).
    other = store.write(
        "notes/a.md", "v2", actor="trung", base_hash=one.note.content_hash, session=True,
        session_key="s2",
    )  # fmt: skip
    assert not other.merged
    again = store.write(
        "notes/a.md", "v3", actor="trung", base_hash=other.note.content_hash, session=True,
        session_key="s2",
    )  # fmt: skip
    assert again.merged
    assert len(_edits(store, "notes/a.md")) == 3


def test_vietnamese_file_names_fold_too(store: BrainStore) -> None:
    note = store.write("notes/mạng.md", "v0", actor="trung").note
    one = store.write(
        "notes/mạng.md", "v1", actor="trung", base_hash=note.content_hash, session=True
    )
    two = store.write(
        "notes/mạng.md", "v2", actor="trung", base_hash=one.note.content_hash, session=True
    )
    assert two.merged


def test_replaced_session_commits_and_odd_bytes(store: BrainStore) -> None:
    note = store.write("notes/s.md", "v1", actor="o").note
    one = store.write(
        "notes/s.md", "mat-khau=abc", actor="o", base_hash=note.content_hash, session=True
    )
    two = store.write(
        "notes/s.md", "v1 fixed", actor="o", base_hash=one.note.content_hash, session=True
    )
    assert two.merged
    # The text typed and removed inside the session is not served by its old commit id.
    with pytest.raises(NotFoundError):
        store.read_at("notes/s.md", str(one.commit))
    # A committed file that is not UTF-8 opens with replacement characters, like read().
    (store.root / "notes/latin.md").write_bytes(b"caf\xe9\n")
    sha = store.repo.commit_paths(["notes/latin.md"], "external")
    assert "caf\ufffd" in store.read_at("notes/latin.md", str(sha)).body


def test_create_only_refuses_an_existing_note(store: BrainStore) -> None:
    store.write("notes/a.md", "v0", actor="trung")
    with pytest.raises(ConflictError):
        store.write("notes/a.md", "", {"title": "A"}, actor="trung", create_only=True)
    assert store.write("notes/b.md", "", actor="trung", create_only=True).commit


def test_unchanged_notes_are_read_once_and_outside_edits_are_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV3-03: every search and every opened note used to read the whole vault again."""
    store = BrainStore(tmp_path / "vault")
    old = time.time_ns() - 60_000_000_000
    monkeypatch.setattr("eve.brain.store._SETTLED_NS", -60_000_000_000)  # no wait in a test

    def outside(rel: str, text: str, stamp: int = old) -> None:
        full = store.root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")
        os.utime(full, ns=(stamp, stamp))

    outside("notes/a.md", "---\ntags: [x]\n---\nmột")
    outside("memory/b.md", "hai")
    parsed: list[str] = []

    def spy(path: str, text: str) -> Note:
        parsed.append(path)
        return parse_note(path, text)

    monkeypatch.setattr("eve.brain.store.parse_note", spy)
    first = store.notes()
    assert sorted(parsed) == ["memory/b.md", "notes/a.md"]
    parsed.clear()
    first[1].frontmatter["tags"].append("của người gọi")  # a caller's change stays its own
    first[1].tags.clear()
    again = store.notes()
    assert parsed == []
    assert (again[1].frontmatter, again[1].tags) == ({"tags": ["x"]}, ["x"])

    outside("notes/a.md", "---\ntags: [y]\n---\nbốn", old + 1)  # same length, another time
    assert [n.tags for n in store.notes("notes")] == [["y"]]
    assert parsed == ["notes/a.md"]
    parsed.clear()
    assert [n.path for n in store.notes()] == ["memory/b.md", "notes/a.md"]
    assert parsed == []  # a look at one folder does not forget the others
    (store.root / "memory/b.md").unlink()
    assert [n.path for n in store.notes()] == ["notes/a.md"]
    assert list(store._parsed) == ["notes/a.md"]
    monkeypatch.setattr("eve.brain.store._PARSED_CHARS", 3)
    store.notes()
    assert store._parsed == {}  # over the limit: read each time, never kept


def test_a_note_saved_a_moment_ago_is_read_again(tmp_path: Path) -> None:
    """Two saves can share one time stamp, so a fresh file is not trusted."""
    store = BrainStore(tmp_path / "vault")
    (store.root / "notes").mkdir(parents=True)
    (store.root / "notes/a.md").write_text("một", encoding="utf-8")
    store.notes()
    assert store._parsed == {}
