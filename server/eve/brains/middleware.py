# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Take the Brain id out of the URL (ADR 0012).

``/api/b/<id>/chat/...``, ``/ws/b/<id>/chat`` and ``/webhooks/b/<id>/...`` reach the usual
routes as ``/api/chat/...``, ``/ws/chat`` and ``/webhooks/...``, with ``<id>`` stored in the
ASGI scope for :func:`eve.state.get_state`. The id must have the right shape and name an open
Brain; otherwise the answer is the same 404 whatever the reason, so the URL tells nothing
about which ids exist or are in the trash. Server-wide API groups are refused with an id, so
there is only one URL for them.

This sits inside the Host, header, rate-limit and Origin/CSRF middleware, which therefore see
the original path; their rules match ``/api/``, ``/ws`` and ``/webhooks/`` prefixes, which the
prefixed paths keep.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from starlette.types import ASGIApp, Receive, Scope, Send

from eve.brains.layout import valid_brain_id
from eve.brains.manager import SCOPE_BRAIN, SCOPE_LEGACY_WEBHOOK

ROOTS: tuple[str, ...] = ("/api", "/ws", "/webhooks")

#: API groups that are not about one Brain: they never take ``/b/<id>``.
CORE_API: tuple[str, ...] = (
    "/api/auth",
    "/api/brains",
    "/api/engines",
    "/api/push",
    "/api/health",
    "/api/system",
    "/api/backup",
)

_NOT_FOUND = json.dumps(
    {"error": {"code": "brain_not_found", "message": "Brain not found"}}
).encode()


def is_core_api(path: str) -> bool:
    """Whether ``path`` belongs to a server-wide API group."""
    return any(path == p or path.startswith(p + "/") for p in CORE_API)


class BrainPathMiddleware:
    """Rewrite Brain-prefixed paths and remember the Brain id for the request."""

    def __init__(self, app: ASGIApp, is_open: Callable[[str], bool]) -> None:
        self.app = app
        self.is_open = is_open

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        for root in ROOTS:
            prefix = f"{root}/b/"
            if not path.startswith(prefix):
                continue
            brain_id, _, tail = path[len(prefix) :].partition("/")
            new_path = f"{root}/{tail}"
            if (
                not valid_brain_id(brain_id)
                or not self.is_open(brain_id)
                or (root == "/api" and is_core_api(new_path))
            ):
                await _not_found(scope, send)
                return
            scope = dict(scope)
            scope["path"] = new_path
            raw = scope.get("raw_path")
            cut = len(prefix) + len(brain_id)
            if isinstance(raw, bytes) and raw[:cut] == f"{prefix}{brain_id}".encode():
                scope["raw_path"] = root.encode() + raw[cut:]
            else:
                scope["raw_path"] = new_path.encode()
            scope["state"] = {**(scope.get("state") or {}), SCOPE_BRAIN: brain_id}
            await self.app(scope, receive, send)
            return
        if path.startswith("/webhooks/"):
            # A URL made before the split: it belongs to "Brain chính", not to the default.
            scope = dict(scope)
            scope["state"] = {**(scope.get("state") or {}), SCOPE_LEGACY_WEBHOOK: True}
        await self.app(scope, receive, send)


async def _not_found(scope: Scope, send: Send) -> None:
    if scope["type"] == "websocket":
        # Closing before accept makes the server answer the handshake with HTTP 403.
        await send({"type": "websocket.close", "code": 1008})
        return
    await send(
        {
            "type": "http.response.start",
            "status": 404,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(_NOT_FOUND)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": _NOT_FOUND})
