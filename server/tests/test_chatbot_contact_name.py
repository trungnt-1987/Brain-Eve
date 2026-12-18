# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""v0.1.16 item 7: the owner edits the customer's name in the Hội thoại; on personal Zalo it is
the friend's alias (tên gợi nhớ), kept in step both ways."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eve.channels.base import ChannelSendError
from eve.channels.zalo_personal import ZaloAccountError, clean_alias
from eve.chatbots.names import (
    OWN_EDIT_WINS_MS,
    clean_name,
    effective_name,
    stamp_ms,
    zalo_alias_change,
)
from eve.state import AppState
from tests.conftest import login
from tests.test_chatbot_inbox import LabelZalo, row_of, zalo_chat
from tests.test_chatbots import incoming, make_bot, receive

T = 1_766_044_800_000  # 2025-12-18 08:00 UTC, in ms


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


def run(coro: Any) -> Any:
    return asyncio.run(coro)


class AliasZalo(LabelZalo):
    """A sidecar with friends' aliases: what Zalo holds and what Eve asked to change."""

    def __init__(self) -> None:
        super().__init__([])
        self.aliases: dict[str, str] = {}
        self.update_time: int | None = None
        self.fetched_at: int | None = T
        self.set_calls: list[tuple[str, str]] = []
        self.read_calls: list[tuple[str | None, bool]] = []
        self.fail: Exception | None = None
        self.not_friend: set[str] = set()

    async def account_set_alias(self, account_id: str, user_id: str, alias: str) -> str:
        if self.fail is not None:
            raise self.fail
        self.set_calls.append((user_id, alias))
        if user_id in self.not_friend:
            return "not_friend"
        if alias:
            self.aliases[user_id] = alias
        else:
            self.aliases.pop(user_id, None)
        return "done"

    async def account_aliases(
        self, account_id: str, user_id: str | None = None, *, refresh: bool = False
    ) -> dict[str, Any]:
        self.read_calls.append((user_id, refresh))
        found = {k: v for k, v in self.aliases.items() if user_id is None or k == user_id}
        return {"aliases": found, "update_time": self.update_time, "fetched_at": self.fetched_at}


# ------------------------------------------------------------------ rules
def test_clean_name_drops_control_and_format_characters() -> None:
    assert clean_name(" Lan\n\tAnh\x00 ") == "Lan Anh"
    assert clean_name("A\u202eB\u200bC\ue000") == "ABC"  # bidi override, zero width, private use
    assert clean_name("👨\u200d👩\u200d👧 nhà") == "👨\u200d👩\u200d👧 nhà"
    assert clean_name("Nguye\u0302\u0303n") == "Nguyễn"  # NFC
    assert clean_alias("x" * 80) == "x" * 60
    assert stamp_ms("1766044800") == T
    assert stamp_ms(str(T)) == T
    assert stamp_ms("") is None
    assert stamp_ms("nan") is None


def test_effective_name_owner_first_then_channel_then_title() -> None:
    assert effective_name({"name": "Zalo Lan", "name_owner": "Chị Lan"}) == "Chị Lan"
    assert effective_name({"name": "Zalo Lan"}, "t") == "Zalo Lan"
    assert effective_name({}, "Tiêu đề") == "Tiêu đề"


def test_alias_conflict_rule_last_write_wins() -> None:
    # Nothing changed on Zalo since Eve last looked: Eve's name stays.
    same = {"name_owner": "Chị Lan", "name_owner_at": T, "name_alias_seen": "Lan cũ"}
    assert zalo_alias_change(same, "Lan cũ", T + 5, T + 10) is None
    # Zalo changed after Eve's save: Zalo wins.
    won = zalo_alias_change(same, "Lan Zalo", T + 1000, T + 2000)
    assert won is not None
    assert won["name_owner"] == "Lan Zalo"
    assert won["name_owner_at"] == T + 1000
    assert won["name_sync"] == "zalo"
    # Eve's save is newer: Eve keeps its name and sends it to Zalo next round.
    kept = zalo_alias_change(same, "Lan Zalo", T - 1000, T + 2000)
    assert kept == {
        "name_alias_seen": "Lan Zalo",
        "name_sync": "pending",
        "name_sync_reason": "newer_in_eve",
        "name_sync_tries": 0,
    }
    # No time from Zalo: an edit in Eve during the last 15 minutes wins, an older one loses.
    recent = zalo_alias_change(same, "Lan Zalo", None, T + OWN_EDIT_WINS_MS - 1)
    assert recent is not None
    assert "name_owner" not in recent
    old = zalo_alias_change(same, "Lan Zalo", None, T + OWN_EDIT_WINS_MS + 1)
    assert old is not None
    assert old["name_owner"] == "Lan Zalo"
    # Never named in Eve: the alias comes in; an alias removed on Zalo clears the name.
    assert zalo_alias_change({}, "Bạn A", None, T) == {
        "name_owner": "Bạn A",
        "name_owner_at": T,
        "name_alias_seen": "Bạn A",
        "name_sync": "zalo",
        "name_sync_reason": "",
        "name_sync_tries": 0,
    }
    gone = zalo_alias_change(
        {"name_owner": "Bạn A", "name_alias_seen": "Bạn A", "name_owner_at": T}, "", T + 1, T + 2
    )
    assert gone is not None
    assert gone["name_owner"] == ""
    # Zalo already shows Eve's name: only the bookkeeping changes.
    match = zalo_alias_change({"name_owner": "X", "name_owner_at": T}, "X", None, T)
    assert match is not None
    assert match["name_sync"] == "zalo"
    assert "name_owner" not in match


