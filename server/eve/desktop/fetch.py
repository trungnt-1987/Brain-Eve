# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""One large file from the Internet, whole and exactly the known one (Eve for Windows).

Size and SHA-256 are known beforehand, from a signed text or from Eve's own package, so where
the file came from proves nothing and does not have to. A cut download goes on where it stopped.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx

from eve.core import hostos
from eve.core.tls import shared_tls

PIECE = 1 << 20


class FetchError(Exception):
    """``network``: it ended too early. ``damaged``: it is not the known file."""

    def __init__(self, reason: Literal["network", "damaged"]) -> None:
        super().__init__(reason)
        self.reason: Literal["network", "damaged"] = reason


@contextlib.asynccontextmanager
async def ask(
    url: str,
    *,
    hosts: tuple[str, ...],
    start: int = 0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[httpx.Response]:
    """The answer to one address, sent on to ``hosts`` only."""
    headers = {"User-Agent": "Eve Brain", "Accept-Encoding": "identity"}
    if start:
        headers["Range"] = f"bytes={start}-"
    timeout = httpx.Timeout(60, connect=15)
    async with httpx.AsyncClient(
        transport=transport, timeout=timeout, verify=shared_tls()
    ) as client:
        for _ in range(5):
            async with client.stream("GET", url, headers=headers) as answer:
                if not answer.is_redirect:
                    yield answer
                    return
                url = str(answer.url.join(answer.headers.get("location", "")))
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc not in hosts:
                break
    raise httpx.RequestError("sent on to somewhere else")


def digest(path: Path) -> hashlib._Hash:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256")


async def fetch(
    url: str,
    target: Path,
    *,
    size: int,
    sha256: str,
    hosts: tuple[str, ...],
    room: Callable[[int], None],
    progress: Callable[[int], None],
    transport: httpx.AsyncBaseTransport | None = None,
) -> Path:
    """``target``, once it is the known file. ``room`` hears how much is there already and raises
    when the rest does not fit; ``progress`` hears the bytes so far."""
    part = target.with_name(f"{target.name}.part")
    if target.exists():
        found = await asyncio.to_thread(digest, target)
        if target.stat().st_size == size and found.hexdigest() == sha256:
            room(size)
            return target
        target.unlink()
    done = part.stat().st_size if part.exists() else 0
    if done > size:
        part.unlink()
        done = 0
    room(done)
    seen = await asyncio.to_thread(digest, part) if done else hashlib.sha256()
    progress(done)
    if done < size:
        async with ask(url, hosts=hosts, start=done, transport=transport) as answer:
            answer.raise_for_status()
            if done and answer.status_code != 206:  # it starts from the beginning
                seen, done = hashlib.sha256(), 0
            with part.open("ab" if done else "wb") as file:
                async for piece in answer.aiter_bytes(PIECE):
                    done += len(piece)
                    progress(done)
                    if done > size:
                        break
                    seen.update(piece)
                    await asyncio.to_thread(file.write, piece)
    if done < size:
        raise FetchError("network")
    if done > size or seen.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise FetchError("damaged")
    await asyncio.to_thread(hostos.replace, part, target)
    return target
