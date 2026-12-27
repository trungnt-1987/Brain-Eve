# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""v0.0.3 Đợt 5, 5C: the ChatGPT card through Codex, Eve's tools through the loopback MCP
endpoint, warm processes, the owner's words mid-answer, ``codex exec`` and text-only fallbacks.

A small stand-in (tests/fake_codex.py) plays Codex. With ``EVE_TEST_CODEX_BIN`` set to the real
program, one more test runs it against a local stand-in for ChatGPT."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from eve.mcp.turn_server import TurnServer
from eve.providers import codex_run
from eve.providers.base import (
    Done,
    Message,
    NoticeEvent,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    SteerBox,
    SteeredEvent,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolDoneEvent,
    ToolSpec,
)
from eve.providers.chatgpt import ChatGPTProvider
from eve.providers.chatgpt_auth import ChatGPTTokens
from eve.providers.codex_app import CodexStartError
from eve.providers.codex_run import CodexConfig, CodexRunner, turn_error
from eve.providers.codex_setup import CONFIG, MCP_KEY_ENV, Transport, account_home

FAKE = Path(__file__).with_name("fake_codex.py")
TOKENS = ChatGPTTokens(
    access="acc-1",
    refresh="refresh-secret",
    account_id="ws-1",
    expires=time.time() + 7200,
    plan="plus",
    email="owner@example.com",
)
ECHO = ToolSpec("eve_echo", "Echo", {"type": "object", "properties": {"q": {"type": "string"}}})


@pytest.fixture(autouse=True)
def _fresh_pool() -> None:
    codex_run._POOL = None


