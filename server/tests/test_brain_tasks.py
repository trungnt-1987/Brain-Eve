# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Task and Dataview in notes (v0.0.3 C7): index, tick, "+ Việc", bullet journal folders."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eve.brain import tasks
from eve.brain.store import BrainStore
from eve.core.errors import ConflictError
from eve.state import AppState
from tests.conftest import login

NOTE = """---
tags: [du-an, "#khach"]
status: dang-lam
---
# Việc tuần

- [ ] Gọi khách A 📅 2026-12-10 ⏫ #ban-hang
- [x] Chốt báo giá ✅ 2026-12-01
* [ ] Việc thường

```
- [ ] không phải việc
```
"""


@pytest.fixture
def store(tmp_path: Path) -> BrainStore:
    s = BrainStore(tmp_path / "vault")
    s.init()
    return s


def test_scan_reads_marks_and_skips_code() -> None:
    fm, tags, found = tasks.scan(NOTE)
    assert fm["status"] == "dang-lam"
    assert {"#du-an", "#khach", "#ban-hang"} <= set(tags)
    assert [t["text"] for t in found] == ["Gọi khách A #ban-hang", "Chốt báo giá", "Việc thường"]
    first = found[0]
    assert (first["line"], first["due"], first["priority"], first["checked"]) == (
        3,
        "2026-12-10",
        1,
        False,
    )
    assert found[1]["done"] == "2026-12-01"
    assert found[1]["checked"] is True
    assert found[2]["priority"] == 3


def test_index_is_incremental_and_narrowed(store: BrainStore) -> None:
    (store.root / "notes" / "a.md").write_text(NOTE, encoding="utf-8")
    (store.root / ".hidden").mkdir()
    (store.root / ".hidden" / "b.md").write_text("- [ ] bí mật", encoding="utf-8")
    index = tasks.MdIndex(store.root)
    files, etag, capped = index.collect([])
    paths = {f["path"] for f in files}
    assert "notes/a.md" in paths
    assert not any(p.startswith(".hidden") for p in paths)
    assert not capped
    again, etag2, _ = index.collect([])
    assert etag2 == etag
    assert again == files
    narrowed, _, _ = index.collect(["notes"])
    assert [f["path"] for f in narrowed] == ["notes/a.md"]
    assert index.collect(["../"])[0] == []


def test_tick_adds_done_date_and_untick_removes_it(store: BrainStore) -> None:
    store.write("notes/a.md", NOTE.split("---\n", 2)[2], {"status": "x"}, actor="t")
    out = tasks.check_task(
        store,
        "notes/a.md",
        3,
        True,
        expect="- [ ] Gọi khách A 📅 2026-12-10 ⏫ #ban-hang",
        today=date(2026, 12, 5),
        actor="t",
    )
    assert out["raw"] == "- [x] Gọi khách A 📅 2026-12-10 ⏫ #ban-hang ✅ 2026-12-05"
    assert out["commit"]
    out = tasks.check_task(
        store, "notes/a.md", 3, False, expect=out["raw"], today=date(2026, 12, 6), actor="t"
    )
    assert out["raw"] == "- [ ] Gọi khách A 📅 2026-12-10 ⏫ #ban-hang"
    # A plain checklist line only changes its box.
    out = tasks.check_task(
        store, "notes/a.md", 5, True, expect="* [ ] Việc thường", today=date(2026, 12, 5), actor="t"
    )
    assert out["raw"] == "* [x] Việc thường"


def test_moved_line_is_found_by_text_and_doubt_is_refused(store: BrainStore) -> None:
    store.write("notes/b.md", "\n\n- [ ] Một\n- [ ] Hai\n- [ ] Hai\n", {}, actor="t")
    out = tasks.check_task(
        store, "notes/b.md", 1, True, expect="- [ ] Một", today=date(2026, 12, 5), actor="t"
    )
    assert out["line"] == 3
    with pytest.raises(ConflictError):
        tasks.check_task(
            store, "notes/b.md", 1, True, expect="- [ ] Hai", today=date(2026, 12, 5), actor="t"
        )
    assert "- [ ] Hai\n- [ ] Hai" in store.read("notes/b.md").body


