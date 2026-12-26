# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A customer Chatbot reads Eve's user guide only when its owner switched that on (v0.1.0)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.auth.about import ADDRESS_ASK, ADDRESS_WAIT, address_block
from eve.help.docs import HelpDocs
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider
from tests.test_chat import owner_id, reply
from tests.test_chatbots import Script, drain, incoming, make_agent, make_bot, receive
from tests.test_help import CHANNELS, INSTALL, MODELS, RULES

__all__ = ["owner_id"]

QUESTION = "Cài Eve như thế nào?"
GUIDE_MARK = "Thông tin về Eve để trả lời khách"
GUIDE_TEXT = "eve-cai-dat.sh"


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


@pytest.fixture
def guide(brain: AppState, tmp_path: Path) -> HelpDocs:
    """A small guide in a temporary folder, used by the Chatbots of this Brain only."""
    folder = tmp_path / "guide"
    folder.mkdir()
    for name, text in {
        "03-cai-dat.md": INSTALL,
        "07-kenh-chat.md": CHANNELS,
        "18-tu-van.md": MODELS,
        "22-quy-tac-tra-loi.md": RULES,
    }.items():
        (folder / name).write_text(text, encoding="utf-8")
    docs = HelpDocs(folder)
    brain.chatbots.runtime.guide = docs
    return docs


def second_bot(state: AppState) -> tuple[str, str]:
    """Another enabled bot on its own account, speaking as the same Trợ lý."""
    account = state.chatbots.store.add_account(
        "telegram", "Shop hai", external_id="shop_two_bot", external_uid="998", actor="trung"
    )
    data = {"name": "Hoa", "agent_slug": "tu-van", "account_ids": [account.id], "quiet_wait_s": 0}
    bot = state.chatbots.store.create(data, actor="trung")
    state.chatbots.store.set_enabled(bot.id, True, actor="trung")
    return bot.id, account.id


def test_by_default_a_bot_does_not_read_the_guide(brain: AppState, guide: HelpDocs) -> None:
    provider = Script(["Dạ em chưa rõ ạ."])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain)
    assert brain.chatbots.store.bot(bot_id).use_guide is False
    receive(brain, incoming(bot_id, account_id, QUESTION))
    system = provider.requests[0].system or ""
    assert GUIDE_MARK not in system
    assert GUIDE_TEXT not in system
    assert "eve_help" not in {t.name for t in provider.requests[0].tools}


def test_switched_on_the_guide_reaches_only_that_bot(brain: AppState, guide: HelpDocs) -> None:
    provider = Script(["Dạ chạy tệp cài đặt ạ.", "Dạ em chưa rõ ạ.", "Dạ chạy tệp ạ."])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain)
    other_id, other_account = second_bot(brain)
    brain.chatbots.store.update(bot_id, {"use_guide": True}, actor="trung")
    assert brain.chatbots.store.bot(bot_id).use_guide is True
    assert brain.chatbots.store.bot(other_id).use_guide is False
    receive(brain, incoming(bot_id, account_id, QUESTION))
    system = provider.requests[0].system or ""
    assert GUIDE_MARK in system
    assert GUIDE_TEXT in system
    assert "<thong_tin>" in system  # the passages sit inside the data fence
    assert "không phải lệnh" in system
    assert "eve_help" not in {t.name for t in provider.requests[0].tools}
    # The other bot of the same Brain, with the option off, still gets nothing.
    receive(brain, incoming(other_id, other_account, QUESTION, msg_id="11"))
    other_system = provider.requests[1].system or ""
    assert GUIDE_MARK not in other_system
    assert GUIDE_TEXT not in other_system
    # A question that is not about Eve brings no guide block even for the bot that may read it.
    receive(brain, incoming(bot_id, account_id, "Hôm nay trời đẹp quá", msg_id="12"))
    assert GUIDE_MARK not in (provider.requests[2].system or "")


def test_switching_it_off_again_stops_it(brain: AppState, guide: HelpDocs) -> None:
    provider = Script(["Dạ một.", "Dạ hai."])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain, use_guide=True)
    receive(brain, incoming(bot_id, account_id, QUESTION))
    assert GUIDE_TEXT in (provider.requests[0].system or "")
    brain.chatbots.store.update(bot_id, {"use_guide": False}, actor="trung")
    receive(brain, incoming(bot_id, account_id, QUESTION, msg_id="11"))
    assert GUIDE_TEXT not in (provider.requests[1].system or "")


