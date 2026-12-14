# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A Cộng sự answers the owner on a channel (v0.1.1): the same persona turn as the web chat,
Eve by default, and Eve again when that assistant is deleted."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from eve.chat.models import Conversation
from eve.core.errors import NotFoundError
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_agents import make_agent
from tests.test_channels import Recorder, fake, pair, post_tg, recorder, telegram, tg_update
from tests.test_chat import owner_id

__all__ = ["fake", "owner_id", "recorder", "telegram"]


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


def chats(state: AppState) -> list[tuple[str | None, str]]:
    with state.db.session() as session:
        rows = session.query(Conversation).order_by(Conversation.created_at, Conversation.id)
        return [(c.persona, c.title) for c in rows]


def last_system(fake: FakeProvider) -> str:
    return fake.requests[-1].system or ""


def say(client: TestClient, path: str, update_id: int, text: str) -> None:
    assert post_tg(client, path, tg_update(update_id, text)) == 200


def test_the_chosen_assistant_answers_and_eve_stays_the_default(
    brain: AppState,
    client: TestClient,
    owner_id: int,
    telegram: str,
    fake: FakeProvider,
    recorder: Recorder,
) -> None:
    slug = make_agent(brain, name="Eve", prompt="Luôn xưng là trợ lý kỹ thuật.")
    pair(brain, client, telegram)

    say(client, telegram, 2, "chào")
    assert "trợ lý kỹ thuật" not in last_system(fake)
    assert chats(brain) == [(None, "chào")]

    brain.channels.set_agent("telegram", slug, actor="t")
    say(client, telegram, 3, "máy in lỗi")
    assert "Luôn xưng là trợ lý kỹ thuật." in last_system(fake)
    assert (f"agent:{slug}", "Telegram · máy in lỗi") in chats(brain)
    say(client, telegram, 4, "vẫn lỗi")
    assert len(chats(brain)) == 2  # the same chat goes on

    brain.channels.set_agent("telegram", None, actor="t")
    say(client, telegram, 5, "quay lại")
    assert "trợ lý kỹ thuật" not in last_system(fake)
    assert (None, "quay lại") in chats(brain)


def test_a_deleted_assistant_hands_the_channel_back_to_eve(
    brain: AppState,
    client: TestClient,
    owner_id: int,
    telegram: str,
    fake: FakeProvider,
    recorder: Recorder,
) -> None:
    slug = make_agent(brain, name="Tạm")
    pair(brain, client, telegram)
    brain.channels.set_agent("telegram", slug, actor="t")
    say(client, telegram, 2, "một")
    brain.agents.delete(slug, actor="t")

    say(client, telegram, 3, "hai")
    assert recorder.sent_texts()[-1].startswith("Cộng sự trả lời kênh này không còn nữa")
    assert brain.channels.get("telegram").agent_slug is None
    say(client, telegram, 4, "ba")
    assert not recorder.sent_texts()[-1].startswith("Cộng sự")  # told once


def test_owner_api_sets_only_an_assistant_of_this_brain(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    slug = make_agent(brain, name="Eve")
    url = "/api/channels/telegram/agent"
    assert client.put(url, json={"agent": slug}).status_code == 401
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    assert client.put(url, json={"agent": slug}, headers=headers).json()["agent_slug"] == slug
    assert client.put(url, json={"agent": "khong-co"}, headers=headers).status_code == 404
    assert client.put(url, json={"agent": "../x"}, headers=headers).status_code == 422
    assert client.put(url, json={"agent": None}, headers=headers).json()["agent_slug"] is None
    with pytest.raises(NotFoundError):
        brain.channels.set_agent("telegram", "khong-co", actor="t")


def test_a_model_without_tools_gets_the_wiki_in_the_prompt(
    brain: AppState,
    client: TestClient,
    owner_id: int,
    telegram: str,
    fake: FakeProvider,
    recorder: Recorder,
) -> None:
    brain.brain.write("wiki/may-in.md", "# Máy in\nKẹt giấy thì mở nắp sau.", actor="t")
    slug = make_agent(brain, name="Kỹ thuật")
    pair(brain, client, telegram)
    brain.channels.set_agent("telegram", slug, actor="t")

    say(client, telegram, 2, "máy in kẹt giấy")
    assert "mở nắp sau" not in last_system(fake)  # a Model with tools searches itself

    fake.supports_tools = False
    say(client, telegram, 3, "máy in vẫn kẹt giấy")
    assert "<wiki>" in last_system(fake)
    assert "mở nắp sau" in last_system(fake)

    brain.channels.set_agent("telegram", None, actor="t")
    say(client, telegram, 4, "máy in kẹt giấy")
    assert "<wiki>" not in last_system(fake)  # only for a Cộng sự
