# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Chatbot page, part 3C (v0.0.3 Đợt 3): the Bộ phán xử nhóm ("Tự đánh giá" in groups)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from eve.chatbots.judge import policy as P  # noqa: N812 - short name for the rule module
from eve.chatbots.judge.models import JudgeDecision
from eve.chatbots.runtime import Incoming
from eve.state import AppState
from tests.test_chatbots import Script, incoming, make_bot, receive

GROUP = "-100"


@pytest.fixture
def brain(state: AppState) -> AppState:
    state.init_vault()
    return state


class Asked:
    """The judge's Model, scripted per kind; records what it was asked."""

    def __init__(self, **answers: Any) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str]] = []

    async def __call__(self, system: str, prompt: str, kind: str, timeout: float) -> str | None:
        self.calls.append((kind, prompt))
        value = self.answers.get(kind)
        if isinstance(value, list):
            return value.pop(0) if value else None
        return value

    def kinds(self) -> list[str]:
        return [k for k, _ in self.calls]


def verdict(v: str, score: float, reaction: str = "") -> str:
    return json.dumps({"verdict": v, "score": score, "reason": "vì", "reaction": reaction})


def judge_bot(brain: AppState, asked: Asked, **kw: Any) -> tuple[str, str, Any]:
    brain.chat.registry.override("fake", lambda: Script(["Dạ áo thun giá 100k ạ"] * 5))
    bot_id, account_id, sender = make_bot(
        brain, audience="all", risk_ack=True, reply_when="auto", judge_trainers=["777"], **kw
    )
    brain.brain.write(
        "chatbot/nhi/bang-gia.md",
        "# Bảng giá áo thun\nÁo thun cotton giá 100k, áo polo giá 150k. Giao hàng toàn quốc.",
        {"title": "Bảng giá áo thun"},
        actor="trung",
        message="test",
    )
    runtime = brain.chatbots.runtime
    assert runtime.judge is not None
    runtime.judge.ask = asked
    runtime.judge_pace_s = 0
    return bot_id, account_id, sender


def group_msg(bot_id: str, account_id: str, text: str, **kw: Any) -> Incoming:
    base: dict[str, Any] = {"chat_id": GROUP, "chat_type": "group", "sender_id": "555"}
    base.update(kw)
    return incoming(bot_id, account_id, text, **base)


def decisions(brain: AppState, bot_id: str) -> list[Any]:
    judge = brain.chatbots.runtime.judge
    assert judge is not None
    return judge.store.decisions(bot_id)


# -- rules (no Model) -------------------------------------------------------------------------


def test_address_gate_threshold_and_parsers() -> None:
    aliases = P.usable_aliases(["Bé Na"], ["Bot", "Shop Áo Đẹp"])
    assert "be na" in aliases
    assert "shop ao dep" in aliases
    assert "bot" not in aliases  # an automatic name needs 4 letters
    assert P.detect_address("hi", aliases, mentioned=True) == ("certain", "tag")
    assert P.detect_address("Bé Na ơi giá áo bao nhiêu", aliases)[0] == "certain"
    assert P.detect_address("hôm nay trời đẹp ghê", aliases)[0] == "none"
    assert P.threshold("medium", 0.0) == pytest.approx(0.60)
    assert P.threshold("high", -0.5) == pytest.approx(0.30)  # clamped
    assert P.threshold("low", 0.5) == pytest.approx(0.90)

    def sig(question: float) -> P.Signals:
        return P.Signals(
            level="none", evidence="", question=question, follow_up=False, open_question="",
            sender_role="new", pace=0.0, starts_with_tag=False,
        )  # fmt: skip

    chatter = sig(0.0)
    assert P.coarse_gate("haha ok", chatter, has_positive=False, tag_case=False,
                         consider_tagged=False) == (False, "no_signal")  # fmt: skip
    assert P.coarse_gate("ok", chatter, has_positive=False, tag_case=False,
                         consider_tagged=False) == (False, "junk")  # fmt: skip
    asked = sig(0.9)
    assert P.coarse_gate("cho hỏi giá áo bao nhiêu vậy", asked, has_positive=False,
                         tag_case=False, consider_tagged=False)[0] is True  # fmt: skip
    assert P.parse_verdict('xx {"verdict":"reply","score":2} yy') == P.Verdict("reply", 1.0, "", "")
    assert P.parse_verdict('{"verdict":"maybe","score":0.5}') is None
    assert P.parse_verdict('{"verdict":"reply","score":"0.9"}') is None  # nothing is guessed
    teach = P.parse_teaching('{"is_teaching":true,"kind":"alias","alias":"Bé Na","rule":""}')
    assert teach is not None
    assert teach.alias == "Bé Na"
    assert P.parse_teaching('{"is_teaching":false}') is None


