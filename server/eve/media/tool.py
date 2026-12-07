# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``eve_generate_image``: "vẽ ..." in a chat (v0.0.3 Đợt 5, 5D; G5).

Level ``safe`` as in ma_nguon-mau (it is refused in read-only chats); the Brain's daily allowance
(K2) bounds what a prompt injection could make it draw. Reference pictures are only pictures of
the same chat (sent by the owner or drawn by Eve), never a path the model invents.
"""

from __future__ import annotations

import asyncio
import base64
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from eve.core.errors import EveError
from eve.mcp.types import Level, Receipt, Tool, ToolContext
from eve.media.image_gen import MAX_REFERENCES, QUALITIES, SIZES, ImageGenError, Painter
from eve.providers.base import ImagePart

TOOL_NAME = "eve_generate_image"
#: Chats of the chat screen (uuid4 hex); jobs and teams use other ids.
_CHAT_ID = re.compile(r"[0-9a-f]{32}")

#: Finds a picture of a chat: (user_id, conversation_id, image_id) -> (file, type).
Resolver = Callable[[int, str, str], tuple[Path, str]]


def image_tool(painter: Painter, resolve: Resolver) -> Tool:
    async def handler(args: dict[str, Any], ctx: ToolContext) -> str | Receipt:
        user_id, chat_id = ctx.user_id, ctx.conversation_id or ""
        if user_id is None or not _CHAT_ID.fullmatch(chat_id):
            # A picture is shown under a chat answer; elsewhere (scheduled work, teams) it
            # would be drawn, counted and never seen.
            return "Pictures can only be drawn in a chat with the user."
        prompt = str(args.get("prompt") or "")
        aspect = str(args.get("aspect") or "square")
        quality = str(args.get("quality") or "") or None
        refs: list[ImagePart] = []
        wanted = args.get("references") or []
        if not isinstance(wanted, list):
            return "references must be a list of picture ids from this chat."
        if len(wanted) > MAX_REFERENCES:
            return f"At most {MAX_REFERENCES} reference pictures."
        for image_id in wanted:
            try:
                path, mime = await asyncio.to_thread(resolve, user_id, chat_id, str(image_id))
                data = await asyncio.to_thread(path.read_bytes)
            except (EveError, OSError):
                return f"Picture {str(image_id)[:64]!r} is not in this chat."
            refs.append(ImagePart(mime, base64.b64encode(data).decode("ascii")))
        try:
            drawn = await painter.draw(
                prompt, aspect=aspect, quality=quality, references=refs, actor=ctx.actor or "eve"
            )
        except ImageGenError as exc:
            return f"Could not draw the picture: {exc.message}"
        return Receipt(
            text=(
                f"Picture drawn and shown to the user under your answer (id {drawn.id}, "
                f"{SIZES[drawn.aspect]}, quality {drawn.quality}). Do not describe it as if "
                "you could see it; say it is ready and offer changes."
            ),
            label="Đã tạo ảnh",
            images=(drawn.row(),),
        )

    return Tool(
        name=TOOL_NAME,
        description=(
            "Draw a picture with the user's ChatGPT plan when they ask to draw, paint, design or "
            "edit an image ('vẽ', 'tạo ảnh'). prompt: a detailed description in any language. "
            "aspect: square, landscape or portrait. quality: low, medium or high (leave it out "
            "for the setting). references: ids of pictures from this chat to follow or edit "
            "(the ids are in the chat's picture list). The picture appears under your answer."
        ),
        parameters={
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "aspect": {"type": "string", "enum": list(SIZES)},
                "quality": {"type": "string", "enum": list(QUALITIES)},
                "references": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["prompt"],
        },
        level=Level.SAFE,
        source="builtin",
        handler=handler,
    )
