# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""EVE-100 part (a): Models page storage, accounts, order of use, failover, background chain."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.core import migrate
from eve.core.errors import ConflictError
from eve.jobs.module import notice_url
from eve.learning.service import LearningService
from eve.providers import catalog
from eve.providers.anthropic_api import AnthropicProvider
from eve.providers.base import (
    Message,
    ProviderError,
    ProviderRequest,
    ProviderUnavailableError,
    Role,
    TextDelta,
    ToolCall,
    ToolDoneEvent,
)
from eve.providers.effort import (
    deepseek_thinking,
    gemini_thinking,
    groq_effort,
    ollama_think,
    openai_effort,
)
from eve.providers.failover import (
    REST_AUTH_S,
    REST_LIMIT_S,
    RestBook,
    kind_from_status,
    kind_from_text,
    rest_seconds,
    retry_after_from,
)
from eve.providers.models import ModelsSettingRecord
from eve.providers.ollama import docker_host, suggested_url
from eve.providers.openai_compat import DeepSeekProvider, to_openai_messages
from eve.providers.routing import (
    Background,
    Picks,
    Profile,
    RoutingDoc,
    background_route,
    chat_route,
    effective_order,
)
from eve.providers.service import (
    LOCAL_BACK_AFTER,
    LOCAL_WATCH_S,
    ROUTING,
    KeyTestFailedError,
    ModelsService,
    ModelsSettingError,
    NoticeRequiredError,
    check_endpoint,
    parse_picks,
)
from eve.state import AppState
from tests.conftest import login
from tests.fakes import FakeProvider

NOW = "2026-11-29 03:00:00"


def _accounts(table: dict[str, list[tuple[str | None, float]]]):  # type: ignore[no-untyped-def]
    return lambda provider, model=None: table.get(provider, [])


# -- pure routing --------------------------------------------------------------------------


def test_order_drops_disconnected_cards_and_appends_new_ones() -> None:
    assert effective_order(["openai", "anthropic", "groq"], ["anthropic", "gemini", "openai"]) == [
        "openai",
        "anthropic",
        "gemini",
    ]


def test_chat_route_pin_first_then_order_with_card_settings() -> None:
    doc = RoutingDoc(
        order=["anthropic", "openai"],
        profiles={
            "openai": Profile(model="gpt-5-mini", effort="low"),
            "anthropic": Profile(effort="high"),
        },
    )
    accounts = _accounts(
        {"anthropic": [("main", 0.0)], "openai": [("main", 0.0)], "groq": [("main", 0.0)]}
    )
    steps = chat_route(doc, ["anthropic", "openai", "groq"], accounts, effort="ultra")
    assert [(s.provider, s.role, s.effort) for s in steps] == [
        ("anthropic", "main", "ultra"),  # the chat chip sets MAIN's level
        ("openai", "fallback", "low"),  # a fallback runs its own card
        ("groq", "fallback", None),
    ]
    pinned = chat_route(doc, ["anthropic", "openai"], accounts, pin="openai", pin_model="gpt-5")
    assert [(s.provider, s.model, s.role) for s in pinned] == [
        ("openai", "gpt-5", "pin"),
        ("anthropic", None, "main"),
    ]


def test_accounts_in_turn_resting_ones_last_and_at_most_three_switches() -> None:
    doc = RoutingDoc(order=["anthropic", "openai"])
    accounts = _accounts(
        {
            "anthropic": [("main", 500.0), ("k2", 0.0), ("k3", 0.0)],
            "openai": [("main", 0.0), ("k2", 100.0)],
        }
    )
    steps = chat_route(doc, ["anthropic", "openai"], accounts)
    assert [(s.provider, s.account) for s in steps] == [
        ("anthropic", "k2"),
        ("anthropic", "k3"),
        ("openai", "main"),
        ("openai", "k2"),  # resting, but wakes before anthropic/main
    ]


def test_background_chain_auto_pick_ladder_main_fallbacks_without_repeats() -> None:
    doc = RoutingDoc(
        order=["anthropic", "claude_code", "openai"],
        profiles={
            "anthropic": Profile(model="claude-opus-5-5"),
            "claude_code": Profile(model="opus"),
        },
        background=Background(auto=True, effort="off"),
        picks={
            "anthropic": Picks(
                light="claude-haiku-5-5",
                mid="claude-sonnet-5-5",
                ladder=["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"],
                sig="x",
            )
        },
    )
    one = _accounts({p: [("main", 0.0)] for p in ("anthropic", "claude_code", "openai")})
    steps = background_route(
        doc,
        ["anthropic", "claude_code", "openai"],
        one,
        tier="light",
        plan_cards=catalog.PLAN_CARDS,
    )
    assert (
        [(s.provider, s.model) for s in steps]
        == [
            ("anthropic", "claude-haiku-5-5"),
            ("anthropic", "claude-sonnet-5-5"),
            ("anthropic", "claude-opus-5-5"),  # MAIN on its own model: already on the ladder
            ("claude_code", "opus"),
            ("openai", None),
        ][: len(steps)]
    )
    fixed = doc.model_copy(
        update={"background": Background(auto=False, provider="openai", model="gpt-5-mini")}
    )
    steps = background_route(fixed, ["anthropic", "claude_code", "openai"], one)
    assert [(s.provider, s.model, s.role) for s in steps][:2] == [
        ("openai", "gpt-5-mini", "background"),
        ("anthropic", "claude-opus-5-5", "main"),
    ]
    # A plan card is tried once, whatever its model.
    plan = doc.model_copy(
        update={"background": Background(auto=False, provider="claude_code", model="haiku")}
    )
    steps = background_route(
        plan, ["anthropic", "claude_code", "openai"], one, plan_cards=catalog.PLAN_CARDS
    )
    assert [s.provider for s in steps].count("claude_code") == 1


# -- failure kinds and rests ---------------------------------------------------------------


def test_failure_kinds_and_rest_times() -> None:
    assert kind_from_status(429) == "limit"
    assert kind_from_status(401) == "auth"
    assert kind_from_status(529) == "down"
    assert kind_from_status(400) == "request"
    assert kind_from_status(404) == "model"
    assert kind_from_text("You've hit your usage limit · resets 3pm") == "limit"
    assert kind_from_text("Invalid API key · Please run /login") == "auth"
    assert retry_after_from("Rate limit. Please try again in 20s.") == 20
    assert retry_after_from("retry-after: 2 min") == 120
    assert rest_seconds(ProviderError("x", kind="limit")) == REST_LIMIT_S
    assert rest_seconds(ProviderError("x", kind="auth")) == REST_AUTH_S
    assert rest_seconds(ProviderError("x", kind="limit", retry_after=7)) == 7
    assert rest_seconds(ProviderError("x", kind="request")) == 0
    assert rest_seconds(ProviderError("x", kind="model")) == REST_AUTH_S


def test_rest_book_expires_and_rests_one_model_only() -> None:
    now = [1000.0]
    book = RestBook(lambda: now[0])
    book.rest("openai", "main", "gpt-5", 60, "limit")
    assert book.resting("openai", "main", "gpt-5") is not None
    # The key's other models stay usable; the page still sees the key resting.
    assert book.resting("openai", "main", "gpt-5-mini") is None
    assert book.resting("openai", "main") is not None
    now[0] += 61
    assert book.resting("openai", "main", "gpt-5") is None
    assert book.resting("openai", "main") is None
    book.rest("openai", "k2", "gpt-5", 60, "limit")
    book.wake("openai")
    assert book.resting("openai", "k2", "gpt-5") is None


# -- Effort per provider -------------------------------------------------------------------


