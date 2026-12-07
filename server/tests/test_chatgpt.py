# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""M12 D2-11: the ChatGPT card signs in with a ChatGPT account (device code) and answers through
the Codex Responses backend. Every call to OpenAI is a mock here."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eve.core.errors import EveError
from eve.providers import catalog
from eve.providers.base import Message, ProviderError, ProviderRequest, Role
from eve.providers.chatgpt import ChatGPTProvider, build_body
from eve.providers.chatgpt_auth import (
    DEVICE_TOKEN_URL,
    TOKEN_URL,
    USERCODE_URL,
    VERIFY_URL,
    ChatGPTSignIn,
    ChatGPTSignInError,
    ChatGPTTokens,
    TokenStore,
    tokens_from,
    valid_tokens,
)
from eve.state import AppState
from tests.conftest import login

NOW = 1_800_000_000.0


def jwt(claims: dict[str, Any]) -> str:
    def part(value: dict[str, Any]) -> str:
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


ID_TOKEN = jwt(
    {
        "email": "trung@example.com",
        "https://api.openai.com/auth": {
            "chatgpt_account_id": "acc-123",
            "chatgpt_plan_type": "plus",
        },
    }
)


def token_answer(n: int, exp: float = NOW + 3600) -> dict[str, Any]:
    return {
        "access_token": jwt({"exp": exp, "n": n}),
        "refresh_token": f"refresh-{n}",
        "id_token": ID_TOKEN,
        "expires_in": 3600,
    }


def tokens(n: int = 1, exp: float = NOW + 3600) -> ChatGPTTokens:
    return tokens_from(token_answer(n, exp), NOW)


# -- tokens ------------------------------------------------------------------------------------


def test_tokens_read_the_account_plan_and_expiry_and_survive_the_store() -> None:
    t = tokens(1)
    assert (t.account_id, t.plan, t.email, t.expires) == (
        "acc-123",
        "plus",
        "trung@example.com",
        NOW + 3600,
    )
    assert t.label() == "trung@example.com"
    again = ChatGPTTokens.loads(t.dumps())
    assert again == ChatGPTTokens(
        access=t.access,
        refresh=t.refresh,
        account_id="acc-123",
        expires=NOW + 3600,
        plan="plus",
        email="trung@example.com",
    )
    assert t.fresh(NOW)
    assert not t.fresh(NOW + 3600 - 60)
    for broken in ("", "sk-abc", '{"v": 2}', '{"v": 1, "a": "", "r": "x"}'):
        with pytest.raises(ValueError, match="ChatGPT sign-in"):
            ChatGPTTokens.loads(broken)


def test_a_refresh_answer_without_id_or_refresh_token_keeps_the_old_ones() -> None:
    first = tokens(1)
    renewed = tokens_from({"access_token": jwt({"exp": NOW + 7200})}, NOW, first)
    assert renewed.refresh == "refresh-1"
    assert (renewed.account_id, renewed.email, renewed.expires) == (
        "acc-123",
        "trung@example.com",
        NOW + 7200,
    )
    with pytest.raises(ProviderError):
        tokens_from({"refresh_token": "x"}, NOW)


# -- refreshing ----------------------------------------------------------------------------------


class Box:
    """A secret in memory, like the store: read and write."""

    def __init__(self, value: str) -> None:
        self.value = value
        self.writes = 0

    def store(self, before_write: Any = None) -> TokenStore:
        def write(value: str, expected: str | None) -> bool:
            if before_write is not None:
                before_write()
            if self.value != expected:
                return False
            self.value = value
            self.writes += 1
            return True

        return TokenStore(key="models.chatgpt.oauth_token", read=lambda: self.value, write=write)


def refresher(seen: list[dict[str, str]], status: int = 200) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == TOKEN_URL
        form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
        seen.append(form)
        if status != 200:
            return httpx.Response(status, json={"error": "invalid_grant", "secret": "never shown"})
        return httpx.Response(200, json=token_answer(len(seen) + 1, NOW + 7200))

    return httpx.MockTransport(handle)


