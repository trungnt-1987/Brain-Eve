# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A chatbot sends the Google Doc links the owner allowed (v0.1.35)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from eve.chatbots import links as lk
from eve.chatbots.models import ChatbotLinkSend
from eve.chatbots.runtime import DOCS_BLOCK
from eve.core.db import utcnow
from eve.core.errors import ConflictError, NotFoundError
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import login
from tests.test_chatbots import FakeSender, Script, incoming, make_agent, receive

ID1 = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
ID2 = "2AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
ID3 = "3AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
DOC1 = f"https://docs.google.com/document/d/{ID1}/edit?usp=sharing"
DOC2 = f"https://docs.google.com/document/d/{ID2}/edit?usp=sharing"
DOC3 = f"https://docs.google.com/document/d/{ID3}/edit?usp=sharing"


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


def make_bot(
    state: AppState, channel: str = "zalo_personal", **kw: Any
) -> tuple[str, str, FakeSender]:
    agent = make_agent(state)
    account = state.chatbots.store.add_account(
        channel, "Shop", external_id="shop_1", external_uid="999", actor="trung"
    )
    data = {
        "name": "Nhi",
        "agent_slug": agent,
        "account_ids": [account.id],
        "quiet_wait_s": 0,
        "level": "auto",
        "risk_ack": True,
        "send_links": True,
    } | kw
    bot = state.chatbots.store.create(data, actor="trung")
    state.chatbots.store.set_enabled(bot.id, True, actor="trung")
    sender = FakeSender()
    state.chatbots.runtime.senders[channel] = sender
    return bot.id, account.id, sender


def ask(
    state: AppState,
    bot_id: str,
    account_id: str,
    text: str,
    channel: str = "zalo_personal",
    **kw: Any,
) -> None:
    receive(state, incoming(bot_id, account_id, text, channel=channel, **kw))


def call(link_id: int) -> ToolCall:
    return ToolCall(id="c1", name="gui_link", arguments={"id": link_id})


# -- the address ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        (DOC1, DOC1),
        (f"https://docs.google.com/document/d/{ID1}/edit", DOC1),
        (f"https://docs.google.com/document/d/{ID1}/edit?tab=t.0#heading=h.x", DOC1),
        (
            f"https://docs.google.com/spreadsheets/d/{ID1}/edit#gid=0",
            f"https://docs.google.com/spreadsheets/d/{ID1}/edit?usp=sharing",
        ),
        (
            f"https://drive.google.com/file/d/{ID1}/view?usp=drive_link",
            f"https://drive.google.com/file/d/{ID1}/view?usp=sharing",
        ),
        (
            f"https://drive.google.com/drive/folders/{ID1}",
            f"https://drive.google.com/drive/folders/{ID1}?usp=sharing",
        ),
        (f"https://docs.google.com/document/u/0/d/{ID1}/edit", DOC1),
        (
            f"https://drive.google.com/open?id={ID1}",
            f"https://drive.google.com/file/d/{ID1}/view?usp=sharing",
        ),
        (
            f"https://drive.google.com/drive/u/1/folders/{ID1}",
            f"https://drive.google.com/drive/folders/{ID1}?usp=sharing",
        ),
    ],
)
def test_a_google_address_is_rebuilt_from_its_id(address: str, expected: str) -> None:
    assert lk.parse_link(f"  {address} ") == (ID1, expected)


@pytest.mark.parametrize(
    "address",
    [
        "",
        "http://docs.google.com/document/d/" + ID1,
        "https://evil.example/document/d/" + ID1,
        "https://docs.google.com.evil.example/document/d/" + ID1,
        "https://user@docs.google.com/document/d/" + ID1,
        "https://docs.google.com:8443/document/d/" + ID1,
        "https://docs.google.com/document/d/short",
        "https://docs.google.com/document/d/" + ID1 + " https://evil.example",
        "https://docs.google.com/document/d/" + ID1 + "\nhttps://evil.example",
        "javascript:alert(1)",
        "https://docs.google.com/",
        "https://www.google.com/url?q=https://evil.example",
        "x" * 700,
    ],
)
def test_any_other_address_is_refused(address: str) -> None:
    with pytest.raises(lk.InvalidLinkError):
        lk.parse_link(address)


# -- the list -------------------------------------------------------------------------------


