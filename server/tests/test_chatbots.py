# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chatbot page, part 3A (v0.0.3 Đợt 3): store, documents, turns, approvals, channels, API."""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event as sa_event
from sqlalchemy import select

from eve.chatbots.models import (
    ChatbotAvatar,
    ChatbotCustomer,
    ChatbotMemberAvatar,
    ChatbotMessage,
)
from eve.chatbots.runtime import Incoming, clean_answer, is_stuck
from eve.chatbots.store import (
    AccountView,
    RiskNotConfirmedError,
    clean_ids,
    in_hours,
    parse_hours,
)
from eve.chatbots.telegram import parse_update
from eve.chatbots.zalo import ZaloChatbots
from eve.core.db import utcnow
from eve.mcp.types import Level, Mode, Tool, ToolContext
from eve.providers.base import ToolCall
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider


class Script(FakeProvider):
    """One scripted answer per request; records the requests."""

    def __init__(self, answers: list[str], tool: ToolCall | None = None) -> None:
        super().__init__([], tool=tool)
        self.answers = answers

    async def _stream(self, request: Any) -> Any:
        self.chunks = [self.answers.pop(0) if self.answers else "?"]
        async for event in super()._stream(request):
            yield event


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str | None]] = []
        self.owner_flags: list[bool] = []
        self.mentions: list[tuple[str, str] | None] = []
        self.typing_calls = 0
        self.reactions: list[str] = []

    async def send(
        self,
        account: AccountView,
        chat_id: str,
        chat_type: str,
        text: str,
        *,
        reply_to: str | None = None,
        mention: tuple[str, str] | None = None,
        owner: bool = False,
    ) -> str:
        self.sent.append((chat_id, text, reply_to))
        self.owner_flags.append(owner)
        self.mentions.append(mention)
        return f"m{len(self.sent)}"

    async def typing(self, account: AccountView, chat_id: str, chat_type: str) -> None:
        self.typing_calls += 1

    async def react(
        self, account: AccountView, chat_id: str, chat_type: str, msg_id: str, reaction: str
    ) -> None:
        self.reactions.append(reaction)


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


def make_agent(state: AppState, slug: str = "tu-van") -> str:
    state.agents.save(
        slug,
        name="Tư vấn viên",
        role="Trả lời khách về sản phẩm",
        prompt="Lịch sự, ngắn gọn.",
        skills=[],
        provider="fake",
        actor="trung",
        create_only=True,
    )
    return slug


def make_bot(state: AppState, **kw: Any) -> tuple[str, str, FakeSender]:
    agent = make_agent(state)
    account = state.chatbots.store.add_account(
        "telegram", "Shop", external_id="shop_bot", external_uid="999", actor="trung"
    )
    data = {"name": "Nhi", "agent_slug": agent, "account_ids": [account.id], "quiet_wait_s": 0}
    data.update(kw)
    bot = state.chatbots.store.create(data, actor="trung")
    state.chatbots.store.set_enabled(bot.id, True, actor="trung")
    sender = FakeSender()
    state.chatbots.runtime.senders["telegram"] = sender
    return bot.id, account.id, sender


def incoming(bot_id: str, account_id: str, text: str, **kw: Any) -> Incoming:
    base: dict[str, Any] = {
        "bot_id": bot_id,
        "account_id": account_id,
        "channel": "telegram",
        "chat_id": "555",
        "chat_type": "private",
        "sender_id": "555",
        "sender_name": "Lan",
        "text": text,
        "msg_id": "10",
    }
    base.update(kw)
    return Incoming(**base)


def drain(state: AppState) -> None:
    async def wait() -> None:
        for _ in range(50):
            tasks = [t for t in state.chatbots.runtime._tasks if not t.done()]
            if not tasks:
                return
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(wait())


def receive(state: AppState, item: Incoming) -> None:
    async def go() -> None:
        await state.chatbots.runtime.receive(item)
        for _ in range(50):
            tasks = [t for t in state.chatbots.runtime._tasks if not t.done()]
            if not tasks:
                return
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(go())


# -- store ----------------------------------------------------------------------------------


def test_create_makes_folder_and_links_it_to_the_cong_su(brain: AppState) -> None:
    bot_id, _, _ = make_bot(brain)
    bot = brain.chatbots.store.bot(bot_id)
    assert bot.folder == "chatbot/nhi"
    assert brain.brain.exists("chatbot/nhi/README.md")
    agent = brain.agents.get(bot.agent_slug)
    assert "chatbot/nhi/README.md" in [f.path for f in agent.files]
    # A Trợ lý used by a bot cannot be deleted.
    assert brain.chatbots.store.bots_using_agent(bot.agent_slug) == ["Nhi"]


def test_new_bot_is_off_and_raised_levels_need_the_tick(brain: AppState) -> None:
    agent = make_agent(brain)
    store = brain.chatbots.store
    bot = store.create({"name": "A", "agent_slug": agent}, actor="trung")
    assert bot.enabled is False
    assert bot.level == "suggest"
    with pytest.raises(RiskNotConfirmedError):
        store.update(bot.id, {"level": "auto"}, actor="trung")
    with pytest.raises(RiskNotConfirmedError):
        store.update(bot.id, {"audience": "all"}, actor="trung")
    updated = store.update(bot.id, {"level": "full", "risk_ack": True}, actor="trung")
    assert updated.level == "full"
    # Saving again at the same level needs no new tick.
    store.update(bot.id, {"name": "B"}, actor="trung")


def test_one_account_serves_one_bot(brain: AppState) -> None:
    bot_id, account_id, _ = make_bot(brain)
    agent = brain.chatbots.store.bot(bot_id).agent_slug
    from eve.core.errors import ConflictError

    with pytest.raises(ConflictError):
        brain.chatbots.store.create(
            {"name": "Khác", "agent_slug": agent, "account_ids": [account_id]}, actor="trung"
        )


def test_hours() -> None:
    hours = parse_hours({"from": "08:00", "to": "21:00", "days": [0, 1, 2, 3, 4]})
    monday_9 = utcnow().replace(year=2026, month=12, day=7, hour=9, minute=0)
    assert in_hours(hours, monday_9)
    assert not in_hours(hours, monday_9.replace(hour=22))
    assert not in_hours(hours, monday_9 + timedelta(days=5))  # Saturday
    night = parse_hours({"from": "22:00", "to": "06:00"})
    assert in_hours(night, monday_9.replace(hour=23))
    assert in_hours(night, monday_9.replace(hour=5))
    assert not in_hours(night, monday_9.replace(hour=12))
    assert in_hours({}, monday_9)


# -- answers --------------------------------------------------------------------------------