def test_a_fresh_token_is_used_as_it_is() -> None:
    seen: list[dict[str, str]] = []
    t = tokens(1)
    got = asyncio.run(valid_tokens(t, None, transport=refresher(seen), clock=lambda: NOW))
    assert got is t
    assert seen == []


def test_an_old_token_with_nowhere_to_keep_the_new_one_is_never_refreshed() -> None:
    seen: list[dict[str, str]] = []
    with pytest.raises(ProviderError) as caught:
        asyncio.run(
            valid_tokens(tokens(1, NOW - 5), None, transport=refresher(seen), clock=lambda: NOW)
        )
    assert caught.value.kind == "auth"
    assert seen == []


def test_a_refresh_never_overwrites_a_sign_in_made_again_meanwhile() -> None:
    seen: list[dict[str, str]] = []
    old = tokens(1, exp=NOW + 10)
    box = Box(old.dumps())
    newer = tokens(9).dumps()

    def signed_in_again() -> None:
        box.value = newer  # "Đăng nhập lại" saved while OpenAI answered the refresh

    got = asyncio.run(
        valid_tokens(old, box.store(signed_in_again), transport=refresher(seen), clock=lambda: NOW)
    )
    assert got.refresh == "refresh-2"  # this call still answers
    assert box.value == newer
    assert box.writes == 0


def test_a_refresh_is_kept_even_when_the_chat_is_stopped_halfway() -> None:
    old = tokens(1, exp=NOW + 10)
    box = Box(old.dumps())

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=token_answer(2, NOW + 7200))

    async def flow() -> None:
        task = asyncio.ensure_future(
            valid_tokens(old, box.store(), transport=httpx.MockTransport(slow), clock=lambda: NOW)
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.2)

    asyncio.run(flow())
    assert ChatGPTTokens.loads(box.value).refresh == "refresh-2"


def test_an_old_token_is_refreshed_once_and_saved_even_with_calls_at_the_same_time() -> None:
    seen: list[dict[str, str]] = []
    old = tokens(1, exp=NOW + 10)
    box = Box(old.dumps())

    async def two() -> list[ChatGPTTokens]:
        transport = refresher(seen)
        return list(
            await asyncio.gather(
                valid_tokens(old, box.store(), transport=transport, clock=lambda: NOW),
                valid_tokens(old, box.store(), transport=transport, clock=lambda: NOW),
            )
        )

    first, second = asyncio.run(two())
    assert len(seen) == 1, "the refresh token is spent once"
    assert seen[0]["grant_type"] == "refresh_token"
    assert seen[0]["refresh_token"] == "refresh-1"
    assert first == second
    assert first.refresh == "refresh-2"
    assert box.writes == 1
    assert ChatGPTTokens.loads(box.value) == first


def test_a_refused_refresh_says_sign_in_again_and_saves_nothing() -> None:
    seen: list[dict[str, str]] = []
    old = tokens(1, exp=NOW - 10)
    box = Box(old.dumps())
    with pytest.raises(ProviderError) as caught:
        asyncio.run(
            valid_tokens(old, box.store(), transport=refresher(seen, 400), clock=lambda: NOW)
        )
    assert caught.value.kind == "auth"
    assert "never shown" not in caught.value.message
    assert box.writes == 0


# -- answering -----------------------------------------------------------------------------------


def test_the_body_follows_the_responses_shape() -> None:
    request = ProviderRequest(
        messages=[
            Message(Role.USER, "Xin chào"),
            Message(Role.ASSISTANT, "Chào anh"),
            Message(Role.USER, "Hôm nay thế nào?"),
        ],
        system="Be brief.",
        model="gpt-5.5",
        effort="xhigh",
    )
    body = build_body(request)
    assert body["model"] == "gpt-5.5"
    assert body["instructions"] == "Be brief."
    assert body["stream"] is True
    assert body["store"] is False
    assert body["reasoning"] == {"effort": "high"}
    assert [i["content"][0]["type"] for i in body["input"]] == [
        "input_text",
        "output_text",
        "input_text",
    ]
    plain = build_body(
        ProviderRequest(messages=[Message(Role.USER, "hi")], model="m", effort="off")
    )
    assert "reasoning" not in plain
    assert plain["instructions"]


