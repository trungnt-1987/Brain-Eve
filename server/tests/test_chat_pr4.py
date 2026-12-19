# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chat screen redesign (M9 PR4): pinned, archived and unread chats, edit a question or ask
again, what Eve used."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.chat.service import ContextUsed, InvalidChatError
from eve.core.config import Settings
from eve.mcp.types import Level, Tool, ToolContext
from eve.providers.base import ToolCall
from eve.security.models import AuditEvent
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import WS_URL, fake, owner_id, reply, ws_headers

__all__ = ["fake", "owner_id"]


# -- pinned chats ----------------------------------------------------------------------------


def test_pinned_chats_come_first(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    old = state.chat.create(owner_id, provider="fake", title="Cũ")
    new = state.chat.create(owner_id, provider="fake", title="Mới")
    assert [c.id for c in state.chat.conversations(owner_id)] == [new.id, old.id]
    assert state.chat.update(owner_id, old.id, pinned=True).pinned is True
    assert [c.id for c in state.chat.conversations(owner_id)] == [old.id, new.id]
    assert state.chat.update(owner_id, old.id, pinned=False).pinned is False
    assert [c.id for c in state.chat.conversations(owner_id)] == [new.id, old.id]


def test_pin_over_the_api(client: TestClient, state: AppState, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    created = client.post(
        "/api/chat/conversations", json={"title": "Ghim"}, headers={"X-CSRF-Token": csrf}
    ).json()
    assert created["pinned"] is False
    patched = client.patch(
        f"/api/chat/conversations/{created['id']}",
        json={"pinned": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert patched.status_code == 200
    assert patched.json()["pinned"] is True
    assert patched.json()["title"] == "Ghim"
    listed = client.get("/api/chat/conversations").json()
    assert listed[0]["pinned"] is True
    bad = client.patch(
        f"/api/chat/conversations/{created['id']}",
        json={"pinned": "yes please"},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad.status_code in {400, 422}


# -- archived and unread chats -----------------------------------------------------------------


def test_archived_chats_leave_the_list_and_come_back(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    kept = state.chat.create(owner_id, provider="fake", title="Giữ")
    gone = state.chat.create(owner_id, provider="fake", title="Cất")
    before = state.chat.get(owner_id, gone.id).updated_at
    assert state.chat.update(owner_id, gone.id, archived=True).archived is True
    assert [c.id for c in state.chat.conversations(owner_id)] == [kept.id]
    assert [c.id for c in state.chat.conversations(owner_id, archived=True)] == [gone.id]
    # Archiving keeps the chat's place in time and its messages.
    assert state.chat.get(owner_id, gone.id).updated_at == before
    state.chat.update(owner_id, gone.id, archived=False)
    assert {c.id for c in state.chat.conversations(owner_id)} == {kept.id, gone.id}
    assert state.chat.conversations(owner_id, archived=True) == []


def test_a_finished_answer_marks_the_chat_unread(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    started = state.chat.create(owner_id, provider="fake", title="Mới")
    assert started.unread is False
    frames = reply(state, owner_id, "Chào Eve", conversation_id=started.id)
    assert frames[-1]["type"] == "done"
    assert state.chat.get(owner_id, started.id).unread is True
    assert state.chat.update(owner_id, started.id, unread=False).unread is False
    assert state.chat.update(owner_id, started.id, unread=True).unread is True


def test_archive_and_unread_over_the_api(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    created = client.post("/api/chat/conversations", json={"title": "Lưu"}, headers=headers).json()
    assert created["archived"] is False
    assert created["unread"] is False
    url = f"/api/chat/conversations/{created['id']}"
    patched = client.patch(url, json={"archived": True, "unread": True}, headers=headers)
    assert patched.status_code == 200
    assert patched.json()["archived"] is True
    assert patched.json()["unread"] is True
    assert client.get("/api/chat/conversations").json() == []
    archived = client.get("/api/chat/conversations", params={"archived": "true"}).json()
    assert [c["id"] for c in archived] == [created["id"]]
    assert client.patch(url, json={"archived": "maybe"}, headers=headers).status_code in {
        400,
        422,
    }
    # Without the CSRF token nothing changes.
    assert client.patch(url, json={"archived": False}).status_code == 403
    assert client.get(url).json()["archived"] is True


# -- edit a question / ask again ---------------------------------------------------------------


def _ids(state: AppState, owner_id: int, cid: str) -> list[tuple[int, str, str]]:
    return [(m.id, m.role, m.content) for m in state.chat.messages(owner_id, cid)]


def test_replace_from_rewrites_the_tail(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    first = reply(state, owner_id, "Câu một", provider="fake")
    cid = first[0]["conversation_id"]
    reply(state, owner_id, "Câu hai", conversation_id=cid)
    reply(state, owner_id, "Câu ba", conversation_id=cid)
    rows = _ids(state, owner_id, cid)
    assert [r[2] for r in rows] == [
        "Câu một",
        "Xin chào",
        "Câu hai",
        "Xin chào",
        "Câu ba",
        "Xin chào",
    ]
    second_question = rows[2][0]

    events = reply(
        state, owner_id, "Câu hai, sửa lại", conversation_id=cid, replace_from=second_question
    )
    assert events[0]["type"] == "start"
    after = _ids(state, owner_id, cid)
    assert [r[2] for r in after] == ["Câu một", "Xin chào", "Câu hai, sửa lại", "Xin chào"]
    # The model only saw what is left, not the removed turns.
    seen = [m.content for m in fake.requests[-1].messages]
    assert seen == ["Câu một", "Xin chào", "Câu hai, sửa lại"]
    with state.core.db.session() as session:
        audit = session.query(AuditEvent).filter_by(action="chat.truncate").one()
    assert audit.brain_id == state.brain_id
    assert audit.target == cid
    assert audit.details == {"from": second_question, "removed": 4}


def test_replace_from_must_be_a_question_of_this_chat(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    a = reply(state, owner_id, "Chat A", provider="fake")[0]["conversation_id"]
    b = reply(state, owner_id, "Chat B", provider="fake")[0]["conversation_id"]
    a_rows = _ids(state, owner_id, a)
    answer_id = a_rows[1][0]
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "x", conversation_id=a, replace_from=answer_id)  # an answer
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "x", conversation_id=b, replace_from=a_rows[0][0])  # other chat
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "x", replace_from=a_rows[0][0])  # no chat given
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "x", conversation_id=a, replace_from=999_999)
    # Nothing was removed by the refused attempts.
    assert len(_ids(state, owner_id, a)) == 2
    assert len(_ids(state, owner_id, b)) == 2


def test_replace_from_drops_a_summary_that_covers_removed_text(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    cid = reply(state, owner_id, "Một", provider="fake")[0]["conversation_id"]
    reply(state, owner_id, "Hai", conversation_id=cid)
    rows = _ids(state, owner_id, cid)
    state.chat._save_summary(cid, "Tóm tắt có câu Hai", rows[3][0])
    assert state.chat.get(owner_id, cid).has_summary
    reply(state, owner_id, "Hai mới", conversation_id=cid, replace_from=rows[2][0])
    assert not state.chat.get(owner_id, cid).has_summary
    assert "Tóm tắt có câu Hai" not in str(fake.requests[-1].system)


def test_ws_replace_from(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    csrf = login(client, owner_secret)

    def run(ws: Any, frame: dict[str, Any]) -> list[dict[str, Any]]:
        ws.send_json(frame)
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] in {"done", "error"}:
                return events

    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        assert ws.receive_json()["type"] == "ready"
        start = run(ws, {"type": "send", "text": "Hỏi", "provider": "fake"})[0]
        cid, question = start["conversation_id"], start["user_message_id"]
        again = run(
            ws,
            {"type": "send", "text": "Hỏi lại", "conversation_id": cid, "replace_from": question},
        )
        assert again[-1]["type"] == "done"
        assert [m.content for m in state.chat.messages(1, cid)] == ["Hỏi lại", "Xin chào"]
        # Junk in replace_from is ignored, never trusted: the question is simply added.
        junk = run(
            ws, {"type": "send", "text": "Thêm", "conversation_id": cid, "replace_from": "1; DROP"}
        )
        assert junk[-1]["type"] == "done"
        assert len(state.chat.messages(1, cid)) == 4


# -- what Eve used -----------------------------------------------------------------------------


def test_context_items_are_sent_and_kept(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    items = [{"kind": "memory", "path": "memory/me.md", "title": "Về anh", "learned": False}]
    state.chat.context_hook = lambda q, **_: ContextUsed("\n<memory>x</memory>", items)
    events = reply(state, owner_id, "Chào", provider="fake")
    assert {"type": "context", "items": items} in events
    assert "<memory>x</memory>" in str(fake.requests[0].system)
    stored = state.chat.messages(owner_id, events[0]["conversation_id"])[-1]
    assert stored.meta == {"context": items}


def test_a_plain_text_hook_still_works(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    state.chat.context_hook = lambda q, **_: "\n<memory>y</memory>"
    events = reply(state, owner_id, "Chào", provider="fake")
    assert all(e["type"] != "context" for e in events)
    assert state.chat.messages(owner_id, events[0]["conversation_id"])[-1].meta is None


def test_tool_names_are_kept_without_arguments(state: AppState, owner_id: int) -> None:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        return "kết quả bí mật"

    state.tooling.hub.register(
        Tool("lookup", "lookup tool", {"type": "object"}, Level.SAFE, "builtin", handler)
    )
    provider = FakeProvider(tool=ToolCall("t1", "lookup", {"q": "mật khẩu wifi"}))
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, owner_id, "tra", provider="fake")
    stored = state.chat.messages(owner_id, events[0]["conversation_id"])[-1]
    assert stored.meta == {"tools": [{"name": "lookup", "status": "ok"}]}
    assert "mật khẩu wifi" not in str(stored.meta)
    assert "kết quả bí mật" not in str(stored.meta)


# -- level menu (M9 PR4 feedback 26/11) -------------------------------------------------------


def test_providers_list_models_fastest_first(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    login(client, owner_secret)
    providers = {e["id"]: e for e in client.get("/api/models").json()["providers"]}
    # The Claude family as ma_nguon-mau 0.758 lists it: the current one fastest first (v0.1.18
    # adds Fable 5.2 and the older ids), then the earlier generations.
    assert providers["anthropic"]["models"][:4] == [
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-fable-5-2",
    ]
    assert len(providers["anthropic"]["models"]) == 10
    assert providers["claude_code"]["models"] == providers["anthropic"]["models"]
    # The default model is always offered, even when the list leaves it out.
    assert providers["openrouter"]["models"] == ["openrouter/auto"]
    assert providers["ollama"]["models"] == [providers["ollama"]["default_model"]]
    assert providers["fake"]["models"] == [providers["fake"]["default_model"]]


def test_model_lists_from_environment_are_checked() -> None:
    settings = Settings(openai_models="gpt-5-mini, gpt-5")
    assert settings.openai_models == ["gpt-5-mini", "gpt-5"]
    with pytest.raises(ValueError, match="invalid model id"):
        Settings(gemini_models="ok, bad model")
    with pytest.raises(ValueError, match="at most 16"):
        Settings(ollama_models=",".join(f"m{i}" for i in range(17)))