# -- deciding ---------------------------------------------------------------------------------


def test_judge_reply_sends_and_remembers_the_reply(brain: AppState) -> None:
    asked = Asked(judge=verdict("reply", 0.9), profile=None)
    bot_id, account_id, sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "Cho hỏi áo thun giá bao nhiêu vậy mọi người?"))
    assert len(sender.sent) == 1
    assert "judge" in asked.kinds()
    prompt = next(p for k, p in asked.calls if k == "judge")
    assert "100k" in prompt  # the document passage grounds the decision
    [d] = decisions(brain, bot_id)
    assert (d.verdict, d.candidate, d.level) == ("reply", True, "none")
    assert d.threshold == pytest.approx(0.60)
    judge = brain.chatbots.runtime.judge
    assert judge is not None
    window = judge.recent((bot_id, account_id, GROUP), skip_last=False)
    assert window[-1].is_bot


def test_below_threshold_is_silent_with_reason_and_reaction(brain: AppState) -> None:
    asked = Asked(judge=verdict("reply", 0.5, "like"))
    bot_id, account_id, sender = judge_bot(brain, asked)
    receive(
        brain,
        group_msg(
            bot_id, account_id, "Áo thun có size XL không ta?", channel="zalo_personal", msg_id="z1"
        ),
    )
    assert sender.sent == []
    assert sender.reactions == ["like"]
    [d] = decisions(brain, bot_id)
    assert (d.verdict, d.code) == ("silent", "below_threshold")
    msgs = brain.chatbots.inbox.messages(brain.chatbots.inbox.conversations()["items"][0]["id"])
    assert msgs[-1]["skip_reason"] == "below_threshold"


def test_chatter_never_reaches_the_model(brain: AppState) -> None:
    asked = Asked(judge=verdict("reply", 1.0))
    bot_id, account_id, sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "ok"))
    receive(brain, group_msg(bot_id, account_id, "haha vui ghê", msg_id="12"))
    receive(brain, group_msg(bot_id, account_id, "@Tuấn mai đi cà phê nha", msg_id="11"))
    assert sender.sent == []
    assert "judge" not in asked.kinds()
    codes = sorted(d.code for d in decisions(brain, bot_id))
    assert codes == ["addressed_other", "junk", "no_signal"]


def test_called_by_name_answers_without_the_judge_model(brain: AppState) -> None:
    asked = Asked(judge=verdict("silent", 0.0))
    bot_id, account_id, sender = judge_bot(brain, asked, judge_aliases=["Bé Na"])
    receive(brain, group_msg(bot_id, account_id, "Bé Na ơi áo polo còn màu đen không"))
    assert len(sender.sent) == 1
    assert "judge" not in asked.kinds()
    [d] = decisions(brain, bot_id)
    assert (d.level, d.verdict) == ("certain", "reply")
    # The customer waits in the Hộp thư only when the bot was called.
    with brain.db.session() as session:
        from eve.chatbots.models import ChatbotChat

        assert session.query(ChatbotChat).one().waiting is False  # answered


