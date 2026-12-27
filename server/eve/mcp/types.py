# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Shared types of the MCP Hub: permission levels, tools, call context and outcomes."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from eve.core.errors import EveError


class Level(StrEnum):
    """How much a tool can change. Checked in code by the Hub, never by the prompt (MCP-02)."""

    READONLY = "readonly"
    SAFE = "safe"
    FULL = "full"


class Mode(StrEnum):
    """Permission mode of one chat turn (MCP-03).

    * ``off``: no tools at all;
    * ``readonly``: only readonly tools are offered to the model;
    * ``safe``: readonly and safe tools, which run without asking;
    * ``full`` (default of the owner's web chats): every tool. The Hub asks for each ``full``
      call; in a web chat nobody is asked (``chat.service._confirmer``).
    """

    OFF = "off"
    READONLY = "readonly"
    SAFE = "safe"
    FULL = "full"


RANK: dict[str, int] = {"readonly": 1, "safe": 2, "full": 3, "off": 0}

#: Tool names every supported provider accepts (Anthropic, OpenAI, Gemini, Ollama).
TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def allowed(level: Level, mode: Mode) -> bool:
    """Whether a tool of ``level`` may be offered and run in ``mode``."""
    return mode is not Mode.OFF and RANK[level.value] <= RANK[mode.value]


def safe_name(*parts: str) -> str:
    """Join parts with ``__`` into a provider-safe tool name (max 64 chars)."""
    joined = "__".join(re.sub(r"[^a-zA-Z0-9_-]", "_", p) for p in parts if p)
    return joined[:64] or "tool"


class ToolError(EveError):
    """A tool failed in an expected way; the message is shown to the model."""

    code = "tool_error"


@dataclass(frozen=True)
class ToolContext:
    """Who is calling, for audit and per-conversation grants."""

    actor: str | None = None
    user_id: int | None = None
    conversation_id: str | None = None
    #: The caller already holds third-party content (a background job on a webhook card), or
    #: the Hub found the chat tainted; write tools mark what they save from such a chat.
    untrusted: bool = False
    #: Work done for a chat but not in it (a Team's job): the chat or job it was given from. Its
    #: project decides what the work may read (:mod:`eve.projects.scope`).
    scope_ref: str | None = None


@dataclass(frozen=True)
class Receipt:
    """What a tool that changed something hands back besides its text (v0.0.3 B3).

    ``label`` is the owner-facing line under the answer ("Đã tạo ghi chú …") and ``undo`` says
    how to take the change back: ``{"kind": "commit", "sha": ...}`` for a vault commit,
    ``{"kind": "card", "id": ...}`` for a task card, ``{"kind": "reminder", "id": ...}``.
    ``untrusted``: the text holds third-party content (a note under ``sources/``), so the chat
    is marked as having seen untrusted content (SR-01), as for web pages.
    """

    text: str
    label: str = ""
    undo: dict[str, Any] | None = None
    untrusted: bool = False
    #: Pictures the tool made (5D): rows as a chat message records them, shown under the
    #: answer and kept with it.
    images: tuple[dict[str, Any], ...] = ()
    #: A page the tool made (a Google Doc, v0.1.35): ``{"title", "url"}``. The chat shows
    #: "Mở" and "Sao chép link" under the answer; only an https address of Google is kept.
    link: dict[str, str] | None = None


@dataclass(frozen=True)
class OwnerQuestion:
    """A handler hands this back when the outside service itself wants the owner's yes before it
    acts (Google's approval form, v0.1.3). Nothing has been done yet. The Hub shows ``preview``
    to the owner; only a yes given there runs ``resume``. The model never sees the question as
    something it could answer, so text inside a mail or a file cannot answer it either."""

    #: The service that asks ("Gmail") and its own words.
    service: str
    preview: str
    resume: Callable[[], Coroutine[Any, Any, ToolResult]] = field(repr=False, compare=False)