def test_effort_mappings() -> None:
    assert openai_effort("gpt-4o", "high") == {}
    assert openai_effort("gpt-5", "ultra") == {"reasoning_effort": "high"}
    assert openai_effort("gpt-5", "off") == {}
    assert groq_effort("qwen/qwen3-32b", "off") == {"reasoning_effort": "none"}
    assert groq_effort("openai/gpt-oss-120b", "medium") == {"reasoning_effort": "medium"}
    assert groq_effort("llama-3.3-70b", "high") == {}
    assert deepseek_thinking("off") == {"thinking": {"type": "disabled"}}
    assert deepseek_thinking(None) == {"thinking": {"type": "disabled"}}
    assert deepseek_thinking("xhigh") == {
        "thinking": {"type": "enabled"},
        "reasoning_effort": "max",
    }
    assert gemini_thinking("gemini-2.5-flash", "off") == {"thinkingBudget": 0}
    assert gemini_thinking("gemini-2.5-pro", "off") is None
    assert gemini_thinking("gemini-3-pro", "medium") == {"thinkingLevel": "low"}
    assert gemini_thinking("gemini-2.0-flash", "high") is None
    assert ollama_think("qwen3:4b", "off") == {"think": False}
    assert ollama_think("gpt-oss:20b", "high") == {"think": "high"}
    assert ollama_think("gemma3:4b", "high") == {}


# -- DeepSeek ------------------------------------------------------------------------------


def _sse(*chunks: dict[str, Any]) -> str:
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def test_deepseek_off_is_sent_and_reasoning_comes_back_for_tools() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        body = _sse(
            {"choices": [{"delta": {"reasoning_content": "thinking..."}}]},
            {"choices": [{"delta": {"content": "Dạ"}, "finish_reason": "stop"}]},
        )
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    provider = DeepSeekProvider(
        api_key="sk-test",
        default_model="deepseek-flash",
        context_window=128_000,
        timeout=10,
        transport=httpx.MockTransport(handler),
    )
    events = asyncio.run(
        _collect(provider, ProviderRequest(messages=[Message(Role.USER, "hi")], effort="off"))
    )
    assert sent[0]["thinking"] == {"type": "disabled"}
    assert "max_tokens" in sent[0]
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "Dạ"
    assert any(getattr(e, "type", "") == "reasoning" for e in events)
    call = Message(Role.ASSISTANT, "", tool_calls=(), reasoning="r")
    assert "reasoning_content" not in to_openai_messages([call], None, reasoning=True)[0]


def test_deepseek_thinking_400_retries_with_thinking_off() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            return httpx.Response(400, json={"error": {"message": "missing reasoning_content"}})
        body = _sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]})
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    provider = DeepSeekProvider(
        api_key="sk-test",
        default_model="deepseek-flash",
        context_window=128_000,
        timeout=10,
        transport=httpx.MockTransport(handler),
    )
    request = ProviderRequest(messages=[Message(Role.USER, "hi")], effort="high")
    asyncio.run(_collect(provider, request))
    assert sent[0]["thinking"] == {"type": "enabled"}
    assert sent[1]["thinking"] == {"type": "disabled"}


def test_http_errors_carry_kind_and_retry_after() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "12"}, json={"error": "slow down"})

    provider = DeepSeekProvider(
        api_key="sk-test",
        default_model="deepseek-flash",
        context_window=128_000,
        timeout=10,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderError) as caught:
        asyncio.run(_collect(provider, ProviderRequest(messages=[Message(Role.USER, "hi")])))
    assert (caught.value.kind, caught.value.retry_after) == ("limit", 12.0)


async def _collect(provider: Any, request: ProviderRequest) -> list[Any]:
    return [e async for e in provider.run(request)]


# -- the Models service --------------------------------------------------------------------


@pytest.fixture
def models(state: AppState, monkeypatch: pytest.MonkeyPatch) -> ModelsService:
    service = state.core.models

    async def ok(self: ModelsService, provider: str, **_: Any) -> list[dict[str, str]]:
        if _.get("credential") == "sk-bad-key-0000":
            raise KeyTestFailedError("the API key was rejected", kind="auth")
        return [{"id": "m-1", "description": ""}]

    async def answers(self: ModelsService, provider: str, account: Any, model: str) -> None:
        return None  # the default model is there: no test asks a real provider

    monkeypatch.setattr(ModelsService, "check", ok)
    monkeypatch.setattr(ModelsService, "_answers_on", answers)
    return service


def test_a_key_set_with_the_cli_is_the_first_account(state: AppState) -> None:
    state.secrets.set("models.openai.api_key", "sk-openai-1234567890")
    service = state.core.models
    assert [a.id for a in service.accounts("openai")] == ["main"]
    assert "openai" in service.connected()
    view = service.account_views("openai")[0]
    assert view.hint == "7890"
    assert view.has_key


def test_connect_tests_first_and_saves_only_on_success(models: ModelsService) -> None:
    with pytest.raises(KeyTestFailedError):
        asyncio.run(models.connect("openai", "sk-bad-key-0000", actor="trung"))
    assert "openai" not in models.connected()
    first = asyncio.run(models.connect("openai", "sk-good-key-1111", label="Key 1", actor="trung"))
    second = asyncio.run(models.connect("openai", "sk-good-key-2222", actor="trung"))
    assert first.id == "main"
    assert len(second.id) == 8
    assert [a.id for a in models.accounts("openai")] == ["main", second.id]
    assert models.order()[-1] == "openai"
    # There is no cap on keys (table (a) A3, as in the sample).
    more = [asyncio.run(models.connect("openai", f"sk-more-key-{n:04d}")) for n in range(10)]
    assert len(models.accounts("openai")) == 12
    for extra in more:
        models.remove_account("openai", extra.id, actor="trung")
    models.order_accounts("openai", [second.id, "main"], actor="trung")
    assert [a for a, _ in models.usable("openai")] == [second.id, "main"]
    models.update_account("openai", second.id, enabled=False, actor="trung")
    assert [a for a, _ in models.usable("openai")] == ["main"]
    models.remove_account("openai", "main", actor="trung")
    assert "openai" not in models.connected()
    assert "openai" not in models.doc().order