def test_the_list_is_kept_per_bot(brain: AppState) -> None:
    one, _, _ = make_bot(brain)
    links = brain.chatbots.store.links
    view = links.add(one, "  Mô tả   công việc Editor ", "Khi ứng viên xin JD", DOC1, actor="trung")
    assert (view.name, view.url) == ("Mô tả công việc Editor", DOC1)
    with pytest.raises(ConflictError):
        links.add(one, "Trùng", "", DOC1, actor="trung")
    with pytest.raises(lk.InvalidLinkError):
        links.add(one, "   ", "", DOC2, actor="trung")
    with pytest.raises(lk.InvalidLinkError):
        links.add(one, "x" * 101, "", DOC2, actor="trung")
    edited = links.update(one, view.id, name="JD Editor", enabled=False, actor="trung")
    assert (edited.name, edited.enabled) == ("JD Editor", False)
    assert links.all(one, enabled_only=True) == []
    # A link of one bot is not reachable through another.
    two = brain.chatbots.store.create(
        {"name": "Khác", "agent_slug": make_agent(brain, "khac")}, actor="trung"
    )
    with pytest.raises(NotFoundError):
        links.update(two.id, view.id, name="x", actor="trung")
    with pytest.raises(NotFoundError):
        links.remove(two.id, view.id, actor="trung")
    links.remove(one, view.id, actor="trung")
    assert links.all(one) == []


def test_a_bot_holds_at_most_twenty(brain: AppState) -> None:
    bot_id, _, _ = make_bot(brain)
    links = brain.chatbots.store.links
    for n in range(lk.MAX_LINKS_PER_BOT):
        links.add(
            bot_id,
            f"Tài liệu {n}",
            "",
            f"https://docs.google.com/document/d/{n:02d}{ID1}",
            actor="t",
        )
    with pytest.raises(lk.InvalidLinkError):
        links.add(bot_id, "Thừa", "", DOC2, actor="trung")


def test_deleting_a_bot_deletes_its_list_and_sends(brain: AppState) -> None:
    bot_id, account_id, _ = make_bot(brain)
    links = brain.chatbots.store.links
    view = links.add(bot_id, "JD", "", DOC1, actor="trung")
    claim(links, bot_id, account_id, "555", view.id)
    brain.chatbots.delete_bot(bot_id, actor="trung")
    with brain.chatbots.store._db.session() as session:
        assert session.scalars(select(ChatbotLinkSend)).all() == []
    assert links.all(bot_id) == []


# -- the limits -----------------------------------------------------------------------------


def claim(
    links: Any, bot_id: str, account_id: str, chat: str, link_id: int, accepted: int = 0
) -> tuple[str, int]:
    why, row = links.claim(bot_id, account_id, chat, link_id, accepted=accepted)
    return str(why), int(row)


def test_limits_per_answer_repeat_and_day(brain: AppState) -> None:
    bot_id, account_id, _ = make_bot(brain)
    links = brain.chatbots.store.links
    a = links.add(bot_id, "A", "", DOC1, actor="t").id
    b = links.add(bot_id, "B", "", DOC2, actor="t").id
    c = links.add(bot_id, "C", "", DOC3, actor="t").id
    assert "tối đa 2" in claim(links, bot_id, account_id, "555", c, accepted=2)[0]
    why, first = claim(links, bot_id, account_id, "555", a)
    assert (why, first > 0) == ("", True)
    assert "10 phút" in claim(links, bot_id, account_id, "555", a)[0]
    assert claim(links, bot_id, account_id, "555", b)[0] == ""
    assert claim(links, bot_id, account_id, "777", a)[0] == ""  # another chat
    # After 10 minutes the same link may go again; ten in a day is the end.
    with brain.chatbots.store._db.session() as session:
        for row in session.scalars(select(ChatbotLinkSend)):
            row.at = utcnow() - timedelta(minutes=11)
    assert claim(links, bot_id, account_id, "555", a)[0] == ""
    # Ten links in a day is the end, however many different ones are asked for.
    more = [
        links.add(
            bot_id, f"M{n}", "", f"https://docs.google.com/document/d/m{n:02d}{ID1}", actor="t"
        ).id
        for n in range(10)
    ]
    sent = [claim(links, bot_id, account_id, "555", m)[0] for m in more]
    assert sent.count("") >= 6
    assert (
        any("10 link" in why for why in sent)
        or "10 link" in claim(links, bot_id, account_id, "555", c)[0]
    )
    with brain.chatbots.store._db.session() as session:
        for row in session.scalars(select(ChatbotLinkSend)):
            row.at = utcnow() - timedelta(hours=25)
    assert claim(links, bot_id, account_id, "555", c)[0] == ""


