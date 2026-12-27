# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Memory index, kinds and layout as in ma_nguon-mau (v0.0.3 Đợt 5, 5F: H4, H14, H15, N2-N4)."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest

from eve.brain.context import BrainContext
from eve.brain.notes import parse_note
from eve.brain.store import BrainStore
from eve.core.errors import ConflictError
from eve.learning import memory_index
from eve.learning.extract import parse_candidates
from eve.learning.runtime import ContextRuntime
from eve.state import AppState
from tests.test_learning import _answer, _chat, _learner, _memory, _user_ids

INDEX = memory_index.INDEX_PATH


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


@pytest.fixture
def brain(state: AppState) -> BrainStore:
    state.brain.init()
    return state.brain


def test_line_and_rebuild_keep_owner_text() -> None:
    a = parse_note("memory/learned/a.md", "---\ntitle: Cà phê [sáng]\nhook: Uống đen\n---\nx\n")
    b = parse_note("memory/ban-than.md", "---\ntitle: Bản thân\n---\nTên là Trung.\n")
    gone = parse_note("memory/learned/c.md", "---\ntitle: Cũ\nsuperseded_by: x\n---\ny\n")
    current = "# Chỉ mục\n\nGhi chú của chủ.\n- [Xoá](learned/zz.md) - mất tệp\n"
    text = memory_index.rebuild(current, [a, b, gone])
    assert text is not None
    assert "Ghi chú của chủ." in text
    assert "learned/zz.md" not in text  # file gone
    assert "- [Cà phê (sáng)](learned/a.md) - Uống đen" in text
    assert "- [Bản thân](ban-than.md) - Tên là Trung." in text
    assert "learned/c.md" not in text  # replaced
    assert memory_index.rebuild(text, [a, b, gone]) is None  # nothing to change
    # listed in a secondary index: not repeated in MEMORY.md
    other = memory_index.rebuild(None, [a, b], secondary=["- [Bản thân](ban-than.md)"])
    assert other is not None
    assert "ban-than.md" not in other


def test_secondary_index_and_superseded_are_not_memories() -> None:
    sec = parse_note("memory/muc-luc-khach.md", "- [A](learned/a.md)\n")
    typed = parse_note("memory/danh-sach.md", "---\ntype: index\n---\n- x\n")
    deep = parse_note("memory/learned/muc-luc-x.md", "nội dung\n")
    assert memory_index.is_index(sec)
    assert memory_index.is_index(typed)
    assert not memory_index.is_index(deep)
    assert memory_index.is_active(deep)


def test_fit_steps_down_and_names_hidden_files() -> None:
    lines = [f"- [Ghi nhớ {i}](learned/m-{i}.md) - " + "mô tả dài " * 20 for i in range(60)]
    text = "# Chỉ mục\n" + "\n".join(lines)
    short = memory_index.fit(text, 6000)
    assert len(short) <= 6000
    assert "rút gọn" in short
    assert "learned/m-59.md" in short
    tiny = memory_index.fit(text, 1200)
    assert len(tiny) <= 1200
    assert "không được liệt kê" in tiny
    assert "Tên tệp: learned/m-" in tiny
    assert memory_index.fit("ngắn", 100) == "ngắn"


def test_migrated_maps_old_kinds_and_leaves_owner_files() -> None:
    old = parse_note(
        "memory/learned/2026-11-18-nas.md",
        "---\ntitle: NAS\nsource: eve-learning\ncategory: fact\nconfidence: 0.8\n"
        "created: '2026-11-18T01:00:00'\ntags: [eve-learned, fact]\n---\nDùng Synology.\n",
    )
    text = memory_index.migrated(old, date(2026, 12, 7))
    assert text is not None
    note = parse_note(old.path, text)
    fm = note.frontmatter
    assert fm["type"] == "business"
    assert fm["origin"] == "eve-learned"
    assert fm["status"] == "active"
    assert fm["provenance"] == "user"
    assert "source" not in fm
    assert "category" not in fm
    assert fm["created"] == "2026-11-18T01:00:00"
    assert fm["confidence"] == 0.8
    assert note.body == old.body
    assert memory_index.migrated(note, date(2026, 12, 7)) is None  # once
    own = parse_note("memory/ban-than.md", "---\ncategory: fact\n---\nx\n")
    assert memory_index.migrated(own, date(2026, 12, 7)) is None


