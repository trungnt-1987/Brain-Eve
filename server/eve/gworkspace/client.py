# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Talk to Google's MCP servers (protocol 2026-07-28, stateless).

There is no handshake and no session: every request names the protocol version, the method and
the tool in headers, and carries a ``_meta`` block that says who is calling and that Eve can put
a form in front of the owner. Google refuses a request whose headers and body disagree.

When Google wants the owner's yes (mail to the outside, sharing, trash) the answer to a call is
``input_required`` with a form instead of a result. :class:`Approval` holds what is needed to
repeat that very call with the owner's choice; nothing has been done until then.
"""

from __future__ import annotations

import json
import logging
import secrets
from dataclasses import dataclass
from typing import Any

import httpx

from eve.core.tls import shared_tls
from eve.mcp.types import ToolError

logger = logging.getLogger("eve.gworkspace")

PROTOCOL = "2026-07-28"
CONNECT_TIMEOUT = 15.0
#: An answer larger than this is refused instead of filling the memory (a file download).
MAX_BODY = 25 * 1024 * 1024
MAX_PAGES = 20
ALLOW = "ALLOW_ONCE"


class GoogleAuthError(ToolError):
    """Google refused the token (401)."""

    code = "google_auth"


@dataclass(frozen=True)
class RemoteTool:
    """A tool as Google lists it."""

    name: str
    description: str
    parameters: dict[str, Any]
    read_only: bool


@dataclass(frozen=True)
class Approval:
    """Google asks the owner. ``answer`` is what to send with the call to say yes, once."""

    preview: str
    answer: dict[str, Any]


def _meta(version: str) -> dict[str, Any]:
    return {
        "io.modelcontextprotocol/protocolVersion": PROTOCOL,
        "io.modelcontextprotocol/clientInfo": {"name": "Eve", "version": version},
        "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}},
    }


def _options(field: Any) -> list[str]:
    """The choices of one form field, however the JSON Schema writes them."""
    if not isinstance(field, dict):
        return []
    values = field.get("enum")
    if isinstance(values, list):
        return [v for v in values if isinstance(v, str)]
    out: list[str] = []
    for key in ("oneOf", "anyOf"):
        for item in field.get(key) or []:
            if isinstance(item, dict) and isinstance(item.get("const"), str):
                out.append(item["const"])
    return out


def read_approval(result: dict[str, Any]) -> Approval:
    """Google's question. Only the form Eve knows is accepted: one request, one field, and "allow
    once" among the choices ("always allow" belongs to a person on Google's own pages)."""
    refused = ToolError(
        "Google asked for something Eve cannot show to the owner, so nothing was done."
    )
    requests = result.get("inputRequests")
    state = result.get("requestState")
    if not isinstance(requests, dict) or len(requests) != 1 or not isinstance(state, str):
        raise refused
    key, request = next(iter(requests.items()))
    form = request.get("params") if isinstance(request, dict) else None
    schema = form.get("requestedSchema") if isinstance(form, dict) else None
    fields = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(form, dict) or not isinstance(fields, dict) or len(fields) != 1:
        raise refused
    name, field = next(iter(fields.items()))
    if ALLOW not in _options(field):
        raise refused
    title = str(field.get("title") or "").strip()
    preview = "\n\n".join(p for p in (str(form.get("message") or "").strip(), title) if p)
    if not preview:
        raise refused
    return Approval(
        preview=preview,
        answer={
            "requestState": state,
            "inputResponses": {key: {"action": "accept", "content": {name: ALLOW}}},
        },
    )


def _message(payload: dict[str, Any], status: int) -> str:
    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or f"HTTP {status}")[:400]
    return f"HTTP {status}"


def _parse(kind: str, body: bytes, rpc_id: int) -> dict[str, Any]:
    """The JSON-RPC answer in a JSON body or in the ``data:`` lines of an event stream."""
    text = body.decode("utf-8", "replace")
    if "text/event-stream" in kind:
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            try:
                item = json.loads(line[5:])
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("id") == rpc_id:
                return item
        return {}
    try:
        item = json.loads(text)
    except ValueError:
        return {}
    return item if isinstance(item, dict) else {}


