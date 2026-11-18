"""Zalo personal account: interface only (EVE-051, waiting on decision N5).

The plan uses a Node.js sidecar around an unofficial client library, which can get the Zalo
account locked (risk R02). Until the owner confirms the safeguards in question N5, this
adapter exists only so the channel list, CLI and API know the channel; it cannot be enabled
and sends nothing. The sidecar will plug in by implementing ``verify``/``parse``/``send``
(``send`` over the sidecar's local MCP stdio connection, not over the internet).
"""

from __future__ import annotations

from collections.abc import Mapping

from eve.channels.base import ChannelAdapter, ChannelError, Inbound

PENDING = "Zalo personal is not available yet: it waits for the owner's decision N5 (EVE-051)"


class ZaloPersonalAdapter(ChannelAdapter):
    """Placeholder until the sidecar exists."""

    id = "zalo_personal"
    label = "Zalo cá nhân"
    max_text = 2000
    available = False

    def verify(self, body: bytes, headers: Mapping[str, str], now: float) -> bool:
        return False

    def parse(self, body: bytes) -> list[Inbound]:
        return []

    async def send(self, chat_id: str, text: str) -> None:
        raise ChannelError(PENDING)