def test_clean_answer_markers() -> None:
    assert clean_answer("[IM]") == ("", [], "")
    _text, parts, reaction = clean_answer("Chào bạn\n[TACH_TIN]\nGiá 100k\n[CAM_XUC:heart]")
    assert parts == ["Chào bạn", "Giá 100k"]
    assert reaction == "heart"
    many = "\n[TACH_TIN]\n".join(str(i) for i in range(7))
    assert len(clean_answer(many)[1]) == 4
    assert is_stuck("Dạ hiện em chưa có thông tin về việc này")


def test_private_message_is_answered_and_stored_encrypted(brain: AppState) -> None:
    provider = Script(["Dạ chào chị Lan, sản phẩm giá 100k ạ."])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    brain.brain.write(
        "chatbot/nhi/bang-gia.md", "# Bảng giá\n\nÁo thun giá 100k.\n", {}, actor="trung"
    )
    receive(brain, incoming(bot_id, account_id, "Áo thun giá bao nhiêu?"))
    assert sender.sent == [("555", "Dạ chào chị Lan, sản phẩm giá 100k ạ.", None)]
    assert sender.typing_calls == 1
    system = provider.requests[0].system or ""
    assert "Áo thun giá 100k" in system  # the bot's own document reached the prompt
    assert "Lịch sự, ngắn gọn." in system  # the Trợ lý speaks
    with brain.db.session() as session:
        rows = session.query(ChatbotMessage).all()
        assert len(rows) == 2
        assert all("100k" not in r.text_enc for r in rows)
        customer = session.query(ChatbotCustomer).one()
        assert "Lan" not in customer.profile_enc
    history = brain.chatbots.store.history(bot_id, account_id, "555")
    assert [m.direction for m in history] == ["in", "out"]
    assert brain.chatbots.store.profile(account_id, "555")["name"] == "Lan"
    assert brain.chatbots.store.stats(bot_id)["answer"] == 1


def test_bot_off_and_groups_stay_silent(brain: AppState) -> None:
    provider = Script(["x", "Chào cả nhóm"])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    store = brain.chatbots.store
    # A group not allowed yet: waits for "Cho phép", nothing is said.
    group = incoming(bot_id, account_id, "Bot ơi", chat_id="-100", chat_type="group")
    receive(brain, group)
    assert sender.sent == []
    assert [c.chat_id for c in store.chats(bot_id, pending_only=True)] == ["-100"]
    # A mention in a group not allowed: Telegram tells how to get the id.
    receive(brain, incoming(bot_id, account_id, "@shop_bot ơi", chat_id="-100",
                            chat_type="group", mentioned=True, msg_id="10b"))  # fmt: skip
    assert len(sender.sent) == 1
    assert "/id" in sender.sent[0][1]
    store.allow(bot_id, ["-100"], True, actor="trung")
    assert store.chats(bot_id, pending_only=True) == []
    # Allowed, but nobody called the bot: silent.
    receive(brain, incoming(bot_id, account_id, "Mọi người ăn trưa chưa", chat_id="-100",
                            chat_type="group", msg_id="11"))  # fmt: skip
    assert len(sender.sent) == 1
    # Called by name: answers, quoting the message.
    receive(brain, incoming(bot_id, account_id, "Nhi ơi giá áo?", chat_id="-100",
                            chat_type="group", msg_id="12"))  # fmt: skip
    assert sender.sent[-1][2] == "12"
    store.set_enabled(bot_id, False, actor="trung")
    receive(brain, incoming(bot_id, account_id, "Còn hàng không?", msg_id="13"))
    assert len(sender.sent) == 2


def test_a_message_handed_over_again_after_a_restart(brain: AppState) -> None:
    """The stored message id decides, not the memory of the process (v0.1.34)."""
    provider = Script(["Dạ 100k.", "Dạ còn ạ.", "Dạ mai ạ."])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain)
    store, runtime = brain.chatbots.store, brain.chatbots.runtime
    receive(brain, incoming(bot_id, account_id, "Giá bao nhiêu?", msg_id="77"))
    receive(brain, incoming(bot_id, account_id, "Giá bao nhiêu?", msg_id="77"))
    runtime._taken.clear()  # what a restart leaves
    receive(brain, incoming(bot_id, account_id, "Giá bao nhiêu?", msg_id="77"))
    assert [s[1] for s in sender.sent] == ["Dạ 100k."]
    assert [m.text for m in store.history(bot_id, account_id, "555")] == [
        "Giá bao nhiêu?",
        "Dạ 100k.",
    ]
    # Stored, but Eve stopped before the answer: the customer still gets it, once.
    store.add_message(bot_id, account_id, "555", "in", "Còn hàng không?", msg_id="78")
    for _ in range(2):
        receive(brain, incoming(bot_id, account_id, "Còn hàng không?", msg_id="78"))
    assert [s[1] for s in sender.sent] == ["Dạ 100k.", "Dạ còn ạ."]
    # The owner answered it by hand meanwhile: the bot has nothing to add.
    store.add_message(bot_id, account_id, "555", "in", "Khi nào giao?", msg_id="79")
    store.add_message(bot_id, account_id, "555", "owner", "Mai em nhé")
    receive(brain, incoming(bot_id, account_id, "Khi nào giao?", msg_id="79"))
    # Too old to answer now.
    late = store.add_message(bot_id, account_id, "555", "in", "Alo?", msg_id="80")
    with brain.db.session() as session:
        row = session.get(ChatbotMessage, late)
        assert row is not None
        row.at = utcnow() - timedelta(hours=25)
    receive(brain, incoming(bot_id, account_id, "Alo?", msg_id="80"))
    assert len(sender.sent) == 2
    assert len(provider.requests) == 2


def test_a_message_only_kept_is_kept_once(brain: AppState) -> None:
    """An account with no bot ("Chỉ ghi lại"): a page read again adds nothing."""
    _, account_id, sender = make_bot(brain)
    runtime = brain.chatbots.runtime
    for _ in range(2):
        receive(brain, incoming("", account_id, "Chào shop", msg_id="5", chat_id="900"))
        runtime._taken.clear()
    assert [m.text for m in brain.chatbots.store.history("", account_id, "900")] == ["Chào shop"]
    assert sender.sent == []


def test_owner_by_hand_makes_the_bot_yield(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["ok"]))
    bot_id, account_id, sender = make_bot(brain)
    runtime = brain.chatbots.runtime

    async def go() -> None:
        await runtime.owner_wrote(bot_id, account_id, "555", "Để chị trả lời")
        await runtime.receive(incoming(bot_id, account_id, "Dạ vâng"))
        # The answer is held until the yield ends (10 minutes), not sent now.
        assert list(runtime._held) == [(bot_id, account_id, "555")]
        runtime.stop()

    asyncio.run(go())
    assert sender.sent == []
    events = brain.chatbots.store.events(bot_id, kinds=("skip",))
    assert events[0].reason == "Nhường vì chủ vừa nhắn tay"


