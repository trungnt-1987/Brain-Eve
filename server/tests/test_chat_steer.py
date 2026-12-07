# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""v0.0.3 Đợt 5, 5C: words the owner adds while an answer runs (ChatGPT through Codex)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import Any

from fastapi.testclient import TestClient

from eve.providers.base import (
    Done,
    NoticeEvent,
    ProviderEvent,
    ProviderRequest,
    SteerBox,
    SteeredEvent,
    TextDelta,
    Usage,
)
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import WS_URL, ws_headers


class Steerable(FakeProvider):
    """Opens the box, waits for the owner's words, answers with them."""

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        self.requests.append(request)
        box = request.steer
        assert box is not None
        box.open = True
        yield NoticeEvent("steer_open")
        text = await asyncio.wait_for(box.get(), 5)
        yield SteeredEvent(text)
        box.open = False
        box.put_back("too late")  # came after the model stopped listening
        yield TextDelta(f"got {text}")
        yield Done(stop_reason="end_turn", usage=Usage(3, 1), model=str(request.model))


def test_steered_words_are_stored_as_the_owner_s_and_late_ones_come_back(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    state.chat.registry.override("fake", lambda: Steerable())
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        # nothing is running yet: refused, handed back
        ws.send_json({"type": "steer", "text": "early"})
        refused = ws.receive_json()
        assert refused == {"type": "steer_refused", "reason": "not_now", "text": "early"}
        ws.send_json({"type": "send", "text": "hỏi", "provider": "fake"})
        events: list[dict[str, Any]] = []
        conv_id = ""
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "start":
                conv_id = event["conversation_id"]
            if event == {"type": "notice", "code": "steer_open"}:
                # words meant for another chat never go into this answer
                ws.send_json({"type": "steer", "text": "lạc", "conversation_id": "other"})
                ws.send_json({"type": "steer", "text": "thêm ý", "conversation_id": conv_id})
            if event["type"] in {"done", "error"}:
                break
    kinds = [e["type"] for e in events]
    steered = next(e for e in events if e["type"] == "steered")
    assert steered["text"] == "thêm ý"
    assert {"type": "steer_left", "texts": ["too late"]} in events
    assert kinds.index("steered") < kinds.index("done")
    assert {"type": "steer_refused", "reason": "not_now", "text": "lạc"} in events
    conv = events[-1]["conversation_id"]
    rows = client.get(f"/api/chat/conversations/{conv}/messages").json()
    assert [(m["role"], m["content"]) for m in rows] == [
        ("user", "hỏi"),
        ("user", "thêm ý"),
        ("assistant", "got thêm ý"),
    ]
    assert rows[1]["meta"] == {"steered": True}


def test_a_card_that_takes_no_words_mid_answer_hands_them_back(
    client: TestClient, state: AppState, owner_secret: str
) -> None:
    state.chat.registry.override("fake", lambda: FakeProvider(chunks=["a"] * 20, delay=0.02))
    csrf = login(client, owner_secret)
    with client.websocket_connect(WS_URL, headers=ws_headers(client)) as ws:
        ws.send_json({"type": "hello", "csrf": csrf})
        ws.receive_json()
        ws.send_json({"type": "send", "text": "hỏi", "provider": "fake"})
        start = ws.receive_json()
        assert start["type"] == "start"
        conv_id = start["conversation_id"]
        ws.send_json({"type": "steer", "text": "x" * 5000})
        seen: list[dict[str, Any]] = []
        sent = False
        while True:
            event = ws.receive_json()
            seen.append(event)
            if event["type"] == "delta" and not sent:
                ws.send_json({"type": "steer", "text": "thêm", "conversation_id": conv_id})
                sent = True
            if event["type"] in {"done", "error"}:
                break
    refusals = [e for e in seen if e["type"] == "steer_refused"]
    assert refusals[0]["reason"] == "bad_text"
    assert {"type": "steer_refused", "reason": "not_now", "text": "thêm"} in refusals
    assert seen[-1]["type"] == "done"


def test_the_box_only_takes_words_while_open() -> None:
    box = SteerBox()
    assert not box.put("a")
    box.open = True
    assert box.put("b")
    box.put_back("c")
    assert box.drain() == ["b", "c"]
    assert box.drain() == []


def test_chatbots_ask_for_function_tools_not_codex(state: AppState) -> None:
    import inspect

    from eve.chatbots import runtime, service

    source = inspect.getsource(runtime) + inspect.getsource(service)
    assert source.count('purpose="bot"') >= 4
