# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Drawing API (5D): Cài đặt > Tạo ảnh and the "Tạo ảnh" box of the chat's "+" menu.

``POST /api/images/generate`` draws one picture with the signed-in ChatGPT plan and records it
in a chat: the description as the owner's message (with its reference pictures) and the picture
as Eve's answer."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import PermissionDeniedError
from eve.media.image_gen import MAX_PROMPT_CHARS, MAX_REFERENCES, ImageSettings
from eve.state import CoreState, get_core

router = APIRouter(tags=["images"])
CoreDep = Annotated[CoreState, Depends(get_core)]


class ImagesOut(BaseModel):
    settings: ImageSettings
    #: Pictures this Brain drew today (K2).
    used_today: int
    #: A ChatGPT account is signed in, so drawing can work.
    available: bool


class GenerateIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS)
    aspect: Literal["square", "landscape", "portrait"] = "square"
    quality: Literal["low", "medium", "high"] | None = None
    #: Staged pictures ("+" > Đính kèm) the drawing follows.
    references: list[Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]] = Field(
        default_factory=list, max_length=MAX_REFERENCES
    )
    conversation_id: str | None = Field(default=None, max_length=64)


class GenerateOut(BaseModel):
    conversation_id: str
    image: dict[str, object]


def _owner(info: SessionDep) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner changes drawing settings")


@router.get("/api/images/settings")
def get_settings(state: StateDep, core: CoreDep, _: SessionDep) -> ImagesOut:
    return ImagesOut(
        settings=core.image_settings.get(),
        used_today=state.painter.used_today(),
        available=state.painter.available(),
    )


@router.put("/api/images/settings")
def put_settings(
    body: ImageSettings, state: StateDep, core: CoreDep, info: SessionDep
) -> ImagesOut:
    _owner(info)
    saved = core.image_settings.save(body, info.username)
    state.audit.record(
        "images.settings",
        "success",
        actor=info.username,
        details={"daily_max": saved.daily_max, "quality": saved.quality},
    )
    return get_settings(state, core, info)


@router.post("/api/images/generate", status_code=201)
async def generate(body: GenerateIn, state: StateDep, info: SessionDep) -> GenerateOut:
    if body.conversation_id:
        # The chat must be the owner's before anything is drawn or counted.
        await asyncio.to_thread(state.chat.get, info.user_id, body.conversation_id)
    refs = await asyncio.to_thread(state.chat.staged_images, body.references)
    parts = [await asyncio.to_thread(state.chat.staged_image_part, r.id) for r in refs]
    drawn = await state.painter.draw(
        body.prompt,
        aspect=body.aspect,
        quality=body.quality,
        references=parts,
        actor=info.username,
    )
    details = {"aspect": drawn.aspect, "quality": drawn.quality}
    conversation_id = await asyncio.to_thread(
        state.chat.add_drawing,
        info.user_id,
        body.conversation_id,
        body.prompt,
        refs,
        drawn.row(),
        details,
    )
    return GenerateOut(conversation_id=conversation_id, image=drawn.row())