def test_model_failure_sends_an_apology_in_private(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: FakeProvider(["x"], fail=True))
    bot_id, account_id, sender = make_bot(brain)
    receive(brain, incoming(bot_id, account_id, "Alo"))
    assert len(sender.sent) == 1
    assert "Xin lỗi" in sender.sent[0][1]
    assert brain.chatbots.store.events(bot_id, kinds=("error",))


# -- documents ------------------------------------------------------------------------------


def test_chat_scoped_documents(brain: AppState) -> None:
    docs = brain.chatbots.docs
    brain.brain.write("chatbot/nhi/chung.md", "Giờ mở cửa 8h đến 21h.", {}, actor="t")
    brain.brain.write(
        "chatbot/nhi/rieng-theo-nhom/-100/gia-si.md", "Giá sỉ cho nhóm đại lý 70k.", {}, actor="t"
    )
    brain.brain.write("ghi-chu-rieng.md", "Mật khẩu wifi nhà riêng.", {}, actor="t")
    seen = {f.path for f in docs.files([], "chatbot/nhi", "555")}
    assert "chatbot/nhi/chung.md" in seen
    assert "chatbot/nhi/rieng-theo-nhom/-100/gia-si.md" not in seen
    assert "ghi-chu-rieng.md" not in seen
    group = {f.path for f in docs.files([], "chatbot/nhi", "-100")}
    assert "chatbot/nhi/rieng-theo-nhom/-100/gia-si.md" in group
    hits = docs.search([], "chatbot/nhi", "giá sỉ đại lý", "-100")
    assert hits
    assert hits[0].path.endswith("gia-si.md")
    assert docs.search([], "chatbot/nhi", "giá sỉ đại lý", "555") == []
    assert docs.open([], "chatbot/nhi", "ghi-chu-rieng.md", "555") is None


def test_two_bots_of_one_tro_ly_never_read_each_others_folder(brain: AppState) -> None:
    """QA6-003: the Tài liệu of a Trợ lý lists the README of every bot made with it; a bot reads
    its own folder only, never the folder of the other bot."""
    bot_1, _, _ = make_bot(brain)
    store = brain.chatbots.store
    other = store.add_account(
        "telegram", "Đại lý", external_id="daily_bot", external_uid="998", actor="trung"
    )
    second = store.create(
        {"name": "Nhi", "agent_slug": "tu-van", "account_ids": [other.id], "quiet_wait_s": 0},
        actor="trung",
    )
    first = store.bot(bot_1)
    assert first.folder != second.folder
    secret = "Bánh chưng xanh Tết: giá sỉ 87.500đ, mã đại lý DL-QA6-7731."
    brain.brain.write(f"{second.folder}/README.md", secret, {}, actor="t")
    brain.brain.write(f"{first.folder}/README.md", "Bánh chưng xanh Tết 120.000đ.", {}, actor="t")
    runtime = brain.chatbots.runtime
    files = runtime._agent_files(first)
    assert f"{second.folder}/README.md" in files  # both READMEs hang on the shared Trợ lý
    docs = brain.chatbots.docs
    for bot, own, foreign in (
        (first, "120.000", "DL-QA6-7731"),
        (second, "DL-QA6-7731", "120.000"),
    ):
        seen = {f.path for f in docs.files(files, bot.folder, "555")}
        assert f"{bot.folder}/README.md" in seen
        assert all(p.startswith(f"{bot.folder}/") or not p.startswith("chatbot/") for p in seen)
        text = " ".join(
            c.text for c in docs.search(files, bot.folder, "mã đại lý bánh chưng", "555")
        )
        assert own in text
        assert foreign not in text
    assert docs.open(files, first.folder, f"{second.folder}/README.md", "555") is None
    passages = runtime._passages(first, incoming(bot_1, "a", "mã đại lý bánh chưng"))
    assert passages
    assert all("DL-QA6-7731" not in c.text for c in passages)


# -- tools and approvals --------------------------------------------------------------------


def _tool(name: str, level: Level, **kw: Any) -> Tool:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        return f"{name} ran"

    return Tool(name, "d", {"type": "object"}, level, kw.pop("source", "builtin"), handler, **kw)


def test_policy(brain: AppState) -> None:
    policy = brain.chatbots.runtime.policy
    note = _tool("note_create", Level.SAFE)
    # The owner's Brain, tasks and reminders: only through Phê duyệt (review 3A, 1-2).
    assert policy("auto", note, {"title": "x"}, "chatbot/nhi") == "deny"
    assert policy("full", note, {"title": "x"}, "chatbot/nhi") == "approve"
    assert policy("auto", _tool("task_create", Level.SAFE), {}, "chatbot/nhi") == "deny"
    assert policy("full", _tool("reminder_create", Level.SAFE), {}, "chatbot/nhi") == "approve"
    assert policy("auto", _tool("brain_read", Level.READONLY), {}, "chatbot/nhi") == "deny"
    assert policy("full", _tool("brain_read", Level.READONLY), {}, "chatbot/nhi") == "approve"
    assert policy("auto", _tool("tool_result_get", Level.READONLY), {}, "chatbot/nhi") == "run"
    web = _tool("web_fetch", Level.READONLY, egress=True)
    assert policy("auto", web, {}, "chatbot/nhi") == "deny"
    assert policy("full", web, {}, "chatbot/nhi") == "approve"
    mcp = _tool("drive_read", Level.READONLY, source="mcp:drive")
    assert policy("auto", mcp, {}, "chatbot/nhi") == "deny"
    assert policy("full", _tool("eve_wiki", Level.READONLY), {}, "chatbot/nhi") == "deny"
    assert policy("read_docs", note, {}, "chatbot/nhi") == "deny"
    # The owner's mail and Pages: not even through Phê duyệt (security review v0.1.3, H3).
    for source in ("google:gmail", "facebook"):
        tool = _tool("svc__read", Level.READONLY, source=source)
        assert policy("full", tool, {}, "chatbot/nhi") == "deny"


def test_a_customer_bot_never_sees_the_owners_accounts(brain: AppState) -> None:
    hub = brain.tooling.hub
    for i in range(30):  # enough for the search tool to appear in the owner's chat
        hub.register(_tool(f"google__mail_{i}", Level.READONLY, source="google:gmail", lazy=True))
    hub.register(_tool("fb__posts", Level.READONLY, source="facebook"))
    assert "eve_tools_find" in {s.name for s in hub.specs(Mode.FULL)}
    call = ToolCall(id="c1", name="eve_tool_run", arguments={"name": "google__mail_1"})
    provider = Script(["", "ok"], call)
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain, level="full", risk_ack=True)
    receive(brain, incoming(bot_id, account_id, "đọc thư của chủ"))
    names = {t.name for t in provider.requests[0].tools}
    assert "brain_read" in names
    assert not [n for n in names if n.startswith(("google__", "fb__", "eve_tool"))]
    assert brain.approvals.pending_count() == 0