def sse(*events: dict[str, Any]) -> bytes:
    return b"".join(f"data: {json.dumps(e)}\n\n".encode() for e in events) + b"data: [DONE]\n\n"


ANSWER = sse(
    {"type": "response.output_text.delta", "delta": "Xin "},
    {"type": "response.output_text.delta", "delta": "chàocite"},
    {"type": "response.completed", "response": {"usage": {"input_tokens": 7, "output_tokens": 3}}},
)


def provider(
    handle: Any, t: ChatGPTTokens | None = None, box: Box | None = None
) -> ChatGPTProvider:
    return ChatGPTProvider(
        tokens=t or tokens(1),
        store=box.store() if box else None,
        default_model="gpt-5.5",
        context_window=272_000,
        timeout=30,
        transport=httpx.MockTransport(handle),
        clock=lambda: NOW,
    )


def ask(p: ChatGPTProvider) -> Any:
    return asyncio.run(p.complete(ProviderRequest(messages=[Message(Role.USER, "hi")])))


def test_an_answer_streams_its_text_and_usage_with_the_account_headers() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=ANSWER, headers={"content-type": "text/event-stream"})

    done = ask(provider(handle))
    assert done.text == "Xin chào"
    assert (done.usage.input_tokens, done.usage.output_tokens) == (7, 3)
    sent = seen[0]
    assert str(sent.url) == "https://chatgpt.com/backend-api/codex/responses"
    assert sent.headers["authorization"] == f"Bearer {tokens(1).access}"
    assert sent.headers["chatgpt-account-id"] == "acc-123"
    assert sent.headers["originator"] == "codex_cli_rs"


def test_the_model_list_is_live_from_the_account(  # M12 D2-39
) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "models": [
                    {"slug": "gpt-5.6", "description": "Newest  model"},
                    {"slug": "gpt-5.6-pro"},
                    {"slug": "gpt-5.5"},
                    {"slug": "gpt-5.5"},
                    {"slug": "bad id <script>"},
                    "gpt-5.5-codex",
                    7,
                ]
            },
        )

    listed = asyncio.run(provider(handle).list_models())
    assert listed == [
        {"id": "gpt-5.6", "description": "Newest model"},
        {"id": "gpt-5.5", "description": ""},
        {"id": "gpt-5.5-codex", "description": ""},
    ]
    sent = seen[0]
    # OpenAI requires client_version (M12: without it the list is a 400 and Eve fell back to
    # names a Free account may not use).
    assert str(sent.url) == "https://chatgpt.com/backend-api/codex/models?client_version=0.173.0"
    assert sent.headers["chatgpt-account-id"] == "acc-123"


def test_the_model_list_is_codex_s_picker_hidden_rows_out_by_priority() -> None:  # M12
    """As OpenAI answered a Free account on 03/12: only "list" rows, lowest priority first."""

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.params["client_version"] == "0.173.0"
        return httpx.Response(
            200,
            json={
                "models": [
                    {"slug": "gpt-reserve", "visibility": "hide", "priority": 1},
                    {"slug": "gpt-5.6-luna", "visibility": "list", "priority": 4},
                    {"slug": "gpt-6-luna", "visibility": "list", "priority": 2},
                    {"slug": "gpt-5.6-terra", "visibility": "hide", "priority": 3},
                    {"slug": "codex-auto-review", "visibility": "hide", "priority": 5},
                    {"slug": "no-field"},
                ]
            },
        )

    listed = asyncio.run(provider(handle).list_models())
    assert [m["id"] for m in listed] == ["gpt-6-luna", "gpt-5.6-luna", "no-field"]