def fake_bin(folder: Path, scenario: dict[str, Any]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / ("codex.py" if os.name == "nt" else "codex")
    script.write_text(f"#!{sys.executable}\n" + FAKE.read_text())
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    (folder / "scenario.json").write_text(json.dumps(scenario))
    return script


def running(pid: int) -> bool:
    if os.name == "nt":  # there os.kill(pid, 0) is Ctrl+C, not a question
        table = subprocess.run(  # noqa: S603
            ["tasklist", "/NH", "/FO", "CSV", "/FI", f"PID eq {pid}"],  # noqa: S607
            capture_output=True,
            check=True,
        )
        return f'"{pid}"'.encode() in table.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def log(folder: Path) -> list[dict[str, Any]]:
    path = folder / "log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def config(tmp_path: Path, scenario: dict[str, Any], **extra: Any) -> CodexConfig:
    return CodexConfig(
        binary=fake_bin(tmp_path / "bin", scenario), root=tmp_path / "codex", **extra
    )


def request(text: str = "hi", **extra: Any) -> ProviderRequest:
    return ProviderRequest(
        messages=[Message(Role.USER, text)], system="Bạn là Eve.", model="gpt-5.5", **extra
    )


async def collect(stream: AsyncIterator[ProviderEvent]) -> list[ProviderEvent]:
    return [event async for event in stream]


def text_of(events: list[ProviderEvent]) -> str:
    return "".join(e.text for e in events if isinstance(e, TextDelta))


# -- set-up -------------------------------------------------------------------------------


def test_the_codex_folder_is_locked_down_and_never_holds_the_refresh_token(tmp_path: Path) -> None:
    home = account_home(tmp_path, TOKENS)
    stamp = home.prepare(TOKENS)
    assert stamp
    if os.name == "posix":  # Windows: the folder says who may open it
        assert (home.path.stat().st_mode & 0o077) == 0
    auth = json.loads((home.path / "auth.json").read_text())
    assert auth["tokens"]["access_token"] == "acc-1"
    assert auth["tokens"]["refresh_token"] == ""
    assert "refresh-secret" not in (home.path / "auth.json").read_text()
    if os.name == "posix":  # Windows: the folder says who may open it
        assert ((home.path / "auth.json").stat().st_mode & 0o077) == 0
    text = (home.path / "config.toml").read_text()
    assert text == CONFIG
    for line in ("shell_tool = false", "apps = false", 'web_search = "disabled"'):
        assert line in text
    # a hand edit does not survive the next start
    (home.path / "config.toml").write_text("approval_policy = 'on-request'\n")
    home.prepare(TOKENS)
    assert (home.path / "config.toml").read_text() == CONFIG
    other = account_home(tmp_path, ChatGPTTokens(access="b", refresh="r", account_id="ws-2"))
    assert other.path != home.path


def test_a_broken_websocket_means_https_for_three_days(tmp_path: Path) -> None:
    now = [1000.0]
    transport = Transport(tmp_path, "auto", clock=lambda: now[0])
    assert transport.overrides() == []
    transport.broken("websocket closed")
    assert transport.https()
    assert transport.overrides() == ['model_provider="eve-chatgpt-https"']
    now[0] += 3 * 86400 + 1
    assert not transport.https()
    assert Transport(tmp_path, "http").https()
    assert not Transport(tmp_path, "ws").https()


def test_turn_errors_tell_the_card_switcher_why() -> None:
    assert turn_error({"message": "x", "codexErrorInfo": "usageLimitExceeded"}).kind == "limit"
    assert turn_error({"message": "x", "codexErrorInfo": "unauthorized"}).kind == "auth"
    assert turn_error({"message": "x", "codexErrorInfo": "modelNotFound"}).kind == "model"
    assert (
        turn_error({"message": "x", "codexErrorInfo": {"httpConnectionFailed": {}}}).kind == "down"
    )
    assert turn_error({"message": "429 Too Many Requests"}).kind == "limit"


# -- the MCP endpoint ----------------------------------------------------------------------


def test_the_endpoint_needs_its_key_the_loopback_name_and_a_running_turn() -> None:
    async def flow() -> None:
        server = TurnServer()
        url = await server.start()
        key = server.issue((ECHO,))
        seen: list[ProviderEvent] = []
        ran: list[ToolCall] = []

        async def runner(call: ToolCall) -> tuple[str, str]:
            ran.append(call)
            return f"echo {call.arguments.get('q')}", "ok"

        def rpc(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
            return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}

        auth = {"Authorization": f"Bearer {key}"}
        async with httpx.AsyncClient(timeout=10) as client:
            assert (await client.post(url, json=rpc("tools/list"))).status_code == 401
            bad = {"Authorization": "Bearer nope"}
            assert (await client.post(url, json=rpc("tools/list"), headers=bad)).status_code == 401
            renamed = url.replace("127.0.0.1", "localhost")
            assert (
                await client.post(renamed, json=rpc("tools/list"), headers=auth)
            ).status_code == 403
            assert (await client.get(url, headers=auth)).status_code == 405
            note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            assert (await client.post(url, json=note, headers=auth)).status_code == 202
            hello = (
                await client.post(
                    url, json=rpc("initialize", {"protocolVersion": "2025-06-18"}), headers=auth
                )
            ).json()
            assert hello["result"]["protocolVersion"] == "2025-06-18"
            listed = (await client.post(url, json=rpc("tools/list"), headers=auth)).json()
            assert [t["name"] for t in listed["result"]["tools"]] == ["eve_echo"]
            call = rpc("tools/call", {"name": "eve_echo", "arguments": {"q": "a"}})
            idle = (await client.post(url, json=call, headers=auth)).json()["result"]
            assert idle["isError"]
            assert not ran  # no turn: nothing runs
            turn = server.attach(key, runner, seen.append)
            done = (await client.post(url, json=call, headers=auth)).json()["result"]
            assert done == {"content": [{"type": "text", "text": "echo a"}], "isError": False}
            other = rpc("tools/call", {"name": "eve_shell", "arguments": {}})
            refused = (await client.post(url, json=other, headers=auth)).json()["result"]
            assert refused["isError"]
            assert len(ran) == 1
            assert [type(e) for e in seen] == [ToolCallEvent, ToolDoneEvent]
            server.detach(key, turn)
            after = (await client.post(url, json=call, headers=auth)).json()["result"]
            assert after["isError"]
            assert len(ran) == 1
            big = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            with pytest.raises(httpx.HTTPError):
                await client.post(url, content=b"x" * 2_000_000, headers=big)
            server.revoke(key)
            assert (await client.post(url, json=rpc("tools/list"), headers=auth)).status_code == 401
        await server.stop()

    asyncio.run(flow())


# -- turns ---------------------------------------------------------------------------------


def test_an_answer_streams_and_the_process_is_kept_warm(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "ok"})

    async def flow() -> tuple[list[ProviderEvent], list[ProviderEvent]]:
        first = await collect(CodexRunner(cfg).stream(TOKENS, request()))
        second = await collect(CodexRunner(cfg).stream(TOKENS, request("again")))
        await codex_run.close_pool()
        return first, second

    first, second = asyncio.run(flow())
    assert text_of(second) == "Hello"
    assert text_of(first) == "Hello"
    done = first[-1]
    assert isinstance(done, Done)
    assert done.usage.input_tokens == 12
    entries = log(tmp_path / "bin")
    assert [e["kind"] for e in entries].count("start") == 1  # the second answer reused it
    start = entries[0]
    assert "--strict-config" in start["argv"]
    # a small environment: no server secrets, no MCP key without tools
    assert MCP_KEY_ENV not in start["env"]
    assert "EVE_MASTER_KEY_FILE" not in start["env"]
    thread = next(e for e in entries if e["kind"] == "thread")["params"]
    assert thread["baseInstructions"] == "Bạn là Eve."
    assert thread["ephemeral"] is True
    assert thread["sandbox"] == "read-only"