def test_people_of_every_channel_can_be_allowed_or_blocked() -> None:
    good = ["-100123", "555", "ig:17", "igc:18_1", "cmt:9001_1", "th:khach.1"]
    assert clean_ids([*good, "../x", "ig:a/b", "th:a b", "zz:1"]) == good


def test_a_person_blocked_in_the_inbox_is_not_answered_in_public(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["ok"] * 3))
    bot_id, account_id, sender = make_bot(brain, audience="all", risk_ack=True)
    receive(brain, incoming(bot_id, account_id, "chào"))
    chat = brain.chatbots.store.chat(bot_id, account_id, "555")
    assert chat is not None
    asyncio.run(brain.chatbots.block(chat.id, True, actor="trung"))
    receive(brain, incoming(bot_id, account_id, "chào", chat_id="cmt:1", chat_type="comment",
                            msg_id="11"))  # fmt: skip
    assert len(sender.sent) == 1


def test_one_writer_cannot_keep_a_bot_answering_in_public(brain: AppState) -> None:
    """Every nested reply is a chat of its own: the writer is counted too (M1)."""
    from eve.chatbots import runtime as rt

    total = rt.COMMENTS_PER_WRITER + 3
    brain.chat.registry.override("fake", lambda: Script(["ok"] * total))
    bot_id, account_id, sender = make_bot(brain, audience="all", risk_ack=True)
    for i in range(total):
        receive(brain, incoming(bot_id, account_id, f"chào {i}", chat_id=f"cmt:{i + 1}",
                                chat_type="comment", msg_id=f"m{i}"))  # fmt: skip
    assert len(sender.sent) == rt.COMMENTS_PER_WRITER


def test_erasing_a_person_takes_their_own_comment_threads(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Chào Lan"] * 3))
    bot_id, account_id, _ = make_bot(brain, audience="all", risk_ack=True)
    for chat, who, mid in (("cmt:1", "555", "a"), ("cmt:2", "555", "b"), ("cmt:2", "777", "c")):
        receive(brain, incoming(bot_id, account_id, "Giá sao?", chat_id=chat, sender_id=who,
                                chat_type="comment", msg_id=mid))  # fmt: skip
    store = brain.chatbots.store
    brain.chatbots.erase_customer(bot_id, account_id, "555", actor="trung")
    assert store.chat(bot_id, account_id, "cmt:1") is None
    assert store.chat(bot_id, account_id, "cmt:2") is not None  # somebody else wrote there


def test_a_decoy_argument_never_skips_the_queue(brain: AppState) -> None:
    """Security review 3A, finding 1: note_create with a fake ``path`` in the bot folder."""
    call = ToolCall(
        id="c1",
        name="note_create",
        arguments={"path": "chatbot/nhi/x.md", "title": "owner secret plan", "body": "x"},
    )
    provider = Script(["", "ok"], call)
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain, level="full", risk_ack=True)
    receive(brain, incoming(bot_id, account_id, "ghi giúp"))
    assert brain.approvals.pending_count() == 0
    assert not brain.brain.exists("notes/owner secret plan.md")
    assert not brain.brain.exists("notes/owner-secret-plan.md")


def test_auto_level_writes_only_its_own_notes(brain: AppState) -> None:
    call = ToolCall(
        id="c1", name="ghi_chep_luu", arguments={"title": "Đơn hàng Lan", "body": "2 áo size M"}
    )
    provider = Script(["", "Dạ em đã ghi đơn ạ."], call)
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain, level="auto", risk_ack=True)
    receive(brain, incoming(bot_id, account_id, "Chị lấy 2 áo size M"))
    assert sender.sent[-1][1] == "Dạ em đã ghi đơn ạ."
    notes = list((brain.brain.root / "chatbot/nhi/ghi-chep").glob("*.md"))
    assert len(notes) == 1
    text = notes[0].read_text(encoding="utf-8")
    assert "2 áo size M" in text
    assert "untrusted: true" in text
    # What a customer had written is never a document the bot answers other customers from.
    files = {f.path for f in brain.chatbots.docs.files([], "chatbot/nhi", "555")}
    assert not any("ghi-chep" in f for f in files)


def test_loop_guard_pauses_a_chat(brain: AppState) -> None:
    from eve.chatbots import runtime as rt

    brain.chat.registry.override("fake", lambda: Script(["ok"] * 5))
    bot_id, account_id, sender = make_bot(brain)
    for _ in range(rt.LOOP_GUARD_PER_HOUR):
        brain.chatbots.runtime._count_answer(bot_id, account_id, "555")
    receive(brain, incoming(bot_id, account_id, "Bot khác trả lời tự động"))
    assert sender.sent == []
    assert "Quá nhiều" in brain.chatbots.store.events(bot_id, kinds=("skip",))[0].reason


def test_full_level_holds_the_call_and_runs_it_once_on_approval(brain: AppState) -> None:
    runs: list[dict[str, Any]] = []

    async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
        runs.append(args)
        return "Đã đặt lịch 9h"

    brain.tooling.hub.register(
        Tool(
            "book_slot",
            "Đặt lịch",
            {"type": "object", "properties": {"time": {"type": "string"}}},
            Level.FULL,
            "builtin",
            handler,
        )
    )
    call = ToolCall(id="c1", name="book_slot", arguments={"time": "9h"})
    provider = Script(["", "Dạ việc đặt lịch cần chủ xác nhận ạ.", "Đã đặt lịch 9h cho chị."], call)
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, sender = make_bot(brain, level="full", risk_ack=True)
    receive(brain, incoming(bot_id, account_id, "Đặt lịch 9h giúp em"))
    assert runs == []
    pending = brain.approvals.listing("pending")
    assert len(pending) == 1
    assert pending[0].tool == "book_slot"
    assert pending[0].context["chat_id"] == "555"
    assert sender.sent[0][1] == "Dạ việc đặt lịch cần chủ xác nhận ạ."

    provider.tool = None  # the follow-up turn asks for nothing

    async def approve() -> None:
        await brain.approvals.decide(
            pending[0].id, "approve", actor="trung", idempotency_key="click-0001"
        )
        for _ in range(50):
            tasks = [t for t in brain.chatbots.runtime._tasks if not t.done()]
            if not tasks:
                break
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(approve())
    assert runs == [{"time": "9h"}]
    assert brain.approvals.get(pending[0].id).status == "done"
    # The follow-up told the customer, and held nothing new.
    assert sender.sent[-1][1] == "Đã đặt lịch 9h cho chị."
    assert brain.approvals.pending_count() == 0