def test_a_key_is_on_a_card_once(
    models: ModelsService, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """QA2-016 of v0.1.28 (owner, 23/12/2026): added or changed to, on the same card only."""
    asyncio.run(models.connect("openai", "sk-good-key-1111"))
    second = asyncio.run(models.connect("openai", "sk-good-key-2222"))
    models.update_account("openai", second.id, enabled=False)  # switched off is still there

    async def untested(self: ModelsService, provider: str, **_: Any) -> list[dict[str, str]]:
        raise AssertionError("a key that is refused is not tried")

    with monkeypatch.context() as patch:
        patch.setattr(ModelsService, "check", untested)
        for call in (
            models.connect("openai", " sk-good-key-2222 "),
            models.change_key("openai", "main", "sk-good-key-2222"),
            models.change_key("openai", second.id, "sk-good-key-2222"),
        ):
            with pytest.raises(ModelsSettingError) as refused:
                asyncio.run(call)
            assert refused.value.details["reason"] == "key_on_card"
            assert "2222" not in refused.value.message
    assert "sk-good-key" not in caplog.text
    # Saved meanwhile by another request: looked at again under the lock.
    with pytest.raises(ModelsSettingError):
        models._save_account("openai", "sk-good-key-1111", "", None, False, None)
    assert len(models.accounts("openai")) == 2
    # The same token with a new day it runs out, another key and another card are fine.
    until = date(2027, 6, 1)
    kept = asyncio.run(models.change_key("openai", "main", "sk-good-key-1111", expires_at=until))
    assert kept.expires_at == until
    asyncio.run(models.change_key("openai", "main", "sk-good-key-3333"))
    asyncio.run(models.connect("openrouter", "sk-good-key-2222"))


def test_deepseek_needs_the_notice_acknowledged(models: ModelsService, state: AppState) -> None:
    with pytest.raises(NoticeRequiredError):
        asyncio.run(models.connect("deepseek", "sk-deepseek-12345678", actor="trung"))
    asyncio.run(models.connect("deepseek", "sk-deepseek-12345678", ack=True, actor="trung"))
    assert "deepseek" in models.doc().acks
    with state.core.db.engine.connect() as conn:
        actions = [r[0] for r in conn.exec_driver_sql("SELECT action FROM audit_events")]
    assert "models.notice_ack" in actions
    assert "models.connect" in actions


def test_a_deepseek_key_from_the_cli_needs_the_notice_before_a_new_key(
    models: ModelsService, state: AppState
) -> None:
    # Set with ``eve secret set``: the card is connected but the notice was never shown.
    state.secrets.set(catalog.BY_ID["deepseek"].secret_for("main"), "sk-deepseek-cli-1234")
    assert [a.id for a in models.accounts("deepseek")] == ["main"]
    with pytest.raises(NoticeRequiredError):
        asyncio.run(models.change_key("deepseek", "main", "sk-deepseek-new-5678", actor="trung"))
    with pytest.raises(NoticeRequiredError):
        asyncio.run(models.connect("deepseek", "sk-deepseek-two-9012", actor="trung"))
    asyncio.run(
        models.change_key("deepseek", "main", "sk-deepseek-new-5678", ack=True, actor="trung")
    )
    assert "deepseek" in models.doc().acks
    with state.core.db.engine.connect() as conn:
        actions = [r[0] for r in conn.exec_driver_sql("SELECT action FROM audit_events")]
    assert "models.notice_ack" in actions
    # acknowledged once: the next key needs no tick
    asyncio.run(models.connect("deepseek", "sk-deepseek-two-9012", actor="trung"))


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("ftp://10.0.0.1", "address_form"),
        ("http://[abc", "address_form"),
        ("http://user:pw@10.0.0.1", "address_login"),
        ("http://10.0.0.1/v1?x=1", "address_query"),
        ("http://10.0.0.1:99999", "address_port"),
        ("http://169.254.169.254", "address_blocked"),
    ],
)
def test_a_refused_address_names_its_reason(url: str, reason: str) -> None:
    """The page words the refusal in the owner's language from this code (QA1-08)."""
    with pytest.raises(ModelsSettingError) as refused:
        check_endpoint(url)
    assert refused.value.details["reason"] == reason


def test_a_refused_key_names_its_reason(models: ModelsService) -> None:
    for key in ("sk key 12345678", "sk-khoá-12345678"):
        with pytest.raises(ModelsSettingError) as refused:
            asyncio.run(models.connect("openai", key, actor="trung"))
        assert refused.value.details["reason"] == "key_chars"


def test_single_key_cards_and_endpoints(models: ModelsService) -> None:
    with pytest.raises(ModelsSettingError, match="address"):
        asyncio.run(models.connect("ollama", "sk-x-12345678", actor="trung"))
    asyncio.run(models.set_endpoint("ollama", "http://192.168.1.20:11434", actor="trung"))
    assert models.usable("ollama") == [(None, 0.0)]
    with pytest.raises(ModelsSettingError):
        check_endpoint("http://169.254.169.254/latest")
    with pytest.raises(ModelsSettingError):
        check_endpoint("http://metadata.google.internal")
    with pytest.raises(ModelsSettingError):
        check_endpoint("ftp://10.0.0.1")
    asyncio.run(
        models.set_endpoint(
            "openai_compat", "http://10.0.0.5:4000/v1", models=["qwen-local"], actor="trung"
        )
    )
    assert models.doc().profiles["openai_compat"].model == "qwen-local"
    asyncio.run(models.connect("openai_compat", "sk-one-12345678", actor="trung"))
    assert models.usable("openai_compat") == [("main", 0.0)]
    with pytest.raises(ModelsSettingError, match="one key"):
        asyncio.run(models.connect("openai_compat", "sk-two-12345678", actor="trung"))
    models.remove_endpoint("openai_compat", actor="trung")
    assert "openai_compat" not in models.connected()


def test_order_card_and_background_settings(models: ModelsService) -> None:
    asyncio.run(models.connect("openai", "sk-good-key-1111", actor="trung"))
    asyncio.run(models.connect("gemini", "sk-good-key-3333", actor="trung"))
    assert models.set_order(["gemini", "openai"], actor="trung")[0] == "gemini"
    with pytest.raises(ModelsSettingError, match="not connected"):
        models.set_order(["groq"], actor="trung")
    models.set_card("openai", model="gpt-5-mini", effort="low", actor="trung")
    with pytest.raises(ModelsSettingError):
        models.set_card("openai", model="bad model", effort=None, actor="trung")
    with pytest.raises(ModelsSettingError):
        models.set_card("openai", model=None, effort="extreme", actor="trung")
    models.set_background(auto=False, provider="openai", model="gpt-5-mini", actor="trung")
    assert models.doc().background.provider == "openai"
    with pytest.raises(ModelsSettingError):
        models.set_background(auto=False, provider=None, actor="trung")


def test_auto_picks_parse() -> None:
    rows = [{"id": i, "description": ""} for i in ("a-mini", "a-mid", "a-max")]
    assert parse_picks(
        '{"ladder": ["a-mini", "a-mid", "a-max"], "light": null, "mid": null}', rows
    ) == {
        "light": "a-mini",
        "mid": "a-mid",
        "ladder": ["a-mini", "a-mid", "a-max"],
    }
    assert parse_picks('{"light": "made-up", "mid": "a-mid"}', rows) == {
        "light": "",
        "mid": "a-mid",
        "ladder": ["a-mid"],
    }
    assert parse_picks("no json here", rows) is None
    swapped = parse_picks(
        '{"ladder": ["a-mini", "a-max"], "light": "a-max", "mid": "a-mini"}', rows
    )
    assert swapped is not None
    assert swapped["light"] == "a-mini"


def test_auto_picks_refresh_asks_main(
    models: ModelsService, monkeypatch: pytest.MonkeyPatch
) -> None:
    asyncio.run(models.connect("openai", "sk-good-key-1111", actor="trung"))
    rows = [{"id": i, "description": ""} for i in ("gpt-5-nano", "gpt-5-mini", "gpt-5")]

    async def listing(self: ModelsService, provider: str, *, refresh: bool = False) -> Any:
        from eve.providers.service import ModelList

        return ModelList(rows, live=True)

    async def ask(self: ModelsService, main: str, prompt: str, view: Any) -> str:
        assert "gpt-5-mini" in prompt
        return json.dumps(
            {
                "ladder": ["gpt-5-nano", "gpt-5-mini", "gpt-5"],
                "light": "gpt-5-nano",
                "mid": "gpt-5-mini",
            }
        )

    monkeypatch.setattr(ModelsService, "models", listing)
    monkeypatch.setattr(ModelsService, "_ask_main", ask)
    picks = asyncio.run(models.refresh_picks())
    assert picks is not None
    assert (picks.light, picks.mid) == ("gpt-5-nano", "gpt-5-mini")
    assert asyncio.run(models.refresh_picks()) == picks  # not due again for a day


# -- chat failover -------------------------------------------------------------------------


