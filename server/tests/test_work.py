# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A working folder for a chat and the undo of what Eve changed there (v0.4.0)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.chatbots.runtime import NEVER
from eve.core.errors import ConflictError, NotFoundError
from eve.mcp.types import Mode, Receipt, ToolContext, ToolError
from eve.providers.base import ToolCall
from eve.state import AppState
from eve.work.service import TOOL_NAMES, WorkFolderRefusedError, WorkService
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import reply


@pytest.fixture
def roots(state: AppState, tmp_path: Path) -> Path:
    """One allowed root holding a project folder, wired like a server with EVE_WORK_ROOTS."""
    root = tmp_path / "work"
    (root / "du-an" / "ghi-chu").mkdir(parents=True)
    (root / "du-an" / "readme.md").write_text("xin chào\n", encoding="utf-8")
    state.settings.work_roots = [root]
    assert state.chat.work is not None
    for tool in state.chat.work.tools():
        state.tooling.hub.register(tool)
    return root.resolve()


@pytest.fixture
def work(state: AppState, roots: Path) -> WorkService:
    assert state.chat.work is not None
    return state.chat.work


@pytest.fixture
def owner(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


@pytest.fixture
def chat(state: AppState, owner: int, work: WorkService) -> str:
    """A chat pinned to ``du-an``."""
    conv = state.chat.create(owner).id
    work.pin(conv, 0, "du-an", actor="t")
    return conv


def ctx(chat: str) -> ToolContext:
    return ToolContext(actor="trung", user_id=1, conversation_id=chat)


def test_off_without_roots(state: AppState, tmp_path: Path) -> None:
    assert state.chat.work is not None
    assert not state.chat.work.enabled()
    assert state.chat.work.browse(0, "")["enabled"] is False
    assert state.chat.work.tools() == []


def test_a_folder_can_be_made_from_the_picker(work: WorkService, roots: Path) -> None:
    assert work.make_folder(0, "", "Dự án mới", actor="t") == "Dự án mới"
    assert (roots / "Dự án mới").is_dir()
    assert work.make_folder(0, "du-an", "v2.0", actor="t") == "du-an/v2.0"
    assert "Dự án mới" in work.browse(0, "")["folders"]
    assert work.browse(0, "")["writable"] is True
    with pytest.raises(ConflictError):
        work.make_folder(0, "", "du-an", actor="t")
    for bad in ("", " ", ".git", "a/b", "a\\b", "..", "x" * 61, "ten.", "-x", "a\x00b"):
        with pytest.raises(WorkFolderRefusedError):
            work.make_folder(0, "", bad, actor="t")
    with pytest.raises(WorkFolderRefusedError):
        work.make_folder(0, "../..", "x", actor="t")
    with pytest.raises(NotFoundError):
        work.make_folder(0, "khong-co", "x", actor="t")
    assert sorted(p.name for p in roots.iterdir()) == ["Dự án mới", "du-an"]


def test_picker_lists_folders_without_hidden_ones(work: WorkService, roots: Path) -> None:
    (roots / ".git").mkdir()
    (roots / "tep.txt").write_text("x", encoding="utf-8")
    top = work.browse(0, "")
    assert top["enabled"]
    assert top["folders"] == ["du-an"]
    assert work.browse(0, "du-an")["folders"] == ["ghi-chu"]
    for bad in ("..", "du-an/../..", "/etc", ".git", "du-an/.x", "C:/Windows"):
        with pytest.raises(WorkFolderRefusedError):
            work.browse(0, bad)
    with pytest.raises(NotFoundError):
        work.browse(3, "")


def test_pin_refuses_the_root_eve_data_and_links(
    work: WorkService, state: AppState, roots: Path, owner: int, tmp_path: Path
) -> None:
    conv = state.chat.create(owner).id
    with pytest.raises(WorkFolderRefusedError):
        work.pin(conv, 0, "", actor="t")
    # A root that contains Eve's data folder cannot hand out the folder around it.
    state.settings.work_roots = [tmp_path]
    with pytest.raises(WorkFolderRefusedError):
        work.pin(conv, 0, "data", actor="t")
    state.settings.work_roots = [roots]
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, roots / "lien-ket")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    with pytest.raises(WorkFolderRefusedError):
        work.pin(conv, 0, "lien-ket", actor="t")
    assert work.info(conv) is None
    assert work.pin(conv, 0, "du-an", actor="t") == {"name": "du-an", "exists": True}
    work.unpin(conv, actor="t")
    assert work.info(conv) is None