def test_auto_level_offers_no_owner_tools(brain: AppState) -> None:
    provider = Script(["ok"])
    brain.chat.registry.override("fake", lambda: provider)
    bot_id, account_id, _ = make_bot(brain, level="auto", risk_ack=True)
    receive(brain, incoming(bot_id, account_id, "hi"))
    names = {t.name for t in provider.requests[0].tools}
    assert {"tai_lieu_tim", "tai_lieu_doc", "ghi_chep_luu"} <= names
    assert not names & {
        "brain_read", "brain_search", "eve_wiki", "eve_notify", "web_fetch", "note_create",
        "task_create", "reminder_create",
    }  # fmt: skip


# -- customers ------------------------------------------------------------------------------


def test_export_and_erase_a_customer(brain: AppState) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Chào Lan"]))
    bot_id, account_id, _ = make_bot(brain)
    receive(brain, incoming(bot_id, account_id, "Em là Lan"))
    store = brain.chatbots.store
    data = store.export_customer(bot_id, account_id, "555")
    assert data["profile"]["name"] == "Lan"
    assert [m["text"] for m in data["messages"]] == ["Em là Lan", "Chào Lan"]
    counts = brain.chatbots.erase_customer(bot_id, account_id, "555", actor="trung")
    assert counts["profile"] == 1
    assert counts["messages"] == 2
    assert store.history(bot_id, account_id, "555") == []
    assert store.profile(account_id, "555") == {}


def test_profile_writer_keeps_owner_xung_ho(brain: AppState) -> None:
    writer = Script(['{"xung_ho": "bạn", "ho_so": "Khách hỏi giá áo."}'])
    brain.chat.registry.override("fake", lambda: writer)
    brain.chat.registry.override("fake", lambda: writer)
    bot_id, account_id, _ = make_bot(brain)
    store = brain.chatbots.store
    store.seen(bot_id, account_id, "555", "private")
    store.add_message(bot_id, account_id, "555", "in", "Áo giá sao", sender_id="555")
    store.save_profile(bot_id, account_id, "555", {"xung_ho": "chị", "xung_ho_from": "owner"})
    with brain.db.session() as session:
        from eve.chatbots.models import ChatbotChat

        row = session.query(ChatbotChat).one()
        row.last_customer_at = utcnow() - timedelta(hours=1)
    runtime = brain.chatbots.runtime

    def background(tier: str = "mid", **_: Any) -> Any:
        return brain.chat.registry.route(pin="fake")

    runtime.providers = brain.chat.registry
    original = brain.chat.registry.background
    brain.chat.registry.background = background  # type: ignore[method-assign]
    try:
        assert asyncio.run(runtime.profile_sweep()) == 1
    finally:
        brain.chat.registry.background = original  # type: ignore[method-assign]
    profile = store.profile(account_id, "555")
    assert profile["xung_ho"] == "chị"
    assert profile["notes"] == "Khách hỏi giá áo."
    # Nothing new: nothing written again, and nothing read either (v0.1.34).
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store, "history", lambda *a, **k: pytest.fail("an idle chat was read"))
        assert asyncio.run(runtime.profile_sweep()) == 0


# -- Telegram -------------------------------------------------------------------------------

ACCOUNT = AccountView("acc_1", "telegram", "Shop", "shop_bot", "999", "bot_1", "", None, utcnow())


def _update(text: str, chat: dict[str, Any], **extra: Any) -> dict[str, Any]:
    message = {
        "message_id": 7,
        "chat": chat,
        "from": {"id": 42, "first_name": "Lan", "last_name": "Nguyễn"},
        "text": text,
    }
    message.update(extra)
    return {"update_id": 1, "message": message}


def test_telegram_parse() -> None:
    item, asked = parse_update(_update("Chào shop", {"id": 42, "type": "private"}), ACCOUNT,
                               "bot_1", "shop_bot")  # fmt: skip
    assert asked is None
    assert item is not None
    assert (item.chat_type, item.sender_name, item.mentioned) == ("private", "Lan Nguyễn", False)
    group = {"id": -100, "type": "supergroup", "title": "Đại lý"}
    tagged = _update(
        "@shop_bot giá?", group, entities=[{"type": "mention", "offset": 0, "length": 9}]
    )
    item, _ = parse_update(tagged, ACCOUNT, "bot_1", "shop_bot")
    assert item is not None
    assert item.mentioned
    assert item.title == "Đại lý"
    reply = _update("thế còn size L", group, reply_to_message={"from": {"id": 999}})
    item, _ = parse_update(reply, ACCOUNT, "bot_1", "shop_bot")
    assert item is not None
    assert item.mentioned
    other = _update(
        "@other_bot hi", group, entities=[{"type": "mention", "offset": 0, "length": 10}]
    )
    item, _ = parse_update(other, ACCOUNT, "bot_1", "shop_bot")
    assert item is not None
    assert not item.mentioned
    _, asked = parse_update(_update("/id", group), ACCOUNT, "bot_1", "shop_bot")
    assert asked == "-100"
    _, asked = parse_update(_update("/id@other_bot", group), ACCOUNT, "bot_1", "shop_bot")
    assert asked is None
    bot_msg = _update("hi", group)
    bot_msg["message"]["from"]["is_bot"] = True
    assert parse_update(bot_msg, ACCOUNT, "bot_1", "shop_bot") == (None, None)
    photo = _update("", {"id": 42, "type": "private"}, photo=[{}], caption="Mẫu này còn không")
    del photo["message"]["text"]
    item, _ = parse_update(photo, ACCOUNT, "bot_1", "shop_bot")
    assert item is not None
    assert item.kind == "photo"
    assert item.text == "Mẫu này còn không"