def test_a_released_claim_does_not_count(brain: AppState) -> None:
    bot_id, account_id, _ = make_bot(brain)
    links = brain.chatbots.store.links
    a = links.add(bot_id, "A", "", DOC1, actor="t").id
    _, row = claim(links, bot_id, account_id, "555", a)
    links.release([row])
    assert claim(links, bot_id, account_id, "555", a)[0] == ""


def test_two_answers_at_once_cannot_both_send_the_same_link(brain: AppState) -> None:
    """QA1-02, SEC1-02: checking and reserving are one step."""
    from concurrent.futures import ThreadPoolExecutor

    bot_id, account_id, _ = make_bot(brain)
    links = brain.chatbots.store.links
    a = links.add(bot_id, "A", "", DOC1, actor="t").id
    with ThreadPoolExecutor(8) as pool:
        won = list(pool.map(lambda _: claim(links, bot_id, account_id, "555", a)[0], range(8)))
    assert won.count("") == 1
    many = [
        links.add(
            bot_id, f"L{n}", "", f"https://docs.google.com/document/d/x{n:02d}{ID1}", actor="t"
        ).id
        for n in range(12)
    ]
    with ThreadPoolExecutor(12) as pool:
        won = list(pool.map(lambda i: claim(links, bot_id, account_id, "888", i)[0], many))
    assert won.count("") == 10  # ten a day, however many ask together


# -- the turn -------------------------------------------------------------------------------


def test_the_bot_names_a_link_and_eve_sends_it_after_the_answer(brain: AppState) -> None:
    provider = Script(["", "Dạ em gửi chị mô tả công việc ở bên dưới ạ."], call(1))
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    view = brain.chatbots.store.links.add(
        bot_id, "Mô tả công việc Editor", "Khi ứng viên xin JD", DOC1, actor="t"
    )
    assert view.id == 1
    ask(brain, bot_id, account_id, "Cho em xin JD Editor", chat_id="555")
    assert [t for _, t, _ in sender.sent] == [
        "Dạ em gửi chị mô tả công việc ở bên dưới ạ.",
        f"Mô tả công việc Editor: {DOC1}",
    ]
    names = {t.name for t in provider.requests[0].tools}
    assert "gui_link" in names
    system = provider.requests[0].system
    assert system is not None
    assert "1. Mô tả công việc Editor (gửi khi: Khi ứng viên xin JD)" in system
    assert DOC1 not in system  # the bot never sees an address
    events = brain.chatbots.store.events(bot_id, kinds=("answer",))
    assert any("Gửi link: Mô tả công việc Editor" in e.reason for e in events)
    with brain.chatbots.store._db.session() as session:
        assert [r.link_id for r in session.scalars(select(ChatbotLinkSend))] == [view.id]


def test_the_same_link_is_not_sent_twice_within_ten_minutes(brain: AppState) -> None:
    provider = Script(["", "Dạ link đây ạ.", "", "Dạ em đã gửi ở trên rồi ạ."], call(1))
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    ask(brain, bot_id, account_id, "xin JD", msg_id="10")
    provider.tool = call(1)  # the model asks for it again
    ask(brain, bot_id, account_id, "gửi lại JD", msg_id="11")
    texts = [t for _, t, _ in sender.sent]
    assert texts.count(f"JD: {DOC1}") == 1
    assert texts[-1] == "Dạ em đã gửi ở trên rồi ạ."


@pytest.mark.parametrize(
    "arguments",
    [{"id": 99}, {"id": "1"}, {"id": True}, {"id": 1, "url": "https://evil.example"}, {}],
)
def test_a_link_that_is_not_on_the_list_is_never_sent(
    brain: AppState, arguments: dict[str, Any]
) -> None:
    provider = Script(
        ["", "Dạ em nhờ người phụ trách gửi ạ."], ToolCall("c1", "gui_link", arguments)
    )
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    ask(brain, bot_id, account_id, "xin JD")
    assert [t for _, t, _ in sender.sent] == ["Dạ em nhờ người phụ trách gửi ạ."]


def test_a_link_off_the_list_is_not_sent_either(brain: AppState) -> None:
    provider = Script(["", "Dạ ạ."], call(1))
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    view = brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    brain.chatbots.store.links.update(bot_id, view.id, enabled=False, actor="trung")
    ask(brain, bot_id, account_id, "xin JD")
    assert all(DOC1 not in t for _, t, _ in sender.sent)
    assert "gui_link" not in {t.name for t in provider.requests[0].tools}