def test_read_list_write_edit(work: WorkService, chat: str) -> None:
    assert "readme.md" in work.list_dir(ctx(chat), "")
    assert "ghi-chu/" in work.list_dir(ctx(chat), "")
    assert "xin chào" in work.read(ctx(chat), "readme.md", 0, 1000)
    made = work.write(ctx(chat), "ghi-chu/moi/a.md", "một\nhai\n")
    assert isinstance(made, Receipt)
    assert made.undo
    assert made.undo["kind"] == "folder"
    assert made.label == "Đã tạo tệp «ghi-chu/moi/a.md»"
    edited = work.edit(ctx(chat), "ghi-chu/moi/a.md", "hai", "ba")
    assert edited.label == "Đã sửa tệp «ghi-chu/moi/a.md»"
    assert "một\nba" in work.read(ctx(chat), "ghi-chu/moi/a.md", 0, 1000)
    with pytest.raises(ToolError, match="not found"):
        work.edit(ctx(chat), "readme.md", "không có", "x")
    work.write(ctx(chat), "x.md", "aa aa")
    with pytest.raises(ToolError, match="2 times"):
        work.edit(ctx(chat), "x.md", "aa", "b")


@pytest.mark.parametrize(
    "bad",
    [
        "../x.md",
        "ghi-chu/../../x.md",
        "/etc/passwd",
        "C:\\Windows\\x",
        ".env",
        ".git/config",
        "ghi-chu/.ssh/id",
        "a\x00b",
        "",
        "x" * 500,
    ],
)
def test_paths_that_leave_the_folder_are_refused(work: WorkService, chat: str, bad: str) -> None:
    with pytest.raises(ToolError):
        work.write(ctx(chat), bad, "x")
    with pytest.raises(ToolError):
        work.read(ctx(chat), bad, 0, 10)


def test_a_link_inside_the_folder_is_not_followed(
    work: WorkService, chat: str, roots: Path, tmp_path: Path
) -> None:
    secret = tmp_path / "ngoai.txt"
    secret.write_text("kín", encoding="utf-8")
    try:
        os.symlink(secret, roots / "du-an" / "lk.txt")
        os.symlink(tmp_path, roots / "du-an" / "lkdir")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    with pytest.raises(ToolError, match="links"):
        work.read(ctx(chat), "lk.txt", 0, 10)
    with pytest.raises(ToolError, match="links"):
        work.write(ctx(chat), "lkdir/moi.txt", "x")
    with pytest.raises(ToolError, match="links"):
        work.write(ctx(chat), "lk.txt", "x")
    assert secret.read_text(encoding="utf-8") == "kín"
    assert not (tmp_path / "moi.txt").exists()
    assert "lk" not in work.list_dir(ctx(chat), "")


def test_size_and_binary_limits(work: WorkService, chat: str, roots: Path) -> None:
    with pytest.raises(ToolError, match="too large"):
        work.write(ctx(chat), "lon.txt", "x" * 1_000_001)
    (roots / "du-an" / "anh.bin").write_bytes(b"\x00\x01\x02")
    with pytest.raises(ToolError, match="binary"):
        work.read(ctx(chat), "anh.bin", 0, 10)
    with pytest.raises(ToolError, match="binary"):
        work.write(ctx(chat), "anh.bin", "text")


def test_a_chat_without_a_folder_or_with_a_gone_folder_has_no_access(
    work: WorkService, state: AppState, owner: int, chat: str, roots: Path
) -> None:
    bare = state.chat.create(owner).id
    with pytest.raises(ToolError, match="no working folder"):
        work.read(ctx(bare), "readme.md", 0, 10)
    # The roots changed after the pin: the call is refused, nothing is read.
    state.settings.work_roots = []
    with pytest.raises(ToolError, match="no working folder"):
        work.read(ctx(chat), "readme.md", 0, 10)
    assert work.info(chat) == {"name": "du-an", "exists": False}


