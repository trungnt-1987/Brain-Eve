# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Borrowed eyes (v0.0.3 Đợt 5, 5D; bảng giữ/bỏ 5D, D2 = like ma_nguon-mau).

A card that cannot see pictures (a text-only local Model, DeepSeek, Groq...) still learns what a
picture shows: another card the owner ALREADY connected looks at it once and describes it as text
(every number, code and phone number copied verbatim), and that description goes into the
question for the card that answers. The card that answers is never changed.

Which card looks, in this order, never the card that is answering and never one without eyes:
the MAIN card of the Models page, then ChatGPT, then Claude Code. Each look has 75 seconds; a
description is kept for later turns of the same pictures (in memory, at most 300 of them). When
no card can look, the answering card is told plainly that it cannot see the pictures.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import OrderedDict
from typing import Any

from eve.core.errors import EveError
from eve.providers.base import ImagePart, Message, ProviderRequest, Role

logger = logging.getLogger(__name__)

#: Kept in Vietnamese like the other prompts sent to a Model (as in ma_nguon-mau).
INSTRUCTIONS = (
    "Bạn là đôi mắt của một trợ lý AI không tự xem được ảnh. Mô tả ĐÚNG những gì thấy trong ảnh "
    "để trợ lý đó dùng: chép lại NGUYÊN VĂN mọi chữ, số, giá, mã, số điện thoại, ngày giờ đọc "
    "được; nêu đồ vật, người, bối cảnh, biểu đồ, bảng. Không đoán điều không thấy, chỗ mờ thì "
    "nói là mờ. Không trả lời câu hỏi, chỉ mô tả ảnh. Trả lời bằng ngôn ngữ của câu hỏi kèm ảnh."
)
LOOK_TIMEOUT = 75.0
MAX_DESCRIPTION_CHARS = 6000
CACHE_MAX = 300
#: After MAIN, the plans that can look at pictures, as in the sample.
FALLBACK_CARDS = ("chatgpt", "claude_code")


def prompt_for(question: str, count: int) -> str:
    lines = [f"Mô tả chi tiết {'từng ảnh' if count > 1 else 'ảnh'} người dùng vừa gửi."]
    asked = " ".join(question.split())[:800]
    if asked:
        lines.append(f"Câu hỏi kèm ảnh (chỉ để biết cần chú ý gì, đừng trả lời): «{asked}»")
    if count > 1:
        lines.append('Mở đầu phần của mỗi ảnh bằng "Ảnh N:" theo đúng thứ tự gửi.')
    return "\n".join(lines)


class BorrowedEyes:
    """Describe pictures with another connected card (see the module text)."""

    def __init__(self, registry: Any, *, max_tokens: int = 2000) -> None:
        self.registry = registry
        self.max_tokens = max_tokens
        self._cache: OrderedDict[str, tuple[str, str]] = OrderedDict()

    def candidates(self, answering: str) -> list[str]:
        """Cards that may look, in order: MAIN, ChatGPT, Claude Code (connected, with eyes)."""
        out: list[str] = []
        for card in (self.registry.main(), *FALLBACK_CARDS):
            if not card or card == answering or card in out:
                continue
            out.append(card)
        return out

    async def describe(
        self, images: tuple[ImagePart, ...], question: str, answering: str
    ) -> tuple[str, str] | None:
        """``(description, card that looked)`` or None when no card could look."""
        if not images:
            return None
        key = hashlib.sha256(b"".join(i.data.encode("ascii") for i in images)).hexdigest()
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        request = ProviderRequest(
            messages=[Message(Role.USER, prompt_for(question, len(images)), images=images)],
            system=INSTRUCTIONS,
            max_tokens=self.max_tokens,
        )
        for card in self.candidates(answering):
            for step in self.registry.single(card):
                try:
                    provider = self.registry.build(step)
                    if not provider.supports_images:
                        break
                    attempt = ProviderRequest(
                        messages=request.messages,
                        system=request.system,
                        max_tokens=request.max_tokens,
                        model=step.model,
                    )
                    done = await asyncio.wait_for(provider.complete(attempt), LOOK_TIMEOUT)
                except (EveError, TimeoutError) as exc:
                    logger.info(
                        "borrowed eyes: a card could not look",
                        extra={"card": card, "error": type(exc).__name__},
                    )
                    if isinstance(exc, EveError) and not self.registry.failed(step, exc):
                        break
                    continue
                text = (done.text or "").strip()[:MAX_DESCRIPTION_CHARS]
                if not text:
                    continue
                found = (text, card)
                self._cache[key] = found
                while len(self._cache) > CACHE_MAX:
                    self._cache.popitem(last=False)
                return found
        return None
