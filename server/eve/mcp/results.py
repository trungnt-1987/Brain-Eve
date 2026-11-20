# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Large tool results (EVE-028, MCP-06).

A result longer than ``tool_result_max_chars`` is cut before it enters the model's context.
The full text is stored encrypted for ``tool_result_ttl_hours`` (24 h by default) and the
model can page through it with the built-in ``tool_result_get`` tool.
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import delete

from eve.core.db import Database, utcnow
from eve.mcp.models import ToolResultRecord
from eve.mcp.types import Level, Tool, ToolContext, ToolError
from eve.security.vault import Vault

NOTE_RESERVE = 400
MAX_PAGE = 20_000


class ResultStore:
    """Shrink, store and page large tool results."""

    def __init__(self, db: Database, vault: Vault, *, max_chars: int, ttl_hours: int) -> None:
        self._db = db
        self._vault = vault
        self.max_chars = max_chars
        self.ttl = timedelta(hours=ttl_hours)

    def purge_expired(self) -> int:
        """Delete stored results past their TTL."""
        with self._db.session() as session:
            result = session.execute(
                delete(ToolResultRecord).where(ToolResultRecord.expires_at < utcnow())
            )
            return int(getattr(result, "rowcount", 0) or 0)

    def save(self, text: str, *, tool: str, conversation_id: str | None) -> str:
        """Store ``text`` encrypted; return its reference."""
        self.purge_expired()
        ref = secrets.token_hex(8)
        now = utcnow()
        with self._db.session() as session:
            session.add(
                ToolResultRecord(
                    id=ref,
                    conversation_id=conversation_id,
                    tool=tool,
                    ciphertext=self._vault.encrypt(text),
                    chars=len(text),
                    created_at=now,
                    expires_at=now + self.ttl,
                )
            )
        return ref

    def shrink(
        self, text: str, *, tool: str, conversation_id: str | None
    ) -> tuple[str, str | None]:
        """Return (text for the model, reference or None when nothing was cut)."""
        if len(text) <= self.max_chars:
            return text, None
        ref = self.save(text, tool=tool, conversation_id=conversation_id)
        shown = max(self.max_chars - NOTE_RESERVE, 200)
        note = (
            f"\n\n[Result truncated: showing {shown} of {len(text)} characters. The full result "
            f"is stored encrypted for {int(self.ttl.total_seconds() // 3600)} h. Call "
            f'tool_result_get with ref="{ref}" and offset={shown} to read more.]'
        )
        return text[:shown] + note, ref

    def read(self, ref: str, *, conversation_id: str | None, offset: int, length: int) -> str:
        """Page through a stored result. Results of another chat are not visible."""
        with self._db.session() as session:
            record = session.get(ToolResultRecord, ref)
            if (
                record is None
                or record.expires_at < utcnow()
                or (record.conversation_id and record.conversation_id != conversation_id)
            ):
                raise ToolError("result not found or expired")
            text = self._vault.decrypt(record.ciphertext)
        offset = max(offset, 0)
        length = min(max(length, 1), MAX_PAGE)
        page = text[offset : offset + length]
        end = offset + len(page)
        tail = (
            f"\n\n[Characters {offset}-{end} of {len(text)}. Next offset: {end}.]"
            if end < len(text)
            else f"\n\n[End of result, {len(text)} characters.]"
        )
        return page + tail

    def tool(self) -> Tool:
        """The built-in ``tool_result_get`` tool (readonly)."""

        async def handler(args: dict[str, Any], ctx: ToolContext) -> str:
            ref = str(args.get("ref", ""))
            try:
                offset = int(args.get("offset", 0))
                length = int(args.get("length", 8000))
            except (TypeError, ValueError) as exc:
                raise ToolError("offset and length must be integers") from exc
            return self.read(ref, conversation_id=ctx.conversation_id, offset=offset, length=length)

        return Tool(
            name="tool_result_get",
            description=(
                "Read more of a large tool result that was truncated. Use the ref and offset "
                "given in the truncation note."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "ref": {"type": "string", "description": "Reference from the note"},
                    "offset": {"type": "integer", "minimum": 0},
                    "length": {"type": "integer", "minimum": 1, "maximum": MAX_PAGE},
                },
                "required": ["ref"],
            },
            level=Level.READONLY,
            source="builtin",
            handler=handler,
            untrusted_output=True,  # may re-read a stored web page (bypass 4)
        )