def _reply(state: AppState, user_id: int, text: str, **kw: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        return [e async for e in state.chat.reply(user_id, text, **kw)]

    return asyncio.run(run())


@pytest.fixture
def owner_id(state: AppState) -> int:
    state.auth.create_owner("trung", "correct horse battery staple")
    with state.core.db.engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT id FROM users").scalar_one())


def test_chat_moves_to_the_next_card_before_the_answer_starts(
    state: AppState, owner_id: int
) -> None:
    broken = FakeProvider(chunks=[], fail=True, kind="limit", name="first")
    spare = FakeProvider(chunks=["Dạ ", "em đây"], name="second")
    state.chat.registry.override("first", lambda: broken)
    state.chat.registry.override("second", lambda: spare)
    events = _reply(state, owner_id, "Chào em")
    kinds = [e["type"] for e in events]
    assert "reroute" in kinds
    assert kinds[-1] == "done"
    reroute = next(e for e in events if e["type"] == "reroute")
    assert (reroute["from"], reroute["to"], reroute["reason"]) == ("first", "second", "limit")
    assert state.core.models.rest.resting("first", "-") is not None
    conv = events[0]["conversation_id"]
    stored = state.chat.messages(owner_id, conv)[-1]
    assert stored.provider == "second"
    assert stored.meta
    assert stored.meta["reroute"]
    # Resting now: the next question goes straight to the spare card, and says so (v0.1.28,
    # QA2-005: never silently, also in a chat that follows the order of use).
    events = _reply(state, owner_id, "Lần nữa", conversation_id=conv)
    notices = [e for e in events if e["type"] == "reroute"]
    assert [(n["from"], n["to"], n["reason"]) for n in notices] == [("first", "second", "resting")]
    assert events[-1]["provider"] == "second"


def test_no_switch_once_text_has_reached_the_owner(state: AppState, owner_id: int) -> None:
    state.chat.registry.override(
        "first", lambda: FakeProvider(chunks=["nửa câu"], fail=True, kind="limit", name="first")
    )
    state.chat.registry.override("second", lambda: FakeProvider(name="second"))
    events = _reply(state, owner_id, "Chào em")
    assert events[-1]["type"] == "error"
    assert "reroute" not in [e["type"] for e in events]


class _RanAToolThenHitTheLimit(FakeProvider):
    async def _stream(self, request: ProviderRequest) -> Any:
        self.requests.append(request)
        call = ToolCall(id="c1", name="eve_notes", arguments={"op": "list"})
        yield ToolDoneEvent(call, "ok", "done")
        raise ProviderError("fake failure", kind="limit")


def test_the_next_card_takes_over_even_after_a_card_ran_a_tool(
    state: AppState, owner_id: int
) -> None:
    # Bảng giữ/bỏ 5C, C3 "như mẫu": only text that reached the owner stops the switch.
    state.chat.registry.override("first", lambda: _RanAToolThenHitTheLimit(name="first"))
    state.chat.registry.override("second", lambda: FakeProvider(["Dạ"], name="second"))
    events = _reply(state, owner_id, "Chào em")
    assert "reroute" in [e["type"] for e in events]
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize("kind", ["request", "down", "model"])
def test_a_chat_switches_only_on_limit_or_sign_in(
    state: AppState, owner_id: int, kind: str
) -> None:
    # As in ma_nguon-mau: an outage or a missing model is shown, not answered elsewhere.
    state.chat.registry.override(
        "first", lambda: FakeProvider(chunks=[], fail=True, kind=kind, name="first")
    )
    state.chat.registry.override("second", lambda: FakeProvider(name="second"))
    events = _reply(state, owner_id, "Chào em")
    assert events[-1]["type"] == "error"


def test_new_chats_follow_the_order_and_an_empty_pick_unpins(
    state: AppState, owner_id: int
) -> None:
    state.chat.registry.override("fake", FakeProvider)
    conv = state.chat.create(owner_id)
    assert conv.provider is None
    pinned = state.chat.update(owner_id, conv.id, provider="fake", model="fake-2")
    assert (pinned.provider, pinned.model) == ("fake", "fake-2")
    back = state.chat.update(owner_id, conv.id, provider="")
    assert (back.provider, back.model) == (None, None)


def test_an_empty_pick_follows_the_order_even_in_a_project_with_its_own_card(
    state: AppState, owner_id: int
) -> None:
    # D2: the chat box's "Theo thứ tự Models" is that chat's own choice; None keeps D1.
    state.chat.registry.override("fake", FakeProvider)
    state.chat.registry.override("other", lambda: FakeProvider(name="other"))
    project = state.projects.create(owner_id, name="Mạng", actor="t")
    state.projects.update(owner_id, project.id, {"provider": "other"}, actor="t")
    assert state.chat.create(owner_id, project_id=project.id).provider == "other"
    assert state.chat.create(owner_id, project_id=project.id, provider="").provider is None
    events = _reply(state, owner_id, "Chào em", project_id=project.id, provider="")
    conv = state.chat.get(owner_id, events[0]["conversation_id"])
    assert conv.provider is None
    pinned = _reply(state, owner_id, "Ghim", conversation_id=conv.id, provider="other")
    assert pinned[0]["provider"] == "other"
    events = _reply(state, owner_id, "Bỏ ghim", conversation_id=conv.id, provider="")
    assert events[0]["provider"] is None
    assert events[-1]["type"] == "done"


def test_jobs_run_on_the_background_chain(state: AppState) -> None:
    state.chat.registry.override(
        "first", lambda: FakeProvider(chunks=[], fail=True, kind="down", name="first")
    )
    state.chat.registry.override("second", lambda: FakeProvider(chunks=["xong"], name="second"))
    steps = state.chat.registry.background("mid")
    assert [s.provider for s in steps] == ["first", "second"]
    request = ProviderRequest(messages=[Message(Role.USER, "việc nền")])
    done, step = asyncio.run(state.chat.registry.complete(request, steps))
    assert (done.text, step.provider) == ("xong", "second")


# -- API -----------------------------------------------------------------------------------


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def test_models_page_api(api: TestClient, models: ModelsService) -> None:
    page = api.get("/api/models/page").json()
    assert [c["id"] for c in page["cards"]] == [c.id for c in catalog.CARDS]
    assert page["main"] is None
    added = api.post("/api/models/openai/accounts", json={"value": "sk-good-key-1111"})
    assert added.status_code == 201, added.text
    assert added.json()["hint"] == "1111"
    assert "value" not in added.json()
    refused = api.post("/api/models/groq/accounts", json={"value": "sk-bad-key-0000"})
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "models_test_failed"
    assert refused.json()["error"]["details"]["kind"] == "auth"
    notice = api.post("/api/models/deepseek/accounts", json={"value": "sk-deepseek-1234"})
    assert notice.json()["error"]["code"] == "notice_required"
    page = api.get("/api/models/page").json()
    assert page["main"] == "openai"
    card = next(c for c in page["cards"] if c["id"] == "openai")
    assert card["position"] == 0
    assert card["accounts"][0]["id"] == "main"
    assert "sk-good" not in json.dumps(page)
    put = api.put("/api/models/openai/card", json={"model": "gpt-5-mini", "effort": "low"})
    assert put.status_code == 200
    listed = {p["id"]: p for p in api.get("/api/models").json()["providers"]}
    assert (listed["openai"]["default_model"], listed["openai"]["card_effort"]) == (
        "gpt-5-mini",
        "low",
    )
    assert listed["groq"]["card_effort"] is None
    assert api.put("/api/models/order", json={"ids": ["groq"]}).status_code == 400
    assert api.delete("/api/models/openai/accounts/main").status_code == 204
    assert api.get("/api/models").json()["order"] == []


def test_a_card_menu_wakes_and_disconnects_a_whole_card(
    api: TestClient, models: ModelsService, state: AppState
) -> None:
    # The card's ⋯ menu, as in ma_nguon-mau: "Dùng lại ngay" and "Ngắt kết nối".
    assert api.post("/api/models/openai/accounts", json={"value": "sk-good-key-1111"}).is_success
    second = api.post(
        "/api/models/openai/accounts", json={"value": "sk-good-key-2222", "label": "Phụ"}
    ).json()
    models.rest.rest("openai", "main", "gpt-5", 300, "limit")
    assert models.rest.resting("openai", "main") is not None
    woke = api.post("/api/models/openai/wake")
    assert woke.status_code == 200
    assert models.rest.resting("openai", "main") is None
    assert api.post("/api/models/nope/wake").status_code == 404

    assert api.post("/api/models/openai/disconnect").status_code == 204
    assert models.accounts("openai") == []
    assert "openai" not in models.doc().order
    names = set(state.secrets.names())
    for account in ("main", second["id"]):
        assert catalog.BY_ID["openai"].secret_for(account) not in names
    with state.core.db.engine.connect() as conn:
        actions = [r[0] for r in conn.exec_driver_sql("SELECT action FROM audit_events")]
    assert "models.wake" in actions
    assert "models.disconnect" in actions

    # Ollama forgets its address.
    asyncio.run(models.set_endpoint("ollama", "http://192.168.1.20:11434", actor="trung"))
    assert api.post("/api/models/ollama/disconnect").status_code == 204
    assert models.endpoint("ollama") is None


def test_the_ollama_address_is_filled_in_from_the_docker_host(
    tmp_path: Path, api: TestClient, models: ModelsService
) -> None:
    # As in ma_nguon-mau: the gateway of the default route is the machine running Docker.
    dockerenv = tmp_path / ".dockerenv"
    routes = tmp_path / "route"
    routes.write_text(
        "Iface\tDestination\tGateway\tFlags\n"
        "eth0\t000012AC\t00000000\t0001\n"
        "eth0\t00000000\t010012AC\t0003\n",
        encoding="utf-8",
    )
    assert docker_host(dockerenv, routes) is None  # not in Docker
    dockerenv.write_text("", encoding="utf-8")
    assert docker_host(dockerenv, routes) == "172.18.0.1"
    routes.write_text("Iface\tDestination\tGateway\n", encoding="utf-8")
    assert docker_host(dockerenv, routes) is None
    assert suggested_url("172.18.0.1") == "http://172.18.0.1:11434"
    assert suggested_url("") == "http://localhost:11434"
    assert api.get("/api/models/page").json()["ollama_suggested"].endswith(":11434")
    asyncio.run(models.set_endpoint("ollama", "http://192.168.1.20:11434", actor="trung"))
    assert api.get("/api/models/page").json()["ollama_suggested"] is None
    # A chat failed on Ollama (B2): the chat box learns it is down; saving the address again
    # after the owner fixed it brings it back.
    models.mark_down("ollama")
    listed = {p["id"]: p for p in api.get("/api/models").json()["providers"]}
    assert listed["ollama"]["down"] is True
    assert listed["openai"]["down"] is False
    asyncio.run(models.set_endpoint("ollama", "http://192.168.1.20:11434", actor="trung"))
    assert "ollama" not in models.doc().down


def test_models_api_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/models/page").status_code == 401
    assert client.post("/api/models/openai/accounts", json={"value": "x"}).status_code in {401, 403}


# -- migrations ----------------------------------------------------------------------------


def test_chats_without_a_model_follow_the_order_after_0016(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("EVE_MODELS_DEFAULT", raising=False)
    db = tmp_path / "brain.db"
    url = f"sqlite:///{db.as_posix()}"
    migrate.upgrade(url, "0015_provider_names")
    con = sqlite3.connect(db)
    for pid, card in (("p1", "anthropic"), ("p2", None)):
        con.execute(
            "insert into projects (id, user_id, name, description, icon, color, folder,"
            " provider, source_kind, source_access, created_at, updated_at)"
            " values (?, 1, ?, '', 'folder', 'blue', ?, ?, 'server', 'read', ?, ?)",
            (pid, pid, pid, card, NOW, NOW),
        )
    rows = (
        ("c1", "anthropic", None, None),  # the old default, never picked: follows the order
        ("c2", "openai", "gpt-5", None),  # a model of its own: kept
        ("c3", "ollama", None, None),  # another card: kept
        ("c4", "anthropic", None, "p1"),  # its project has a card: kept
        ("c5", "anthropic", None, "p2"),  # its project follows the order: follows too
    )
    for cid, card, model, project in rows:
        con.execute(
            "insert into conversations (id, user_id, title, provider, model, project_id,"
            " created_at, updated_at) values (?, 1, 't', ?, ?, ?, ?, ?)",
            (cid, card, model, project, NOW, NOW),
        )
    con.commit()
    con.close()
    migrate.upgrade(url)
    con = sqlite3.connect(db)
    assert dict(con.execute("select id, provider from conversations")) == {
        "c1": None,
        "c2": "openai",
        "c3": "ollama",
        "c4": "anthropic",
        "c5": None,
    }
    con.close()
    migrate.downgrade(url, "0015_provider_names")
    con = sqlite3.connect(db)
    assert dict(con.execute("select id, provider from conversations")) == {
        "c1": "anthropic",
        "c2": "openai",
        "c3": "ollama",
        "c4": "anthropic",
        "c5": "anthropic",
    }
    con.close()


# -- security review of part (a) -----------------------------------------------------------


def test_the_stored_key_never_follows_the_address_to_another_server(
    models: ModelsService,
) -> None:
    asyncio.run(
        models.set_endpoint(
            "anthropic_compat", "http://10.0.0.5:4000", key="sk-gateway-12345678", actor="trung"
        )
    )
    # Same server, another path: the saved key is tested again there.
    asyncio.run(models.set_endpoint("anthropic_compat", "http://10.0.0.5:4000/v2", actor="t"))
    with pytest.raises(ModelsSettingError, match="key again"):
        asyncio.run(models.set_endpoint("anthropic_compat", "http://10.0.0.9:4000", actor="t"))
    with pytest.raises(ModelsSettingError, match="key again"):
        asyncio.run(models.set_endpoint("anthropic_compat", "https://10.0.0.5:4000", actor="t"))
    asyncio.run(
        models.set_endpoint(
            "anthropic_compat", "http://10.0.0.9:4000", key="sk-gateway-87654321", actor="t"
        )
    )
    assert models.endpoint("anthropic_compat") == "http://10.0.0.9:4000"


@pytest.mark.parametrize(
    "url",
    [
        "http://[fd00:ec2::254]/",
        "http://100.100.100.200/latest",
        "http://metadata.google.internal./computeMetadata",
        "http://[::ffff:169.254.169.254]/",
        "http://10.0.0.1:99999/",
    ],
)
def test_more_metadata_addresses_and_bad_ports_are_refused(url: str) -> None:
    with pytest.raises(ModelsSettingError):
        check_endpoint(url)


def test_a_pinned_card_that_is_not_connected_falls_back_with_a_line(
    state: AppState, owner_id: int
) -> None:
    # Round 14 D1: the chat or project card is gone, so the order of use answers and the
    # chat says so; nothing happens quietly.
    state.chat.registry.override("second", lambda: FakeProvider(chunks=["ok"], name="second"))
    conv = state.chat.create(owner_id, provider="openai")
    events = _reply(state, owner_id, "Chào em", conversation_id=conv.id)
    reroute = next(e for e in events if e["type"] == "reroute")
    assert (reroute["from"], reroute["to"], reroute["reason"]) == (
        "openai",
        "second",
        "not_connected",
    )
    assert events[-1]["type"] == "done"
    assert events[-1]["provider"] == "second"
    stored = state.chat.messages(owner_id, conv.id)[-1]
    assert stored.meta
    assert stored.meta["reroute"][0]["reason"] == "not_connected"
    assert [s.provider for s in state.chat.registry.background("mid", pin="openai")] == ["second"]


def test_a_local_card_that_is_not_connected_fails_instead(state: AppState, owner_id: int) -> None:
    state.chat.registry.override("second", lambda: FakeProvider(name="second"))
    conv = state.chat.create(owner_id, provider="ollama")
    events = _reply(state, owner_id, "Dữ liệu nội bộ", conversation_id=conv.id)
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "provider_unavailable"
    assert "reroute" not in [e["type"] for e in events]
    with pytest.raises(ProviderUnavailableError):
        state.chat.registry.background("mid", pin="ollama")


def test_a_chat_on_a_local_card_never_moves_to_a_cloud_one(state: AppState, owner_id: int) -> None:
    state.chat.registry.override(
        "ollama", lambda: FakeProvider(chunks=[], fail=True, kind="limit", name="ollama")
    )
    state.chat.registry.override("second", lambda: FakeProvider(name="second"))
    assert [s.provider for s in state.chat.registry.route(pin="ollama")] == ["ollama"]
    assert [s.provider for s in state.chat.registry.background(pin="ollama")] == ["ollama"]
    conv = state.chat.create(owner_id, provider="ollama")
    events = _reply(state, owner_id, "Dữ liệu nội bộ", conversation_id=conv.id)
    assert events[-1]["type"] == "error"
    assert "reroute" not in [e["type"] for e in events]
    # A cloud pin still falls back along the order of use.
    assert [s.provider for s in state.chat.registry.route(pin="second")] == ["second", "ollama"]


def test_a_failed_local_chat_asks_then_offers_the_way_back(
    state: AppState, owner_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Trung, table (a) B2: Ollama fails -> the page asks; "Có" -> another Model; Eve tries
    # Ollama again and, once it answers twice in a row, tells the owner to go back.
    registry = state.chat.registry
    registry.override(
        "ollama", lambda: FakeProvider(chunks=[], fail=True, kind="down", name="ollama")
    )
    registry.override("second", lambda: FakeProvider(chunks=["Dạ"], name="second"))
    models = state.core.models
    conv = state.chat.create(owner_id, provider="ollama")
    events = _reply(state, owner_id, "Tóm tắt tài liệu", conversation_id=conv.id)
    assert events[-1]["type"] == "error"
    assert events[-1]["local"] == "ollama"
    question, failed = state.chat.messages(owner_id, conv.id)[-2:]
    assert failed.meta
    assert failed.meta["local"] == "ollama"
    assert "ollama" in models.doc().down

    # "Có", then a cloud Model: the question is asked again there, and the chat remembers.
    events = _reply(
        state,
        owner_id,
        "Tóm tắt tài liệu",
        conversation_id=conv.id,
        provider="second",
        replace_from=question.id,
    )
    assert events[-1]["type"] == "done"
    assert state.chat.get(owner_id, conv.id).left_local == "ollama"
    assert state.chat.left_local("ollama") == (1, conv.id)

    # Ollama answers again: after five answers in a row (table (b) K2) it is back, and the
    # Brain is told.
    async def answers(self: ModelsService, provider: str, **_: Any) -> list[dict[str, str]]:
        return []

    monkeypatch.setattr(ModelsService, "_check", answers)
    models._change(lambda d: d.endpoints.__setitem__("ollama", "http://192.168.1.20:11434"), None)
    seen: list[str] = []

    def back(provider: str) -> None:
        seen.append(provider)
        state.local_back(provider)

    models.on_local_back = back
    assert LOCAL_WATCH_S == 120
    for _ in range(LOCAL_BACK_AFTER - 1):
        assert asyncio.run(models.watch_local()) == []
    assert asyncio.run(models.watch_local()) == ["ollama"]
    assert seen == ["ollama"]
    assert "ollama" not in models.doc().down
    notice = state.jobs.inbox.items(limit=5)[0]
    assert notice.title == "Ollama đã kết nối lại"
    assert notice.source_ref == f"chat:{conv.id}"
    assert notice_url(notice) == f"/chat?c={conv.id}"

    # "Chuyển về Ollama": the chat is on Ollama again and nothing is offered any more.
    assert state.chat.update(owner_id, conv.id, provider="ollama").left_local is None
    assert state.chat.left_local("ollama") == (0, None)


def test_leaving_a_local_card_that_works_offers_nothing(state: AppState, owner_id: int) -> None:
    state.chat.registry.override("ollama", lambda: FakeProvider(chunks=["ok"], name="ollama"))
    state.chat.registry.override("second", lambda: FakeProvider(name="second"))
    conv = state.chat.create(owner_id, provider="ollama")
    assert _reply(state, owner_id, "Chào", conversation_id=conv.id)[-1]["type"] == "done"
    assert state.chat.update(owner_id, conv.id, provider="second").left_local is None
    assert "ollama" not in state.core.models.doc().down
    # A failure that is not on a local card does not mark anything down either.
    state.core.models.mark_down("second")
    assert "second" not in state.core.models.doc().down


class _ToolTrouble(FakeProvider):
    """Ollama answers, then Eve itself fails (a tool, a lock): not the card's fault."""

    async def _stream(self, request: ProviderRequest):  # type: ignore[no-untyped-def]
        yield TextDelta("Dạ")
        raise ConflictError("a tool could not run")


def test_an_error_that_is_not_ollamas_does_not_mark_it_down(state: AppState, owner_id: int) -> None:
    # Security review of part (c): only a failure of the card itself asks the owner and
    # marks the card down; otherwise a healthy Ollama would later be "back" for nothing.
    state.chat.registry.override("ollama", lambda: _ToolTrouble(name="ollama"))
    conv = state.chat.create(owner_id, provider="ollama")
    events = _reply(state, owner_id, "Dữ liệu nội bộ", conversation_id=conv.id)
    assert events[-1]["type"] == "error"
    assert "local" not in events[-1]
    assert "ollama" not in state.core.models.doc().down


def test_a_local_chat_is_learned_on_the_local_card_whatever_the_setting(
    state: AppState, owner_id: int, models: ModelsService
) -> None:
    # EVE_LEARNING_PROVIDER names a cloud card: a chat kept on Ollama is still learned on
    # Ollama, never sent to the cloud (table (a) B2, risk R52). Other chats use the setting.
    asyncio.run(models.set_endpoint("ollama", "http://192.168.1.20:11434", actor="trung"))
    asyncio.run(models.connect("openai", "sk-good-key-1111", actor="trung"))
    settings = state.settings.model_copy(update={"learning_provider": "openai"})
    learning = LearningService(
        state.db, state.brain, state.chat.registry, state.learning.evidence, state.audit, settings
    )
    local = state.chat.create(owner_id, provider="ollama")
    cloud = state.chat.create(owner_id, provider="anthropic")
    steps = learning._learning_steps(learning._load(local.id)[0])
    assert [s.provider for s in steps] == ["ollama"]
    steps = learning._learning_steps(learning._load(cloud.id)[0])
    assert [s.provider for s in steps] == ["openai"]


def test_a_local_card_behind_a_key_is_checked_with_its_key(
    models: ModelsService, monkeypatch: pytest.MonkeyPatch
) -> None:
    asyncio.run(
        models.set_endpoint("ollama", "https://ollama.lan:11434", key="olk-secret-1234", actor="t")
    )
    models.mark_down("ollama")
    seen: list[str | None] = []

    async def answers(self: ModelsService, provider: str, **kw: Any) -> list[dict[str, str]]:
        seen.append(kw.get("credential"))
        return []

    monkeypatch.setattr(ModelsService, "_check", answers)
    asyncio.run(models.watch_local())
    assert seen == ["olk-secret-1234"]


def test_a_missing_model_moves_background_work_on_and_rests_that_model_only(
    state: AppState,
) -> None:
    registry = state.chat.registry
    registry.override(
        "first", lambda: FakeProvider(chunks=[], fail=True, kind="model", name="first")
    )
    registry.override("second", lambda: FakeProvider(chunks=["xong"], name="second"))
    request = ProviderRequest(messages=[Message(Role.USER, "việc nền")])
    steps = registry.background("mid", pin="first", model="m-missing")
    # The job's own model, then MAIN (the same card on its own model), then the fallback.
    assert [(s.provider, s.model) for s in steps] == [
        ("first", "m-missing"),
        ("first", None),
        ("second", None),
    ]
    done, step = asyncio.run(registry.complete(request, steps))
    assert (done.text, step.provider) == ("xong", "second")
    rest = state.core.models.rest
    assert rest.resting("first", "-", "m-missing") is not None
    assert rest.resting("first", "-", "m-other") is None


def test_the_anthropic_client_does_not_follow_redirects() -> None:
    provider = AnthropicProvider(
        api_key="sk-ant-test-12345678",
        default_model="claude-test",
        context_window=1000,
        timeout=10,
        base_url="http://10.0.0.5:4000",
    )
    assert provider._client._client.follow_redirects is False


def test_unreadable_settings_are_never_overwritten(models: ModelsService) -> None:
    assert models._db is not None
    with models._db.session() as session:
        session.add(ModelsSettingRecord(name=ROUTING, data='{"order": 5}', updated_by="x"))
    assert models.doc().order == [models._settings.models_default]
    with pytest.raises(ModelsSettingError, match="cannot be read"):
        models.set_order([], actor="trung")
    with models._db.session() as session:
        row = session.get(ModelsSettingRecord, ROUTING)
        assert row is not None
        assert row.data == '{"order": 5}'


def test_failed_key_tests_are_not_kept_and_bodies_refuse_unknown_fields(
    api: TestClient, state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(self: ModelsService, provider: str, **_: Any) -> list[dict[str, str]]:
        raise KeyTestFailedError("the API key was rejected", kind="auth")

    monkeypatch.setattr(ModelsService, "_check", refuse)
    refused = api.post("/api/models/openai/accounts", json={"value": "sk-bad-key-0000"})
    assert refused.status_code == 422
    # As in ma_nguon-mau (table (a) A2): a failed test is not logged, and the key is not kept.
    assert not [e for e in state.audit.recent(20) if e.action == "models.test"]
    assert "sk-bad" not in json.dumps([e.details for e in state.audit.recent(20)])
    assert "sk-bad" not in json.dumps(refused.json())
    extra = api.put("/api/models/order", json={"ids": [], "sneaky": True})
    assert extra.status_code == 422


def test_chatgpt_default_and_picker_follow_the_account_live_list(state: AppState) -> None:
    """M12: a Free ChatGPT account may not use the built-in names (gpt-5.4, gpt-5.5); once its
    live list is read, the card's default and the chat picker are that list, first one first."""
    from eve.providers.service import ModelList

    service = state.core.models
    registry = state.chat.registry
    assert service.default_for("chatgpt") == catalog.default_model(state.settings, "chatgpt")
    service._lists["chatgpt"] = ModelList(
        [{"id": "gpt-6-luna", "description": ""}, {"id": "gpt-5.6-luna", "description": ""}],
        live=True,
        fetched_at=0.0,
    )
    assert service.default_for("chatgpt") == "gpt-6-luna"
    assert registry.default_model("chatgpt") == "gpt-6-luna"
    assert registry.models_of("chatgpt") == ("gpt-6-luna", "gpt-5.6-luna")
    # A failed read keeps the built-in names: nothing better is known.
    service._lists["chatgpt"] = ModelList([{"id": "gpt-5.5", "description": ""}], live=False)
    assert service.default_for("chatgpt") == catalog.default_model(state.settings, "chatgpt")
    # API-key cards keep their built-in picker list.
    service._lists["openai"] = ModelList([{"id": "x-live", "description": ""}], live=True)
    assert "x-live" not in registry.models_of("openai")


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            '{"error": {"message": "The model is  not\\nsupported", "code": "x"}}',
            "The model is not supported",
        ),
        ('{"error": "plain words"}', "plain words"),
        ('{"detail": {"message": "inner"}}', "inner"),
        ('{"detail": "Field required"}', "Field required"),
        ("<html><body>blocked</body></html>", ""),
        ("short text", "short text"),
        ("", ""),
        ('{"error": {"message": "key sk-abcdefghijklmnopqrstuv here"}}', "key [REDACTED] here"),
    ],
)
def test_a_provider_reason_is_short_plain_and_masked(body: str, reason: str) -> None:
    from eve.providers.failover import REASON_MAX, reason_from_body

    assert reason_from_body(body) == reason
    assert len(reason_from_body('{"error": "' + "x" * 900 + '"}')) == REASON_MAX


def test_the_chat_page_waits_little_for_a_slow_model_list(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review M12: a slow ChatGPT list never holds the chat page more than WARM_WAIT_S; one
    read runs at a time and fills the copy for the next load."""
    from eve.providers import service as service_mod
    from eve.providers.service import ModelList

    models = state.core.models
    calls: list[int] = []

    async def slow(self: ModelsService, provider: str, **_: Any) -> ModelList:
        calls.append(1)
        await asyncio.sleep(0.3)
        listed = ModelList([{"id": "gpt-6-luna", "description": ""}], live=True)
        self._lists[provider] = listed
        return listed

    monkeypatch.setattr(service_mod, "WARM_WAIT_S", 0.05)
    monkeypatch.setattr(ModelsService, "models", slow)

    async def run() -> None:
        await asyncio.gather(models.warm("chatgpt"), models.warm("chatgpt"))
        assert models.live_models("chatgpt") is None  # the page did not wait for it
        await asyncio.sleep(0.4)
        assert models.live_models("chatgpt") == ["gpt-6-luna"]

    asyncio.run(run())
    assert len(calls) == 1
    asyncio.run(models.warm("openai"))  # API-key cards are never read here
    assert len(calls) == 1


def test_follow_the_order_runs_the_chatgpt_account_default(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M12 (Trung 03/12): with nothing picked ("Theo thứ tự Models") the ChatGPT card ran the
    built-in gpt-5.5, which a Free account may not use. It runs the account's first model."""
    from eve.providers import service as service_mod
    from eve.providers.service import ModelList

    seen: list[str | None] = []

    def fake_build(*_: Any, **kw: Any) -> object:
        seen.append(kw.get("model"))
        return object()

    monkeypatch.setattr(service_mod, "build_provider", fake_build)
    models = state.core.models
    monkeypatch.setattr(ModelsService, "credential", lambda self, provider, account: None)
    models._lists["chatgpt"] = ModelList(
        [{"id": "gpt-6-luna", "description": ""}], live=True, fetched_at=0.0
    )
    models.build("chatgpt", "main")
    models.build("chatgpt", "main", model="gpt-5.6-luna")  # a pick is kept
    models.build("openai", "main")  # API-key cards keep their own default
    assert seen == ["gpt-6-luna", "gpt-5.6-luna", None]


# -- v0.1.28: a default model the account really has, a missing model is not a resting key ------


def test_nearest_models_of_a_default() -> None:
    from eve.providers.service import _names_model, nearest_models

    listed = [
        "gemma-4-31b-it",
        "gemini-flash-latest",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "lyria-4",
    ]
    assert nearest_models("gemini-2.5-flash", listed) == [
        "gemini-flash-latest",
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-flash-lite",
    ]
    assert nearest_models("", listed) == []
    body = "models/gemini-2.5-flash is no longer available. Use models/gemini-3.5-flash-lite for"
    assert _names_model(body, "gemini-3.5-flash-lite")
    assert not _names_model(body, "gemini-3.5-flash")
    assert not _names_model(body, "gemini-3.5")


def _gemini_with_live_list(
    models: ModelsService, monkeypatch: pytest.MonkeyPatch, answers: dict[str, Any]
) -> list[str]:
    """A connected Gemini card whose models answer as ``answers`` says (None: fine)."""
    from eve.providers.service import ModelList

    asked: list[str] = []
    rows = [
        {"id": i, "description": ""}
        for i in ("gemini-flash-latest", "gemini-2.5-flash", "gemini-3.5-flash-lite")
    ]

    async def listing(self: ModelsService, provider: str, *, refresh: bool = False) -> Any:
        return ModelList(rows, live=True)

    async def answers_on(self: ModelsService, provider: str, account: Any, model: str) -> Any:
        asked.append(model)
        return answers.get(model)

    monkeypatch.setattr(ModelsService, "models", listing)
    monkeypatch.setattr(ModelsService, "_answers_on", answers_on)
    monkeypatch.setattr(models._settings, "gemini_model", "gemini-2.5-flash")
    asyncio.run(models.connect("gemini", "AIza-good-key-1111", actor="trung"))
    return asked


def _gone(body: str = "") -> ProviderError:
    error = ProviderError("the model or endpoint was not found", kind="model", status=404)
    error.body = body
    return error


def test_a_new_card_gets_a_default_model_its_account_really_has(
    models: ModelsService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QA2-003: Google answers 404 for the built-in default with a new key."""
    said = "models/gemini-2.5-flash is no longer available. Use models/gemini-3.5-flash-lite."
    asked = _gemini_with_live_list(models, monkeypatch, {"gemini-2.5-flash": _gone(said)})
    assert asyncio.run(models.settle_default("gemini", "main")) == "gemini-3.5-flash-lite"
    # The built-in default first, then the name the provider gave instead.
    assert asked == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]
    assert models.default_for("gemini") == "gemini-3.5-flash-lite"
    # Nothing more to settle once the card has a model.
    assert asyncio.run(models.settle_default("gemini", "main")) is None
    assert len(asked) == 2


def test_the_default_stays_when_it_answers_or_when_the_failure_is_not_about_the_model(
    models: ModelsService, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy = ProviderError("the provider is overloaded", kind="down", status=503)
    answers: dict[str, Any] = {}
    asked = _gemini_with_live_list(models, monkeypatch, answers)
    assert asyncio.run(models.settle_default("gemini", "main")) is None
    answers["gemini-2.5-flash"] = busy
    assert asyncio.run(models.settle_default("gemini", "main")) is None
    assert asked == ["gemini-2.5-flash", "gemini-2.5-flash"]
    assert models.doc().profiles.get("gemini") is None
    # Not there and nothing named: the nearest names are tried, the first that answers wins.
    answers.update({"gemini-2.5-flash": _gone(), "gemini-flash-latest": busy})
    assert asyncio.run(models.settle_default("gemini", "main")) == "gemini-3.5-flash-lite"
    assert asked[2:] == ["gemini-2.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"]
    # The owner's own pick is never replaced.
    models.set_card("gemini", model="gemini-2.5-flash", effort=None, actor="trung")
    assert asyncio.run(models.settle_default("gemini", "main")) is None


def test_a_missing_model_does_not_rest_the_whole_key(models: ModelsService) -> None:
    """QA2-003/QA2-009: 404 for one model rests that model on the key, nothing else."""
    asyncio.run(models.connect("gemini", "AIza-good-key-1111", actor="trung"))
    models.set_card("gemini", model="gemini-3.5-flash-lite", effort=None, actor="trung")
    models.note_failure("gemini", "main", _gone(), model="gemini-2.5-flash")
    view = models.account_views("gemini")[0]
    assert (view.resting_until, view.resting_kind) == (None, None)
    assert [until for _, until in models.usable("gemini")] == [0.0]
    # The card's own model is not there: the page says so, speech to text still has the key.
    models.note_failure("gemini", "main", _gone(), model="gemini-3.5-flash-lite")
    view = models.account_views("gemini")[0]
    assert view.resting_kind == "model"
    assert models.usable("gemini")[0][1] > 0
    assert models.usable_keys("gemini") == [("main", 0.0)]
    # A key out of quota rests for speech to text too (ADR 0022).
    models.rest.wake("gemini")
    limit = ProviderError("rate limit", kind="limit", status=429)
    models.note_failure("gemini", "main", limit, model="gemini-3.5-flash-lite")
    assert models.usable_keys("gemini")[0][1] > 0


def test_background_work_pinned_to_a_card_runs_the_model_picked_on_it(
    state: AppState, models: ModelsService
) -> None:
    """QA1-06: "Dùng cho việc nền" stores no model of its own; Eve then asked the built-in
    default (gone for new keys) instead of the model on the card."""
    asyncio.run(models.connect("gemini", "AIza-good-key-1111", actor="trung"))
    models.set_card("gemini", model="gemini-of-the-card", effort=None, actor="trung")
    models.set_background(auto=False, provider="gemini", actor="trung")
    registry = state.chat.registry
    first = registry.background("mid")[0]
    assert (first.provider, first.model, first.role) == (
        "gemini",
        "gemini-of-the-card",
        "background",
    )
    # A job pinned to the card without a model, and a background model with its own.
    assert registry.background("mid", pin="gemini")[0].model == "gemini-of-the-card"
    models.set_background(auto=False, provider="gemini", model="gemini-own", actor="trung")
    assert registry.background("mid")[0].model == "gemini-own"


def test_a_failure_rests_only_the_model_that_was_asked(models: ModelsService) -> None:
    """QA1-06: a step without a model asked the default; the card's model is fine and awake."""
    asyncio.run(models.connect("gemini", "AIza-good-key-1111", actor="trung"))
    provider = FakeProvider(chunks=[], fail=True, kind="model", name="gemini")
    provider.default_model = "gemini-gone"
    with pytest.raises(ProviderError) as caught:
        asyncio.run(provider.complete(ProviderRequest(messages=[Message(Role.USER, "a")])))
    assert caught.value.model == "gemini-gone"
    models.set_card("gemini", model="gemini-of-the-card", effort=None, actor="trung")
    assert models.note_failure("gemini", "main", caught.value) > 0
    assert models.usable("gemini") == [("main", 0.0)]
    assert models.usable("gemini", model="gemini-gone")[0][1] > 0


def test_a_pinned_model_is_never_replaced_silently(state: AppState) -> None:
    """QA5-001: the order of use still takes over, with a line that says who answered."""
    registry = state.chat.registry
    registry.override(
        "first", lambda: FakeProvider(chunks=[], fail=True, kind="down", name="first")
    )
    registry.override("second", lambda: FakeProvider(chunks=["xong"], name="second"))
    steps = registry.background("mid", pin="first", model="m-own")
    request = ProviderRequest(messages=[Message(Role.USER, "việc của trợ lý")])
    done, step = asyncio.run(registry.complete(request, steps))
    assert step.provider == "second"
    note = registry.stand_in_note("first", step, done.model)
    assert "first" in note
    assert "second" in note
    assert "đang tạm nghỉ" in note
    assert "," + " và" not in note
    # The pinned card answered, or nothing was pinned: no line.
    assert registry.stand_in_note("second", step, done.model) == ""
    assert registry.stand_in_note(None, step, done.model) == ""
    # A pinned card that is not connected any more.
    assert "chưa kết nối" in registry.stand_in_note("openai", step, done.model)
