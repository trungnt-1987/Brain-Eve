# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Asks the Model for background work about a meeting (v0.1.30).

The request carries no tools and nothing else of the Brain: what was said in a meeting can
change the draft at most, and the draft waits for the owner.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from eve.core.errors import EveError
from eve.meetings.review import ThinkError
from eve.providers.base import (
    Message,
    ProviderError,
    ProviderRequest,
    ProviderUnavailableError,
    Role,
)

if TYPE_CHECKING:
    from eve.providers.registry import ProviderRegistry


class ModelMind:
    """:class:`eve.meetings.review.Mind` on the Models page's background Model."""

    def __init__(self, registry: ProviderRegistry) -> None:
        self._registry = registry

    def ready(self) -> bool:
        """Whether any Model is connected."""
        return bool(self._registry.background("mid"))

    async def __call__(self, system: str, prompt: str, schema: dict[str, Any]) -> str:
        """The whole answer."""
        steps = await asyncio.to_thread(self._registry.background, "mid")
        request = ProviderRequest(
            messages=[Message(Role.USER, prompt)], system=system, answer_schema=schema
        )
        try:
            done, _ = await self._registry.complete(request, steps)
        except ProviderUnavailableError as exc:
            raise ThinkError("no_model") from exc
        except ProviderError as exc:
            if exc.kind in ("auth", "model"):
                raise ThinkError("no_model") from exc
            raise ThinkError("refused" if exc.kind == "request" else "wait") from exc
        except EveError as exc:
            raise ThinkError("wait") from exc
        return done.text