@pytest.mark.parametrize(
    ("changes", "channel", "chat"),
    [
        ({"send_links": False}, "zalo_personal", {}),
        ({"level": "read_docs"}, "zalo_personal", {}),
        ({"level": "suggest"}, "zalo_personal", {}),
        ({}, "telegram", {}),
        ({}, "zalo_personal", {"chat_type": "group"}),
    ],
)
def test_links_are_offered_only_where_allowed(
    brain: AppState, changes: dict[str, Any], channel: str, chat: dict[str, Any]
) -> None:
    provider = Script(["Dạ."])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain, channel=channel, **changes)
    brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    ask(brain, bot_id, account_id, "@Nhi xin JD", channel=channel, **chat)
    for request in provider.requests:
        assert "gui_link" not in {t.name for t in request.tools}
        assert "TÀI LIỆU CÓ THỂ GỬI LINK" not in (request.system or "")


def test_other_bots_keep_the_rule_about_links() -> None:
    assert "gui_link" not in DOCS_BLOCK
    assert "đường link với khách" in DOCS_BLOCK


# -- the page -------------------------------------------------------------------------------


def test_the_list_through_the_api(brain: AppState, client: TestClient, owner_secret: str) -> None:
    bot_id, _, _ = make_bot(brain, send_links=False)
    base = f"/api/chatbots/{bot_id}/links"
    assert client.get(base).status_code == 401
    headers = {"X-CSRF-Token": login(client, owner_secret)}
    assert client.get(base).json() == {"links": [], "docs": []}
    bad = client.post(base, json={"name": "JD", "url": "https://evil.example/x"}, headers=headers)
    assert bad.status_code == 400
    ok = client.post(
        base,
        json={"name": "JD", "when_text": "Khi xin JD", "url": f"{DOC1[:-14]}/edit?x=1"},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    link = ok.json()
    assert link["url"] == DOC1
    assert client.post(base, json={"name": "JD2", "url": DOC1}, headers=headers).status_code == 409
    patched = client.patch(f"{base}/{link['id']}", json={"enabled": False}, headers=headers)
    assert patched.json()["enabled"] is False
    assert client.patch(f"{base}/999", json={"enabled": True}, headers=headers).status_code == 404
    listed = client.get(base).json()
    assert [x["name"] for x in listed["links"]] == ["JD"]
    switched = client.patch(f"/api/chatbots/{bot_id}", json={"send_links": True}, headers=headers)
    assert switched.json()["send_links"] is True
    assert client.delete(f"{base}/{link['id']}", headers=headers).status_code == 204
    assert client.get(base).json()["links"] == []


def test_the_page_offers_the_docs_eve_made(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    from eve.documents.models import GoogleDocMade

    bot_id, _, _ = make_bot(brain)
    with brain.db.session() as session:
        session.add(GoogleDocMade(file_id=ID1, title="Mô tả Editor", url=DOC1, account="a@b.c"))
        session.add(
            GoogleDocMade(file_id=ID2, title="Riêng tư", url=DOC2, account="a@b.c", shared=False)
        )
    login(client, owner_secret)
    docs = client.get(f"/api/chatbots/{bot_id}/links").json()["docs"]
    assert docs == [{"title": "Mô tả Editor", "url": DOC1}]


def test_erasing_a_customer_erases_what_was_sent_to_them(brain: AppState) -> None:
    bot_id, account_id, _ = make_bot(brain)
    links = brain.chatbots.store.links
    view = links.add(bot_id, "JD", "", DOC1, actor="t")
    claim(links, bot_id, account_id, "555", view.id)
    brain.chatbots.store.erase_customer(bot_id, account_id, "555", actor="trung")
    assert claim(links, bot_id, account_id, "555", view.id)[0] == ""


# -- the answers of the bot -------------------------------------------------------------------


def test_an_address_the_model_wrote_never_reaches_the_customer(brain: AppState) -> None:
    """QA1-03: with a list of links, only the owner's links go out."""
    provider = Script(
        ["", "Dạ xem tại https://evil.example/x hoặc www.evil.example/y ạ. Link bên dưới."],
        call(1),
    )
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    ask(brain, bot_id, account_id, "xin JD")
    texts = [t for _, t, _ in sender.sent]
    assert all("evil.example" not in t for t in texts)
    assert texts[-1] == f"JD: {DOC1}"


def test_a_silent_bot_sends_no_link_and_the_limit_is_not_used(brain: AppState) -> None:
    """QA1-04, QA1-06."""
    provider = Script(["", "[IM]"], call(1))
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    view = brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    ask(brain, bot_id, account_id, "xin JD")
    assert sender.sent == []
    assert claim(brain.chatbots.store.links, bot_id, account_id, "555", view.id)[0] == ""


def test_a_link_switched_off_during_the_turn_is_not_sent(brain: AppState) -> None:
    """QA1-05."""
    bot_id, account_id, sender = make_bot(brain)
    view = brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")

    class Switch(Script):
        async def _stream(self, request: Any) -> Any:
            if request.tools and self.tool is not None:
                brain.chatbots.store.links.update(bot_id, view.id, enabled=False, actor="trung")
            async for event in super()._stream(request):
                yield event

    provider = Switch(["", "Dạ link bên dưới ạ."], call(view.id))
    brain.chat.registry.override("fake", lambda: provider)
    # The owner switches it off once the bot has chosen it: the choice came first.
    original = brain.chatbots.runtime._choose_link

    async def choose_then_switch(*a: Any, **kw: Any) -> Any:
        out = await original(*a, **kw)
        brain.chatbots.store.links.update(bot_id, view.id, enabled=False, actor="trung")
        return out

    brain.chatbots.runtime._choose_link = choose_then_switch  # type: ignore[method-assign]
    ask(brain, bot_id, account_id, "xin JD")
    assert all(DOC1 not in t for _, t, _ in sender.sent)
    assert claim(brain.chatbots.store.links, bot_id, account_id, "555", view.id)[0] == ""


def test_an_answer_that_never_went_out_does_not_use_the_limit(brain: AppState) -> None:
    """QA1-06: a draft waits for the owner, a failed send is not a sent link."""
    provider = Script(["", "Dạ link bên dưới ạ."], call(1))
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    view = brain.chatbots.store.links.add(bot_id, "JD", "", DOC1, actor="t")
    store = brain.chatbots.store
    original = brain.chatbots.runtime._choose_link

    async def choose_then_draft(*a: Any, **kw: Any) -> Any:
        out = await original(*a, **kw)
        chat = store.chat(bot_id, account_id, "555")
        assert chat is not None
        store.set_mode(chat.id, "draft")  # the owner reviews this chat before it goes out
        return out

    brain.chatbots.runtime._choose_link = choose_then_draft  # type: ignore[method-assign]
    ask(brain, bot_id, account_id, "xin JD")
    assert sender.sent == []
    assert claim(brain.chatbots.store.links, bot_id, account_id, "555", view.id)[0] == ""


def test_removing_a_channel_account_removes_what_was_sent_there(brain: AppState) -> None:
    """QA1-09."""
    bot_id, account_id, _ = make_bot(brain)
    links = brain.chatbots.store.links
    view = links.add(bot_id, "JD", "", DOC1, actor="t")
    claim(links, bot_id, account_id, "555", view.id)
    brain.chatbots.store.remove_account(account_id, actor="trung")
    with brain.chatbots.store._db.session() as session:
        assert session.scalars(select(ChatbotLinkSend)).all() == []


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("Dạ xem tại https://evil.example/x ạ", "Dạ xem tại ạ"),
        ("bit.ly/abc123 nhé", "nhé"),
        ("t.me/abc", ""),
        ("hxxps://a.b/c", ""),
        ("https ://a.b", ""),
        (
            "\uff48\uff54\uff54\uff50\uff53\uff1a\uff0f\uff0f\uff45\uff56\uff49\uff4c\uff0e\uff43\uff4f\uff4d",
            "",
        ),
        ("[Bấm vào đây](https://x.com/y) nhé", "Bấm vào đây nhé"),
        ("mailto:a@b.com", ""),
        ("ví dụ shop.vn nhé", "ví dụ nhé"),
        (
            "Ở TP.HCM, 15.000.000đ, v0.1.35. Gặp Mr.Nam. xong.Ok",
            "Ở TP.HCM, 15.000.000đ, v0.1.35. Gặp Mr.Nam. xong.Ok",
        ),
    ],
)
def test_strip_addresses_removes_every_kind_of_address(text: str, left: str) -> None:
    """QA2-01, SEC2-02."""
    assert lk.strip_addresses(text) == left


def test_a_failed_send_that_will_be_tried_again_keeps_its_links_counted(
    brain: AppState,
) -> None:
    """QA2-02: the retry sends the link too, so it must not be free to send it a second time."""
    bot_id, account_id, _sender = make_bot(brain)
    runtime = brain.chatbots.runtime
    item = incoming(bot_id, account_id, "xin JD")
    assert runtime._will_retry(item) is False
    runtime._unsent[1] = (item, ["JD"], True)
    assert runtime._will_retry(item) is True
    assert runtime._will_retry(incoming(bot_id, account_id, "khác")) is False
