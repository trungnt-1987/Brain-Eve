# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""2E: two-way sync of every Brain with one GitHub repository (two machines, one bare repo)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.app import build_app
from eve.backup import github_sync as gs
from eve.backup.github_sync import GitHubSync, Report, SyncError, check_branch, check_url
from eve.core import migrate
from eve.core.config import Settings
from eve.core.db import Database
from eve.jobs.models import InboxItem
from eve.security.models import AuditEvent
from eve.security.vault import Vault, init_master_key
from eve.state import AppState, CoreState
from tests.conftest import login

GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@localhost",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@localhost",
}


def git(*args: str, cwd: Path | None = None) -> str:
    command = ["git", *args]
    result = subprocess.run(  # noqa: S603
        command, cwd=cwd, env=GIT_ENV, capture_output=True, text=True, check=True
    )
    return result.stdout


class Machine:
    def __init__(self, base: Path, name: str, remote: Path) -> None:
        self.settings = Settings(
            data_dir=base / name / "data",
            master_key_file=base / name / "keys" / "master.key",
            env="test",
            channel_polling=False,
            brain_min_free_mb=0,
        )
        migrate.upgrade(self.settings.resolved_database_url, tree="core")
        self.db = Database(self.settings.resolved_database_url)
        init_master_key(self.settings.resolved_master_key_file)
        vault = Vault.from_file(self.settings.resolved_master_key_file)
        self.app, state = build_app(self.settings, self.db, vault)
        self.core: CoreState = state.core
        self.core.github_sync = GitHubSync(
            self.core, private_check=lambda _u, _t: None, allow_file=True
        )
        self.core.github_sync.configure(actor="t", repo_url=f"file://{remote}")

    @property
    def sync(self) -> GitHubSync:
        return self.core.github_sync

    def run(self) -> Report:
        return asyncio.run(self.sync.run(actor="t"))

    def vault(self, brain_id: str | None = None) -> Path:
        infos = self.core.brains.infos()
        info = next(i for i in infos if i.id == brain_id or (brain_id is None and i.is_default))
        return self.core.brains.paths(info).vault_dir

    def labels(self) -> dict[str, str]:
        return {i.label: i.id for i in self.core.brains.infos()}


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    bare = tmp_path / "remote.git"
    git("init", "--bare", "-q", "--initial-branch=main", str(bare))
    return bare


@pytest.fixture
def machines(tmp_path: Path, remote: Path) -> Iterator[tuple[Machine, Machine]]:
    a, b = Machine(tmp_path, "a", remote), Machine(tmp_path, "b", remote)
    yield a, b
    for m in (a, b):
        m.core.brains.close()
        m.db.dispose()


def remote_files(remote: Path, tmp_path: Path) -> set[str]:
    out = git("--git-dir", str(remote), "ls-tree", "-r", "--name-only", "main")
    return set(out.split())


def old(path: Path, seconds: int = 120) -> None:
    """Make a file look written before the round started."""
    when = time.time() - seconds
    os.utime(path, (when, when))


# ------------------------------------------------------------------------------- rules
def test_only_text_travels_and_raw_material_stays() -> None:
    assert not gs.skipped("notes/a.md", False)
    assert not gs.skipped("wiki/page.canvas", False)
    assert gs.skipped(".obsidian/app.json", False)
    assert gs.skipped(".gitignore", False)
    assert gs.skipped("notes/.gitkeep", False)
    assert gs.skipped("memory/agents/viet/runs/1.md", False)
    assert gs.skipped("loops/log/2026-12-06.md", False)
    assert gs.skipped("projects/p1/files/a.txt", False)
    assert gs.skipped("node_modules/x/readme.md", False)
    assert gs.skipped("tmp/a.json", False)
    assert not gs.skipped("tmp/note.md", False)
    assert gs.skipped("attachments/2026-12/a.txt", False)
    assert gs.skipped("notes/a.png", False)
    assert not gs.skipped("notes/a.png", True)
    assert gs.skipped("inbox/a.png", True)
    assert gs.skipped("notes/a.pdf", True)
    assert gs.skipped("notes/a.md.tmp", False)