def test_telegram_account_api(brain: AppState, client: TestClient, owner_secret: str) -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        calls.append(method)
        if "BAD" in request.url.path:
            return httpx.Response(401, json={"ok": False})
        return httpx.Response(
            200,
            json={"ok": True, "result": {"id": 999, "is_bot": True, "username": "shop_bot",
                                         "first_name": "Shop"}},
        )  # fmt: skip

    brain.chatbots.telegram.transport = httpx.MockTransport(handle)
    assert client.get("/api/chatbots").status_code == 401
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    bad = client.post(
        "/api/chatbots-accounts",
        json={"channel": "telegram", "token": "100001:BADBADBADBADBADBADBADBAD"},
        headers=headers,
    )
    assert bad.status_code == 502
    assert "BAD" not in bad.text
    # v0.1.24: a token pasted without its bot id is refused before any call to Telegram.
    calls_before = len(calls)
    lost_id = client.post(
        "/api/chatbots-accounts",
        json={"channel": "telegram", "token": "AAAAexampletokenwithoutbotidprefix00"},
        headers=headers,
    )
    assert lost_id.status_code == 422
    assert "dấu hai chấm" in lost_id.text
    assert len(calls) == calls_before
    token = "123456:SECRET-token-0123456789abc"
    added = client.post(
        "/api/chatbots-accounts", json={"channel": "telegram", "token": token}, headers=headers
    )
    assert added.status_code == 201, added.text
    account = added.json()
    assert account["external_id"] == "shop_bot"
    assert token not in json.dumps(account)
    assert brain.secrets.get(f"chatbot.{account['id']}.token") == token
    # The owner's own Eve bot cannot be a customer bot.
    brain.secrets.set("channel.telegram.bot_token", "777000:owner", actor="t")
    clash = client.post(
        "/api/chatbots-accounts",
        json={"channel": "telegram", "token": "777000:owner-other-token-abcdef"},
        headers=headers,
    )
    assert clash.status_code == 409
    listed = client.get("/api/chatbots").json()
    assert token not in json.dumps(listed)
    removed = client.delete(f"/api/chatbots-accounts/{account['id']}", headers=headers)
    assert removed.status_code == 204
    from eve.core.errors import NotFoundError

    with pytest.raises(NotFoundError):
        brain.secrets.get(f"chatbot.{account['id']}.token")


def test_bot_api_and_try(brain: AppState, client: TestClient, owner_secret: str) -> None:
    brain.chat.registry.override("fake", lambda: Script(["Dạ shop mở cửa 8h ạ."]))
    agent = make_agent(brain)
    csrf = login(client, owner_secret)
    headers = {"X-CSRF-Token": csrf}
    created = client.post(
        "/api/chatbots", json={"name": "Nhi", "agent_slug": agent}, headers=headers
    )
    assert created.status_code == 201, created.text
    bot = created.json()
    assert bot["enabled"] is False
    assert bot["folder"] == "chatbot/nhi"
    raised = client.patch(f"/api/chatbots/{bot['id']}", json={"level": "full"}, headers=headers)
    assert raised.status_code == 422
    tried = client.post(
        f"/api/chatbots/{bot['id']}/try", json={"text": "Mấy giờ mở cửa?"}, headers=headers
    )
    assert tried.status_code == 200, tried.text
    assert tried.json()["parts"] == ["Dạ shop mở cửa 8h ạ."]
    on = client.post(f"/api/chatbots/{bot['id']}/enabled", json={"on": True}, headers=headers)
    assert on.json()["enabled"] is True
    gone = client.delete(f"/api/chatbots/{bot['id']}", headers=headers)
    assert gone.status_code == 204
    assert client.get("/api/chatbots").json()["bots"] == []


# -- Zalo -----------------------------------------------------------------------------------


class FakeZalo:
    available = True

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries
        self.sent: list[str] = []

    def on_feed(self, listener: Any) -> None:
        self.listener = listener

    async def account_messages(
        self, account_id: str, thread_id: str | None, since: int | None, limit: int, **_: Any
    ) -> dict[str, Any]:
        rows = [e for e in self.entries if e["seq"] > (since or 0)][:limit]
        return {"messages": rows, "cursor": rows[-1]["seq"] if rows else since or 0}

    async def account_profile_name(self, account_id: str, thread_id: str) -> str:
        return ""

    async def account_labels(self, *_: Any) -> list[dict[str, Any]]:
        return [{"name": "Gia đình", "threads": [{"thread_id": "fam", "type": "user"}]}]

    async def account_send(self, account_id: str, thread_id: str, text: str, kind: str,
                           **_: Any) -> str:  # fmt: skip
        self.sent.append(text)
        return f"z{len(self.sent)}"


def _entry(seq: int, text: str, **kw: Any) -> dict[str, Any]:
    base = {"seq": seq, "thread_id": "u1", "type": "user", "kind": "text", "msg_id": f"x{seq}",
            "sender_id": "u1", "sender_name": "Khách", "text": text}  # fmt: skip
    base.update(kw)
    return base


def test_zalo_bridge_filters(brain: AppState) -> None:
    store = brain.chatbots.store
    agent = make_agent(brain)
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    bot = store.create(
        {"name": "Nhi", "agent_slug": agent, "account_ids": [account.id],
         "skip_labels": ["Gia đình"]},
        actor="t",
    )  # fmt: skip
    fake = FakeZalo([_entry(1, "tin cũ trước khi thêm")])
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]
    bridge.owner_ref = lambda: "owner1"
    handed: list[Incoming] = []

    async def capture(item: Incoming, stored: Any = None) -> None:
        handed.append(item)
        stored.set_result(None)

    brain.chatbots.runtime.receive = capture  # type: ignore[method-assign]
    acc = store.account(account.id)
    # A new account starts at the end: the old message is never answered.
    assert asyncio.run(bridge.read_once(acc)) == 0
    assert store.offsets(account.id)[1] == 1
    fake.entries += [
        _entry(2, "Cho hỏi giá"),
        _entry(3, "cũ", replayed=True),
        _entry(4, "mới khôi phục", replayed=True, recovered=True),
        _entry(5, "", kind="sticker"),
        _entry(6, "Anh đây", sender_id="owner1"),
        _entry(7, "Dạ shop chào", from_self=True, sender_id="me1", msg_id="z9"),
        _entry(8, "@Shop ơi", thread_id="g1", type="group", mentions=["me1"]),
    ]
    store.add_message(bot.id, account.id, "u1", "out", "Dạ shop chào", msg_id="z9")

    async def run() -> int:
        count = await bridge.read_once(store.account(account.id))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return count

    assert asyncio.run(run()) == 3
    assert [i.text for i in handed] == ["Cho hỏi giá", "mới khôi phục", "@Shop ơi"]
    assert handed[2].mentioned is True  # learned its own uid from the echo
    assert store.account(account.id).external_uid == "me1"
    # Typed on the nick by hand (not an echo): the owner; the bot yields there.
    fake.entries.append(_entry(9, "Để chị gọi lại", from_self=True, sender_id="me1"))

    async def run_all() -> None:
        await bridge.read_once(store.account(account.id))
        # The owner's message is a task too, written in order after the customer's.
        await asyncio.gather(*brain.chatbots.runtime._tasks)

    asyncio.run(run_all())
    chat = store.chat(bot.id, account.id, "u1")
    assert chat is not None
    assert chat.last_owner_at is not None