def test_signing_the_account_out_clears_its_codex_folder_and_warm_process(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "ok"})

    async def flow() -> tuple[int, int, int]:
        await collect(CodexRunner(cfg).stream(TOKENS, request()))
        app = codex_run.pool(cfg)
        warm = len(app._idle)
        # from a worker thread, as the Models page does
        await asyncio.to_thread(codex_run.forget_account, cfg.root, TOKENS)
        await asyncio.sleep(0.2)
        after = len(app._idle)
        # signed in again: a new process, kept warm again
        await collect(CodexRunner(cfg).stream(TOKENS, request("again")))
        again = len(app._idle)
        await codex_run.close_pool()
        return warm, after, again

    warm, after, again = asyncio.run(flow())
    assert (warm, after, again) == (1, 0, 1)
    assert [e["kind"] for e in log(tmp_path / "bin")].count("start") == 2
    # the folder came back for the new sign-in only; forgetting again removes it
    home = account_home(cfg.root, TOKENS).path
    assert (home / "auth.json").exists()
    codex_run.forget_account(cfg.root, TOKENS)
    assert not home.exists()


def test_eve_s_tools_run_through_the_runner_and_only_during_the_turn(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "tool", "tool": "eve_echo"})
    calls: list[ToolCall] = []

    async def runner(call: ToolCall) -> tuple[str, str]:
        calls.append(call)
        return "pong", "ok"

    async def flow() -> list[ProviderEvent]:
        events = await collect(
            CodexRunner(cfg).stream(TOKENS, request(tools=(ECHO,), tool_runner=runner))
        )
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    assert [c.name for c in calls] == ["eve_echo"]
    assert any(isinstance(e, ToolCallEvent) for e in events)
    assert any(isinstance(e, ToolDoneEvent) for e in events)
    assert text_of(events) == "tool said pong"
    start = log(tmp_path / "bin")[0]
    assert MCP_KEY_ENV in start["env"]
    joined = " ".join(start["argv"])
    assert 'default_tools_approval_mode="approve"' in joined
    # the key itself is only in the environment, never on the command line
    assert "Bearer" not in joined


def test_tool_calls_stop_at_the_answer_s_limit(tmp_path: Path) -> None:  # review 5C M1
    cfg = config(tmp_path, {"mode": "loop", "tool": "eve_echo"})
    calls: list[ToolCall] = []

    async def runner(call: ToolCall) -> tuple[str, str]:
        calls.append(call)
        return "pong", "ok"

    async def flow() -> list[ProviderEvent]:
        events = await collect(
            CodexRunner(cfg).stream(
                TOKENS, request(tools=(ECHO,), tool_runner=runner, max_tool_rounds=2)
            )
        )
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    assert len(calls) == 2  # the rest were refused without running
    entries = log(tmp_path / "bin")
    refused = [e for e in entries if e["kind"] == "call" and "limit" in e["text"]]
    assert refused
    assert any(e["kind"] == "interrupt" for e in entries)  # it kept calling: stopped
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "end_turn"