def test_candidates_take_new_kinds_and_safe_supersedes() -> None:
    answer = _answer(
        _memory("Cà phê", "Anh uống cà phê đen.", [1], hook="Cà phê đen", why="Ít đường"),
        _memory("Hồ sơ", "Anh làm IT.", [1], category="profile"),
        _memory("Thay", "Anh đổi sang trà.", [1], supersedes="learned/2026-12-01-ca-phe.md"),
        _memory("Lách", "Anh đổi.", [1], supersedes="../ban-than.md"),
        _memory("Chủ", "Anh đổi ý.", [1], supersedes="ban-than.md"),
    )
    accepted, _ = parse_candidates(answer, {1}, min_confidence=0.5, max_items=10)
    by = {c.title: c for c in accepted}
    assert by["Cà phê"].category == "preference"
    assert by["Cà phê"].why == "Ít đường"
    assert by["Hồ sơ"].category == "user"  # old kind mapped (N4)
    assert by["Thay"].supersedes == "memory/learned/2026-12-01-ca-phe.md"
    assert by["Lách"].supersedes == ""
    assert by["Chủ"].supersedes == ""  # the owner's own file is never replaced (N3)


def test_learning_writes_index_supersedes_and_undoes(
    state: AppState, owner_id: int, brain: BrainStore
) -> None:
    cid = _chat(state, owner_id, "Anh uống cà phê đen mỗi sáng.", "Nhớ giúp anh nhé.")
    first = _user_ids(state, owner_id, cid)[0]
    learner = _learner(
        state, _answer(_memory("Cà phê sáng", "Anh uống cà phê đen mỗi sáng.", [first]))
    )
    old_path = asyncio.run(learner.extract(cid)).written[0]
    index = (brain.root / INDEX).read_text(encoding="utf-8")
    assert f"]({memory_index.link_of(old_path)})" in index
    assert brain.history(INDEX)[0].sha == brain.history(old_path)[0].sha  # one commit

    cid2 = _chat(state, owner_id, "Anh bỏ cà phê, giờ uống trà xanh mỗi sáng.", "Nhớ nhé.")
    ids2 = _user_ids(state, owner_id, cid2)
    learner2 = _learner(
        state,
        _answer(
            _memory(
                "Trà xanh buổi sáng",
                "Anh bỏ cà phê, giờ uống trà xanh mỗi sáng.",
                [ids2[0]],
                supersedes=memory_index.link_of(old_path),
            )
        ),
    )
    new_path = asyncio.run(learner2.extract(cid2)).written[0]
    old = brain.read(old_path)
    assert old.frontmatter["superseded_by"] == new_path
    assert "## Lịch sử" in old.body
    index = (brain.root / INDEX).read_text(encoding="utf-8")
    assert memory_index.link_of(old_path) not in index
    assert memory_index.link_of(new_path) in index
    rows = {m.path: m.status for m in learner2.memories()}
    assert rows[old_path] == "superseded"
    # not copied into chats any more
    runtime = ContextRuntime(BrainContext(brain))
    assert old_path not in runtime.build("cà phê trà sáng", can_load=False).paths

    # a later memory does not block undoing the replacement (the index is redrawn)
    brain.write("memory/ghi-tay.md", "Anh thích nhạc trịnh.", {"title": "Nhạc"}, actor="t")
    learner2.sync_index()
    row = next(m for m in learner2.memories() if m.path == new_path)
    learner2.undo(row.id, actor="t")
    assert not brain.exists(new_path)
    back = brain.read(old_path)
    assert "superseded_by" not in back.frontmatter
    index = (brain.root / INDEX).read_text(encoding="utf-8")
    assert memory_index.link_of(old_path) in index
    assert "ghi-tay.md" in index
    assert memory_index.link_of(new_path) not in index
    assert {m.path: m.status for m in learner2.memories()}[old_path] == "active"


