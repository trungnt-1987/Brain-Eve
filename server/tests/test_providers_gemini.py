# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Gemini takes any JSON Schema tool and gets the signature of its tool calls back
(v0.1.28, QA2-001/QA2-002: four built-in schemas made Gemini refuse every chat turn with
tools, and every turn after a tool call failed with "missing a thought_signature").

The request and response shapes below were recorded from the live API on 2026-12-22
(``gemini-3.5-flash-lite``, ``streamGenerateContent``)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from typing import Any

import httpx

from eve.mcp.finder import FIND_PARAMETERS, FIND_TOOL, RUN_PARAMETERS, RUN_TOOL
from eve.projects.service import MEMORY_TOOL, MEMORY_TOOL_PARAMETERS
from eve.providers.base import (
    Done,
    Message,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    ToolSpec,
)
from eve.providers.gemini import (
    NO_SIGNATURE,
    GeminiProvider,
    to_gemini_contents,
    to_gemini_tools,
)
from eve.state import AppState

SIGNATURE = "EqMBCqABAVjVB3s/MaYArifO5GjnxB8PZBCvtZgaK4/pzeJrj1TeUSz27JP/+svstCBSne8jcFtNd2H2"
#: A model turn with two calls, as the live API streamed it: Gemini gives each call its own
#: id, signs the FIRST call only and ends with an empty text part.
RECORDED_TWO_CALLS: list[dict[str, Any]] = [
    {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "functionCall": {
                                "name": "task_create",
                                "args": {"title": "Gọi nhà cung cấp"},
                                "id": "call_7519876926771296695",
                            },
                            "thoughtSignature": SIGNATURE,
                        }
                    ],
                    "role": "model",
                },
                "index": 0,
            }
        ]
    },
    {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "functionCall": {
                                "name": "reminder_create",
                                "args": {"at": "2026-12-23T09:15:00", "text": "Nhắc họp"},
                                "id": "call_7519876926771295290",
                            }
                        }
                    ],
                    "role": "model",
                },
                "index": 0,
            }
        ]
    },
    {
        "candidates": [
            {"content": {"parts": [{"text": ""}], "role": "model"}, "finishReason": "STOP"}
        ],
        "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 40},
    },
]
RECORDED_ANSWER: list[dict[str, Any]] = [
    {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "Đã tạo việc và đặt nhắc hẹn.", "thoughtSignature": "EqQB"}],
                    "role": "model",
                },
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 12},
    }
]
#: What the old ``parameters`` field made Gemini refuse (HTTP 400), one schema each.
ODD_SCHEMAS: dict[str, dict[str, Any]] = {
    "eve_chatbot_judge_tune": {
        "type": "object",
        "properties": {"value": {"type": ["string", "number"]}},
        "required": ["value"],
    },
    "eve_memory": {
        "type": "object",
        "properties": {"op": {"type": "string", "enum": ["list", "read"]}},
        "required": ["op"],
        "additionalProperties": False,
    },
    "eve_sandbox_run": {
        "type": "object",
        "properties": {"files": {"type": "object", "additionalProperties": {"type": "string"}}},
    },
    "note_create": {"type": "object", "properties": {"tags": {"type": "array"}}},
    "m__server__third_party": {
        "type": "object",
        "$defs": {"P": {"type": "object", "properties": {"x": {"type": "integer", "minimum": 0}}}},
        "properties": {
            "p": {"$ref": "#/$defs/P"},
            "q": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "c": {"const": "a"},
            "n": {"type": ["string", "null"], "format": "date-time", "default": "a"},
        },
    },
}


def every_spec(state: AppState) -> list[ToolSpec]:
    """Every tool of the catalog, whatever its level or switch, plus the ones a chat adds."""
    specs = [
        ToolSpec(t.name, t.description, t.parameters) for t, _, _ in state.tooling.hub.catalog()
    ]
    specs.append(ToolSpec(MEMORY_TOOL, "project memory", MEMORY_TOOL_PARAMETERS))
    specs.append(ToolSpec(FIND_TOOL, "find", FIND_PARAMETERS))
    specs.append(ToolSpec(RUN_TOOL, "run", RUN_PARAMETERS))
    return specs