def test_stopping_while_codex_starts_leaves_nothing_running(tmp_path: Path) -> None:  # M2
    cfg = config(tmp_path, {"mode": "ok", "slow_init": 5})
    server = TurnServer()

    async def runner(call: ToolCall) -> tuple[str, str]:
        return "pong", "ok"

    async def flow() -> None:
        stream = CodexRunner(cfg, server).stream(TOKENS, request(tools=(ECHO,), tool_runner=runner))
        task = asyncio.ensure_future(collect(stream))
        for _ in range(100):
            await asyncio.sleep(0.05)
            if any(e["kind"] == "pid" for e in log(tmp_path / "bin")):
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.3)
        await codex_run.close_pool()
        await server.stop()

    asyncio.run(flow())
    pid = next(e["pid"] for e in log(tmp_path / "bin") if e["kind"] == "pid")
    for _ in range(40):
        if not running(pid):
            break
        time.sleep(0.05)
    assert not running(pid)
    assert server._lanes == {}


def test_codex_asking_for_approval_is_always_refused(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "approval"})

    async def flow() -> list[ProviderEvent]:
        events = await collect(CodexRunner(cfg).stream(TOKENS, request()))
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    assert text_of(events) == "after approval"
    approval = next(e for e in log(tmp_path / "bin") if e["kind"] == "approval")
    assert approval["result"] == {"decision": "decline"}


def test_a_failed_turn_raises_with_its_kind_and_the_process_is_not_kept(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "fail"})

    async def flow() -> None:
        with pytest.raises(ProviderError) as caught:
            await collect(CodexRunner(cfg).stream(TOKENS, request()))
        assert caught.value.kind == "limit"
        assert codex_run.pool(cfg)._idle == []
        await codex_run.close_pool()

    asyncio.run(flow())


def test_a_message_that_comes_whole_is_shown(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "whole"})

    async def flow() -> list[ProviderEvent]:
        events = await collect(CodexRunner(cfg).stream(TOKENS, request()))
        await codex_run.close_pool()
        return events

    assert text_of(asyncio.run(flow())) == "whole message"


def test_a_broken_websocket_is_noticed_and_remembered(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "ws"})

    async def flow() -> list[ProviderEvent]:
        events = await collect(CodexRunner(cfg).stream(TOKENS, request()))
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    assert NoticeEvent("reconnecting") in events
    assert text_of(events) == "ok"
    assert Transport(cfg.root).https()


def test_the_owner_s_words_reach_the_running_answer(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "steer"})
    box = SteerBox()

    async def flow() -> list[ProviderEvent]:
        events: list[ProviderEvent] = []
        async for event in CodexRunner(cfg).stream(TOKENS, request(steer=box)):
            events.append(event)
            if event == NoticeEvent("steer_open"):
                assert box.put("thêm ý này")
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    assert SteeredEvent("thêm ý này") in events
    assert text_of(events) == "got thêm ý này"
    assert not box.open
    assert box.drain() == []
    assert not box.put("late")  # the answer is over


def test_a_stopped_answer_interrupts_codex(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "hang"})

    async def flow() -> None:
        stream = CodexRunner(cfg).stream(TOKENS, request(steer=SteerBox()))
        async for event in stream:
            if event == NoticeEvent("steer_open"):
                break
        await stream.aclose()
        await codex_run.close_pool()

    asyncio.run(flow())
    assert any(e["kind"] == "interrupt" for e in log(tmp_path / "bin"))


def test_codex_exec_answers_when_the_app_server_does_not_start(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"app_fail": True})

    async def flow() -> list[ProviderEvent]:
        return await collect(CodexRunner(cfg).stream(TOKENS, request()))

    events = asyncio.run(flow())
    assert text_of(events) == "from exec"
    run = next(e for e in log(tmp_path / "bin") if e["kind"] == "exec")
    # the system prompt goes in on stdin, never on the command line
    assert "Bạn là Eve." in run["prompt"]
    assert not any("Bạn là Eve." in a for a in run["argv"])