def test_a_model_the_account_may_not_use_says_so_with_openai_s_words() -> None:  # M12
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "The 'gpt-5.4' model is not supported when using Codex with a "
                    "ChatGPT account.",
                    "type": "invalid_request_error",
                    "code": "model_not_found",
                }
            },
        )

    with pytest.raises(ProviderError) as caught:
        ask(provider(handle))
    assert caught.value.kind == "model"
    assert caught.value.details["status"] == 400
    assert caught.value.detail.startswith("The 'gpt-5.4' model is not supported")
    assert "gpt-5.4" not in caught.value.message  # the message stays Eve's own words


def test_a_reason_never_carries_a_token() -> None:  # M12
    # Built from parts so the secret scanner does not take this fake token for a real one.
    jwt = ".".join(
        ("eyJ" + "hbGciOiJSUzI1NiJ9", "eyJ" + "zdWIiOiJ4eHh4eHh4eCJ9", "c2lnbmF0dXJl" * 2)
    )

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": f"bad token {jwt} \u202e x"}})

    with pytest.raises(ProviderError) as caught:
        ask(provider(handle))
    assert jwt not in caught.value.detail
    assert "\u202e" not in caught.value.detail
    assert "[REDACTED]" in caught.value.detail


def test_an_empty_or_refused_model_list_fails() -> None:
    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": []})

    with pytest.raises(ValueError, match="no models"):
        asyncio.run(provider(empty).list_models())

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "no"})

    with pytest.raises(ProviderError):
        asyncio.run(provider(refused).list_models())


def test_a_401_refreshes_once_then_answers() -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == TOKEN_URL:
            calls.append("refresh")
            return httpx.Response(200, json=token_answer(2, NOW + 7200))
        calls.append(request.headers["authorization"][-12:])
        if len(calls) == 1:
            return httpx.Response(401, json={"error": "expired"})
        return httpx.Response(200, content=ANSWER)

    box = Box(tokens(1).dumps())
    assert ask(provider(handle, box=box)).text == "Xin chào"
    assert calls[1] == "refresh"
    assert len(calls) == 3
    assert ChatGPTTokens.loads(box.value).refresh == "refresh-2"


@pytest.mark.parametrize(("status", "kind"), [(429, "limit"), (403, "auth"), (500, "down")])
def test_errors_tell_the_kind_without_the_body(status: int, kind: str) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status, json={"detail": "private words"}, headers={"retry-after": "20"}
        )

    with pytest.raises(ProviderError) as caught:
        ask(provider(handle))
    assert caught.value.kind == kind
    assert "private words" not in caught.value.message
    if status == 429:
        assert caught.value.retry_after == 20


def test_an_error_inside_the_stream_and_an_empty_answer_fail() -> None:
    def failed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=sse(
                {
                    "type": "response.failed",
                    "response": {"error": {"message": "usage limit reached"}},
                }
            ),
        )

    with pytest.raises(ProviderError) as caught:
        ask(provider(failed))
    assert caught.value.kind == "limit"
    assert caught.value.detail == "usage limit reached"  # shown to the owner (M12)

    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse({"type": "response.completed", "response": {}}))

    with pytest.raises(ProviderError):
        ask(provider(empty))


# -- the device-code sign-in ---------------------------------------------------------------------


