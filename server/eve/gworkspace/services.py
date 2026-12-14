# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The nine Google Workspace MCP servers: addresses, scopes and the level of every tool.

Google runs one server per product (generally available since 2026-11-24). Addresses and scopes
come from Google's "Configure the Google Workspace MCP servers" page; tool names were read from
the live servers. They are constants here and never come from a request, so nothing can point a
Google token at another host.

Levels (the owner's choice C06): reading is ``readonly``; drafting, creating and editing is
``safe``; whatever leaves the account, disappears or keeps acting by itself is ``full``. A tool
Google adds later is ``readonly`` only if Google marks it read-only, otherwise ``full`` (fail
closed) until it is sorted here.
"""

from __future__ import annotations

from dataclasses import dataclass

from eve.mcp.types import Level

_SCOPE = "https://www.googleapis.com/auth/"


@dataclass(frozen=True)
class GoogleService:
    """One product. ``id`` is also the prefix of its tools ("gmail_search_threads")."""

    id: str
    product: str
    url: str
    scopes: tuple[str, ...]

    @property
    def scope_urls(self) -> tuple[str, ...]:
        return tuple(_SCOPE + s for s in self.scopes)


def _mcp(host: str) -> str:
    return f"https://{host}.googleapis.com/mcp/v1"


SERVICES: tuple[GoogleService, ...] = (
    GoogleService(
        "gmail",
        "Gmail",
        _mcp("gmailmcp"),
        ("gmail.readonly", "gmail.compose", "gmail.modify", "gmail.settings.basic"),
    ),
    GoogleService(
        "calendar",
        "Google Calendar",
        _mcp("calendarmcp"),
        (
            "calendar.calendarlist.readonly",
            "calendar.events.freebusy",
            "calendar.events.readonly",
            "calendar.events",
        ),
    ),
    GoogleService(
        "drive", "Google Drive", _mcp("drivemcp"), ("drive.readonly", "drive.file")
    ),
    GoogleService(
        "docs",
        "Google Docs",
        _mcp("docsmcp"),
        ("drive.readonly", "drive.file", "documents.readonly", "documents"),
    ),
    GoogleService(
        "sheets",
        "Google Sheets",
        _mcp("sheetsmcp"),
        ("drive.readonly", "drive.file", "spreadsheets.readonly", "spreadsheets"),
    ),
    GoogleService(
        "slides",
        "Google Slides",
        _mcp("slidesmcp"),
        ("drive.readonly", "drive.file", "presentations.readonly", "presentations"),
    ),
    GoogleService("tasks", "Google Tasks", _mcp("tasksmcp"), ("tasks.readonly", "tasks")),
    GoogleService(
        "chat",
        "Google Chat",
        _mcp("chatmcp"),
        (
            "chat.spaces.readonly",
            "chat.memberships.readonly",
            "chat.messages.readonly",
            "chat.messages.create",
            "chat.users.readstate",
            "chat.users.spacesettings",
        ),
    ),
    GoogleService(
        "people",
        "Google Contacts",
        _mcp("people"),
        ("directory.readonly", "userinfo.profile", "contacts.readonly"),
    ),
)

#: Drafting, creating and editing: runs without asking at "An toàn".
SAFE_TOOLS = frozenset(
    {
        "gmail_create_draft",
        "gmail_update_draft",
        "gmail_create_label",
        "gmail_update_label",
        "gmail_label_message",
        "gmail_label_thread",
        "gmail_unlabel_message",
        "gmail_unlabel_thread",
        "gmail_update_message_labels",
        "gmail_unmark_message_spam",
        "gmail_unmark_thread_spam",
        "gmail_untrash_message",
        "gmail_untrash_thread",
        "calendar_create_event",
        "calendar_update_event",
        "calendar_respond_to_event",
        "drive_copy_file",
        "drive_create_file",
        "drive_update_file",
        "drive_upload_file_revision",
        "docs_update_doc",
        "sheets_append_values",
        "sheets_batch_clear_values",
        "sheets_copy_sheet_to_another_spreadsheet",
        "sheets_insert_dimension",
        "sheets_update_formulas",
        "sheets_update_spreadsheet",
        "sheets_update_values",
        "slides_update_presentation",
        "tasks_complete_task",
        "tasks_create_task",
        "tasks_uncomplete_task",
        "tasks_undelete_task",
        "tasks_update_task",
    }
)

#: The ``SAFE_TOOLS`` that can still carry what Eve has read to somebody else: an invitation, a
#: formula or a picture that loads an address, a file another person shared with the owner. Once
#: the chat holds outside content the owner is asked for each call (SR-01).
REACHES_OTHERS = frozenset(
    name
    for name in SAFE_TOOLS
    if name.startswith(("calendar_", "drive_", "docs_", "sheets_", "slides_"))
)

#: Known ``full`` tools: mail or chat that leaves, trash and spam, deletions, a mail filter (it
#: acts on every later mail and can forward it) and asking a stranger for access to a file.
FULL_TOOLS = frozenset(
    {
        "gmail_send_message",
        "gmail_reply",
        "gmail_forward",
        "gmail_create_filter",
        "gmail_trash_message",
        "gmail_trash_thread",
        "gmail_mark_message_spam",
        "gmail_mark_thread_spam",
        "gmail_apply_sensitive_message_label",
        "gmail_apply_sensitive_thread_label",
        "calendar_delete_event",
        "drive_trash_file",
        "drive_request_access",
        "tasks_delete_task",
        "chat_send_message",
    }
)


def level_of(name: str, read_only: bool) -> Level:
    """The level of ``name`` ("gmail_reply"). The lists here win over Google's hint."""
    if name in FULL_TOOLS:
        return Level.FULL
    if name in SAFE_TOOLS:
        return Level.SAFE
    return Level.READONLY if read_only else Level.FULL


def scopes_for(services: list[str]) -> list[str]:
    """The scopes to ask Google for, without repeats. ``openid email`` names the account."""
    out = ["openid", "email"]
    for service in SERVICES:
        if service.id in services:
            out.extend(s for s in service.scope_urls if s not in out)
    return out


def _own(service: GoogleService) -> tuple[str, ...]:
    """The scopes that make the service work, without the Drive ones Docs, Sheets and Slides
    share (those alone do not open a document)."""
    if service.id == "drive":
        return service.scope_urls
    return tuple(_SCOPE + s for s in service.scopes if not s.startswith("drive."))


def granted_services(services: list[str], granted: list[str]) -> tuple[list[str], list[str]]:
    """(usable, incomplete): a service is usable when Google gave at least one scope of its own
    and incomplete when some box was left unticked."""
    have = set(granted)
    usable = [s for s in SERVICES if s.id in services and have.intersection(_own(s))]
    partial = [s for s in SERVICES if s.id in services and not have.issuperset(s.scope_urls)]
    return [s.id for s in usable], [s.id for s in partial]