def test_undo_restores_exactly_and_never_overwrites_the_owner(
    work: WorkService, chat: str, roots: Path
) -> None:
    target = roots / "du-an" / "readme.md"
    original = target.read_bytes()
    receipt = work.edit(ctx(chat), "readme.md", "xin chào", "tạm biệt")
    assert receipt.undo
    first = int(receipt.undo["id"])
    created = work.write(ctx(chat), "moi.md", "mới")
    assert created.undo
    # Two changes of one file: the newest goes first.
    second = work.write(ctx(chat), "readme.md", "ghi đè")
    assert second.undo
    with pytest.raises(ConflictError, match="later change"):
        work.undo(chat, first, actor="t")
    work.undo(chat, int(second.undo["id"]), actor="t")
    assert target.read_text(encoding="utf-8") == "tạm biệt\n"
    work.undo(chat, first, actor="t")
    assert target.read_bytes() == original
    with pytest.raises(ConflictError, match="already"):
        work.undo(chat, first, actor="t")
    # A file made by Eve goes away again; one the owner changed afterwards is left alone.
    work.undo(chat, int(created.undo["id"]), actor="t")
    assert not (roots / "du-an" / "moi.md").exists()
    again = work.write(ctx(chat), "moi.md", "mới")
    assert again.undo
    (roots / "du-an" / "moi.md").write_text("chủ sửa", encoding="utf-8")
    with pytest.raises(ConflictError, match="changed after"):
        work.undo(chat, int(again.undo["id"]), actor="t")
    assert (roots / "du-an" / "moi.md").read_text(encoding="utf-8") == "chủ sửa"
    shown = work.changes(chat)
    assert [c["undone"] for c in shown].count(True) == 3


def test_undo_is_confined_to_the_chat_and_the_folder(
    work: WorkService, state: AppState, owner: int, chat: str, roots: Path
) -> None:
    receipt = work.write(ctx(chat), "a.md", "a")
    assert receipt.undo
    other = state.chat.create(owner).id
    with pytest.raises(NotFoundError):
        work.undo(other, int(receipt.undo["id"]), actor="t")
    # The pin moved elsewhere: the change cannot be applied to another folder by mistake.
    (roots / "khac").mkdir()
    work.pin(chat, 0, "khac", actor="t")
    with pytest.raises(ConflictError):
        work.undo(chat, int(receipt.undo["id"]), actor="t")
    assert (roots / "du-an" / "a.md").exists()


def test_changes_follow_their_chat(
    work: WorkService, state: AppState, owner: int, chat: str
) -> None:
    work.write(ctx(chat), "a.md", "a")
    assert len(work.changes(chat)) == 1
    state.chat.delete(owner, chat, actor="t")
    assert work.changes(chat) == []
    assert work.info(chat) is None


def test_customer_bots_never_get_the_folder_tools() -> None:
    assert set(TOOL_NAMES) <= NEVER


def test_tools_are_offered_only_in_a_chat_with_a_folder(
    state: AppState, owner: int, roots: Path, work: WorkService
) -> None:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner, "xin chào", provider="fake")
    assert not {t.name for t in provider.requests[0].tools} & set(TOOL_NAMES)
    conv = state.chat.create(owner).id
    work.pin(conv, 0, "du-an", actor="t")
    reply(state, owner, "xem thư mục", provider="fake", conversation_id=conv)
    names = {t.name for t in provider.requests[1].tools}
    assert set(TOOL_NAMES) <= names
    assert "Working folder of this chat: du-an" in str(provider.requests[1].system)
    assert str(roots) not in str(provider.requests[1].system)  # never the server path


def test_a_tool_call_writes_a_file_and_leaves_an_undo(
    state: AppState, owner: int, roots: Path, work: WorkService
) -> None:
    conv = state.chat.create(owner).id
    work.pin(conv, 0, "du-an", actor="t")
    provider = FakeProvider(
        chunks=["Xong."],
        tool=ToolCall("w1", "folder_write", {"path": "ghi-chu/kq.md", "content": "kết quả"}),
    )
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner, "ghi kết quả", provider="fake", conversation_id=conv)
    assert (roots / "du-an" / "ghi-chu" / "kq.md").read_text(encoding="utf-8") == "kết quả"
    receipt = next(e for e in events if e["type"] == "receipt")
    assert receipt["label"] == "Đã tạo tệp «ghi-chu/kq.md»"
    answer = state.chat.messages(owner, conv)[-1]
    assert (answer.meta or {})["receipts"][0]["undo"]["kind"] == "folder"


