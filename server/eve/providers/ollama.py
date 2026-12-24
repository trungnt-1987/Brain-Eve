# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Ollama provider for offline use (EVE-021) and a hardware recommendation helper.

Ollama has no authentication. Run it on a LAN address that only Eve can reach (firewall it to
Eve's IP), never on the internet. See ``docs/models/huong-dan-models.md``.
"""

from __future__ import annotations

import os
import socket
import struct
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from eve.core import hostos
from eve.providers.base import (
    Done,
    Provider,
    ProviderError,
    ProviderEvent,
    ProviderRequest,
    Role,
    TextDelta,
    ToolCall,
    ToolCallEvent,
    Usage,
    UsageEvent,
    parse_arguments,
)
from eve.providers.effort import ollama_think
from eve.providers.http import make_client, ndjson, raise_for_status


class OllamaProvider(Provider):
    """Local models through Ollama's ``/api/chat``."""

    id = "ollama"
    supports_images = True
    label = "Ollama (Local)"
    offline = True
    supports_effort = True

    def __init__(
        self,
        *,
        base_url: str,
        default_model: str,
        context_window: int,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            default_model=default_model, context_window=context_window, timeout=timeout
        )
        self.base_url = base_url
        self._transport = transport

    def _body(self, request: ProviderRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for message in request.messages:
            item: dict[str, Any] = {"role": message.role.value, "content": message.content}
            if message.role is Role.TOOL and message.name:
                item["tool_name"] = message.name
            if message.images and message.role is Role.USER:
                item["images"] = [i.data for i in message.images]  # vision models read them
            if message.tool_calls:
                item["tool_calls"] = [
                    {"function": {"name": c.name, "arguments": c.arguments}}
                    for c in message.tool_calls
                ]
            messages.append(item)
        body: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "stream": True,
            "options": {"num_ctx": self.context_window, "num_predict": request.max_tokens},
            **ollama_think(request.model, request.effort),
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in request.tools
            ]
        return body

    async def _stream(self, request: ProviderRequest) -> AsyncGenerator[ProviderEvent, None]:
        usage: Usage | None = None
        finish = "end_turn"
        calls = 0
        async with (
            make_client(self.timeout, self._transport) as client,
            client.stream("POST", f"{self.base_url}/api/chat", json=self._body(request)) as resp,
        ):
            await raise_for_status(resp, self.id)
            async for chunk in ndjson(resp):
                if chunk.get("error"):
                    raise ProviderError("Ollama reported an error", provider=self.id)
                message = chunk.get("message") or {}
                if message.get("content"):
                    yield TextDelta(message["content"])
                for call in message.get("tool_calls") or []:
                    function = call.get("function") or {}
                    calls += 1
                    yield ToolCallEvent(
                        ToolCall(
                            id=f"ollama_{calls}",
                            name=str(function.get("name", "")),
                            arguments=parse_arguments(function.get("arguments")),
                        )
                    )
                if chunk.get("done"):
                    usage = Usage(
                        input_tokens=int(chunk.get("prompt_eval_count") or 0),
                        output_tokens=int(chunk.get("eval_count") or 0),
                    )
                    if chunk.get("done_reason") == "length":
                        finish = "max_tokens"
        if calls:
            finish = "tool_use"
        if usage:
            yield UsageEvent(usage)
        yield Done(stop_reason=finish, usage=usage or Usage(), model=str(request.model))

    async def list_models(self) -> list[dict[str, str]]:
        """Models pulled on the Ollama host, with their size."""
        async with make_client(min(self.timeout, 15.0), self._transport) as client:
            response = await client.get(f"{self.base_url}/api/tags")
            await raise_for_status(response, self.id)
            data = response.json()
        out: list[dict[str, str]] = []
        for row in data.get("models") or []:
            if not row.get("name"):
                continue
            details = row.get("details") or {}
            parts = [str(details.get(k)) for k in ("parameter_size", "quantization_level")]
            out.append(
                {"id": str(row["name"]), "description": " ".join(p for p in parts if p != "None")}
            )
        return sorted(out, key=lambda m: m["id"])


@dataclass(frozen=True)
class HardwareTier:
    """One row of the sizing table in the project plan (section 4.3)."""

    tier: str
    models: tuple[str, ...]
    suitable_for: str
    note: str


TIERS = {
    "minimum": HardwareTier(
        "minimum",
        ("qwen3:4b", "llama3.2:3b", "gemma3:4b"),
        "short summaries, classification, background jobs (slow, a few tokens per second)",
        "CPU only. Needs about 3-4 GB free RAM per model.",
    ),
    "recommended": HardwareTier(
        "recommended",
        ("qwen3:8b", "qwen3:14b", "llama3.1:8b"),
        "Vietnamese chat and simple tool calls",
        "NVIDIA GPU with 12-16 GB VRAM and 32 GB RAM.",
    ),
    "high": HardwareTier(
        "high",
        ("qwen3:30b-a3b", "gemma3:27b"),
        "close to cloud models for everyday work",
        "GPU with 24 GB VRAM, or Apple Silicon with 32-64 GB unified memory.",
    ),
}


@dataclass(frozen=True)
class Recommendation:
    """Hardware seen (or given) and the matching tier."""

    cpu_count: int
    ram_gb: float | None
    gpu_vram_gb: float | None
    tier: HardwareTier
    warnings: tuple[str, ...]


def _ram_gb(meminfo: Path = Path("/proc/meminfo")) -> float | None:
    if (memory := hostos.memory_mb()) is not None:
        return round(memory[0] / 1024, 1)
    try:
        for line in meminfo.read_text().splitlines():
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1024 / 1024, 1)
    except (OSError, ValueError, IndexError):
        return None
    return None


