# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chat service, REST API, search and the WebSocket protocol."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from eve.brains.layout import CORE_ONLY_TABLES, CORE_TABLES
from eve.chat.service import InvalidChatError, fts_query, split_snippet
from eve.core.config import Settings
from eve.core.db import Database
from eve.models import metadata
from eve.providers.base import CancelToken, ToolCall
from eve.state import AppState
from tests.conftest import ORIGIN, login
from tests.fakes import FakeProvider

WS_URL = "ws://localhost/ws/chat"  # the test client otherwise sends Host: testserver


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


@pytest.fixture
def fake(state: AppState) -> FakeProvider:
    provider = FakeProvider()
    state.chat.registry.override("fake", lambda: provider)
    return provider


async def _reply(state: AppState, user_id: int, text: str, **kw: Any) -> list[dict[str, Any]]:
    return [e async for e in state.chat.reply(user_id, text, **kw)]


def reply(state: AppState, user_id: int, text: str, **kw: Any) -> list[dict[str, Any]]:
    return asyncio.run(_reply(state, user_id, text, **kw))


# -- schema ----------------------------------------------------------------------------------


def _schema_diff(database: Database, keep: Callable[[str], bool]) -> list[Any]:
    def include(obj: Any, name: str | None, type_: str, *_: Any) -> bool:
        table = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", None)
        return table is None or keep(table)

    with database.engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"include_object": include})
        diff = compare_metadata(context, metadata)
    return [d for d in diff if "fts" not in str(d)]


def test_migration_matches_models(db: Database, state: AppState) -> None:
    # Two trees (ADR 0012): the core database and each Brain's own database.
    assert _schema_diff(db, lambda table: table in CORE_TABLES) == []
    assert _schema_diff(state.db, lambda table: table not in CORE_ONLY_TABLES) == []


# -- service ---------------------------------------------------------------------------------


def test_reply_stores_both_turns(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    events = reply(state, owner_id, "  Chào Eve, hôm nay thế nào?  ", provider="fake")
    kinds = [e["type"] for e in events]
    assert kinds == ["start", "delta", "delta", "done"]
    start, done = events[0], events[-1]
    assert start["title"] == "Chào Eve, hôm nay thế nào?"
    assert done["usage"] == {"input_tokens": 10, "output_tokens": 2, "estimated": False}
    cid = start["conversation_id"]
    msgs = state.chat.messages(owner_id, cid)
    assert [(m.role, m.content, m.status) for m in msgs] == [
        ("user", "Chào Eve, hôm nay thế nào?", "complete"),
        ("assistant", "Xin chào", "complete"),
    ]
    assert msgs[1].provider == "fake"
    assert "Eve" in str(fake.requests[0].system)

    reply(state, owner_id, "Câu thứ hai", conversation_id=cid)
    second = fake.requests[1]
    assert [m.content for m in second.messages] == [
        "Chào Eve, hôm nay thế nào?",
        "Xin chào",
        "Câu thứ hai",
    ]


def test_reply_validation(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "   ", provider="fake")
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "x" * (state.settings.chat_max_message_chars + 1), provider="fake")
    with pytest.raises(InvalidChatError):
        reply(state, owner_id, "hi", provider="unknown")


def test_provider_error_is_stored_and_audited(state: AppState, owner_id: int) -> None:
    state.chat.registry.override("fake", lambda: FakeProvider(chunks=["part"], fail=True))
    events = reply(state, owner_id, "hello", provider="fake")
    assert events[-1] == {
        "type": "error",
        "code": "provider_error",
        "message": "fake failure",
        "kind": "other",
    }
    msgs = state.chat.messages(owner_id, events[0]["conversation_id"])
    assert (msgs[-1].status, msgs[-1].content) == ("error", "part")
    assert msgs[-1].meta == {"error": "provider_error", "error_kind": "other"}
    with state.core.db.engine.connect() as conn:
        actions = [r[0] for r in conn.exec_driver_sql("SELECT action FROM audit_events")]
    assert "chat.provider_error" in actions


def test_unconfigured_provider_reports_error(state: AppState, owner_id: int) -> None:
    events = reply(state, owner_id, "hello", provider="anthropic")
    assert events[-1]["code"] == "provider_unavailable"
    msgs = state.chat.messages(owner_id, events[0]["conversation_id"])
    assert (msgs[-1].status, msgs[-1].content, msgs[-1].meta) == (
        "error",
        "",
        {"error": "provider_unavailable"},
    )