def test_add_task_makes_the_inbox_on_first_use(store: BrainStore) -> None:
    assert not (store.root / "00 - Dashboard" / "Task Inbox.md").exists()
    out = tasks.add_task(store, "  Gọi   lại khách  ", due="2026-12-09", actor="t")
    assert out["path"] == "00 - Dashboard/Task Inbox.md"
    tasks.add_task(store, "Việc hai", actor="t")
    body = store.read(out["path"]).body
    assert "# Task Inbox" in body
    assert body.rstrip().endswith("- [ ] Gọi lại khách 📅 2026-12-09\n- [ ] Việc hai")


def test_journal_folders_respect_existing_names(tmp_path: Path) -> None:
    root = tmp_path / "v"
    (root / "Daily").mkdir(parents=True)
    (root / "Dashboard").mkdir()
    (root / "Dashboard" / "Dashboard.md").write_text("của tôi", encoding="utf-8")
    s = BrainStore(root)
    s.init()
    names = {p.name for p in root.iterdir() if p.is_dir()}
    assert {"02 - Weekly Log", "03 - Monthly Log", "04 - Future Log"} <= names
    assert "01 - Daily Log" not in names
    assert "00 - Dashboard" not in names
    assert (root / "Dashboard" / "Dashboard.md").read_text(encoding="utf-8") == "của tôi"
    assert tasks.dashboard_folder(root) == "Dashboard"
    assert s.init() is False  # nothing more to make


def test_new_vault_gets_dashboard_seed(store: BrainStore) -> None:
    text = (store.root / "00 - Dashboard" / "Dashboard.md").read_text(encoding="utf-8")
    assert "```tasks\nnot done\ndue before today" in text


def test_routes(client: TestClient, owner_secret: str, state: AppState) -> None:
    state.brain.init()
    h = {"X-CSRF-Token": login(client, owner_secret)}
    state.brain.write("notes/viec.md", "- [ ] Nộp báo cáo 📅 2026-12-08\n", {}, actor="t")
    res = client.get("/api/brain/mdindex", params={"path": "notes"})
    assert res.status_code == 200, res.text
    etag = res.headers["etag"]
    assert [f["path"] for f in res.json()["files"]] == ["notes/viec.md"]
    assert (
        client.get(
            "/api/brain/mdindex", params={"path": "notes"}, headers={"If-None-Match": etag}
        ).status_code
        == 304
    )
    done = client.post(
        "/api/brain/tasks/check",
        json={
            "path": "notes/viec.md",
            "line": 1,
            "checked": True,
            "expect": "- [ ] Nộp báo cáo 📅 2026-12-08",
        },
        headers=h,
    )
    assert done.status_code == 200, done.text
    assert "✅" in done.json()["raw"]
    stale = client.post(
        "/api/brain/tasks/check",
        json={"path": "notes/viec.md", "line": 1, "checked": True, "expect": "- [ ] Khác"},
        headers=h,
    )
    assert stale.status_code == 409
    bad = client.post(
        "/api/brain/tasks/check", json={"path": "../x.md", "line": 1, "checked": True}, headers=h
    )
    assert bad.status_code in (400, 422)
    added = client.post(
        "/api/brain/tasks/add", json={"text": "Mua giấy", "due": "2026-12-07"}, headers=h
    )
    assert added.status_code == 201, added.text
    assert added.json()["raw"] == "- [ ] Mua giấy 📅 2026-12-07"
    assert client.post(
        "/api/brain/tasks/add", json={"text": "x", "path": "a.txt"}, headers=h
    ).status_code in (400, 422)


def test_untick_is_fast_on_long_runs_of_spaces(store: BrainStore) -> None:
    import time

    line = "- [x] a" + " " * 50_000 + "b ✅ 2026-12-01"
    store.write("notes/dai.md", line + "\n", {}, actor="t")
    started = time.monotonic()
    out = tasks.check_task(
        store, "notes/dai.md", 1, False, expect=line, today=date(2026, 12, 5), actor="t"
    )
    assert time.monotonic() - started < 2
    assert "✅" not in out["raw"]


def test_index_caps_tasks_per_note(store: BrainStore) -> None:
    store.write("notes/nhieu.md", "- [ ] a\n" * (tasks.TASKS_PER_NOTE + 50), {}, actor="t")
    files, _, _ = tasks.MdIndex(store.root).collect(["notes"])
    assert len(files[0]["tasks"]) == tasks.TASKS_PER_NOTE
