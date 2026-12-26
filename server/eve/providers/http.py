# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Shared HTTP helpers for providers that talk JSON over HTTP (OpenAI, OpenRouter, Gemini, Ollama).

Only ``httpx`` is used. Error bodies from providers are logged (redacted) but never sent to the
browser, because they can echo request data.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit

import httpx

from eve.core.errors import ConfigurationError
from eve.core.log import redact_text
from eve.core.tls import shared_tls
from eve.providers.base import ProviderError
from eve.providers.failover import (
    kind_from_status,
    kind_from_text,
    reason_from_body,
    retry_after_from,
)

logger = logging.getLogger("eve.providers")

USER_AGENT = "Eve-One (self-hosted assistant)"


def check_base_url(url: str, *, allow_http: bool) -> str:
    """Validate a provider base URL from settings: http(s), a host, no embedded credentials."""
    parts = urlsplit(url)
    allowed = {"https", "http"} if allow_http else {"https"}
    if parts.scheme not in allowed or not parts.hostname:
        raise ConfigurationError(f"provider URL must use {' or '.join(sorted(allowed))}: {url!r}")
    if parts.username or parts.password:
        raise ConfigurationError("provider URL must not contain credentials")
    return url.rstrip("/")


def make_client(timeout: float, transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    """A client with sane timeouts. ``transport`` is injected by tests."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=10.0),
        headers={"User-Agent": USER_AGENT},
        transport=transport,
        follow_redirects=False,
        verify=shared_tls(),
    )


async def raise_for_status(response: httpx.Response, provider: str) -> None:
    """Turn an HTTP error into a safe :class:`ProviderError` with its kind (EVE-100).

    The body is logged redacted and kept on the error as ``body`` for code that must look at
    it (DeepSeek's thinking switch); it is never part of the message or the details.
    """
    if response.status_code < 400:
        return
    body = (await response.aread())[:2000].decode("utf-8", "replace")
    logger.warning(
        "provider http error",
        extra={"provider": provider, "status": response.status_code, "body": redact_text(body)},
    )
    status = response.status_code
    kind = kind_from_status(status)
    if kind in {"request", "other"} and kind_from_text(body) == "limit":
        kind = "limit"  # some gateways answer 400/402 for an empty balance
    reason = {
        401: "the API key was rejected",
        402: "the account has no credit left",
        403: "the API key is not allowed to use this model",
        404: "the model or endpoint was not found",
        429: "the provider rate limit was reached; try again later",
        529: "the provider is overloaded; try again later",
    }.get(status, f"the provider returned HTTP {status}")
    header = response.headers.get("retry-after")
    retry = None
    if header:
        try:
            retry = max(1.0, float(header))
        except ValueError:
            retry = None
    retry = retry or retry_after_from(body)
    error = ProviderError(reason, provider=provider, status=status, kind=kind, retry_after=retry)
    error.body = body
    error.detail = reason_from_body(body)
    raise error


async def sse_json(response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    """Yield JSON objects from a Server-Sent Events body (``data:`` lines; ``[DONE]`` ends)."""
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data:
            continue
        if data == "[DONE]":
            return
        value = json.loads(data)
        if isinstance(value, dict):
            yield value


async def ndjson(response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    """Yield JSON objects from a newline-delimited JSON body (Ollama)."""
    async for line in response.aiter_lines():
        line = line.strip()
        if line:
            value = json.loads(line)
            if isinstance(value, dict):
                yield value