def test_tool_call_is_reported(state: AppState, owner_id: int) -> None:
    state.chat.registry.override("fake", lambda: FakeProvider(tool=ToolCall("1", "web", {})))
    events = reply(state, owner_id, "hi", provider="fake")
    calls = [e for e in events if e["type"] == "tool_call"]
    results = [e for e in events if e["type"] == "tool_result"]
    assert calls[0]["name"] == "web"
    assert results[0]["status"] == "denied"  # unknown tool: the Hub refuses it
    assert events[-1]["type"] == "done"


def test_cancel_marks_message(state: AppState, owner_id: int) -> None:
    state.chat.registry.override("fake", lambda: FakeProvider(chunks=["a"] * 100, delay=0.01))

    async def scenario() -> list[dict[str, Any]]:
        cancel = CancelToken()
        out = []
        async for event in state.chat.reply(owner_id, "go", provider="fake", cancel=cancel):
            out.append(event)
            if event["type"] == "delta":
                cancel.cancel()
        return out

    events = asyncio.run(scenario())
    assert events[-1]["status"] == "cancelled"


def test_compaction_summarizes_old_turns(state: AppState, owner_id: int) -> None:
    provider = FakeProvider(chunks=["tóm tắt cũ"], context_window=12_000)
    state.chat.registry.override("fake", lambda: provider)
    state.settings.chat_max_output_tokens = 2000
    state.settings.chat_context_budget_tokens = 4000
    cid: str | None = None
    events: list[dict[str, Any]] = []
    for i in range(30):
        events = reply(
            state,
            owner_id,
            f"câu hỏi {i} " + "nội dung " * 60,
            provider="fake",
            conversation_id=cid,
        )
        cid = events[0]["conversation_id"]
    assert cid is not None
    assert state.chat.get(owner_id, cid).has_summary
    last = provider.requests[-1]
    assert "earlier_conversation_summary" in str(last.system)
    assert len(last.messages) < 60
    assert state.chat.message_count(cid) == 60