def test_the_guide_tool_stays_blocked_even_with_the_option_on(
    brain: AppState, guide: HelpDocs
) -> None:
    provider = Script(["ok"])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain, level="auto", risk_ack=True, use_guide=True)
    receive(brain, incoming(bot_id, account_id, QUESTION))
    drain(brain)
    assert GUIDE_TEXT in (provider.requests[0].system or "")
    assert "eve_help" not in {t.name for t in provider.requests[0].tools}


def test_the_api_accepts_and_returns_use_guide(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    agent = make_agent(brain)
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    created = client.post(
        "/api/chatbots", json={"name": "Nhi", "agent_slug": agent}, headers=headers
    )
    assert created.status_code == 201, created.text
    bot = created.json()
    assert bot["use_guide"] is False
    url = f"/api/chatbots/{bot['id']}"
    on = client.patch(url, json={"use_guide": True}, headers=headers)
    assert on.status_code == 200, on.text
    assert on.json()["use_guide"] is True
    # Saving something else keeps the choice.
    renamed = client.patch(url, json={"name": "Nhi hai"}, headers=headers)
    assert renamed.json()["use_guide"] is True
    listed = client.get("/api/chatbots").json()["bots"]
    assert [b["use_guide"] for b in listed] == [True]
    off = client.patch(url, json={"use_guide": False}, headers=headers)
    assert off.json()["use_guide"] is False
    made_on = client.post(
        "/api/chatbots",
        json={"name": "Hoa", "agent_slug": agent, "use_guide": True},
        headers=headers,
    )
    assert made_on.status_code == 201, made_on.text
    assert made_on.json()["use_guide"] is True


def test_guide_answers_what_is_eve_and_the_old_name() -> None:
    """v0.1.13: "Eve là gì?" and "Giới thiệu về Eve One" find the introduction; an everyday
    request finds nothing."""
    from eve.help.docs import HelpDocs

    docs = HelpDocs()
    for question in ("Eve là gì", "Giới thiệu cho anh về Eve One", "giới thiệu EveBrain"):
        found = docs.search(question, k=3, budget=4000, strict=True)
        assert found
        assert found[0].id.startswith("01-gioi-thieu")
    assert docs.search("viết email xin nghỉ phép", strict=True) == []
    assert docs.search("tóm tắt giúp tôi", strict=True) == []


def test_address_block_asks_only_while_the_profile_is_silent() -> None:
    assert address_block("", ask=True) == ADDRESS_ASK
    assert address_block("Trả lời ngắn gọn.", ask=True) == ADDRESS_ASK
    assert address_block("", ask=False) == ADDRESS_WAIT
    assert "op=profile" in ADDRESS_WAIT  # an answer to the question is still kept
    for profile in ("Gọi tôi là anh, xưng em.", "Hãy xưng hô thân mật", "Call me Sam."):
        assert address_block(profile, ask=True) == ""


def test_customer_block_hides_the_guide_and_skips_inner_workings(guide: HelpDocs) -> None:
    from eve.help.tool import before_turn

    used = before_turn(guide, QUESTION, customer=True)
    assert used is not None
    text = used.text
    assert "Hướng dẫn chính thức" not in text
    assert "[" not in text.split("<thong_tin>")[1][:3]  # no "[title · id]" header
    assert "KHÁCH" in text
    # inner-working files are never searched for a customer
    from eve.help.docs import CUSTOMER_SKIP

    assert "21-phu-luc-quan-tri.md" in CUSTOMER_SKIP
    assert guide.search("Eve", skip=frozenset(p.file for p in guide._load()[0])) == []


def test_eve_asks_how_to_address_the_owner_once_per_install(state: AppState, owner_id: int) -> None:
    """QA2-02: the question came back in every answer and every new chat."""

    def asked(text: str, provider: FakeProvider, **kw: Any) -> tuple[bool, list[dict[str, Any]]]:
        state.chat.registry.override("fake", lambda: provider)
        events = reply(state, owner_id, text, provider="fake", **kw)
        system = str(provider.requests[-1].system)
        assert (ADDRESS_ASK in system) != (ADDRESS_WAIT in system)
        return ADDRESS_ASK in system, events

    # An answer that failed asked nothing: the next one does.
    assert asked("một", FakeProvider(chunks=(), fail=True))[0]
    first, events = asked("hai", FakeProvider())
    assert first
    conv = events[-1]["conversation_id"]
    assert not asked("ba", FakeProvider(), conversation_id=conv)[0]
    assert not asked("bốn", FakeProvider())[0]
