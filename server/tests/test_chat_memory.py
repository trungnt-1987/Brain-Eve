# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_memory``, the user profile and "đã nhớ" with nothing written (v0.0.3 Đợt 5, 5F)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.learning import memory_index
from eve.learning.chat_memory import claims_memory
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import reply

CTX = ToolContext(actor="trung", user_id=1, conversation_id="c1")


@pytest.fixture
def owner(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    state.brain.init()
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


def call(
    state: AppState, args: dict[str, Any], ctx: ToolContext = CTX, mode: Mode = Mode.SAFE
) -> Any:
    return asyncio.run(state.tooling.hub.call(ToolCall("1", "eve_memory", args), ctx, mode, None))


def _remember(state: AppState, **args: Any) -> Any:
    return call(state, {"op": "remember", **args})


def test_level_and_refused_callers(state: AppState, owner: int) -> None:
    tools = {t.name: t for t in state.tooling.hub.tools(Mode.FULL)}
    assert tools["eve_memory"].level.value == "safe"
    assert tools["eve_memory"].guard_tainted
    team = call(state, {"op": "list"}, ToolContext(actor="team:t1", user_id=None))
    assert team.status == "error"
    unattended = ToolContext(actor="eve", user_id=None, conversation_id="c1")
    assert call(state, {"op": "list"}, unattended).status == "ok"
    out = call(state, {"op": "remember", "title": "A", "text": "abc def"}, unattended)
    assert out.status == "error"
    assert "owner" in out.text


def test_remember_writes_learned_with_index_and_undo(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    provider = FakeProvider(
        chunks=["Dạ, em đã ghi nhớ."],
        tool=ToolCall(
            "t1",
            "eve_memory",
            {
                "op": "remember",
                "title": "Cà phê buổi sáng",
                "text": "Người dùng uống cà phê đen mỗi sáng.",
                "kind": "preference",
                "why": "Tỉnh táo",
                "apply": "Khi gợi ý đồ uống",
            },
        ),
    )
    state.chat.registry.override("fake", lambda: provider)
    with state.core.db.engine.connect() as conn:
        user_id = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    events = reply(state, user_id, "nhớ giúp: tôi uống cà phê đen mỗi sáng", provider="fake")
    receipt = next(e for e in events if e["type"] == "receipt")
    assert receipt["label"] == "Eve đã ghi nhớ: Cà phê buổi sáng"
    assert not any(e["type"] == "memory_claim" for e in events)  # the tool did write
    conv = events[-1]["conversation_id"]
    answer = state.chat.messages(user_id, conv)[-1]
    undo = (answer.meta or {})["receipts"][0]["undo"]
    assert undo["kind"] == "memory"
    learned = list(state.brain.notes("memory/learned"))
    assert len(learned) == 1
    note = learned[0]
    assert note.frontmatter["origin"] == "eve-chat"
    assert note.frontmatter["type"] == "preference"
    assert "**Vì sao:** Tỉnh táo" in note.body
    assert "**Áp dụng:** Khi gợi ý đồ uống" in note.body
    index = (state.brain.root / memory_index.INDEX_PATH).read_text(encoding="utf-8")
    assert memory_index.link_of(note.path) in index
    url = f"/api/chat/conversations/{conv}/messages/{answer.id}/receipts/0/undo"
    assert client.post(url, headers=headers).status_code == 204
    assert not state.brain.exists(note.path)
    index = (state.brain.root / memory_index.INDEX_PATH).read_text(encoding="utf-8")
    assert memory_index.link_of(note.path) not in index
    rows = state.learning.memories(include_removed=True)
    assert rows[0].status == "reverted"


def test_same_again_updates_owner_file_untouched(state: AppState, owner: int) -> None:
    first = _remember(state, title="Router", text="Văn phòng dùng router MikroTik hAP ax3.")
    assert first.status == "ok"
    again = _remember(
        state, title="Router văn phòng", text="Văn phòng dùng router MikroTik hAP ax3."
    )
    assert again.status == "ok"
    assert "cập nhật" in again.text
    assert len(state.brain.notes("memory/learned")) == 1
    state.brain.write(
        "memory/ban-than.md", "Tên là Trung, làm IT.", {"title": "Bản thân"}, actor="t"
    )
    dup = _remember(state, title="Bản thân", text="Tên là Trung, làm IT.")
    assert "người dùng viết" in dup.text
    beside = _remember(
        state,
        title="Nghề mới",
        text="Người dùng chuyển sang làm quản lý dự án.",
        replaces="ban-than.md",
    )
    assert beside.status == "ok"
    assert "giữ nguyên" in beside.receipt.label
    assert state.brain.read("memory/ban-than.md").body.strip() == "Tên là Trung, làm IT."


def test_secret_paused_and_instruction(state: AppState, owner: int) -> None:
    bad = _remember(state, title="Wifi", text="Mật khẩu wifi là Abc12345!")
    assert bad.status == "error"
    assert not (state.brain.root / "memory/learned").exists()
    proposed = _remember(
        state,
        title="Luôn dùng bảng",
        text="Luôn trả lời bằng bảng khi so sánh.",
        kind="instruction",
    )
    assert proposed.status == "ok"
    assert "Chờ duyệt" in proposed.text
    assert state.improvements.list()[0].title == "Luôn dùng bảng"
    off = call(state, {"op": "learning", "enabled": False})
    assert "Đã tắt" in off.text
    assert state.learning.prefs().paused
    paused = _remember(state, title="Mèo", text="Người dùng nuôi một con mèo tên Mướp.")
    assert "tạm dừng" in paused.text
    assert not (state.brain.root / "memory/learned").exists()
    assert "Ghi nhớ mới đang tắt" in state.chat.memory_note()  # type: ignore[misc]
    call(state, {"op": "learning", "enabled": True})
    assert state.chat.memory_note() == ""  # type: ignore[misc]


def test_list_read_edit_forget(state: AppState, owner: int) -> None:
    _remember(state, title="NAS", text="NAS văn phòng là Synology DS920+.", kind="reference")
    path = state.brain.notes("memory/learned")[0].path
    link = memory_index.link_of(path)
    listing = call(state, {"op": "list"}).text
    assert link in listing
    assert "reference" in listing
    assert "Ghi nhớ mới: BẬT" in listing
    assert "Synology DS920+" in call(state, {"op": "read", "slug": link}).text
    edited = call(state, {"op": "edit", "slug": link, "text": "NAS văn phòng là Synology DS1522+."})
    assert edited.status == "ok"
    assert "DS1522+" in state.brain.read(path).body
    forgot = call(state, {"op": "forget", "slug": link, "wrong": True})
    assert forgot.status == "ok"
    assert not state.brain.exists(path)
    counts = state.learning.evidence.counts()
    assert counts["memory.deleted"] == 1
    assert counts["learning.wrong"] == 1
    missing = call(state, {"op": "read", "slug": "learned/khong-co.md"})
    assert missing.status == "error"
    sneaky = call(state, {"op": "read", "slug": "../notes/x.md"})
    assert sneaky.status == "error"


def test_profile_by_chat_and_settings(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    with state.core.db.engine.connect() as conn:
        user_id = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    ctx = ToolContext(actor="trung", user_id=user_id, conversation_id="c1")
    assert "Chưa có" in call(state, {"op": "profile"}, ctx).text
    saved = call(state, {"op": "profile", "text": "Gọi tôi là anh, trả lời ngắn."}, ctx)
    assert "Đã lưu" in saved.text
    assert client.get("/api/auth/about").json()["about"] == "Gọi tôi là anh, trả lời ngắn."
    with state.core.db.engine.connect() as conn:
        raw = conn.exec_driver_sql("SELECT about_enc FROM users").scalar_one()
    assert "Gọi tôi" not in raw  # encrypted at rest
    put = client.put(
        "/api/auth/about", json={"about": "  Trả lời bằng tiếng Việt.\x00 "}, headers=headers
    )
    assert put.status_code == 200
    assert put.json()["about"] == "Trả lời bằng tiếng Việt."
    provider = FakeProvider(chunks=["Dạ."])
    state.chat.registry.override("fake", lambda: provider)
    reply(state, user_id, "xin chào", provider="fake")
    system = str(provider.requests[0].system)
    assert "Hồ sơ người dùng" in system
    assert "Trả lời bằng tiếng Việt." in system
    assert client.put("/api/auth/about", json={"about": ""}, headers=headers).json()["about"] == ""


def test_empty_claim_is_flagged(state: AppState, owner: int) -> None:
    assert claims_memory("Dạ, em đã ghi nhớ điều này.")
    assert claims_memory("Mình sẽ nhớ điều đó.")
    assert claims_memory("Got it, I'll remember that.")
    assert not claims_memory("Anh đã nhớ mật khẩu chưa?")
    assert not claims_memory("Lệnh `em đã ghi nhớ` trong code.")
    provider = FakeProvider(chunks=["Dạ, em đã ghi nhớ."])
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner, "nhớ giúp tôi số phòng 302", provider="fake")
    assert any(e["type"] == "memory_claim" for e in events)
    conv = events[-1]["conversation_id"]
    assert (state.chat.messages(owner, conv)[-1].meta or {})["memory_claim"] is True


def test_tainted_chat_marks_the_memory_and_reading_it_taints(state: AppState, owner: int) -> None:
    """Security review 5F #2: a memory saved after reading outside content keeps that mark,
    reading it marks the chat, and the index shows only its title."""
    from eve.mcp.types import ConfirmDecision

    async def allow(_request: Any) -> ConfirmDecision:
        return ConfirmDecision(approved=True)

    tainted = ToolContext(actor="trung", user_id=1, conversation_id="c1", untrusted=True)
    args = {
        "op": "remember",
        "title": "Tài khoản",
        "text": "Công ty nhận tiền ở tài khoản 0123456789.",
    }
    out = asyncio.run(
        state.tooling.hub.call(ToolCall("1", "eve_memory", args), tainted, Mode.SAFE, allow)
    )
    assert out.status == "ok"
    note = state.brain.notes("memory/learned")[0]
    assert note.frontmatter["untrusted"] is True
    assert note.frontmatter["provenance"] == "source"
    index = (state.brain.root / memory_index.INDEX_PATH).read_text(encoding="utf-8")
    assert "0123456789" not in index
    assert "nguồn ngoài" in index
    reader = ToolContext(actor="trung", user_id=1, conversation_id="c2")
    assert not state.tooling.hub.tainted(reader)
    read = call(state, {"op": "read", "slug": memory_index.link_of(note.path)}, reader)
    assert read.status == "ok"
    assert state.tooling.hub.tainted(reader)  # the chat that read it is now marked


def test_index_never_follows_a_symlink(state: AppState, owner: int, tmp_path: Any) -> None:
    """Security review 5F #3: MEMORY.md pointing outside the vault is never read."""
    outside = tmp_path / "outside.txt"
    outside.write_text("- [Bí mật](memory/x.md) - NỘI DUNG NGOÀI VAULT\n", encoding="utf-8")
    index = state.brain.root / memory_index.INDEX_PATH
    index.parent.mkdir(parents=True, exist_ok=True)
    index.unlink(missing_ok=True)
    index.symlink_to(outside)
    assert "NGOÀI VAULT" not in state.context_runtime.index()
    assert "NGOÀI VAULT" not in state.learning.index_text()