class OpenAI:
    """auth.openai.com as a mock: a code, then pending until ``typed``, then tokens."""

    def __init__(self) -> None:
        self.typed = False
        self.polls = 0
        self.usercode_status = 200

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == USERCODE_URL:
            assert json.loads(request.content)["client_id"].startswith("app_")
            if self.usercode_status != 200:
                return httpx.Response(self.usercode_status)
            return httpx.Response(
                200, json={"device_auth_id": "dev-1", "user_code": "ABCD-1234", "interval": "5"}
            )
        if url == DEVICE_TOKEN_URL:
            self.polls += 1
            assert json.loads(request.content) == {
                "device_auth_id": "dev-1",
                "user_code": "ABCD-1234",
            }
            if not self.typed:
                return httpx.Response(403)
            return httpx.Response(
                200, json={"authorization_code": "code-1", "code_verifier": "ver-1"}
            )
        if url == TOKEN_URL:
            form = request.content.decode()
            assert "grant_type=authorization_code" in form
            assert "code_verifier=ver-1" in form
            return httpx.Response(200, json=token_answer(1))
        raise AssertionError(url)


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_the_sign_in_shows_a_code_and_gives_tokens_once_typed() -> None:
    openai, clock = OpenAI(), Clock()
    signin = ChatGPTSignIn(
        transport=httpx.MockTransport(openai.handle), clock=clock, wall=lambda: NOW
    )

    async def flow() -> Any:
        started = await signin.start(account=None, label="")
        assert (started.state, started.user_code, started.link) == (
            "waiting",
            "ABCD-1234",
            VERIFY_URL,
        )
        run = started.run
        clock.now += 6
        assert await signin.poll(run) is None  # not typed yet
        assert await signin.poll(run) is None  # too soon: OpenAI is not asked
        assert openai.polls == 1
        openai.typed = True
        clock.now += 6
        result = await signin.poll(run)
        assert result is not None
        assert result.tokens.account_id == "acc-123"
        signin.finish(run, "main")
        return signin.state(run)

    done = asyncio.run(flow())
    assert (done.state, done.account, done.user_code) == ("done", "main", "")


def test_a_sign_in_cancelled_while_openai_answers_saves_nothing() -> None:
    openai, clock = OpenAI(), Clock()
    signin = ChatGPTSignIn(
        transport=httpx.MockTransport(openai.handle), clock=clock, wall=lambda: NOW
    )

    async def flow() -> bool:
        run = (await signin.start(account=None, label="")).run
        openai.typed = True
        clock.now += 6
        result = await signin.poll(run)
        assert result is not None
        signin.stop(run)  # "Huỷ" pressed while the tokens were on their way
        return signin.saving(run)

    assert asyncio.run(flow()) is False


def test_a_sign_in_runs_out_after_15_minutes_and_a_refused_start_says_so() -> None:
    openai, clock = OpenAI(), Clock()
    signin = ChatGPTSignIn(transport=httpx.MockTransport(openai.handle), clock=clock, retry_wait=0)
    run = asyncio.run(signin.start(account=None, label="")).run
    clock.now += 15 * 60 + 1
    assert signin.state(run).state == "ended"
    assert asyncio.run(signin.poll(run)) is None
    assert openai.polls == 0

    openai.usercode_status = 400
    with pytest.raises(ChatGPTSignInError) as caught:
        asyncio.run(signin.start(account=None, label=""))
    assert getattr(caught.value, "code", "") == "chatgpt_signin_failed"


# -- the Models page -----------------------------------------------------------------------------


@pytest.fixture
def api(client: TestClient, owner_secret: str) -> TestClient:
    client.headers["X-CSRF-Token"] = login(client, owner_secret)
    return client


def test_the_page_signs_in_saves_an_account_and_never_shows_a_token(
    state: AppState, api: TestClient
) -> None:
    openai, clock = OpenAI(), Clock()
    state.core.models.chatgpt_signin = ChatGPTSignIn(
        transport=httpx.MockTransport(openai.handle), clock=clock, wall=lambda: NOW
    )
    started = api.post("/api/models/chatgpt/signin", json={})
    assert started.status_code == 200, started.text
    body = started.json()
    assert (body["state"], body["user_code"], body["link"]) == ("waiting", "ABCD-1234", VERIFY_URL)
    run = body["run"]

    clock.now += 6
    assert api.get("/api/models/chatgpt/signin", params={"run": run}).json()["state"] == "waiting"
    openai.typed = True
    clock.now += 6
    done = api.get("/api/models/chatgpt/signin", params={"run": run}).json()
    assert (done["state"], done["account"]) == ("done", "main")

    page = api.get("/api/models/page")
    card = next(c for c in page.json()["cards"] if c["id"] == "chatgpt")
    assert card["connected"]
    assert card["oauth"]
    assert card["kind"] == "plan"
    assert [(a["label"], a["hint"], a["expires_at"]) for a in card["accounts"]] == [
        ("trung@example.com", None, None)
    ]
    assert "refresh-1" not in page.text
    assert tokens(1).access not in page.text
    saved = ChatGPTTokens.loads(state.core.secrets.get(catalog.BY_ID["chatgpt"].secret_main))
    assert saved.refresh == "refresh-1"

    # Signing out also clears the account's Codex folder (v0.0.3 Đợt 5, 5C).
    from eve.providers.codex_setup import account_home

    home = account_home(state.core.settings.data_dir / "codex", saved)
    home.prepare(saved)
    assert (home.path / "auth.json").exists()
    state.core.models.remove_account("chatgpt", "main")
    assert not home.path.exists()

    # No key can be pasted on this card, and Claude's sign-in is not its own.
    pasted = api.post("/api/models/chatgpt/accounts", json={"value": "sk-" + "a" * 40})
    assert pasted.status_code == 400 or pasted.status_code == 422
    assert (
        api.post(
            "/api/models/claude_code/signin/code", json={"code": "x" * 10, "run": "r" * 16}
        ).status_code
        != 200
    )