OLLAMA_PORT = 11434


def docker_host(
    dockerenv: Path = Path("/.dockerenv"), routes: Path = Path("/proc/net/route")
) -> str | None:
    """The IP of the machine that runs Docker, seen from inside Eve's container: the gateway
    of the default route. A compose project gets its own bridge network, so the address is
    read rather than assumed (172.17.0.1 is only the default bridge). None outside Docker or
    when the table cannot be read."""
    if not dockerenv.exists():
        return None
    try:
        lines = routes.read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        # Destination 00000000 is the default route; the gateway is little-endian hex.
        if len(fields) > 2 and fields[1] == "00000000" and fields[2] != "00000000":
            try:
                return socket.inet_ntoa(struct.pack("<L", int(fields[2], 16)))
            except (ValueError, struct.error, OSError):
                return None
    return None


def suggested_url(host: str | None = None) -> str:
    """The address put in the Ollama box before anything is saved (round 14 A1, as in
    ma_nguon-mau): the Docker host when Eve runs in a container, else this machine."""
    host = host if host is not None else docker_host()
    return f"http://{host or 'localhost'}:{OLLAMA_PORT}"


def recommend_hardware(
    *,
    gpu_vram_gb: float | None = None,
    ram_gb: float | None = None,
    cpu_count: int | None = None,
    unified_memory: bool = False,
) -> Recommendation:
    """Pick a tier. Without ``gpu_vram_gb`` Eve assumes CPU only (a VMware VM gets no GPU)."""
    cpus = cpu_count if cpu_count is not None else (os.cpu_count() or 1)
    ram = ram_gb if ram_gb is not None else _ram_gb()
    warnings: list[str] = []
    vram = gpu_vram_gb or 0.0
    if (unified_memory and ram and ram >= 32) or vram >= 24:
        tier = TIERS["high"]
    elif vram >= 12:
        tier = TIERS["recommended"]
    else:
        tier = TIERS["minimum"]
        if not gpu_vram_gb:
            warnings.append(
                "No GPU given. VMware Workstation does not pass a GPU into the VM; run Ollama "
                "on a host with a GPU and point EVE_OLLAMA_BASE_URL at it over the LAN."
            )
    if ram is not None and ram < 8:
        warnings.append("Less than 8 GB RAM: even 3-4B models may swap and be very slow.")
    if cpus < 4:
        warnings.append("Fewer than 4 CPU cores: CPU inference will be slow.")
    return Recommendation(
        cpu_count=cpus, ram_gb=ram, gpu_vram_gb=gpu_vram_gb, tier=tier, warnings=tuple(warnings)
    )