CONVERSATIONS = (
    "memory/conversations/2026-12-25.md",
    "zalo-media/nhom/a.txt",
    "chatbot/bot-a/ghi-chep/2026-12-25-don-hang.md",
    "chatbot/bot-a/anh-video/abc/2026-12-25.md",
    "chatbot/bot-a/da-xac-nhan.md",
    "chatbot/bot-a/da-xac-nhan.conflict-local-20261225-010203.md",
    "memory/learned/bots/bot-a.private.json",
    "memory/learned/bots/bot-a.json",
    "attachments/2026-12/a.png",
)


def test_conversation_data_never_travels() -> None:
    for rel in CONVERSATIONS:
        assert gs.conversation_data(rel), rel
        assert gs.skipped(rel, True), rel
    for rel in (
        "chatbot/bot-a/bang-gia.md",
        "chatbot/bot-a/rieng-theo-nhom/1/hop-dong.md",
        "notes/ghi-chep/a.md",
        "attachments/so-do.png",
    ):
        assert not gs.conversation_data(rel), rel


def put(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    old(path)
    return path


def remote_history(remote: Path) -> str:
    return git("--git-dir", str(remote), "log", "-p", "--format=", "main")


def test_no_conversation_reaches_the_repository(
    machines: tuple[Machine, Machine], remote: Path, tmp_path: Path
) -> None:
    a, _ = machines
    a.sync.configure(actor="t", sync_images=True)
    put(a.vault(), "notes/n.md", "ghi chú\n")
    for rel in CONVERSATIONS:
        put(a.vault(), rel, "KHACH-0901234567\n")
    report = a.run()
    assert report.ok
    assert report.warnings == []
    assert "main/notes/n.md" in remote_files(remote, tmp_path)
    assert "KHACH-0901234567" not in remote_history(remote)


def test_conversations_an_earlier_version_sent_leave_the_repository(
    machines: tuple[Machine, Machine],
    remote: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    a, b = machines
    put(a.vault(), "notes/n.md", "ghi chú\n")
    mine = [put(a.vault(), rel, "KHACH\n") for rel in CONVERSATIONS if rel.endswith(".md")]
    with monkeypatch.context() as patch:
        patch.setattr(gs, "conversation_data", lambda rel: False)
        assert a.run().ok
    assert "main/memory/conversations/2026-12-25.md" in remote_files(remote, tmp_path)
    report = a.run()
    assert report.ok
    assert any("lịch sử commit" in w for w in report.warnings)
    left = remote_files(remote, tmp_path)
    assert "main/notes/n.md" in left
    assert not [p for p in left if gs.conversation_data(p.partition("/")[2])]
    assert all(p.is_file() for p in mine)  # this machine keeps its own copies
    # Another machine takes the notes only; the next round has nothing left to say.
    assert b.run().ok
    assert not (b.vault() / "memory" / "conversations").exists()
    assert a.run().warnings == []


def test_a_first_push_never_carries_an_old_history_with_conversations(
    machines: tuple[Machine, Machine], remote: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, _ = machines
    put(a.vault(), "notes/n.md", "ghi chú\n")
    put(a.vault(), "memory/conversations/2026-12-25.md", "KHACH\n")
    with monkeypatch.context() as patch:
        patch.setattr(gs, "conversation_data", lambda rel: False)
        patch.setattr(gs.Mirror, "push", lambda self: (False, False, "push: mất mạng"))
        assert not a.run().ok
    assert a.run().ok
    assert "KHACH" not in remote_history(remote)
    assert "ghi chú" in remote_history(remote)


def test_settings_are_checked() -> None:
    assert check_url("https://github.com/me/brain/") == "https://github.com/me/brain"
    for bad in (
        "http://github.com/me/brain",
        "https://tok@github.com/me/brain",
        "https://github.com/me",
        "file:///tmp/x",
        "ext::sh -c id",
        "https://github.com/me/brain?x=1",
        # Only github.com: no other host may receive the notes (security review 2E).
        "https://gitlab.com/me/brain",
        "https://git.example.net/me/brain",
        "https://github.com:8443/me/brain",
    ):
        with pytest.raises(SyncError):
            check_url(bad)
    assert check_branch("") == "main"
    for bad in ("-x", "a..b", "a b", "x.lock", "../main"):
        with pytest.raises(SyncError):
            check_branch(bad)


def test_redact_hides_the_token_and_its_header() -> None:
    token = "github_pat_ABCDEFG123456"
    text = f"fatal: {token} {gs._basic(token)}"
    assert token not in gs.redact(text, token)
    assert gs._basic(token) not in gs.redact(text, token)


# ------------------------------------------------------------------------------- two machines
def test_a_note_travels_both_ways_and_lands_in_history(
    machines: tuple[Machine, Machine], remote: Path, tmp_path: Path
) -> None:
    a, b = machines
    (a.vault() / "notes" / "hello.md").write_text("# xin chào\n", encoding="utf-8")
    (a.vault() / ".obsidian").mkdir()
    (a.vault() / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")
    (a.vault() / "notes" / "anh.png").write_bytes(b"\x89PNG....")
    first = a.run()
    assert first.ok, first.error
    assert first.pushed
    assert first.media_skipped == 1
    files = remote_files(remote, tmp_path)
    assert "main/notes/hello.md" in files
    assert not any(".obsidian" in f or f.endswith(".png") or ".gitignore" in f for f in files)
    assert ".eve-sync/brains/main.json" in files

    second = b.run()
    assert second.ok, second.error
    assert (b.vault() / "notes" / "hello.md").read_text(encoding="utf-8") == "# xin chào\n"
    assert second.restored == [b.core.brains.infos()[0].label]
    store = b.core.brains.get(b.core.brains.infos()[0].id).brain
    assert "eve: đồng bộ GitHub" in store.repo.run("log", "--format=%s", "-1")

    (b.vault() / "notes" / "from-b.md").write_text("b\n", encoding="utf-8")
    assert b.run().ok
    assert a.run().ok
    assert (a.vault() / "notes" / "from-b.md").read_text(encoding="utf-8") == "b\n"


def test_same_file_changed_on_both_machines_keeps_both_copies(
    machines: tuple[Machine, Machine],
) -> None:
    a, b = machines
    note = "notes/plan.md"
    (a.vault() / note).write_text("v1\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    (a.vault() / note).write_text("from a\n", encoding="utf-8")
    old(a.vault() / note)
    assert a.run().ok
    time.sleep(1.1)  # commit times are in seconds: b's change is newer
    (b.vault() / note).write_text("from b\n", encoding="utf-8")
    old(b.vault() / note)
    report = b.run()
    assert report.ok, report.error
    assert report.conflicts
    assert report.conflicts[0]["winner"] == "local"
    assert (b.vault() / note).read_text(encoding="utf-8") == "from b\n"
    saved = b.vault() / report.conflicts[0]["saved"].removeprefix("main/")
    assert saved.read_text(encoding="utf-8") == "from a\n"
    assert a.run().ok
    assert (a.vault() / note).read_text(encoding="utf-8") == "from b\n"
    assert saved.name in os.listdir(a.vault() / "notes")


def test_changed_beats_deleted(machines: tuple[Machine, Machine]) -> None:
    a, b = machines
    note = "notes/keep.md"
    (a.vault() / note).write_text("v1\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    (a.vault() / note).unlink()
    assert a.run().ok
    (b.vault() / note).write_text("v2 changed\n", encoding="utf-8")
    old(b.vault() / note)
    report = b.run()
    assert report.ok, report.error
    assert (b.vault() / note).read_text(encoding="utf-8") == "v2 changed\n"
    assert a.run().ok
    assert (a.vault() / note).read_text(encoding="utf-8") == "v2 changed\n"


def test_a_delete_travels(machines: tuple[Machine, Machine]) -> None:
    a, b = machines
    (a.vault() / "notes" / "x.md").write_text("x\n", encoding="utf-8")
    (a.vault() / "notes" / "y.md").write_text("y\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    old(b.vault() / "notes" / "x.md")
    (a.vault() / "notes" / "x.md").unlink()
    assert a.run().ok
    report = b.run()
    assert report.deleted == 1
    assert not (b.vault() / "notes" / "x.md").exists()


def test_an_empty_machine_restores_and_never_pushes_a_wipe(
    machines: tuple[Machine, Machine], remote: Path, tmp_path: Path
) -> None:
    a, b = machines
    (a.vault() / "notes" / "n.md").write_text("n\n", encoding="utf-8")
    assert a.run().ok
    # b has only what a new Brain starts with: nothing of it is recorded as deleted.
    assert b.run().ok
    assert "main/notes/n.md" in remote_files(remote, tmp_path)


def test_a_new_brain_and_a_trashed_brain_reach_the_other_machine(
    machines: tuple[Machine, Machine],
) -> None:
    a, b = machines
    info = asyncio.run(a.core.brains.create("Khách hàng", actor="t"))
    (a.vault(info.id) / "notes" / "k.md").write_text("k\n", encoding="utf-8")
    assert a.run().ok
    report = b.run()
    assert report.ok, report.error
    assert report.created == ["Khách hàng"]
    assert b.labels()["Khách hàng"] == info.id
    assert (b.vault(info.id) / "notes" / "k.md").read_text(encoding="utf-8") == "k\n"

    asyncio.run(a.core.brains.trash(info.id, actor="t"))
    assert a.run().ok
    report = b.run()
    assert report.ok, report.error
    assert report.trashed == ["Khách hàng"]
    assert "Khách hàng" not in b.labels()
    assert info.id in {i.id for i in b.core.registry.trashed()}
    # Nothing brings it back on the next rounds.
    assert a.run().ok
    assert b.run().ok
    assert "Khách hàng" not in a.labels()
    assert "Khách hàng" not in b.labels()


def test_a_brain_restored_from_the_trash_takes_its_delete_back(
    machines: tuple[Machine, Machine],
) -> None:
    a, b = machines
    info = asyncio.run(a.core.brains.create("Tạm", actor="t"))
    (a.vault(info.id) / "notes" / "t.md").write_text("t\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    asyncio.run(a.core.brains.trash(info.id, actor="t"))
    assert a.run().ok
    asyncio.run(a.core.brains.restore(info.id, actor="t"))
    assert a.run().ok
    report = b.run()
    assert report.ok
    assert not report.trashed
    assert "Tạm" in b.labels()


def test_the_default_brain_is_never_trashed_by_a_tombstone(
    machines: tuple[Machine, Machine], remote: Path, tmp_path: Path
) -> None:
    a, b = machines
    (a.vault() / "notes" / "n.md").write_text("n\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    work = tmp_path / "evil"
    git("clone", "-q", str(remote), str(work))
    (work / ".eve-sync" / "tombstones").mkdir(parents=True)
    stamp = int(time.time()) + 3600
    (work / ".eve-sync" / "tombstones" / "main.json").write_text(
        f'{{"folder": "main", "deleted_at": {stamp}}}', encoding="utf-8"
    )
    git("add", "-A", cwd=work)
    git("commit", "-qm", "x", cwd=work)
    git("push", "-q", "origin", "HEAD:main", cwd=work)
    report = b.run()
    assert report.ok
    assert not report.trashed
    assert b.core.brains.default()


def test_every_new_folder_and_every_tombstone_applies_in_one_round(
    machines: tuple[Machine, Machine], remote: Path, tmp_path: Path
) -> None:
    """As ma_nguon-mau (Trung, keep/remove 2E G7): every new repository folder becomes a Brain
    in the same round, and a tombstone is applied whatever date it carries."""
    a, b = machines
    info = asyncio.run(a.core.brains.create("Khách hàng", actor="t"))
    (a.vault(info.id) / "notes" / "k.md").write_text("k\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    work = tmp_path / "other"
    git("clone", "-q", str(remote), str(work))
    tombs = work / ".eve-sync" / "tombstones"
    tombs.mkdir(parents=True, exist_ok=True)
    future = int(time.time()) + 30 * 86400
    (tombs / f"{info.id}.json").write_text(
        f'{{"folder": "{info.id}", "deleted_at": {future}}}', encoding="utf-8"
    )
    for n in range(7):
        folder = work / f"lu{n:06d}" / "notes"
        folder.mkdir(parents=True)
        (folder / "x.md").write_text("x\n", encoding="utf-8")
    git("add", "-A", cwd=work)
    git("commit", "-qm", "x", cwd=work)
    git("push", "-q", "origin", "HEAD:main", cwd=work)
    report = b.run()
    assert report.ok, report.error
    assert len(report.created) == 7
    assert report.trashed
    assert "Khách hàng" not in b.labels()


def test_nothing_from_the_repository_can_reach_outside_a_brain(
    machines: tuple[Machine, Machine], remote: Path, tmp_path: Path
) -> None:
    a, b = machines
    (a.vault() / "notes" / "n.md").write_text("n\n", encoding="utf-8")
    assert a.run().ok
    assert b.run().ok
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET", encoding="utf-8")
    work = tmp_path / "evil"
    git("clone", "-q", str(remote), str(work))
    (work / "main" / "notes" / "link.md").symlink_to(secret)
    (work / "main" / ".obsidian").mkdir()
    (work / "main" / ".obsidian" / "plugin.js").write_text("alert(1)", encoding="utf-8")
    (work / "main" / ".gitignore").write_text("*\n", encoding="utf-8")
    git("add", "-A", "-f", cwd=work)
    git("commit", "-qm", "x", cwd=work)
    git("push", "-q", "origin", "HEAD:main", cwd=work)
    report = b.run()
    assert report.ok, report.error
    link = b.vault() / "notes" / "link.md"
    assert not link.is_symlink()
    assert not link.exists() or "TOP SECRET" not in link.read_text(encoding="utf-8")
    assert not (b.vault() / ".obsidian" / "plugin.js").exists()
    assert (b.vault() / ".gitignore").read_text(encoding="utf-8") != "*\n"
    # The repository's .gitignore does not stop this machine from recording its notes.
    (b.vault() / "notes" / "after.md").write_text("after\n", encoding="utf-8")
    assert b.run().ok
    assert "main/notes/after.md" in remote_files(remote, tmp_path)
    assert "main/.gitignore" not in remote_files(remote, tmp_path)


def test_the_token_never_lands_in_git_config_or_messages(tmp_path: Path, remote: Path) -> None:
    m = Machine(tmp_path, "c", remote)
    try:
        token = "github_pat_NOT_REAL_123456"
        git_obj = gs._Git(tmp_path, token=token, url="https://github.com/me/brain")
        assert all(token not in part for part in git_obj._cmd(("fetch",)))
        assert gs._basic(token) in git_obj.env["GIT_CONFIG_VALUE_0"]
        assert git_obj.env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraHeader"
        m.sync.configure(actor="t", token=token)
        assert m.core.secrets.get(gs.TOKEN_SECRET) == token
        assert token not in str(m.sync.status())
        assert m.run().ok
        config = (m.sync.mirror_dir / ".git" / "config").read_text(encoding="utf-8")
        assert token not in config
        assert gs._basic(token) not in config
        assert token not in (m.sync.dir / "config.json").read_text(encoding="utf-8")
    finally:
        m.core.brains.close()
        m.db.dispose()


def test_a_failed_apply_rolls_back_and_pushes_nothing(
    machines: tuple[Machine, Machine], remote: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = machines
    (a.vault() / "notes" / "n.md").write_text("n\n", encoding="utf-8")
    assert a.run().ok
    before = git("--git-dir", str(remote), "rev-parse", "main")
    (b.vault() / "notes" / "b.md").write_text("b\n", encoding="utf-8")

    def broken(*_args: Any, **_kw: Any) -> list[str]:
        return ["notes/n.md"]

    monkeypatch.setattr(gs, "apply_back", broken)
    report = b.run()
    assert not report.ok
    assert "lượt sau tự thử lại" in report.error
    assert git("--git-dir", str(remote), "rev-parse", "main") == before
    monkeypatch.undo()
    assert b.run().ok
    assert (b.vault() / "notes" / "n.md").exists()


def test_failures_in_a_row_ring_the_bell_once_a_day(machines: tuple[Machine, Machine]) -> None:
    a, _ = machines
    a.sync.configure(actor="t", repo_url="file:///nonexistent/repo.git")
    assert not a.run().ok
    assert not a.run().ok
    assert not a.run().ok
    with a.core.brains.default().db.session() as session:
        titles = [i.title for i in session.query(InboxItem)]
    assert titles.count("Đồng bộ GitHub đang lỗi") == 1
    assert a.sync.config()["fail_streak"] == 3


def test_a_public_repository_is_refused(machines: tuple[Machine, Machine]) -> None:
    a, _ = machines
    a.sync.private_check = lambda _u, _t: False
    a.sync.configure(actor="t", token="github_pat_NOT_REAL_123456")
    report = a.run()
    assert not report.ok
    assert "công khai" in report.error


def test_another_repository_starts_from_a_clean_mirror(
    machines: tuple[Machine, Machine], tmp_path: Path
) -> None:
    a, _ = machines
    (a.vault() / "notes" / "n.md").write_text("n\n", encoding="utf-8")
    assert a.run().ok
    assert a.sync.mirror_dir.exists()
    other = tmp_path / "other.git"
    git("init", "--bare", "-q", "--initial-branch=main", str(other))
    a.sync.configure(actor="t", repo_url=f"file://{other}")
    assert not a.sync.mirror_dir.exists()
    assert a.run().ok


# ------------------------------------------------------------------------------- HTTP
def test_routes_are_owner_only_and_never_show_the_token(
    app_and_state: tuple[object, AppState], owner_secret: str, client: TestClient
) -> None:
    _, state = app_and_state
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    body = client.get("/api/backup/github").json()
    assert body["token_set"] is False
    assert body["enabled"] is False
    bad = client.put("/api/backup/github", json={"repo_url": "http://github.com/a/b"})
    assert bad.status_code == 422
    no_token = client.put("/api/backup/github", json={"enabled": True})
    assert no_token.status_code == 422
    token = "github_pat_NOT_REAL_123456"
    saved = client.put(
        "/api/backup/github",
        json={"repo_url": "https://github.com/a/b", "token": token, "interval_hours": 12},
    )
    assert saved.status_code == 200, saved.text
    assert token not in saved.text
    assert saved.json()["token_set"] is True
    assert saved.json()["interval_hours"] == 12
    assert client.put("/api/backup/github", json={"interval_hours": 5}).status_code == 422
    assert client.get("/api/b/x/backup/github").status_code == 404
    gone = client.delete("/api/backup/github")
    assert gone.json()["token_set"] is False
    assert gone.json()["repo_url"] == ""
    with state.core.db.session() as session:
        actions = {e.action for e in session.query(AuditEvent)}
    assert {"github_sync.configure", "github_sync.disconnect"} <= actions


def test_an_unpushed_commit_of_an_older_version_never_leaves(
    machines: tuple[Machine, Machine], remote: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old version committed a conversation, could not push, then Eve was updated."""
    a, _ = machines
    put(a.vault(), "notes/n.md", "ghi chú\n")
    assert a.run().ok
    put(a.vault(), "memory/conversations/2026-12-25.md", "KHACH-0901\n")
    with monkeypatch.context() as before:
        before.setattr(gs, "conversation_data", lambda _rel: False)
        before.setattr(gs.Mirror, "fetch", lambda _self: (False, "fetch: offline"))
        assert not a.run().ok
    put(a.vault(), "notes/m.md", "ghi chú mới\n")
    report = a.run()
    assert report.ok
    history = remote_history(remote)
    assert "KHACH-0901" not in history
    assert "ghi chú mới" in history
    # Nothing had been sent, so the owner is not told that GitHub still holds some.
    assert not any("Đã gỡ" in w for w in report.warnings)