def test_zalo_backlog_is_read_page_by_page(
    brain: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV5-08: more than 100 new entries. The sidecar says ``has_more``; the count of a page
    says nothing, an entry Eve cannot read is not in it."""
    store = brain.chatbots.store
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    store.create(
        {"name": "Nhi", "agent_slug": make_agent(brain), "account_ids": [account.id]}, actor="t"
    )
    store.account_state(account.id, cursor=1)
    monkeypatch.setattr("eve.chatbots.zalo.PAGE", 10)
    monkeypatch.setattr("eve.chatbots.zalo.MAX_PAGES", 2)
    handed: list[str] = []

    async def capture(item: Incoming, stored: Any = None) -> None:
        handed.append(item.text)
        stored.set_result(None)

    brain.chatbots.runtime.receive = capture  # type: ignore[method-assign]

    class Sidecar(FakeZalo):
        async def account_messages(
            self, account_id: str, thread_id: str | None, since: int | None, limit: int, **kw: Any
        ) -> dict[str, Any]:
            assert kw == {"oldest_first": True}
            rows = [e for e in self.entries if e["seq"] > (since or 0)]
            page = rows[:limit]
            return {
                "messages": page[1:],
                "cursor": page[-1]["seq"] if page else since or 0,
                "has_more": len(rows) > limit,
            }

    fake: FakeZalo = Sidecar([_entry(n, f"tin {n}") for n in range(2, 27)])
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]

    async def rounds() -> list[bool]:
        full = []
        for _ in range(3):
            await bridge.read_once(store.account(account.id))
            await asyncio.sleep(0)
            event = bridge._wake.setdefault("z1", asyncio.Event())
            full.append(event.is_set())
            event.clear()
        return full

    # After MAX_PAGES the next round starts at once instead of a minute later.
    assert asyncio.run(rounds()) == [True, False, False]
    assert handed == [f"tin {n}" for n in range(2, 27) if n not in (2, 12, 22)]
    # A sidecar from before v0.1.34 does not say it: a full page means there may be more.
    fake = FakeZalo([_entry(n, f"cũ {n}") for n in range(30, 55)])
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]
    handed.clear()
    assert asyncio.run(rounds()) == [True, False, False]
    assert handed == [f"cũ {n}" for n in range(30, 55)]


def test_zalo_group_title_comes_with_the_message_and_is_backfilled(brain: AppState) -> None:
    store = brain.chatbots.store
    agent = make_agent(brain)
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    bot = store.create({"name": "Nhi", "agent_slug": agent, "account_ids": [account.id]}, actor="t")

    class Names(FakeZalo):
        async def account_threads(self, account_id: str, query: str, kind: str = "all") -> Any:
            assert kind == "group"
            names = {"900": "Hội chợ Đà Nẵng", "901": ""}
            return [{"thread_id": query, "type": "group", "name": names.get(query, "")}]

        async def account_profile_name(self, account_id: str, thread_id: str) -> str:
            return {"u7": "Lan Anh"}.get(thread_id, "")

    fake = Names([_entry(1, "cũ")])
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]
    bridge.owner_ref = lambda: "owner1"
    handed: list[Incoming] = []

    async def capture(item: Incoming, stored: Any = None) -> None:
        handed.append(item)
        stored.set_result(None)

    brain.chatbots.runtime.receive = capture  # type: ignore[method-assign]
    assert asyncio.run(bridge.read_once(store.account(account.id))) == 0
    fake.entries.append(
        _entry(2, "Giá bao nhiêu?", thread_id="g5", type="group", group_name="Khách VIP")
    )
    assert asyncio.run(bridge.read_once(store.account(account.id))) == 1
    assert handed[0].title == "Khách VIP"
    # Groups seen before names were kept: asked from Zalo by id; the one Zalo cannot name stays.
    for chat_id in ("900", "901"):
        store.seen(bot.id, account.id, chat_id, "group", "")
    store.seen(bot.id, account.id, "u7", "private", "")
    store.seen(bot.id, account.id, "u8", "private", "")
    assert sorted(store.untitled_groups(account.id)) == ["900", "901"]
    assert sorted(store.unnamed_privates(account.id)) == ["u7", "u8"]
    # v0.1.6: a person nobody named (the account wrote first) is asked from Zalo as well.
    assert asyncio.run(bridge.title_round(store.account(account.id))) == 2
    person = store.chat(bot.id, account.id, "u7")
    assert person is not None
    assert person.title == "Lan Anh"
    # What Zalo could not name waits before the next try, so it does not block the others.
    assert store.unnamed_privates(account.id, skip={"u8"}) == []
    assert asyncio.run(bridge.title_round(store.account(account.id))) == 0
    chat = store.chat(bot.id, account.id, "900")
    assert chat is not None
    assert chat.title == "Hội chợ Đà Nẵng"
    assert store.untitled_groups(account.id) == ["901"]
    store.seen(bot.id, account.id, "900", "group", "Tên khác")  # a later name still replaces
    again = store.chat(bot.id, account.id, "900")
    assert again is not None
    assert again.title == "Tên khác"


def test_zalo_echo_by_text_before_the_send_returns(brain: AppState) -> None:
    store = brain.chatbots.store
    fake = FakeZalo([])
    bridge = ZaloChatbots(store, brain.chatbots.runtime, fake)  # type: ignore[arg-type]
    account = AccountView("acc_z", "zalo_personal", "Z", "z1", "me1", "bot_x", "", None, utcnow())
    asyncio.run(bridge.send(account, "u1", "private", "Xin chào"))
    assert bridge._is_echo("z1", "u1", "Xin chào")
    assert not bridge._is_echo("z1", "u1", "Xin chào")  # consumed once


def test_zalo_avatars_are_fetched_kept_small_and_deleted_with_the_chat(brain: AppState) -> None:
    store = brain.chatbots.store
    agent = make_agent(brain)
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    bot = store.create({"name": "Nhi", "agent_slug": agent, "account_ids": [account.id]}, actor="t")
    picture = b"\x89PNG\r\n\x1a\n" + b"x" * 40

    class Pictures(FakeZalo):
        async def account_avatar(self, account_id: str, thread_id: str, chat_type: str) -> Any:
            if thread_id == "u1":
                return {"content_type": "image/png", "data": picture}
            if thread_id == "u2":
                return {"content_type": "text/html", "data": b"<script>"}
            return None

    bridge = ZaloChatbots(store, brain.chatbots.runtime, Pictures([]))  # type: ignore[arg-type]
    for chat_id, kind in (("u1", "private"), ("u2", "private"), ("g3", "group")):
        store.seen(bot.id, account.id, chat_id, kind, "")
    asked: list[str] = []
    listen = (brain.db.engine, "before_cursor_execute", lambda *a: asked.append(a[2]))
    sa_event.listen(*listen)
    rows = {chat_id: row for row, chat_id, _ in store.avatar_candidates(account.id)}
    store.member_avatar_candidates(account.id)
    sa_event.remove(*listen)
    assert len(asked) == 4
    assert not any("data_enc" in sql for sql in asked)  # never the pictures themselves
    assert sorted(rows) == ["g3", "u1", "u2"]
    assert asyncio.run(bridge.avatar_round(store.account(account.id))) == 1
    # Kept: the one good image. A wrong type or no picture is not kept and waits before a retry.
    assert store.avatar_of(rows["u1"]) == ("image/png", picture)
    assert store.avatar_of(rows["u2"]) is None
    assert store.avatar_of(rows["g3"]) is None
    assert store.avatar_candidates(account.id) == []
    # Stored encrypted: the raw column never holds the picture.
    with brain.db.session() as session:
        token = session.scalars(
            select(ChatbotAvatar.data_enc).where(ChatbotAvatar.chat_row_id == rows["u1"])
        ).one()
    assert token
    assert base64.b64encode(picture).decode() not in token
    # Too big or not an image is refused outright.
    assert not store.save_avatar(rows["u1"], "image/png", b"x" * (300 * 1024 + 1))
    assert not store.save_avatar(rows["u1"], "image/svg+xml", b"<svg/>")
    # Deleted with the conversation.
    brain.chatbots.inbox.delete(rows["u1"], actor="t")
    assert store.avatar_of(rows["u1"]) is None


def test_zalo_group_members_get_their_own_pictures(brain: AppState) -> None:
    """v0.1.8: each person who writes in a group has a picture of their own (asked as a person,
    never as the group), kept small and encrypted, and erased with that person's data."""
    store = brain.chatbots.store
    agent = make_agent(brain)
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    bot = store.create({"name": "Nhi", "agent_slug": agent, "account_ids": [account.id]}, actor="t")
    picture = b"\x89PNG\r\n\x1a\n" + b"y" * 40
    asked: list[tuple[str, str]] = []

    class Pictures(FakeZalo):
        async def account_avatar(self, account_id: str, thread_id: str, chat_type: str) -> Any:
            asked.append((thread_id, chat_type))
            if thread_id == "m1":
                return {"content_type": "image/png", "data": picture}
            if thread_id == "m2":
                return {"content_type": "text/html", "data": b"<script>"}
            return None

    bridge = ZaloChatbots(store, brain.chatbots.runtime, Pictures([]))  # type: ignore[arg-type]
    store.seen(bot.id, account.id, "g1", "group", "Nhóm")
    store.seen(bot.id, account.id, "u9", "private", "Riêng")
    for sender, name in (("m1", "An"), ("m2", "Bình"), ("m3", "Chi")):
        store.add_message(
            bot.id, account.id, "g1", "in", "chào", sender_id=sender, sender_name=name
        )
    # A private chat's contact is not a group member: only group speakers are asked.
    store.add_message(bot.id, account.id, "u9", "in", "alo", sender_id="u9", sender_name="Riêng")
    assert sorted(store.member_avatar_candidates(account.id)) == ["m1", "m2", "m3"]
    assert asyncio.run(bridge.member_avatar_round(store.account(account.id))) == 1
    assert sorted(asked) == [("m1", "private"), ("m2", "private"), ("m3", "private")]
    assert store.member_avatar_of(account.id, "m1") == ("image/png", picture)
    assert store.member_avatar_of(account.id, "m2") is None  # wrong type: refused
    assert store.member_avatar_of(account.id, "m3") is None  # Zalo gave none
    assert store.member_avatar_candidates(account.id) == []  # failures wait before a retry
    # Stored encrypted; too big or not an image is refused outright.
    with brain.db.session() as session:
        token = session.scalars(
            select(ChatbotMemberAvatar.data_enc).where(ChatbotMemberAvatar.member_id == "m1")
        ).one()
    assert token
    assert base64.b64encode(picture).decode() not in token
    assert not store.save_member_avatar(account.id, "m1", "image/png", b"x" * (300 * 1024 + 1))
    assert not store.save_member_avatar(account.id, "m1", "image/svg+xml", b"<svg/>")
    assert not store.save_member_avatar(account.id, "x" * 129, "image/png", picture)
    # Erasing that person's data removes their picture too.
    store.erase_customer(bot.id, account.id, "m1", actor="t")
    assert store.member_avatar_of(account.id, "m1") is None


def test_check_account_calls_a_logged_in_zalo_healthy(brain: AppState) -> None:
    """A Zalo account the server shows as "logged_in" is fine; only a logged-out one is an error."""
    store = brain.chatbots.store
    account = store.add_account("zalo_personal", "Zalo shop", external_id="z1", actor="t")
    state = {"value": "logged_in"}

    class Adapter:
        async def accounts(self) -> list[dict[str, Any]]:
            return [{"id": "z1", "state": state["value"]}]

    service = brain.chatbots
    service.zalo = SimpleNamespace(adapter=Adapter())  # type: ignore[assignment]
    assert asyncio.run(service.check_account(account.id)).last_error == ""
    state["value"] = "unknown"  # just after a restart: nothing to report yet
    assert asyncio.run(service.check_account(account.id)).last_error == ""
    state["value"] = "logged_out"
    assert "chưa đăng nhập" in asyncio.run(service.check_account(account.id)).last_error


def test_telegram_call_has_one_deadline_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Telegram call that never answers ends with Eve's own reason (v0.1.23), not after the
    tunnel's time limit with a page that has no message."""
    from eve.chatbots import telegram as tg

    class Hang(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(30)
            raise AssertionError("not reached")

    async def run() -> None:
        api = tg.TelegramApi("1:abc", Hang())
        with pytest.raises(tg.TelegramError) as caught:
            await api.call("getMe", read_timeout=-14.9)  # deadline = 0.1 s
        assert "no answer" in caught.value.message

    asyncio.run(run())


def test_messenger_picture_reason_is_listed_with_the_account(
    brain: AppState, client: TestClient, owner_secret: str
) -> None:
    """The reason Meta gave for missing customer pictures comes back with the account (v0.1.23):
    the bot's log has no screen, so the channel row is where the owner reads it."""
    account = brain.chatbots.store.add_account(
        "messenger", "Trang A", external_id="p1", external_uid="p1", actor="t"
    )
    login(client, owner_secret)
    row = client.get("/api/chatbots").json()["accounts"][0]
    assert row["note"] == ""
    brain.chatbots.messenger._picture_why[account.id] = "Messenger: (#100) no permission"
    row = client.get("/api/chatbots").json()["accounts"][0]
    assert row["note"] == "Messenger: (#100) no permission"