def test_codex_exec_with_a_noisy_stderr_does_not_hang(tmp_path: Path) -> None:  # review L6
    cfg = config(tmp_path, {"app_fail": True, "stderr_flood": True})

    async def flow() -> list[ProviderEvent]:
        return await asyncio.wait_for(collect(CodexRunner(cfg).stream(TOKENS, request())), 20)

    events = asyncio.run(flow())
    assert text_of(events) == "from exec"
    run = next(e for e in log(tmp_path / "bin") if e["kind"] == "exec")
    assert "--model=gpt-5.5" in run["argv"]


def test_a_codex_that_exits_mid_answer_fails_as_down(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "exit"})

    async def flow() -> None:
        with pytest.raises(ProviderError) as caught:
            await collect(CodexRunner(cfg).stream(TOKENS, request()))
        assert caught.value.kind in {"down", "other"}
        await codex_run.close_pool()

    asyncio.run(flow())


# -- the card ------------------------------------------------------------------------------


def _responses(text: str, calls: list[dict[str, Any]] | None = None) -> bytes:
    lines = []
    for item in calls or []:
        lines.append({"type": "response.output_item.done", "item": item})
    if text:
        lines.append({"type": "response.output_text.delta", "delta": text})
    lines.append(
        {
            "type": "response.completed",
            "response": {"usage": {"input_tokens": 3, "output_tokens": 1}},
        }
    )
    return "".join(f"data: {json.dumps(x)}\n\n" for x in lines).encode()


def test_without_codex_the_owner_gets_text_only_and_bots_get_function_tools(tmp_path: Path) -> None:
    bodies: list[dict[str, Any]] = []

    def handle(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        bodies.append(body)
        if body.get("tools") and not any(
            i.get("type") == "function_call_output" for i in body["input"]
        ):
            call = {
                "type": "function_call",
                "call_id": "c1",
                "name": "eve_echo",
                "arguments": '{"q":"z"}',
            }
            return httpx.Response(200, content=_responses("", [call]))
        return httpx.Response(200, content=_responses("done"))

    cfg = config(tmp_path, {"app_fail": True, "exec_fail": True})
    ran: list[ToolCall] = []

    async def runner(call: ToolCall) -> tuple[str, str]:
        ran.append(call)
        return "zz", "ok"

    def card() -> ChatGPTProvider:
        return ChatGPTProvider(
            tokens=TOKENS,
            store=None,
            default_model="gpt-5.5",
            context_window=1000,
            timeout=30,
            transport=httpx.MockTransport(handle),
            codex=cfg,
        )

    async def flow() -> tuple[list[ProviderEvent], list[ProviderEvent]]:
        owner = await collect(card().run(request(tools=(ECHO,), tool_runner=runner)))
        bot = await collect(card().run(request(tools=(ECHO,), tool_runner=runner, purpose="bot")))
        return owner, bot

    owner, bot = asyncio.run(flow())
    assert text_of(owner) == "done"
    assert "tools" not in bodies[0]  # Codex failed: text only
    assert [c.name for c in ran] == ["eve_echo"]  # the bot's call
    assert text_of(bot) == "done"
    assert bodies[-1]["input"][-1] == {
        "type": "function_call_output",
        "call_id": "c1",
        "output": "zz",
    }
    # neither Codex start reached the bot
    assert sum(1 for e in log(tmp_path / "bin") if e["kind"] == "exec") == 1


def test_a_refused_sign_in_inside_codex_is_refreshed_and_tried_again(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"mode": "fail", "info": "unauthorized", "message": "401 Unauthorized"})
    refreshed: list[bool] = []

    class Card(ChatGPTProvider):
        async def _valid(self, *, force: bool = False) -> ChatGPTTokens:
            refreshed.append(force)
            if force:
                (tmp_path / "bin" / "scenario.json").write_text(json.dumps({"mode": "ok"}))
                return ChatGPTTokens(
                    access="acc-2",
                    refresh="r",
                    account_id="ws-1",
                    email=TOKENS.email,
                    expires=time.time() + 7200,
                )
            return TOKENS

    provider = Card(
        tokens=TOKENS,
        store=None,
        default_model="gpt-5.5",
        context_window=1000,
        timeout=30,
        codex=cfg,
    )

    async def flow() -> list[ProviderEvent]:
        events = await collect(provider.run(request()))
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    assert text_of(events) == "Hello"
    assert refreshed == [False, True]
    home = account_home(cfg.root, TOKENS)
    assert json.loads((home.path / "auth.json").read_text())["tokens"]["access_token"] == "acc-2"


