# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The tool ``document_create`` (v0.1.35). No network: Google Drive is a mock transport."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from eve.chatbots.runtime import NEVER
from eve.documents.models import GoogleDocMade
from eve.documents.tool import TOOL_NAME
from eve.mcp.types import ConfirmDecision, ConfirmRequest, Level, Mode, ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.fake_drive import Drive
from tests.test_gworkspace import connect, run

CTX = ToolContext(actor="trung", user_id=1, conversation_id="doc1")
TEXT = "# Thư mời\n\nKính gửi **anh Nam**,\n\n- Một\n- Hai\n"


def call(state: AppState, mode: Mode = Mode.SAFE, confirm: Any = None, **args: Any) -> Any:
    ctx = args.pop("ctx", CTX)
    return asyncio.run(state.tooling.hub.call(ToolCall("1", TOOL_NAME, args), ctx, mode, confirm))


def test_the_tool_is_there_and_never_for_a_customer_bot(state: AppState) -> None:
    tool = state.tooling.hub.find(TOOL_NAME)
    assert tool is not None
    assert tool.level is Level.SAFE
    assert tool.egress
    assert TOOL_NAME in NEVER


def test_a_doc_comes_back_with_its_link_and_is_remembered(state: AppState, drive: Drive) -> None:
    connect(state.google)
    out = call(state, content=TEXT, template="thu")
    assert out.status == "ok"
    url = f"https://docs.google.com/document/d/{'D' * 30}/edit?usp=sharing"
    assert url in out.text
    assert out.receipt is not None
    assert out.receipt.link == {"title": "Thư mời", "url": url}
    assert out.receipt.label == "Đã tạo Google Doc «Thư mời»"
    with state.db.session() as session:
        rows = session.scalars(select(GoogleDocMade)).all()
        assert [(r.file_id, r.title, r.account, r.shared) for r in rows] == [
            ("D" * 30, "Thư mời", "chu@example.com", True)
        ]
    upload = next(r for r in drive.requests if r.url.path.startswith("/upload/"))
    html = upload.content.decode()
    assert "Kính gửi" in html
    assert "<b>anh Nam</b>" in html


def test_an_own_title_and_a_private_doc(state: AppState, drive: Drive) -> None:
    connect(state.google)
    out = call(state, content=TEXT, title="  Mô tả   công việc ", share="private")
    assert out.status == "ok"
    assert out.receipt is not None
    assert out.receipt.link is not None
    assert out.receipt.link["title"] == "Mô tả công việc"
    assert "private" in out.text
    assert not [r for r in drive.requests if r.url.path.endswith("/permissions")]


def test_text_from_the_model_is_written_as_text_not_as_html(state: AppState, drive: Drive) -> None:
    connect(state.google)
    call(state, content="<script>alert(1)</script> [x](javascript:alert(1))")
    upload = next(r for r in drive.requests if r.url.path.startswith("/upload/"))
    html = upload.content.decode()
    assert "<script>" not in html
    assert 'href="javascript' not in html


def test_without_google_the_answer_gets_the_way_to_connect(state: AppState, drive: Drive) -> None:
    out = call(state, content=TEXT)
    assert out.status == "error"
    assert "Kết nối MCP > Đang kết nối > Google Workspace" in out.text
    assert not drive.requests


@pytest.mark.parametrize(
    "args",
    [
        {"content": ""},
        {"content": "   "},
        {"content": 5},
        {"content": TEXT, "template": "lạ"},
        {"content": TEXT, "share": "public_edit"},
        {"content": TEXT, "account": "khac@example.com"},
    ],
)
def test_bad_arguments_stop_before_google(
    state: AppState, drive: Drive, args: dict[str, Any]
) -> None:
    connect(state.google)
    assert call(state, **args).status in ("error", "denied")
    assert not [r for r in drive.requests if r.url.path.startswith("/upload/")]


def test_after_outside_text_only_the_owner_lets_a_doc_out(state: AppState, drive: Drive) -> None:
    """A planted instruction in a web page or a mail must not make a public document."""
    connect(state.google)
    run(state, "google__gmail_search_threads", q="a")  # third-party text now in this chat
    gmail_ctx = ToolContext(actor="trung", user_id=1, conversation_id="g1")
    asked: list[ConfirmRequest] = []

    async def owner(request: ConfirmRequest) -> ConfirmDecision:
        asked.append(request)
        return ConfirmDecision(approved=True, by_owner=True)

    assert call(state, ctx=gmail_ctx, content=TEXT).status == "denied"
    out = call(state, Mode.FULL, owner, ctx=gmail_ctx, content=TEXT)
    assert out.status == "ok"
    assert [r.tool for r in asked] == [TOOL_NAME]
    assert json.loads(asked[0].arguments)["content"].startswith("# Thư mời")


def test_the_chat_shows_the_link_under_the_answer_and_keeps_it(
    state: AppState, drive: Drive, owner_secret: str, client: TestClient
) -> None:
    """The line "Đã tạo Google Doc" carries the link, also after a reload (meta of the answer)."""
    from tests.fakes import FakeProvider
    from tests.test_chat import reply

    state.brain.init()
    connect(state.google)
    with state.core.db.engine.connect() as conn:
        user_id = int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())
    provider = FakeProvider(
        chunks=["Dạ, em đã tạo xong."],
        tool=ToolCall("t1", TOOL_NAME, {"title": "Thư mời", "content": TEXT}),
    )
    state.chat.registry.override("fake", lambda: provider)
    events = reply(state, user_id, "tạo Google Doc thư mời", provider="fake")
    receipt = next(e for e in events if e["type"] == "receipt")
    url = f"https://docs.google.com/document/d/{'D' * 30}/edit?usp=sharing"
    assert receipt["link"] == {"title": "Thư mời", "url": url}
    stored = state.chat.messages(user_id, events[-1]["conversation_id"])[-1]
    assert (stored.meta or {})["receipts"][0]["link"]["url"] == url


def test_a_title_loses_control_and_reversing_characters(state: AppState, drive: Drive) -> None:
    """SEC1-04."""
    connect(state.google)
    out = call(state, content="# JD\u202e Editor\u0000\n\nnội dung")
    assert out.status == "ok"
    with state.db.session() as session:
        title = session.scalars(select(GoogleDocMade)).one().title
    assert "\u202e" not in title
    assert "\x00" not in title


def test_more_than_twenty_docs_in_an_hour_are_refused(state: AppState, drive: Drive) -> None:
    """SEC1-07."""
    from eve.core.db import utcnow
    from eve.documents.tool import MAX_PER_HOUR

    connect(state.google)
    with state.db.session() as session:
        for n in range(MAX_PER_HOUR):
            session.add(
                GoogleDocMade(
                    file_id=f"old{n:02d}" + "x" * 20,
                    title=f"Doc {n}",
                    url="https://docs.google.com/document/d/x/edit",
                    account="chu@example.com",
                    folder="f",
                    shared=True,
                    created_at=utcnow(),
                )
            )
    before = len(drive.requests)
    out = call(state, content="# Một nữa\n\nx")
    assert out.status == "error"
    assert len(drive.requests) == before  # nothing went to Google
