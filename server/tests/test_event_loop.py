# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""No database work on the event loop where every answer waits for it (DEV1-07), and how many
statements the busiest pages take (DEV1-02, DEV1-08)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_account_profile import png
from tests.test_agents import make_agent
from tests.test_chat import owner_id, reply

__all__ = ["owner_id"]


class Seen:
    def __init__(self) -> None:
        self.all: list[str] = []
        self.on_loop: list[str] = []


@pytest.fixture
def statements() -> Iterator[Seen]:
    seen = Seen()

    def note(_c: Any, _cur: Any, statement: str, *_: Any) -> None:
        seen.all.append(statement)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        seen.on_loop.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    yield seen
    event.remove(Engine, "before_cursor_execute", note)


def test_a_chat_turn_reads_nothing_on_the_loop(
    state: AppState, owner_id: int, statements: Seen
) -> None:
    state.chat.registry.override("fake", FakeProvider)
    reply(state, owner_id, "xin chào", provider="fake")
    assert statements.all
    assert statements.on_loop == []


def test_uploads_write_nothing_on_the_loop(
    client: TestClient, state: AppState, owner_secret: str, statements: Seen
) -> None:
    state.init_vault()
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    slug = make_agent(state)
    package = client.get(f"/api/agents/{slug}/export").content
    picture = headers | {"Content-Type": "image/png"}
    statements.on_loop.clear()
    assert client.put("/api/auth/avatar", content=png(), headers=picture).status_code == 200
    path = f"/api/agents/{slug}/avatar"
    assert client.put(path, content=png(), headers=picture).status_code == 200
    state.agents.delete(slug, actor="t")
    for path in ("/api/agents/import/preview", "/api/agents/import"):
        assert client.post(path, content=package, headers=headers).status_code in (200, 201)
    assert state.agents.exists(slug)
    assert statements.on_loop == []


@pytest.mark.parametrize(("path", "most"), [("/api/models/page", 6), ("/api/approvals", 5)])
def test_a_page_is_read_in_a_few_statements(
    client: TestClient, owner_secret: str, statements: Seen, path: str, most: int
) -> None:
    login(client, owner_secret)
    client.get(path)
    statements.all.clear()
    assert client.get(path).status_code == 200
    assert len(statements.all) <= most, statements.all