def test_every_registered_tool_goes_through_the_gemini_conversion(state: AppState) -> None:
    specs = tuple(every_spec(state))
    tools = to_gemini_tools(specs)
    assert len(tools) == 1
    declared = tools[0]["functionDeclarations"]
    assert [d["name"] for d in declared] == [s.name for s in specs]
    for row, spec in zip(declared, specs, strict=True):
        # The OpenAPI-subset field refuses union types and additionalProperties: never sent.
        assert "parameters" not in row
        assert row["parametersJsonSchema"] == spec.parameters
        assert row["parametersJsonSchema"]["type"] == "object"
    json.dumps(tools)  # plain JSON all the way down


def test_gemini_takes_any_json_schema_as_it_is() -> None:
    odd = {
        "type": "object",
        "properties": {
            "value": {"type": ["string", "number"]},
            "files": {"type": "object", "additionalProperties": {"type": "string"}},
            "tags": {"type": "array"},
            "when": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        },
        "additionalProperties": False,
    }
    (tool,) = to_gemini_tools((ToolSpec("m__server__odd", "from an MCP server", odd),))
    assert tool["functionDeclarations"][0]["parametersJsonSchema"] == odd
    # A tool without a schema still declares an object.
    (bare,) = to_gemini_tools((ToolSpec("bare", "no arguments", {}),))
    assert bare["functionDeclarations"][0]["parametersJsonSchema"]["type"] == "object"


def _request(*messages: Message) -> ProviderRequest:
    return ProviderRequest(messages=messages, system="", model="gemini-x", max_tokens=100)


def test_gemini_sends_back_the_signature_of_a_tool_call() -> None:
    first = ToolCall("gemini_a", "task_create", {"title": "x"}, signature="SIG-1")
    second = ToolCall("gemini_b", "reminder_create", {"text": "y"})
    contents = to_gemini_contents(
        _request(
            Message(Role.USER, "làm hai việc"),
            Message(Role.ASSISTANT, "", tool_calls=(first, second)),
            Message(Role.TOOL, "ok 1", tool_call_id="gemini_a", name="task_create"),
            Message(Role.TOOL, "ok 2", tool_call_id="gemini_b", name="reminder_create"),
        )
    )
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    calls = contents[1]["parts"]
    # Signed parts go back signed, the others as they came (Gemini signs the first only).
    assert calls[0] == {
        "functionCall": {"name": "task_create", "args": {"title": "x"}},
        "thoughtSignature": "SIG-1",
    }
    assert calls[1] == {"functionCall": {"name": "reminder_create", "args": {"text": "y"}}}
    # The results of one model turn answer together, in the order of the calls.
    assert [p["functionResponse"]["name"] for p in contents[2]["parts"]] == [
        "task_create",
        "reminder_create",
    ]


def test_gemini_accepts_a_call_that_has_no_signature() -> None:
    call = ToolCall("call_1", "brain_search", {"query": "x"})  # made by another card
    contents = to_gemini_contents(
        _request(
            Message(Role.USER, "tìm"),
            Message(Role.ASSISTANT, "", tool_calls=(call, call)),
            Message(Role.TOOL, "kết quả", tool_call_id="call_1", name="brain_search"),
            Message(Role.TOOL, "kết quả", tool_call_id="call_1", name="brain_search"),
            Message(Role.ASSISTANT, "xong"),
            Message(Role.USER, "tiếp"),
        )
    )
    parts = contents[1]["parts"]
    assert parts[0]["thoughtSignature"] == NO_SIGNATURE
    assert "thoughtSignature" not in parts[1]
    assert [c["role"] for c in contents] == ["user", "model", "user", "model", "user"]


def _sse(chunks: list[dict[str, Any]]) -> str:
    return "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)


def _provider(replies: list[list[dict[str, Any]]], sent: list[dict[str, Any]]) -> GeminiProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text=_sse(replies[len(sent) - 1]))

    return GeminiProvider(
        api_key="g-key",
        default_model="gemini-3.5-flash-lite",
        context_window=100_000,
        timeout=5,
        transport=httpx.MockTransport(handler),
    )


def _run(provider: GeminiProvider, request: ProviderRequest) -> list[ProviderEvent]:
    async def collect() -> list[ProviderEvent]:
        return [event async for event in provider.run(request)]

    return asyncio.run(collect())