def test_judge_failure_means_silence(brain: AppState) -> None:
    asked = Asked(judge="không phải JSON")
    bot_id, account_id, sender = judge_bot(brain, asked)
    receive(
        brain, group_msg(bot_id, account_id, "Giao hàng ra Đà Nẵng mất mấy ngày vậy mọi người?")
    )
    assert sender.sent == []
    [d] = decisions(brain, bot_id)
    assert d.code == "policy_error"


def test_unprompted_reply_waits_and_steps_back_when_someone_answers(brain: AppState) -> None:
    asked = Asked(judge=verdict("reply", 0.95))
    bot_id, account_id, sender = judge_bot(brain, asked)
    runtime = brain.chatbots.runtime
    runtime.judge_pace_s = 0.3

    async def go() -> None:
        first = runtime.spawn(
            runtime.receive(group_msg(bot_id, account_id, "Áo polo giá bao nhiêu vậy shop?"))
        )
        await asyncio.sleep(0.15)
        await runtime.receive(
            group_msg(bot_id, account_id, "haha ok", sender_id="556", sender_name="Tú", msg_id="12")
        )
        await first

    asyncio.run(go())
    assert sender.sent == []
    codes = [d.code for d in decisions(brain, bot_id)]
    assert "pace_changed" in codes


# -- learning ---------------------------------------------------------------------------------


def test_asking_again_marks_missed_and_lowers_the_bar(brain: AppState) -> None:
    asked = Asked(judge=[verdict("silent", 0.2), verdict("reply", 0.9)])
    bot_id, account_id, _sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "Áo thun cotton giá bao nhiêu vậy?"))
    receive(brain, group_msg(bot_id, account_id, "sao không trả lời vậy bot ơi", msg_id="11"))
    judge = brain.chatbots.runtime.judge
    assert judge is not None
    first = min(decisions(brain, bot_id), key=lambda d: d.id)
    assert first.label == "missed"
    assert judge.store.offset(bot_id, account_id, GROUP) < 0
    assert any("label:missed" in c["reason"] for c in judge.store.case_list(bot_id))


def test_owner_thumb_and_takeover_mark_intruded(brain: AppState) -> None:
    asked = Asked(judge=verdict("reply", 0.9))
    bot_id, account_id, _sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "Áo thun giao trong mấy ngày vậy?"))
    judge = brain.chatbots.runtime.judge
    assert judge is not None
    [d] = decisions(brain, bot_id)
    after = judge.owner_label(bot_id, d.id, "down")
    assert after.label == "intruded"
    assert judge.store.offset(bot_id, account_id, GROUP) > 0
    again = judge.owner_label(bot_id, d.id, "up")  # changing the mind undoes the first label
    assert again.label == "correct"
    assert judge.store.offset(bot_id, account_id, GROUP) == pytest.approx(0.0, abs=1e-6)
    receive(brain, group_msg(bot_id, account_id, "Còn áo polo size M không shop?", msg_id="13"))
    row = brain.chatbots.inbox.conversations()["items"][0]["id"]
    asyncio.run(brain.chatbots.runtime.owner_reply(row, "Để chị kiểm tra nha"))
    newest = max(decisions(brain, bot_id), key=lambda x: x.id)
    assert newest.label == "intruded"  # "Tiếp quản" in a group


def test_trainer_teaches_a_name_and_a_lesson(brain: AppState) -> None:
    teach = json.dumps({"is_teaching": True, "kind": "alias", "alias": "Bé Na", "rule": ""})
    asked = Asked(judge=verdict("silent", 0.1), teach=teach)
    bot_id, account_id, _sender = judge_bot(brain, asked, judge_aliases=["Nhi"])
    receive(
        brain,
        group_msg(bot_id, account_id, "Nhi ơi, ai gọi Bé Na là gọi em đó nha", sender_id="777"),
    )
    assert "Bé Na" in brain.chatbots.store.bot(bot_id).judge_aliases
    # A stranger cannot teach.
    asked.calls.clear()
    receive(brain, group_msg(bot_id, account_id, "Nhi ơi gọi em là Sếp", msg_id="14"))
    assert "teach" not in asked.kinds()