def test_undo_refused_after_owner_edit(state: AppState, owner_id: int, brain: BrainStore) -> None:
    cid = _chat(state, owner_id, "Anh dùng MikroTik ở chi nhánh.", "Nhớ nhé.")
    first = _user_ids(state, owner_id, cid)[0]
    learner = _learner(
        state, _answer(_memory("MikroTik", "Anh dùng MikroTik ở chi nhánh.", [first]))
    )
    path = asyncio.run(learner.extract(cid)).written[0]
    commit = brain.history(path)[0].sha
    note = brain.read(path)
    brain.write(path, "Đã sửa tay.", note.frontmatter, actor="t")
    with pytest.raises(ConflictError):
        learner.undo_commit(commit, actor="t")


def test_migration_runs_once_and_undoes(state: AppState, brain: BrainStore) -> None:
    brain.write(
        "memory/learned/2026-11-20-nas.md",
        "Dùng Synology.",
        {"title": "NAS", "source": "eve-learning", "category": "project"},
        actor="t",
    )
    brain.write("memory/ban-than.md", "Tên Trung.", {"category": "profile"}, actor="t")
    learner = _learner(state, _answer())
    assert learner.migrate() == 1
    assert brain.read("memory/learned/2026-11-20-nas.md").frontmatter["type"] == "business"
    assert brain.read("memory/ban-than.md").frontmatter == {"category": "profile"}
    index = (brain.root / INDEX).read_text(encoding="utf-8")
    assert "learned/2026-11-20-nas.md" in index
    assert "ban-than.md" in index
    info = learner.migration()
    assert info is not None
    assert info["files"] == 1
    assert not info["undone"]
    assert learner.migrate() == 0  # once per Brain
    learner.undo_migration(actor="t")
    assert brain.read("memory/learned/2026-11-20-nas.md").frontmatter["category"] == "project"
    assert learner.migration()["undone"]  # type: ignore[index]
    assert learner.migrate() == 0  # not moved again after an undo
    learner.evidence.prune(older_than_days=-1)  # a year later: the mark is still there (DEV3-08)
    assert learner.migrate() == 0
    assert brain.read("memory/learned/2026-11-20-nas.md").frontmatter["category"] == "project"
    with pytest.raises(ConflictError):
        learner.undo_migration(actor="t")


def test_context_index_only_with_tools(state: AppState, brain: BrainStore) -> None:
    brain.write("memory/pin.md", "Luôn trả lời tiếng Việt.", {"pinned": True}, actor="t")
    brain.write("memory/nas.md", "NAS là Synology DS920+.", {"title": "NAS"}, actor="t")
    runtime = ContextRuntime(BrainContext(brain), index_max=5000)
    tools = runtime.hook_detailed("NAS của anh là gì", can_load=True)
    assert "Bộ nhớ dài hạn (chỉ mục)" in tools.text
    assert "brain_read" in tools.text
    assert "- [NAS](nas.md) - NAS là Synology DS920+." in tools.text  # drawn on the fly
    assert "Luôn trả lời tiếng Việt." in tools.text  # pinned still loads whole
    paths = [i["path"] for i in tools.items]
    assert paths[0] == INDEX
    assert "memory/nas.md" not in paths
    plain = runtime.hook_detailed("NAS của anh là gì", can_load=False)
    assert "memory/nas.md" in [i["path"] for i in plain.items]  # N2: copied in without tools
    assert "chép đủ ở phần dưới" in plain.text
    project_only = runtime.hook_detailed("NAS", include_memory=False)
    assert "Bộ nhớ dài hạn" not in project_only.text