ToolResult = str | Receipt | OwnerQuestion
ToolHandler = Callable[[dict[str, Any], ToolContext], Coroutine[Any, Any, ToolResult]]


@dataclass(frozen=True)
class Tool:
    """One tool registered in the Hub.

    ``source`` is ``builtin``, ``plugin:<id>`` or ``mcp:<server>``. ``path_args`` names
    arguments that are file paths; the secret guard always checks them (MCP-08).

    ``untrusted_output``: the result holds third-party content (web pages, search results,
    external MCP servers) that may carry instructions aimed at the model. ``egress``: the
    call sends data to an address the model chooses, so it can leak what the model has read.
    Once a chat has seen untrusted output, egress tools need the owner's confirmation (SR-01).
    ``confirm_each``: the owner is asked for every call, never "allow for N minutes" (a tool
    that messages people on the owner's behalf).
    ``guard_tainted``: the call leaves something that outlives the chat and acts later (a
    skill, a reminder, a task card), so once the chat holds untrusted content the owner is
    asked for each call, as for egress (security review 2A, H1).
    ``public``: the call reaches other people under the owner's name or cannot be taken back (a
    Page post, a public reply, a mail, a deletion at Google). Once the chat holds untrusted
    content only the owner can allow it, also at "Toàn quyền" and in unattended work (v0.1.3, C03).
    ``lazy``: one of many tools of a connected service; past a limit they are offered through
    search instead of being listed in every question (``eve.mcp.finder``, v0.1.3).
    ``timeout``: seconds this tool may take when the Hub's usual limit is too short (a video
    upload).
    """

    name: str
    description: str
    parameters: dict[str, Any]
    level: Level
    source: str
    handler: ToolHandler = field(repr=False, compare=False)
    path_args: tuple[str, ...] = ()
    untrusted_output: bool = False
    egress: bool = False
    confirm_each: bool = False
    guard_tainted: bool = False
    public: bool = False
    lazy: bool = False
    timeout: float | None = None


class ToolProvider(Protocol):
    """Something that contributes tools at call time (plugins, external MCP servers)."""

    def tools(self) -> list[Tool]:
        """Current tools. Must be cheap: called on every chat turn."""
        ...


@dataclass(frozen=True)
class ConfirmRequest:
    """What the owner sees before a ``full`` tool runs."""

    id: str
    tool: str
    description: str
    level: Level
    source: str
    arguments: str
    max_grant_minutes: int
    #: Asked because the chat holds third-party text (SR-01), not only for the tool's level. The
    #: page says so in the owner's language.
    untrusted: bool = False
    #: Only a person who saw this request may say yes (``ConfirmDecision.by_owner``): the Hub
    #: refuses any other yes, so a confirmer that answers by itself cannot let it through.
    owner_only: bool = False
    #: Set when the outside service asks (``OwnerQuestion``): its name. ``arguments`` then holds
    #: the service's own preview of the action.
    service: str = ""


@dataclass(frozen=True)
class ConfirmDecision:
    """The owner's answer. ``minutes`` > 0 allows the same tool in this chat for a while."""

    approved: bool
    minutes: int = 0
    #: True when nobody was asked: the chat runs at "Toàn quyền" (v0.1.2).
    unasked: bool = False
    #: True only when a person read this request (or a card with exactly this call) and agreed.
    by_owner: bool = False


Confirmer = Callable[[ConfirmRequest], Awaitable[ConfirmDecision]]


@dataclass(frozen=True)
class Outcome:
    """Result of one call as the model will see it. ``status`` is ok, error, denied, timeout,
    cancelled (stopped before it ran) or stopped (stopped while it ran: it may have acted)."""

    tool: str
    status: str
    text: str
    level: Level | None = None
    ref: str | None = None
    duration_ms: int = 0
    #: Set when the tool changed something the owner can take back (v0.0.3 B3).
    receipt: Receipt | None = None
