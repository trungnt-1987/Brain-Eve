# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What the Overview screen needs from the server (M9 PR3): the saved layout, when notes
changed, and channels whose polling keeps failing."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.auth.models import User
from eve.channels.service import PollState
from eve.state import AppState
from tests.conftest import login
from tests.test_channels import Recorder, set_secrets

DEFAULT = [
    {"id": "todo", "span": 7, "hidden": False},
    {"id": "reminders", "span": 5, "hidden": False},
    {"id": "bots", "span": 7, "hidden": False},
    {"id": "system", "span": 5, "hidden": False},
    {"id": "notes", "span": 12, "hidden": True},
]

EMPTY = {"version": 1, "overview": None, "overview_parts": None}


def test_layout_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/auth/layout").status_code == 401
    assert client.put("/api/auth/layout", json={"overview": DEFAULT}).status_code in (401, 403)


def test_layout_round_trip(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    assert client.get("/api/auth/layout").json() == EMPTY
    saved = client.put(
        "/api/auth/layout", json={"overview": DEFAULT}, headers={"X-CSRF-Token": csrf}
    )
    assert saved.status_code == 200, saved.text
    # A card without a height is as tall as its content needs.
    assert client.get("/api/auth/layout").json()["overview"] == [
        {**c, "rows": None} for c in DEFAULT
    ]


@pytest.mark.parametrize(
    "overview",
    [
        [{"id": "todo", "span": 7}, {"id": "todo", "span": 5}],  # twice
        [{"id": "weather", "span": 7}],  # unknown card
        [{"id": "todo", "span": 2}],  # too narrow
        [{"id": "todo", "span": 13}],  # wider than twelve twelfths
        [{"id": "todo", "span": 7.5}],  # not a whole column
        [{"id": "todo", "span": "7"}],  # not a number
        [{"id": "todo", "span": 7, "rows": 5}],  # version 1 has no heights
        [{"id": "todo", "span": 7, "hidden": "yes"}],  # not a bool
        [{"id": "todo", "span": 7, "hidden": 1}],  # not a bool
        [{"id": "todo", "span": 7, "html": "<b>x</b>"}],  # extra field
        [{"id": "todo", "span": 7}] * 11,  # too many
    ],
)
def test_layout_rejects_unknown_shapes(
    client: TestClient, owner_secret: str, overview: list[dict[str, object]]
) -> None:
    csrf = login(client, owner_secret)
    response = client.put(
        "/api/auth/layout", json={"overview": overview}, headers={"X-CSRF-Token": csrf}
    )
    assert response.status_code == 422


def test_layout_keeps_square_grid_sizes_and_parts(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    body = {
        "version": 2,
        "overview": [
            {"id": "todo", "span": 6, "hidden": False, "rows": 5},
            {"id": "notes", "span": 24, "hidden": False},
        ],
        "overview_parts": {"greeting": False, "ask": True},
    }
    saved = client.put("/api/auth/layout", json=body, headers={"X-CSRF-Token": csrf})
    assert saved.status_code == 200, saved.text
    got = client.get("/api/auth/layout").json()
    assert got["version"] == 2
    assert got["overview"] == [{"rows": None, **c} for c in body["overview"]]
    assert got["overview_parts"] == body["overview_parts"]


@pytest.mark.parametrize(
    "card",
    [
        {"id": "todo", "span": 5},  # narrower than a quarter
        {"id": "todo", "span": 25},  # wider than the grid
        {"id": "todo", "span": 8, "rows": 2},  # too short
        {"id": "todo", "span": 8, "rows": 41},  # too tall
        {"id": "todo", "span": 8, "rows": 4.5},  # not a whole cell
    ],
)
def test_layout_v2_rejects_sizes_out_of_range(
    client: TestClient, owner_secret: str, card: dict[str, object]
) -> None:
    csrf = login(client, owner_secret)
    response = client.put(
        "/api/auth/layout",
        json={"version": 2, "overview": [card]},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"overview_parts": {"greeting": True, "weather": True}},  # unknown part
        {"overview_parts": {"greeting": "off"}},  # not a bool
        {"version": True},  # not a version number
        {"version": 3},  # unknown version
    ],
)
def test_layout_rejects_unknown_parts(
    client: TestClient, owner_secret: str, body: dict[str, object]
) -> None:
    csrf = login(client, owner_secret)
    response = client.put("/api/auth/layout", json=body, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 422


def test_layout_rejects_extra_sections(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    response = client.put(
        "/api/auth/layout", json={"script": "alert(1)"}, headers={"X-CSRF-Token": csrf}
    )
    assert response.status_code == 422


def test_broken_stored_layout_falls_back_to_default(
    client: TestClient, owner_secret: str, state: AppState
) -> None:
    login(client, owner_secret)
    with state.core.db.session() as session:
        for user in session.query(User).all():
            user.ui_layout = '{"overview": [{"id": "gone", "span": 7}]}'
    assert client.get("/api/auth/layout").json() == EMPTY


def test_note_list_says_when_each_note_changed(client: TestClient, owner_secret: str) -> None:
    csrf = login(client, owner_secret)
    client.put("/api/brain/notes/notes/a.md", json={"body": "x"}, headers={"X-CSRF-Token": csrf})
    listed = {n["path"]: n for n in client.get("/api/brain/notes").json()}
    assert listed["notes/a.md"]["modified_at"]


def test_channel_view_counts_failed_polls(state: AppState) -> None:
    state.settings.channel_polling = True
    state.settings.public_url = None
    recorder = Recorder(lambda _: httpx.Response(401, json={"ok": False}))
    for adapter in state.channels.adapters.values():
        adapter._transport = recorder.transport
    set_secrets(state, "telegram", bot_token="123:abc")
    state.channels.set_enabled("telegram", True, actor="t")
    poll = PollState()
    state.channels._poll_states["telegram"] = poll
    assert state.channels.get("telegram").poll_failures == 0
    asyncio.run(state.channels.poll_once("telegram", poll))
    asyncio.run(state.channels.poll_once("telegram", poll))
    assert state.channels.get("telegram").poll_failures == 2
    state.channels.set_enabled("telegram", False, actor="t")
    asyncio.run(state.channels.poll_once("telegram", poll))
    assert state.channels.get("telegram").poll_failures == 0