# ------------------------------------------------------------------ other channels: kept in Eve
def test_name_on_telegram_is_local_and_wins_over_the_channel_name(brain: AppState) -> None:
    from eve.chatbots.store import InvalidChatbotError
    from tests.test_chatbots import Script

    brain.chat.registry.override("fake", lambda: Script(["ok"]))
    bot_id, account_id, _ = make_bot(brain)
    receive(brain, incoming(bot_id, account_id, "Alo"))
    row = row_of(brain)
    chatbots, inbox = brain.chatbots, brain.chatbots.inbox
    assert inbox.detail(row)["title"] == "Lan"
    out = run(chatbots.save_contact(row, actor="t", name="  Chị\x07 Lan\u202e VIP "))
    assert out["name"] == "Chị Lan VIP"
    assert out["name_platform"] == "Lan"
    assert out["name_sync"] == "local"
    assert out["name_sync_reason"] == "channel"
    assert out["name_saved_at"]
    assert "name_owner_at" not in out
    assert "name_alias_seen" not in out
    assert inbox.detail(row)["title"] == "Chị Lan VIP"
    assert inbox.conversations(q="vip")["total"] == 1
    assert inbox.conversations(q="lan")["total"] == 1  # the channel's name still finds it
    # The bot sees the owner's name (inside the data block, as before).
    profile = brain.chatbots.store.profile(account_id, "555")
    assert effective_name(profile) == "Chị Lan VIP"
    # Too long is refused; clearing brings the channel's name back.
    with pytest.raises(InvalidChatbotError, match="60"):
        inbox.set_contact(row, name="x" * 61)
    cleared = run(chatbots.save_contact(row, actor="t", name=""))
    assert cleared["name"] == "Lan"
    assert cleared["name_owner"] == ""
    assert inbox.detail(row)["title"] == "Lan"
    # Other fields alone leave the name alone.
    run(chatbots.save_contact(row, actor="t", name="Chị Lan"))
    run(chatbots.save_contact(row, actor="t", phone="0912345678"))
    assert inbox.name_state(row)["name"] == "Chị Lan"


# ------------------------------------------------------------------ personal Zalo: the alias
def test_zalo_save_sets_the_alias_or_says_why_not(brain: AppState) -> None:
    fake = AliasZalo()
    _, _, row = zalo_chat(brain, fake)
    chatbots = brain.chatbots
    out = run(chatbots.save_contact(row, actor="t", name="Chị Lan"))
    assert out["name_sync"] == "zalo"
    assert fake.set_calls == [("555", "Chị Lan")]
    out = run(chatbots.save_contact(row, actor="t", name=""))
    assert fake.set_calls[-1] == ("555", "")
    assert out["name"] == "Lan"
    assert out["name_sync"] == "zalo"
    fake.not_friend.add("555")
    out = run(chatbots.save_contact(row, actor="t", name="Lan bán sỉ"))
    assert (out["name"], out["name_sync"], out["name_sync_reason"]) == (
        "Lan bán sỉ",
        "local",
        "not_friend",
    )
    fake.fail = ZaloAccountError("not_allowed", 403)
    out = run(chatbots.save_contact(row, actor="t", name="Lan 2"))
    assert (out["name_sync"], out["name_sync_reason"]) == ("local", "zalo_refused")
    assert out["name"] == "Lan 2", "the name is kept in Eve whatever Zalo says"
    events = [
        e for e in brain.chatbots.store._audit.recent(50) if e.action == "chatbot.contact.name"
    ]
    assert len(events) == 4
    assert events[0].details == {"sync": "local", "reason": "zalo_refused", "cleared": False}
    assert "Lan" not in repr([e.details for e in events]), "no names in the audit log"