def test_role_profile_and_seed_cases_are_written_once(brain: AppState) -> None:
    seeds = json.dumps(
        [{"text": "giá áo thun bao nhiêu", "verdict": "reply", "reason": "hỏi giá"},
         {"text": "mai đi nhậu không", "verdict": "silent", "reason": "chuyện riêng"}]
    )  # fmt: skip
    profile = "Đảm nhiệm:\n- tư vấn áo thun\nKhông đảm nhiệm:\n- chuyện riêng của nhóm"
    asked = Asked(judge=verdict("silent", 0.1), profile=[profile, seeds])
    bot_id, account_id, _sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "chào cả nhà"))
    judge = brain.chatbots.runtime.judge
    assert judge is not None
    text, digest, by_owner = judge.store.profile(bot_id)
    assert "tư vấn áo thun" in text
    assert digest
    assert not by_owner
    assert len(judge.store.case_list(bot_id)) == 2
    receive(brain, group_msg(bot_id, account_id, "chào cả nhà lần nữa", msg_id="15"))
    assert asked.kinds().count("profile") == 2  # not again: checked at most every 5 minutes


def test_reaction_on_the_bots_reply_is_a_weak_correct(brain: AppState) -> None:
    asked = Asked(judge=verdict("reply", 0.9))
    bot_id, account_id, _sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "Áo thun có màu trắng không shop?"))
    runtime = brain.chatbots.runtime
    account = brain.chatbots.store.account(account_id)
    asyncio.run(runtime.reaction_seen(account, GROUP, "556", "m1", "heart"))
    [d] = decisions(brain, bot_id)
    assert d.label == "correct"
    # Someone else's message, or an unknown reaction: nothing.
    asyncio.run(runtime.reaction_seen(account, GROUP, "557", "not-the-bot", "angry"))
    assert decisions(brain, bot_id)[0].label == "correct"


# -- privacy ----------------------------------------------------------------------------------


def test_judge_text_is_encrypted_and_forgotten(brain: AppState) -> None:
    asked = Asked(judge=verdict("silent", 0.1))
    bot_id, account_id, _sender = judge_bot(brain, asked)
    receive(brain, group_msg(bot_id, account_id, "Áo thun BÍMẬT999 giá bao nhiêu?"))
    receive(
        brain,
        group_msg(bot_id, account_id, "Áo polo giá bao nhiêu?", sender_id="556", msg_id="16"),
    )
    with brain.db.session() as session:
        rows = session.query(JudgeDecision).all()
        assert rows
        assert all("BÍMẬT999" not in r.text_enc for r in rows)
    judge = brain.chatbots.runtime.judge
    assert judge is not None
    assert any("BÍMẬT999" in d.text for d in decisions(brain, bot_id))
    # Q5 erase of one person: their decisions and window lines go, others stay.
    counts = brain.chatbots.erase_customer(bot_id, account_id, "555", actor="owner")
    assert counts["judge"] == 1
    assert [d.sender_id for d in decisions(brain, bot_id)] == ["556"]
    lines = judge.recent((bot_id, account_id, GROUP), skip_last=False)
    assert all(line.sender_id != "555" for line in lines)
    # Deleting the conversation forgets the chat.
    row = brain.chatbots.inbox.conversations()["items"][0]["id"]
    brain.chatbots.inbox.delete(row, actor="owner")
    assert decisions(brain, bot_id) == []
    # Deleting the bot drops every judge row of it.
    receive(brain, group_msg(bot_id, account_id, "Áo polo còn không?", msg_id="17"))
    brain.chatbots.delete_bot(bot_id, actor="owner")
    assert decisions(brain, bot_id) == []
