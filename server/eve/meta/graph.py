# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Calls to Meta's Graph API (v0.1.3).

Tokens travel in the Authorization header, never in an address; calls made with a user or Page
token carry ``appsecret_proof``. Redirects are not followed. An error keeps Meta's code and its
words, shortened; nothing that was sent is repeated in it.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import httpx

from eve.channels.base import USER_AGENT
from eve.core.errors import EveError
from eve.core.tls import shared_tls

logger = logging.getLogger("eve.meta")

GRAPH = "https://graph.facebook.com"
GRAPH_VIDEO = "https://graph-video.facebook.com"
TIMEOUT = 30.0
#: Meta did not act on these (rate limit, temporary failure): asking again cannot post twice.
RETRY_CODES = frozenset({613, 1200})
RETRY_WAIT = (2.0, 4.0)
#: The app or the token lacks a permission.
PERMISSION_CODES = frozenset({3, 10, 200, 210, 294, 299})
TOKEN_CODES = frozenset({102, 190, 463, 467})

#: ``<digits>`` or ``<page>_<post>``: the only ids that may become part of an address.
OBJECT_ID = re.compile(r"[0-9]{1,32}(?:_[0-9]{1,32})?")
#: What looks like a token in text Meta sends back (it never should).
_TOKENISH = re.compile(r"\b(?:EAA|IG|TH)[A-Za-z0-9_-]{30,}")


class MetaError(EveError):
    """Meta refused a call or could not be reached."""

    status_code = 502
    code = "meta_error"

    def __init__(self, message: str, *, meta_code: int = 0) -> None:
        super().__init__(message)
        self.meta_code = meta_code

    @property
    def permission(self) -> bool:
        return self.meta_code in PERMISSION_CODES

    @property
    def token_gone(self) -> bool:
        return self.meta_code in TOKEN_CODES


def appsecret_proof(token: str, app_secret: str) -> str:
    return hmac.new(app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def object_id(value: Any, what: str = "id") -> str:
    """``value`` as an id that is safe inside a Graph address."""
    text = str(value or "")
    if not OBJECT_ID.fullmatch(text):
        raise MetaError(f"{what} is not a Meta id")
    return text


def _code(payload: Any) -> tuple[int, str]:
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict):
        return 0, ""
    code = error.get("code")
    number = code if isinstance(code, int) and not isinstance(code, bool) else 0
    words = str(error.get("error_user_msg") or error.get("message") or "")
    return number, _TOKENISH.sub("[...]", re.sub(r"\s+", " ", words))[:240]


class Graph:
    """One way to call Meta for everything in :mod:`eve.meta`."""

    def __init__(
        self,
        version: str,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.version = version
        self._transport = transport
        self._sleep = sleep

    async def call(
        self,
        method: str,
        path: str,
        *,
        token: str = "",
        app_secret: str = "",
        params: Mapping[str, str] | None = None,
        data: Mapping[str, str] | None = None,
        json: Mapping[str, Any] | None = None,
        files: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        content: Any = None,
        host: str = GRAPH,
        versioned: bool = True,
        timeout: float = TIMEOUT,
    ) -> dict[str, Any]:
        """One call; the decoded answer or :class:`MetaError`.

        ``app_secret`` adds the proof that belongs to ``token``. A body that can be read only
        once (``files``, ``content``) is never sent a second time."""
        prefix = f"{host}/{self.version}" if versioned else host
        url = f"{prefix}/{path.lstrip('/')}"
        query = dict(params or {})
        if token and app_secret:
            query["appsecret_proof"] = appsecret_proof(token, app_secret)
        sent = {"User-Agent": USER_AGENT, **(headers or {})}
        if token and "Authorization" not in sent:
            sent["Authorization"] = f"Bearer {token}"
        once = files is not None or content is not None
        attempts = 1 if once else len(RETRY_WAIT) + 1
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(
                    timeout=timeout,
                    transport=self._transport,
                    follow_redirects=False,
                    verify=shared_tls(),
                ) as client:
                    response = await client.request(
                        method,
                        url,
                        params=query or None,
                        data=dict(data) if data is not None else None,
                        json=dict(json) if json is not None else None,
                        files=files,
                        content=content,
                        headers=sent,
                    )
            except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
                logger.warning("meta: no answer (%s)", type(exc).__name__)
                raise MetaError(f"cannot reach Meta ({type(exc).__name__})") from None
            try:
                payload = response.json()
            except ValueError:
                payload = None
            code, words = _code(payload)
            if response.status_code < 400 and isinstance(payload, dict) and not words and not code:
                return payload
            if (response.status_code == 429 or code in RETRY_CODES) and attempt + 1 < attempts:
                await self._sleep(RETRY_WAIT[attempt])
                continue
            logger.info("meta refused a call: HTTP %s, code %s", response.status_code, code)
            refused = f"Meta refused the call (HTTP {response.status_code})"
            raise MetaError(f"Meta: {words}" if words else refused, meta_code=code)
        raise MetaError("Meta did not answer")  # pragma: no cover