def test_zalo_pending_is_retried_by_the_round_then_fails(brain: AppState) -> None:
    fake = AliasZalo()
    _, account_id, row = zalo_chat(brain, fake)
    chatbots, store = brain.chatbots, brain.chatbots.store
    zalo = chatbots.zalo
    assert zalo is not None
    fake.fail = ZaloAccountError("not_logged_in", 409)
    out = run(chatbots.save_contact(row, actor="t", name="Chị Lan"))
    assert (out["name_sync"], out["name_sync_reason"]) == ("pending", "not_logged_in")
    account = store.account(account_id)
    fake.fail = None
    run(zalo.alias_round(account))
    assert fake.set_calls == [("555", "Chị Lan")]
    assert brain.chatbots.inbox.name_state(row)["name_sync"] == "zalo"
    # The sidecar unreachable three times in a row: "failed", and no more tries.
    fake.fail = ChannelSendError("down")
    run(chatbots.save_contact(row, actor="t", name="Chị Lan 2"))
    run(zalo.alias_round(account))
    assert brain.chatbots.inbox.name_state(row)["name_sync"] == "pending"
    run(zalo.alias_round(account))
    assert brain.chatbots.inbox.name_state(row)["name_sync"] == "failed"
    fake.fail = None
    run(zalo.alias_round(account))
    assert fake.set_calls == [("555", "Chị Lan")], "a failed name is not sent again by itself"


def test_zalo_alias_changes_come_into_eve(brain: AppState) -> None:
    fake = AliasZalo()
    _, account_id, row = zalo_chat(brain, fake)
    store, inbox = brain.chatbots.store, brain.chatbots.inbox
    zalo = brain.chatbots.zalo
    assert zalo is not None
    account = store.account(account_id)
    fake.aliases = {"555": "Lan\u202e Zalo", "999": "Không có chat"}
    fake.update_time = None
    assert run(zalo.alias_round(account)) == 1
    state = inbox.name_state(row)
    assert (state["name"], state["name_sync"]) == ("Lan Zalo", "zalo")
    assert store.private_profiles(account_id).keys() == {"555"}, "no profile for a stranger"
    # The owner renames in Eve (pushed); then renames again while the sidecar is down.
    run(brain.chatbots.save_contact(row, actor="t", name="Chị Lan"))
    assert fake.aliases["555"] == "Chị Lan"
    fake.fail = ChannelSendError("down")
    run(brain.chatbots.save_contact(row, actor="t", name="Chị Lan mới"))
    fake.fail = None
    # Meanwhile someone renamed on Zalo, before Eve's save: Eve's newer name wins and goes out.
    fake.aliases["555"] = "Lan trên Zalo"
    fake.update_time = int(time.time() * 1000) - 60_000
    assert run(zalo.alias_round(account)) == 0
    assert inbox.name_state(row)["name"] == "Chị Lan mới"
    assert fake.aliases["555"] == "Chị Lan mới"
    assert inbox.name_state(row)["name_sync"] == "zalo"
    # A later rename on Zalo wins.
    fake.aliases["555"] = "Lan sau cùng"
    fake.update_time = int(time.time() * 1000) + 60_000
    assert run(zalo.alias_round(account)) == 1
    assert inbox.name_state(row)["name"] == "Lan sau cùng"
    # The sidecar has not read Zalo yet: nothing is compared (an empty list is not "removed").
    fake.aliases = {}
    fake.fetched_at = None
    assert run(zalo.alias_round(account)) == 0
    assert inbox.name_state(row)["name"] == "Lan sau cùng"


def test_opening_a_conversation_reads_its_alias_at_most_once_a_minute(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    fake = AliasZalo()
    _, _, row = zalo_chat(brain, fake)
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    fake.aliases = {"555": "Chị Lan"}
    r = client.post(f"/api/chatbot-inbox/{row}/name/refresh", headers=headers)
    assert r.status_code == 200
    assert r.json()["name"] == "Chị Lan"
    assert r.json()["name_sync"] == "zalo"
    assert fake.read_calls == [("555", True)]
    r = client.post(f"/api/chatbot-inbox/{row}/name/refresh", headers=headers)
    assert r.status_code == 200
    assert fake.read_calls == [("555", True)], "debounced"
    got = client.get(f"/api/chatbot-inbox/{row}/name").json()
    assert set(got) == {
        "name", "name_owner", "name_platform", "name_sync", "name_sync_reason", "name_saved_at",
    }  # fmt: skip
    # The contact endpoint takes a name; a name too long is refused; no CSRF token, no change.
    r = client.post(f"/api/chatbot-inbox/{row}/contact", json={"name": "Lan"}, headers=headers)
    assert r.status_code == 200
    assert (r.json()["name"], r.json()["name_sync"]) == ("Lan", "zalo")
    assert fake.set_calls[-1] == ("555", "Lan")
    too_long = client.post(
        f"/api/chatbot-inbox/{row}/contact", json={"name": "x" * 61}, headers=headers
    )
    assert too_long.status_code == 422
    assert client.post(f"/api/chatbot-inbox/{row}/contact", json={"name": "y"}).status_code in (
        401,
        403,
    )
    assert client.get(f"/api/chatbot-inbox/{row}/name").json()["name"] == "Lan"
