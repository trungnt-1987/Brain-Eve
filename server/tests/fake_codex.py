# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A stand-in for the Codex program in tests (5C): ``app-server`` and ``exec``, driven by a
scenario file. The real program is tried with ``EVE_TEST_CODEX_BIN`` (test_codex.py)."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(os.environ.get("FAKE_CODEX_DIR") or Path(sys.argv[0]).resolve().parent)


def scenario() -> dict[str, Any]:
    try:
        data = json.loads((HERE / "scenario.json").read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def log(entry: dict[str, Any]) -> None:
    with (HERE / "log.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def config_values(argv: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for i, value in enumerate(argv):
        if value == "-c" and i + 1 < len(argv):
            key, _, raw = argv[i + 1].partition("=")
            out[key] = raw.strip('"')
    return out


def call_tool(url: str, name: str, arguments: dict[str, Any]) -> str:
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    ).encode()
    request = urllib.request.Request(  # noqa: S310 - loopback test endpoint
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ.get('EVE_MCP_KEY', '')}",
        },
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310  # nosec B310
        data = json.loads(response.read())
    return str(data["result"]["content"][0]["text"])


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def note(method: str, params: dict[str, Any]) -> None:
    send({"method": method, "params": params})


def app_server(argv: list[str], sc: dict[str, Any]) -> None:
    if sc.get("app_fail"):
        sys.stderr.write("app-server is broken\n")
        sys.exit(3)
    values = config_values(argv)
    log(
        {
            "kind": "start",
            "argv": argv,
            "env": sorted(os.environ),
            "home": os.environ.get("CODEX_HOME"),
        }
    )
    log({"kind": "pid", "pid": os.getpid()})
    pending_approval = False
    for line in sys.stdin:
        message = json.loads(line)
        method = message.get("method")
        rid = message.get("id")
        params = message.get("params") or {}
        if method is None:
            if rid == 99 and pending_approval:
                log({"kind": "approval", "result": message.get("result")})
                pending_approval = False
                note("item/agentMessage/delta", {"itemId": "m1", "delta": "after approval"})
                note("turn/completed", {"turn": {"id": "u1", "status": "completed"}})
            continue
        if method == "initialize":
            if sc.get("slow_init"):
                time.sleep(float(sc["slow_init"]))
            send({"id": rid, "result": {"userAgent": "fake"}})
        elif method == "thread/start":
            log({"kind": "thread", "params": params})
            send({"id": rid, "result": {"thread": {"id": "t1"}}})
        elif method == "turn/start":
            log({"kind": "turn", "params": params})
            send({"id": rid, "result": {"turn": {"id": "u1"}}})
            mode = sc.get("mode", "ok")
            if mode == "ok":
                note("item/agentMessage/delta", {"itemId": "m1", "delta": "Hel"})
                note("item/agentMessage/delta", {"itemId": "m1", "delta": "lo"})
                note(
                    "thread/tokenUsage/updated",
                    {"tokenUsage": {"total": {"inputTokens": 12, "outputTokens": 3}}},
                )
                note("turn/completed", {"turn": {"id": "u1", "status": "completed"}})
            elif mode == "tool":
                text = call_tool(values["mcp_servers.eve.url"], sc["tool"], {"q": "x"})
                note("item/agentMessage/delta", {"itemId": "m2", "delta": f"tool said {text}"})
                note("turn/completed", {"turn": {"id": "u1", "status": "completed"}})
            elif mode == "loop":
                # keeps calling tools; stops after 10 refusals and waits (for turn/interrupt)
                refused = 0
                for _ in range(60):
                    text = call_tool(values["mcp_servers.eve.url"], sc["tool"], {"q": "x"})
                    log({"kind": "call", "text": text})
                    if "limit" in text:
                        refused += 1
                        if refused >= 10:
                            break
                note("item/agentMessage/delta", {"itemId": "m2", "delta": "partial"})
            elif mode == "fail":
                note(
                    "turn/completed",
                    {
                        "turn": {
                            "id": "u1",
                            "status": "failed",
                            "error": {
                                "message": sc.get("message", "You've hit your usage limit."),
                                "codexErrorInfo": sc.get("info", "usageLimitExceeded"),
                            },
                        }
                    },
                )
            elif mode == "ws":
                note(
                    "error",
                    {
                        "error": {
                            "message": "websocket closed by server before response.completed"
                        },
                        "willRetry": True,
                    },
                )
                note("item/agentMessage/delta", {"itemId": "m1", "delta": "ok"})
                note("turn/completed", {"turn": {"id": "u1", "status": "completed"}})
            elif mode == "approval":
                pending_approval = True
                send(
                    {
                        "id": 99,
                        "method": "item/commandExecution/requestApproval",
                        "params": {"command": "rm -rf /"},
                    }
                )
            elif mode == "whole":
                note(
                    "item/completed",
                    {"item": {"type": "agentMessage", "id": "m9", "text": "whole message"}},
                )
                note("turn/completed", {"turn": {"id": "u1", "status": "completed"}})
            elif mode == "exit":
                sys.exit(1)
            # "steer" and "hang" wait for the client
        elif method == "turn/steer":
            log({"kind": "steer", "params": params})
            send({"id": rid, "result": {}})
            text = params["input"][0]["text"]
            note("item/agentMessage/delta", {"itemId": "m3", "delta": f"got {text}"})
            note("turn/completed", {"turn": {"id": "u1", "status": "completed"}})
        elif method == "turn/interrupt":
            log({"kind": "interrupt"})
            send({"id": rid, "result": {}})
            note("turn/completed", {"turn": {"id": "u1", "status": "interrupted"}})
        elif rid is not None:
            send({"id": rid, "result": {}})


def exec_mode(argv: list[str], sc: dict[str, Any]) -> None:
    prompt = sys.stdin.read()
    log({"kind": "exec", "argv": argv, "prompt": prompt})
    if sc.get("exec_fail"):
        sys.exit(2)
    if sc.get("stderr_flood"):
        sys.stderr.write("noise " * 50_000)  # far more than a pipe holds
        sys.stderr.flush()
    print(json.dumps({"type": "thread.started", "thread_id": "x"}))
    print(
        json.dumps(
            {"type": "item.completed", "item": {"type": "agent_message", "text": "from exec"}}
        )
    )
    print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}}))


def main() -> None:
    sc = scenario()
    argv = sys.argv[1:]
    if argv and argv[0] == "app-server":
        app_server(argv, sc)
    elif argv and argv[0] == "exec":
        exec_mode(argv, sc)
    else:
        sys.exit(64)


if __name__ == "__main__":
    main()