class GoogleMcp:
    """One call at a time to one of Google's servers."""

    def __init__(
        self,
        version: str,
        *,
        timeout: float = 55.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._version = version
        self._timeout = httpx.Timeout(timeout, connect=CONNECT_TIMEOUT)
        self._transport = transport

    async def _post(
        self, url: str, method: str, params: dict[str, Any], *, name: str = "", token: str = ""
    ) -> dict[str, Any]:
        rpc_id = secrets.randbelow(1 << 30) + 1
        headers = {
            "Accept": "application/json, text/event-stream",
            "Accept-Language": "vi, en;q=0.7",
            "MCP-Protocol-Version": PROTOCOL,
            "Mcp-Method": method,
        }
        if name:
            headers["Mcp-Name"] = name
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "method": method,
            "params": {**params, "_meta": _meta(self._version)},
        }
        chunks: list[bytes] = []
        size = 0
        try:
            async with (
                httpx.AsyncClient(
                    transport=self._transport,
                    timeout=self._timeout,
                    follow_redirects=False,
                    verify=shared_tls(),
                ) as client,
                client.stream("POST", url, headers=headers, json=body) as response,
            ):
                status = response.status_code
                kind = response.headers.get("content-type", "").lower()
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BODY:
                        raise ToolError("Google's answer is too large for Eve to read")
                    chunks.append(chunk)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            logger.warning("google mcp: no answer (%s)", type(exc).__name__)
            raise ToolError("Google did not answer; try again in a moment") from None
        payload = _parse(kind, b"".join(chunks), rpc_id)
        if status == 401:
            raise GoogleAuthError("Google refused the sign-in")
        if status >= 400 or "error" in payload:
            raise ToolError(f"Google: {_message(payload, status)}")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise ToolError("Google sent an answer Eve cannot read")
        return result

    async def list_tools(self, url: str) -> list[RemoteTool]:
        """Every tool of one server. Google answers this without a sign-in."""
        tools: list[RemoteTool] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            page = await self._post(url, "tools/list", {"cursor": cursor} if cursor else {})
            for item in page.get("tools") or []:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                    continue
                hints = item.get("annotations")
                schema = item.get("inputSchema")
                tools.append(
                    RemoteTool(
                        name=item["name"],
                        description=str(item.get("description") or item["name"]),
                        parameters=schema if isinstance(schema, dict) else {"type": "object"},
                        read_only=isinstance(hints, dict) and hints.get("readOnlyHint") is True,
                    )
                )
            cursor = page.get("nextCursor") if isinstance(page.get("nextCursor"), str) else None
            if not cursor:
                break
        return tools

    async def call(
        self,
        url: str,
        tool: str,
        arguments: dict[str, Any],
        token: str,
        answer: dict[str, Any] | None = None,
    ) -> dict[str, Any] | Approval:
        """Run a tool. ``answer`` comes from an :class:`Approval` the owner said yes to."""
        params = {"name": tool, "arguments": arguments, **(answer or {})}
        result = await self._post(url, "tools/call", params, name=tool, token=token)
        if result.get("resultType") == "input_required":
            return read_approval(result)
        return result


def render(result: dict[str, Any]) -> str:
    """Text for the model from a tool result; pictures and files are only named."""
    parts: list[str] = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text") or ""))
        elif kind == "resource" and isinstance(item.get("resource"), dict):
            resource = item["resource"]
            parts.append(str(resource.get("text") or f"[resource {resource.get('uri', '')}]"))
        else:
            parts.append(f"[{kind or 'binary'} content omitted]")
    structured = result.get("structuredContent")
    if not any(parts) and structured is not None:
        parts = [json.dumps(structured, ensure_ascii=False, default=str)]
    return "\n".join(p for p in parts if p)