def test_the_pages_api(
    client: TestClient, owner_secret: str, state: AppState, roots: Path, work: WorkService
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    listing = client.get("/api/chat/work-folders").json()
    assert listing["folders"] == ["du-an"]
    assert listing["roots"] == ["work"]
    assert client.get("/api/chat/work-folders?path=..").status_code == 400
    new = {"root": 0, "path": "", "name": "Mới"}
    assert client.post("/api/chat/work-folders", json=new).status_code in (401, 403)  # no CSRF
    made_dir = client.post("/api/chat/work-folders", json=new, headers=headers)
    assert made_dir.status_code == 201
    assert made_dir.json() == {"path": "Mới"}
    again = client.post("/api/chat/work-folders", json=new, headers=headers)
    assert again.status_code == 409
    bad = client.post("/api/chat/work-folders", json={**new, "name": "../x"}, headers=headers)
    assert bad.status_code == 400
    with state.core.db.engine.connect() as conn:
        owner = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    conv = state.chat.create(owner).id
    url = f"/api/chat/conversations/{conv}/work-folder"
    assert client.get(url).json() == {"folder": None, "enabled": True}
    put = client.put(url, json={"root": 0, "path": "du-an"}, headers=headers)
    assert put.status_code == 200
    assert put.json()["folder"] == {"name": "du-an", "exists": True}
    assert str(roots) not in put.text
    assert client.put(url, json={"root": 0, "path": "../x"}, headers=headers).status_code == 400
    made = work.write(ctx(conv), "api.md", "x")
    assert made.undo
    changes = client.get(f"/api/chat/conversations/{conv}/changes").json()["changes"]
    assert [(c["path"], c["kind"], c["undone"]) for c in changes] == [("api.md", "create", False)]
    undo = f"/api/chat/conversations/{conv}/changes/{changes[0]['id']}/undo"
    assert client.post(undo, headers=headers).status_code == 204
    assert not (roots / "du-an" / "api.md").exists()
    assert client.post(undo, headers=headers).status_code == 409
    assert client.delete(url, headers=headers).status_code == 204
    assert client.get(url).json()["folder"] is None
    # Another chat that does not exist: 404, for every route.
    assert client.get("/api/chat/conversations/nope/work-folder").status_code == 404


def test_receipt_undo_route_takes_the_change_back(
    client: TestClient, owner_secret: str, state: AppState, roots: Path, work: WorkService
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    with state.core.db.engine.connect() as conn:
        owner = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    conv = state.chat.create(owner).id
    work.pin(conv, 0, "du-an", actor="t")
    provider = FakeProvider(
        chunks=["ok"], tool=ToolCall("w1", "folder_write", {"path": "z.md", "content": "z"})
    )
    state.chat.registry.override("fake", lambda: provider)
    reply(state, owner, "ghi", provider="fake", conversation_id=conv)
    answer = state.chat.messages(owner, conv)[-1]
    url = f"/api/chat/conversations/{conv}/messages/{answer.id}/receipts/0/undo"
    assert (roots / "du-an" / "z.md").exists()
    assert client.post(url, headers=headers).status_code == 204
    assert not (roots / "du-an" / "z.md").exists()


def test_a_tainted_chat_has_to_ask_before_writing(state: AppState, work: WorkService) -> None:
    tools: dict[str, Any] = {t.name: t for t in state.tooling.hub.tools(Mode.FULL)}
    assert tools["folder_write"].guard_tainted
    assert tools["folder_edit"].guard_tainted
    assert tools["folder_read"].level.value == "readonly"
    result = asyncio.run(
        state.tooling.hub.call(
            ToolCall("1", "folder_write", {"path": "a.md", "content": "x"}),
            ToolContext(actor="trung", user_id=1, conversation_id="nope"),
            Mode.SAFE,
            None,
        )
    )
    assert result.status == "error"