def test_gemini_round_trip_with_two_calls_as_recorded() -> None:
    """User message -> two tool calls -> their results -> the answer (QA2-002)."""
    sent: list[dict[str, Any]] = []
    provider = _provider([RECORDED_TWO_CALLS, RECORDED_TWO_CALLS, RECORDED_ANSWER], sent)
    tools = tuple(ToolSpec(name, f"tool {name}", schema) for name, schema in ODD_SCHEMAS.items())
    ask = Message(Role.USER, "tạo một việc rồi đặt nhắc hẹn")
    first = ProviderRequest(messages=(ask,), system="sys", tools=tools, max_tokens=100)
    events = _run(provider, first)
    calls = [event.call for event in events if isinstance(event, ToolCallEvent)]
    assert [call.name for call in calls] == ["task_create", "reminder_create"]
    assert calls[0].arguments == {"title": "Gọi nhà cung cấp"}
    assert calls[0].signature == SIGNATURE
    assert calls[1].signature is None
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "tool_use"
    # Ids are unique across rounds of one turn: the chat tells calls apart by id.
    again = [e.call for e in _run(provider, first) if isinstance(e, ToolCallEvent)]
    assert len({call.id for call in calls + again}) == 4

    declared = sent[0]["tools"][0]["functionDeclarations"]
    assert {row["name"]: row["parametersJsonSchema"] for row in declared} == ODD_SCHEMAS
    assert all("parameters" not in row for row in declared)

    history = (
        ask,
        Message(Role.ASSISTANT, "", tool_calls=tuple(calls)),
        Message(Role.TOOL, "Đã tạo việc 12", tool_call_id=calls[0].id, name=calls[0].name),
        Message(Role.TOOL, "Đã đặt nhắc hẹn 7", tool_call_id=calls[1].id, name=calls[1].name),
    )
    events = _run(provider, ProviderRequest(messages=history, tools=tools, max_tokens=100))
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == (
        "Đã tạo việc và đặt nhắc hẹn."
    )
    done = events[-1]
    assert isinstance(done, Done)
    assert done.stop_reason == "end_turn"
    # The shape the live API accepted (HTTP 200) for the second request.
    assert sent[2]["contents"] == [
        {"role": "user", "parts": [{"text": "tạo một việc rồi đặt nhắc hẹn"}]},
        {
            "role": "model",
            "parts": [
                {
                    "functionCall": {"name": "task_create", "args": {"title": "Gọi nhà cung cấp"}},
                    "thoughtSignature": SIGNATURE,
                },
                {
                    "functionCall": {
                        "name": "reminder_create",
                        "args": {"at": "2026-12-23T09:15:00", "text": "Nhắc họp"},
                    }
                },
            ],
        },
        {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "name": "task_create",
                        "response": {"content": "Đã tạo việc 12"},
                    }
                },
                {
                    "functionResponse": {
                        "name": "reminder_create",
                        "response": {"content": "Đã đặt nhắc hẹn 7"},
                    }
                },
            ],
        },
    ]


def test_gemini_plain_chat_sends_no_tools() -> None:
    sent: list[dict[str, Any]] = []
    provider = _provider([RECORDED_ANSWER], sent)
    events = _run(provider, _request(Message(Role.USER, "chào")))
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Đã tạo việc và đặt nhắc hẹn."]
    assert "tools" not in sent[0]
    assert sent[0]["contents"] == [{"role": "user", "parts": [{"text": "chào"}]}]


def test_gemini_is_held_to_the_form_of_the_answer() -> None:
    """``answer_schema`` (v0.1.30, meetings) goes along; without it nothing changes."""
    sent: list[dict[str, Any]] = []
    provider = _provider([RECORDED_ANSWER, RECORDED_ANSWER], sent)
    form = {"type": "OBJECT", "properties": {"tasks": {"type": "ARRAY"}}}
    asked = _request(Message(Role.USER, "đọc"))
    _run(provider, replace(asked, answer_schema=form))
    _run(provider, asked)
    config = sent[0]["generationConfig"]
    assert (config["responseMimeType"], config["responseSchema"]) == ("application/json", form)
    assert "responseSchema" not in sent[1].get("generationConfig", {})