# -- the browser sign-in (M12 D2-39) --------------------------------------------------------------


class Browser:
    """auth.openai.com's token endpoint for the browser sign-in."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.forms: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == TOKEN_URL
        self.forms.append(request.content.decode())
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "invalid_grant"})
        return httpx.Response(200, json=token_answer(2))


def _state_of(link: str) -> str:
    from urllib.parse import parse_qs, urlparse

    query = parse_qs(urlparse(link).query)
    assert link.startswith("https://auth.openai.com/oauth/authorize?")
    assert query["redirect_uri"] == ["http://localhost:1455/auth/callback"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["client_id"][0].startswith("app_")
    return query["state"][0]


def test_the_browser_sign_in_takes_the_pasted_address_once() -> None:
    openai = Browser()
    signin = ChatGPTSignIn(transport=httpx.MockTransport(openai.handle), wall=lambda: NOW)
    started = signin.start_browser(account=None, label="")
    assert (started.state, started.way, started.user_code) == ("waiting", "browser", "")
    state = _state_of(started.link)
    # The device poll never runs on a browser sign-in.
    assert asyncio.run(signin.poll(started.run)) is None
    back = f"http://localhost:1455/auth/callback?code=ac_good-code.1&state={state}"
    result = asyncio.run(signin.finish_browser(started.run, back))
    assert result.tokens.refresh == "refresh-2"
    form = openai.forms[0]
    assert "grant_type=authorization_code" in form
    assert "code=ac_good-code.1" in form
    assert "code_verifier=" in form
    assert "redirect_uri=http%3A%2F%2Flocalhost%3A1455%2Fauth%2Fcallback" in form
    signin.finish(started.run, "main")
    assert signin.state(started.run).state == "done"
    # Used once: the same address again is refused.
    with pytest.raises(ChatGPTSignInError):
        asyncio.run(signin.finish_browser(started.run, back))


@pytest.mark.parametrize(
    "pasted",
    [
        "http://localhost:1455/auth/callback?code=ac_good-code&state=wrong-state",
        "http://localhost:1455/auth/callback?error=access_denied&state=wrong-state",
        "http://localhost:1455/auth/callback?state=STATE",
        "a code with spaces",
        "short",
        "javascript:alert(1)",
    ],
)
def test_a_wrong_paste_is_refused_and_the_sign_in_keeps_waiting(pasted: str) -> None:
    openai = Browser()
    signin = ChatGPTSignIn(transport=httpx.MockTransport(openai.handle), wall=lambda: NOW)
    started = signin.start_browser(account=None, label="")
    with pytest.raises(ChatGPTSignInError) as caught:
        asyncio.run(
            signin.finish_browser(started.run, pasted.replace("STATE", _state_of(started.link)))
        )
    assert caught.value.details.get("reason") == "paste"
    assert openai.forms == []
    assert signin.state(started.run).state == "waiting"


def test_an_error_from_openai_or_a_refused_code_ends_the_browser_sign_in() -> None:
    signin = ChatGPTSignIn(transport=httpx.MockTransport(Browser().handle), wall=lambda: NOW)
    started = signin.start_browser(account=None, label="")
    state = _state_of(started.link)
    with pytest.raises(ChatGPTSignInError):
        asyncio.run(
            signin.finish_browser(
                started.run,
                f"http://localhost:1455/auth/callback?error=access_denied&state={state}",
            )
        )
    assert signin.state(started.run).state == "ended"

    refused = ChatGPTSignIn(transport=httpx.MockTransport(Browser(400).handle), wall=lambda: NOW)
    again = refused.start_browser(account=None, label="")
    with pytest.raises(ChatGPTSignInError):
        asyncio.run(refused.finish_browser(again.run, "ac_bare-code-1234"))
    assert refused.state(again.run).state == "ended"


def test_the_page_signs_in_through_the_browser(state: AppState, api: TestClient) -> None:
    openai = Browser()
    state.core.models.chatgpt_signin = ChatGPTSignIn(
        transport=httpx.MockTransport(openai.handle), wall=lambda: NOW
    )
    started = api.post("/api/models/chatgpt/signin/browser", json={})
    assert started.status_code == 200, started.text
    body = started.json()
    assert (body["state"], body["way"], body["user_code"]) == ("waiting", "browser", "")
    run, link = body["run"], body["link"]
    bad = api.post(
        "/api/models/chatgpt/signin/callback", json={"run": run, "url": "not the address"}
    )
    assert bad.status_code == 422
    back = f"http://localhost:1455/auth/callback?code=ac_good-code&state={_state_of(link)}"
    done = api.post("/api/models/chatgpt/signin/callback", json={"run": run, "url": back})
    assert done.status_code == 200, done.text
    assert (done.json()["state"], done.json()["account"]) == ("done", "main")
    assert "refresh-2" not in done.text
    saved = ChatGPTTokens.loads(state.core.secrets.get(catalog.BY_ID["chatgpt"].secret_main))
    assert saved.refresh == "refresh-2"
    # Not on other cards.
    assert api.post("/api/models/claude_code/signin/browser", json={}).status_code == 404


def test_a_failed_model_list_falls_back_to_one_answer(
    state: AppState, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As in ma_nguon-mau: the Codex model list failing is not a failed test of the sign-in;
    # a refused sign-in still is.
    async def no_list(self: ChatGPTProvider) -> list[dict[str, str]]:
        raise ValueError("ChatGPT returned no models")

    answered: list[str | None] = []

    async def answer(self: ChatGPTProvider, request: ProviderRequest) -> Any:
        answered.append(request.model)
        return None

    monkeypatch.setattr(ChatGPTProvider, "list_models", no_list)
    monkeypatch.setattr(ChatGPTProvider, "complete", answer)
    service = state.core.models
    listed = asyncio.run(service.check("chatgpt", credential=tokens(1).dumps(), endpoint=None))
    assert listed == []
    assert len(answered) == 1

    async def refused(self: ChatGPTProvider) -> list[dict[str, str]]:
        raise ProviderError("refused", kind="auth")

    monkeypatch.setattr(ChatGPTProvider, "list_models", refused)
    with pytest.raises(EveError, match="refused"):
        asyncio.run(service.check("chatgpt", credential=tokens(1).dumps(), endpoint=None))


def test_another_400_about_a_parameter_is_not_a_missing_model() -> None:  # review M12
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400, json={"error": {"message": "reasoning.summary is not supported when x"}}
        )

    with pytest.raises(ProviderError) as caught:
        ask(provider(handle))
    assert caught.value.kind == "request"


def test_a_jwt_glued_to_a_word_is_still_masked() -> None:  # review M12
    from eve.core.log import redact_text

    # Built from parts so the secret scanner does not take this fake token for a real one.
    jwt = ".".join(("eyJ" + "hbGciOiJSUzI1NiJ9", "eyJ" + "zdWIiOiJ4eHh4eHh4eCJ9", "c2lnbmF0dXJl"))
    assert jwt not in redact_text(f"token_{jwt}")
    assert "rt_" not in redact_text("refresh rt_abcdefghijklmnopqrstuvwx1234 end")
