# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""How :mod:`eve.meetings.post` reaches Zalo and Gmail (v0.1.30).

What matters here is telling "not sent" from "nobody knows": only an answer that says no counts as
not sent. A lost connection may have come after the message.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import TYPE_CHECKING

from eve.channels.base import ChannelSendError
from eve.channels.zalo_personal import ZaloAccountError
from eve.core.errors import EveError
from eve.mcp.types import ToolError
from eve.meetings.members import ZaloFriend
from eve.meetings.post import PostError, ZaloAccount

if TYPE_CHECKING:
    from eve.channels.service import ChannelService
    from eve.gworkspace.service import GoogleWorkspace

#: The link to Zalo refused before anything left.
_REFUSED = {
    "not_logged_in": "zalo_off",
    "not_found": "zalo_off",
    "not_allowed": "not_friend",
    "hourly_limit": "busy",
    "busy": "busy",
    "retry_later": "busy",
    "too_large": "error",
    "invalid_text": "error",
}


class ZaloCarrier:
    """The owner's personal Zalo accounts, through the sidecar."""

    def __init__(self, channels: Callable[[], ChannelService]) -> None:
        self._channels = channels

    async def accounts(self) -> list[ZaloAccount]:
        """Every account of this Brain, whether it is signed in or not. None where Zalo is not
        installed or belongs to another Brain."""
        channels = self._channels()
        if not channels.adapters["zalo_personal"].available:
            return []
        try:
            rows = await channels.zalo_accounts()
        except ZaloAccountError as exc:
            if exc.details.get("reason") == "other_brain":
                return []
            raise
        return [
            ZaloAccount(
                str(a["id"]), str(a["nickname"] or a["zalo_name"] or ""), a["state"] == "logged_in"
            )
            for a in rows
        ]

    async def friends(self, account_id: str, query: str) -> list[ZaloFriend]:
        """Friends and people the account talked with, by name; no groups."""
        rows = await self._channels().zalo().account_threads(account_id, query, "user")
        return [
            ZaloFriend(account=account_id, id=str(r["thread_id"]), name=str(r["name"]))
            for r in rows
            if r["type"] == "user" and r["name"]
        ]

    async def send(self, friend: ZaloFriend, name: str, data: bytes, text: str) -> None:
        """One message with the file. Raises :class:`PostError`."""
        try:  # first a question that sends nothing: a link that is down is found out here
            ready = {a.id for a in await self.accounts() if a.ready}
        except EveError as exc:
            raise PostError("zalo_off") from exc
        if friend.account not in ready:
            raise PostError("zalo_off")
        try:
            await (
                self._channels()
                .zalo()
                .account_send_file(friend.account, friend.id, "user", name, data, text, owner=True)
            )
        except ZaloAccountError as exc:
            reason = _REFUSED.get(str(exc.details.get("reason")))
            raise PostError(reason or "no_answer", unsure=reason is None) from exc
        except ChannelSendError as exc:
            raise PostError("no_answer", unsure=True) from exc


class GmailCarrier:
    """The owner's Google accounts (Kết nối MCP > Google Workspace) with Gmail on."""

    def __init__(self, google: Callable[[], GoogleWorkspace]) -> None:
        self._google = google

    def accounts(self) -> list[str]:
        """Addresses mail can be sent from."""
        return self._google().mail_accounts()

    async def send(self, account: str, message: bytes) -> None:
        """One mail. Raises :class:`PostError`."""
        raw = base64.urlsafe_b64encode(message).decode("ascii")
        try:
            answer = await self._google().send_mail(account, raw)
        except ToolError as exc:  # the sign-in is not valid any more
            raise PostError("mail_off") from exc
        if answer != "sent":
            raise PostError(answer, unsure=answer == "no_answer")