def test_codex_off_or_missing_means_the_old_card(tmp_path: Path) -> None:
    on = config(tmp_path, {"mode": "ok"})
    off = CodexConfig(binary=on.binary, root=on.root, enabled=False)
    missing = CodexConfig(binary=tmp_path / "nope", root=on.root)
    for cfg, uses in ((on, True), (off, False), (missing, False)):
        provider = ChatGPTProvider(
            tokens=TOKENS, store=None, default_model="m", context_window=1, timeout=10, codex=cfg
        )
        assert provider.uses_codex(request()) is uses
        assert provider.uses_codex(request(purpose="bot")) is False


def test_a_codex_that_cannot_start_at_all_raises_start_error(tmp_path: Path) -> None:
    cfg = config(tmp_path, {"app_fail": True})
    broken = CodexConfig(binary=tmp_path / "bin" / "missing", root=cfg.root)

    async def flow() -> None:
        with pytest.raises(CodexStartError):
            await collect(CodexRunner(broken).stream(TOKENS, request()))

    asyncio.run(flow())


@pytest.mark.skipif(not os.environ.get("EVE_TEST_CODEX_BIN"), reason="the real Codex is not here")
def test_the_real_codex_answers_through_a_local_stand_in(
    tmp_path: Path,
) -> None:  # pragma: no cover
    """Run with EVE_TEST_CODEX_BIN=/path/to/codex: the pinned program, locked down, reaches a
    local Responses stand-in with the account's token and calls Eve's tool."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            return

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append({"auth": self.headers.get("authorization"), "body": body})
            done = any(i.get("type") == "function_call_output" for i in body["input"])
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            out: list[dict[str, Any]] = [{"type": "response.created", "response": {"id": "r"}}]
            if not done:
                item = {
                    "type": "function_call",
                    "namespace": "mcp__eve",
                    "name": "eve_echo",
                    "arguments": "{}",
                    "call_id": "c1",
                }
                out.append({"type": "response.output_item.done", "output_index": 0, "item": item})
            else:
                msg = {
                    "type": "message",
                    "role": "assistant",
                    "id": "m",
                    "content": [{"type": "output_text", "text": "xong"}],
                }
                out.append(
                    {
                        "type": "response.output_text.delta",
                        "item_id": "m",
                        "output_index": 0,
                        "content_index": 0,
                        "delta": "xong",
                    }
                )
                out.append({"type": "response.output_item.done", "output_index": 0, "item": msg})
            out.append(
                {
                    "type": "response.completed",
                    "response": {
                        "id": "r",
                        "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                    },
                }
            )
            self.wfile.write(
                "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in out).encode()
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    cfg = CodexConfig(
        binary=Path(os.environ["EVE_TEST_CODEX_BIN"]),
        root=tmp_path / "codex",
        extra=(
            f'model_providers.stand_in={{name="s",base_url="http://127.0.0.1:{port}/v1",wire_api="responses",requires_openai_auth=true,supports_websockets=false}}',
            'model_provider="stand_in"',
        ),
    )

    async def runner(call: ToolCall) -> tuple[str, str]:
        return "pong", "ok"

    async def flow() -> list[ProviderEvent]:
        events = await collect(
            CodexRunner(cfg).stream(TOKENS, request(tools=(ECHO,), tool_runner=runner))
        )
        await codex_run.close_pool()
        return events

    events = asyncio.run(flow())
    server.shutdown()
    assert text_of(events) == "xong"
    assert seen[0]["auth"] == "Bearer acc-1"
    names = {t.get("name") for t in seen[0]["body"]["tools"]}
    # No shell, no web, no images. Codex still lists apply_patch for some models; the
    # read-only sandbox with no approvals refuses every patch ("patch rejected", checked by hand
    # with 0.174.0 inside and outside the workspace).
    for name in ("shell", "exec_command", "web_search", "view_image", "image_generation"):
        assert name not in names