def test_compact_now_keeps_the_last_two_messages(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    events = reply(state, owner_id, "một", provider="fake")
    cid = events[0]["conversation_id"]
    assert state.chat.get(owner_id, cid).has_summary is False
    reply(state, owner_id, "hai", provider="fake", conversation_id=cid)
    result = asyncio.run(state.chat.compact(owner_id, cid))
    assert result["summarized"] == 2
    assert result["kept"] == 2
    assert state.chat.get(owner_id, cid).has_summary
    again = asyncio.run(state.chat.compact(owner_id, cid))
    assert again["summarized"] == 0
    reply(state, owner_id, "ba", provider="fake", conversation_id=cid)
    last = fake.requests[-1]
    assert "earlier_conversation_summary" in str(last.system)
    assert [m.content for m in last.messages][-1] == "ba"
    assert len(last.messages) == 3
    with pytest.raises(Exception, match="not found"):
        asyncio.run(state.chat.compact(owner_id + 1, cid))


def test_usage_counts_today_and_all(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    reply(state, owner_id, "một", provider="fake")
    reply(state, owner_id, "hai", provider="fake")
    usage = state.chat.usage(owner_id, None)
    assert usage["total"]["turns"] == 2
    assert usage["total"]["input"] + usage["total"]["output"] > 0
    assert usage["models"]
    future = state.chat.usage(owner_id, datetime.now(UTC) + timedelta(days=1))
    assert future["today"]["turns"] == 0
    assert future["total"]["turns"] == 2
    assert state.chat.usage(owner_id + 1, None)["total"]["turns"] == 0


def test_context_hook(state: AppState, owner_id: int, fake: FakeProvider) -> None:
    state.chat.context_hook = lambda q, **_: f"\n<memory>{q[:5]}</memory>"
    reply(state, owner_id, "Nhớ giúp em", provider="fake")
    assert "<memory>Nhớ g</memory>" in str(fake.requests[0].system)


def test_conversation_crud_and_ownership(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    conv = state.chat.create(owner_id, provider="fake", title="Kế hoạch")
    assert state.chat.conversations(owner_id)[0].id == conv.id
    updated = state.chat.update(owner_id, conv.id, title=" Mới ", model="m2")
    assert (updated.title, updated.model) == ("Mới", "m2")
    switched = state.chat.update(owner_id, conv.id, provider="ollama")
    assert (switched.provider, switched.model) == ("ollama", None)
    with pytest.raises(Exception, match="not found"):
        state.chat.get(owner_id + 1, conv.id)
    state.chat.delete(owner_id, conv.id, actor="trung")
    assert state.chat.conversations(owner_id) == []


# -- search ----------------------------------------------------------------------------------


def test_fts_query_is_safe() -> None:
    assert fts_query('nhà OR "x" NEAR(a) *') == '"nhà"* AND "OR"* AND "x"* AND "NEAR"* AND "a"*'
    assert fts_query("!!!") is None
    # A plain "d" also looks for "đ" (QA2-010); the typed words stay quoted.
    assert fts_query("doan") == '("doan"* OR "đoan"*)'
    assert fts_query("Da dd") == '("Da"* OR "Đa"*) AND ("dd"* OR "đd"* OR "đđ"*)'


def test_search_finds_d_with_stroke_typed_without_it(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    """QA2-010: "doan", "duong dan", "da sua" found nothing although "hien thi" worked."""
    reply(state, owner_id, "Xem đoạn 3 của đường dẫn, chữ đậm, mục ĐÃ SỬA", provider="fake")
    reply(state, owner_id, "Danh sách dự án cần hiển thị", provider="fake")
    for typed in ("doan", "duong dan", "dam", "da sua", "đoạn", "Đường Dẫn"):
        hits = state.chat.search(owner_id, typed)
        assert len(hits) == 1, typed
        assert "đoạn 3" in "".join(text for text, _ in hits[0].snippet)
    assert len(state.chat.search(owner_id, "danh sach du an")) == 1
    assert state.chat.search(owner_id, "doan khong co") == []


def test_split_snippet() -> None:
    assert split_snippet("a \x02b\x03 c") == [("a ", False), ("b", True), (" c", False)]


def test_search_finds_without_diacritics(
    state: AppState, owner_id: int, fake: FakeProvider
) -> None:
    reply(state, owner_id, "Lịch họp với nhà cung cấp Synology tuần sau", provider="fake")
    reply(state, owner_id, "Cấu hình FortiGate policy", provider="fake")
    hits = state.chat.search(owner_id, "nha cung")
    assert len(hits) == 1
    assert hits[0].role == "user"
    assert any(match for _, match in hits[0].snippet)
    assert state.chat.search(owner_id, "fortigate")[0].conversation_title.startswith("Cấu hình")
    assert state.chat.search(owner_id, 'OR "') == []
    assert state.chat.search(owner_id + 1, "fortigate") == []
    conv = hits[0].conversation_id
    state.chat.delete(owner_id, conv, actor="trung")
    assert state.chat.search(owner_id, "synology") == []


def test_search_like_fallback(
    state: AppState, owner_id: int, fake: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply(state, owner_id, "Backup 100% xong", provider="fake")
    monkeypatch.setattr(state.db.engine.dialect, "name", "postgresql")
    hits = state.chat.search(owner_id, "backup 100")
    assert len(hits) == 1
    assert state.chat.search(owner_id, "...") == []


# -- REST ------------------------------------------------------------------------------------


def test_rest_api(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    assert client.get("/api/models").status_code == 401
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}

    providers = client.get("/api/models").json()
    # MAIN is the first connected card in the order of use; only the fake one is (EVE-100).
    assert providers["default"] == "fake"
    assert providers["order"] == ["fake"]
    assert "fake" in [e["id"] for e in providers["providers"]]
    by_id = {e["id"]: e for e in providers["providers"]}
    # Cards that map Effort to a thinking setting: all but the two gateways, Ollama Cloud, Muse.
    assert [k for k, e in by_id.items() if not e["effort"]] == [
        "ollama_cloud",
        "muse",
        "openai_compat",
        "anthropic_compat",
        "fake",
    ]
    assert all(
        "key" not in str(e).lower() or "secret set" in str(e) for e in providers["providers"]
    )

    assert client.post("/api/chat/conversations", json={"provider": "fake"}).status_code == 403
    created = client.post(
        "/api/chat/conversations", json={"provider": "fake", "title": "T"}, headers=headers
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    assert client.get("/api/chat/conversations").json()[0]["id"] == cid
    assert client.get(f"/api/chat/conversations/{cid}").json()["title"] == "T"
    patched = client.patch(f"/api/chat/conversations/{cid}", json={"title": "T2"}, headers=headers)
    assert patched.json()["title"] == "T2"
    assert client.get(f"/api/chat/conversations/{cid}/messages").json() == []
    assert client.get("/api/chat/search", params={"q": "abc"}).json() == []
    assert client.get("/api/chat/conversations/nope").status_code == 404
    compacted = client.post(f"/api/chat/conversations/{cid}/compact", headers=headers)
    assert compacted.json() == {"summarized": 0, "kept": 0, "model": None}
    assert client.post(f"/api/chat/conversations/{cid}/compact").status_code == 403
    usage = client.get("/api/chat/usage", params={"since": "2026-12-05T00:00:00+07:00"})
    assert usage.json()["total"]["turns"] == 0
    assert client.delete(f"/api/chat/conversations/{cid}", headers=headers).status_code == 204

    rec = client.get("/api/models/ollama/recommendation", params={"gpu_vram_gb": 16}).json()
    assert rec["tier"] == "recommended"
    assert client.get("/api/models/ollama/models").status_code == 503


# -- WebSocket -------------------------------------------------------------------------------


def ws_headers(client: TestClient) -> dict[str, str]:
    cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
    return {"Origin": ORIGIN, "Cookie": cookie}


def test_ws_requires_session(client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(WS_URL, headers={"Origin": ORIGIN}) as ws,
    ):
        ws.receive_text()


def test_ws_rejects_bad_origin(client: TestClient, owner_secret: str) -> None:
    login(client, owner_secret)
    headers = ws_headers(client) | {"Origin": "https://evil.example"}
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(WS_URL, headers=headers) as ws,
    ):
        ws.receive_text()


def test_ws_requires_csrf_hello(client: TestClient, owner_secret: str) -> None:
    login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": "wrong"})
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 1008


@pytest.mark.parametrize("hello", ["[" * 50_000, "9" * 5_000, "{"])
def test_ws_hello_that_cannot_be_read(client: TestClient, owner_secret: str, hello: str) -> None:
    """RSEC-02: very deep JSON dropped the socket with a traceback."""
    login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_text(hello)
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 1008


def test_ws_chat_flow(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        for unreadable in ("not json", "[" * 50_000, "9" * 5_000):
            ws.send_text(unreadable)
            assert ws.receive_json()["code"] == "bad_frame"
        ws.send_json(["list"])
        assert ws.receive_json()["code"] == "bad_frame"
        ws.send_json({"type": "nope"})
        assert ws.receive_json()["code"] == "bad_frame"
        ws.send_json({"type": "cancel"})
        ws.send_json({"type": "send", "text": "Xin chào Eve", "provider": "fake"})
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] in {"done", "error"}:
                break
        assert [e["type"] for e in events] == ["start", "delta", "delta", "done"]
        assert fake.requests[-1].effort is None
        # The Effort slider's level reaches the provider; an unknown level is refused (M9 PR4).
        ws.send_json({"type": "send", "text": "Kỹ hơn", "provider": "fake", "effort": "ultra"})
        while ws.receive_json()["type"] not in {"done", "error"}:
            pass
        assert fake.requests[-1].effort == "ultra"
        # An empty provider unpins the chat: it follows the order of use again (D2).
        conv = next(e for e in events if e["type"] == "start")["conversation_id"]
        ws.send_json(
            {"type": "send", "text": "Theo thứ tự", "conversation_id": conv, "provider": ""}
        )
        start = ws.receive_json()
        assert (start["type"], start["provider"]) == ("start", None)
        while ws.receive_json()["type"] not in {"done", "error"}:
            pass
        ws.send_json({"type": "send", "text": "x", "provider": "fake", "effort": "max"})
        assert ws.receive_json()["code"] == "bad_frame"
        ws.send_json({"type": "send", "text": "", "provider": "fake"})
        assert ws.receive_json()["code"] == "invalid_chat"
        ws.send_text("x" * (state.settings.chat_max_message_chars * 4 + 5000))
        assert ws.receive_json()["code"] == "frame_too_large"


def test_ws_left_or_fed_bytes_ends_without_an_error(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    """A tab closed before its hello (SEC1-01), a binary frame before or after it (DEV1-05)."""
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)):
        pass
    for hello, code in ((False, 1008), (True, 1003)):
        with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
            if hello:
                ws.send_json({"type": "hello", "csrf": csrf})
                assert ws.receive_json()["type"] == "ready"
            ws.send_bytes(b"\x00\x01")
            with pytest.raises(WebSocketDisconnect) as info:
                ws.receive_json()
        assert info.value.code == code


def test_ws_busy_and_rate_limit(client: TestClient, state: AppState, owner_secret: str) -> None:
    state.chat.registry.override("fake", lambda: FakeProvider(chunks=["a"] * 30, delay=0.02))
    state.chat_limiter.limit = 1
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json({"type": "send", "text": "one", "provider": "fake"})
        ws.send_json({"type": "send", "text": "two", "provider": "fake"})
        seen = []
        while True:
            event = ws.receive_json()
            seen.append(event)
            if event.get("code") == "busy":
                ws.send_json({"type": "cancel"})
            if event["type"] == "done":
                break
        assert any(e.get("code") == "busy" for e in seen)
        assert seen[-1]["status"] == "cancelled"
        ws.send_json({"type": "send", "text": "three", "provider": "fake"})
        assert ws.receive_json()["code"] == "rate_limited"


def test_ws_session_revoked(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
        ws.send_json({"type": "send", "text": "hi", "provider": "fake"})
        assert ws.receive_json()["code"] == "unauthenticated"
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4401


def test_settings_defaults() -> None:
    settings = Settings(env="test")
    assert settings.anthropic_model == "claude-opus-5-5"
    assert settings.ollama_base_url is None


def test_ws_session_locked(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        assert client.post("/api/auth/lock", headers={"X-CSRF-Token": csrf}).status_code == 204
        ws.send_json({"type": "send", "text": "hi", "provider": "fake"})
        assert ws.receive_json()["code"] == "session_locked"
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4423


def test_ws_confirm_after_lock_closes(
    client: TestClient, state: AppState, owner_secret: str, fake: FakeProvider
) -> None:
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        assert client.post("/api/auth/lock", headers={"X-CSRF-Token": csrf}).status_code == 204
        ws.send_json({"type": "confirm", "id": "x", "decision": "allow"})
        assert ws.receive_json()["code"] == "session_locked"
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
    assert info.value.code == 4423


def test_ws_connect_while_locked(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    client.post("/api/auth/lock", headers={"X-CSRF-Token": csrf})
    with (
        client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws,
        pytest.raises(WebSocketDisconnect) as info,
    ):
        ws.receive_json()
    assert info.value.code == 4423


def test_provider_error_keeps_the_providers_reason(state: AppState, owner_id: int) -> None:
    """M12: a failed answer says why (kind, HTTP status, the provider's words), not a bare "lỗi"."""
    from eve.providers.base import ProviderError

    class Refusing(FakeProvider):
        async def _stream(self, request):  # type: ignore[no-untyped-def]
            error = ProviderError("ChatGPT returned HTTP 400", status=400, kind="model")
            error.detail = "The 'gpt-5.4' model is not supported when using Codex"
            raise error
            yield  # pragma: no cover

    state.chat.registry.override("fake", lambda: Refusing(chunks=[]))
    events = reply(state, owner_id, "hello", provider="fake")
    assert events[-1]["kind"] == "model"
    assert events[-1]["status"] == 400
    assert events[-1]["detail"].startswith("The 'gpt-5.4' model")
    msgs = state.chat.messages(owner_id, events[0]["conversation_id"])
    assert msgs[-1].meta == {
        "error": "provider_error",
        "error_kind": "model",
        "error_status": 400,
        "error_detail": "The 'gpt-5.4' model is not supported when using Codex",
    }
    with state.core.db.engine.connect() as conn:
        rows = [
            r[0]
            for r in conn.exec_driver_sql(
                "SELECT details FROM audit_events WHERE action = 'chat.provider_error'"
            )
        ]
    # The audit keeps the kind and the status, never the provider's words.
    assert rows
    assert "gpt-5.4" not in rows[-1]
    assert "model" in rows[-1]
