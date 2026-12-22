# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Eve Store catalog (v0.1.24): one public JSON file plus the zip of each pack.

* The catalog lives in the project's own GitHub repository (``EVE_STORE_INDEX_URL``). It is
  fetched by the server, through the same SSRF guard as ``web_fetch`` (public addresses only,
  https only, port 443, every redirect checked again), and kept for ``EVE_STORE_CACHE_HOURS``.
* When the address cannot be reached, Eve falls back to the copy shipped inside the install
  (``store/bundled``), so the Store still opens offline. A pack that is not in that copy needs
  the internet.
* Every zip is checked against the ``sha256`` of the catalog before anything is read from it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from eve.core.errors import EveError, NotFoundError
from eve.mcp.types import ToolError
from eve.store.pack import ID, KINDS, MAX_ZIP_BYTES, TIERS, VERSION
from eve.tools.web import WebFetcher

logger = logging.getLogger(__name__)

BUNDLED = Path(__file__).parent / "bundled"
INDEX_MAX_BYTES = 3_000_000
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
TIMEOUT = 30.0
#: How long a failed online fetch is not tried again (the copy in Eve is served meanwhile).
RETRY_AFTER = 300.0


class StoreUnavailableError(EveError):
    """The catalog or a pack cannot be reached."""

    code = "store_unavailable"
    status_code = 502


class PackDamagedError(EveError):
    """A downloaded pack does not match the catalog (its digest differs)."""

    code = "pack_damaged"
    status_code = 502


@dataclass(frozen=True)
class CatalogItem:
    id: str
    kind: str
    name: dict[str, str]
    description: dict[str, str]
    category: str
    version: str
    tier: str
    license: str
    author_name: str
    author_url: str
    homepage: str
    count: int
    skipped: int
    featured: bool
    url: str
    #: The address as written in the catalog (relative to the catalog file, or absolute).
    rel: str
    sha256: str
    size: int


@dataclass
class CatalogView:
    items: list[CatalogItem]
    #: "online" (the repository answered) or "bundled" (the copy in Eve).
    source: str
    updated: str = ""
    #: Why the online catalog could not be used (short, for the screen); "" when it was.
    error: str = ""
    base: str = field(default="", repr=False)
    fetched: float = field(default_factory=time.monotonic, repr=False)

    def get(self, item_id: str) -> CatalogItem:
        for item in self.items:
            if item.id == item_id:
                return item
        raise NotFoundError("no such item in the Store", id=item_id)


def _loc(raw: Any, limit: int) -> dict[str, str]:
    """``{"vi": ..., "en": ...}`` with text only."""
    if isinstance(raw, str):
        raw = {"vi": raw, "en": raw}
    if not isinstance(raw, dict):
        return {"vi": "", "en": ""}
    vi = str(raw.get("vi") or raw.get("en") or "").strip()[:limit]
    en = str(raw.get("en") or raw.get("vi") or "").strip()[:limit]
    return {"vi": vi, "en": en}


def _web_url(value: Any) -> str:
    """A link shown on the card: https only, no user name; anything else is dropped."""
    text = str(value or "").strip()[:300]
    parts = urlsplit(text)
    return text if parts.scheme == "https" and parts.hostname and not parts.username else ""


def parse_index(raw: bytes, base: str) -> tuple[list[CatalogItem], str]:
    """Read a catalog file. An entry that is not valid is left out, never trusted halfway."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise StoreUnavailableError("the catalog is not valid JSON") from exc
    if not isinstance(data, dict) or data.get("format") != "eve-store-index":
        raise StoreUnavailableError("this is not an Eve Store catalog")
    if data.get("spec") != 1:
        raise StoreUnavailableError("the catalog needs a newer Eve")
    items: list[CatalogItem] = []
    seen: set[str] = set()
    rows = data.get("items")
    if not isinstance(rows, list):
        raise StoreUnavailableError("the catalog has no list of items")
    for row in rows[:2000]:
        try:
            item = _item(row, base)
        except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError):
            logger.warning("a catalog entry was left out", exc_info=True)
            continue
        if item.id not in seen:
            seen.add(item.id)
            items.append(item)
    return items, str(data.get("updated") or "")[:20]


def _item(row: Any, base: str) -> CatalogItem:
    if not isinstance(row, dict):
        raise TypeError("entry")
    download = row["download"]
    item_id, sha, rel = row["id"], download["sha256"], download["url"]
    size = download["size"]
    if not all(isinstance(v, str) for v in (item_id, sha, rel)) or not isinstance(size, int):
        raise TypeError("entry")
    if isinstance(size, bool):
        raise TypeError("entry")
    sha = sha.lower()
    url = urljoin(base, rel)
    author = row.get("author") or {}
    if (
        not ID.match(item_id)
        or row["kind"] not in KINDS
        or row["tier"] not in TIERS
        or not VERSION.match(str(row["version"]))
        or not SHA256.match(sha)
        or not 0 < size <= MAX_ZIP_BYTES
    ):
        raise ValueError("entry")
    if base.startswith("https://") and not url.startswith("https://"):
        raise ValueError("a pack must come over https")
    return CatalogItem(
        id=item_id,
        kind=str(row["kind"]),
        name=_loc(row.get("name"), 120),
        description=_loc(row.get("description"), 600),
        category=str(row.get("category") or "")[:60],
        version=str(row["version"]),
        tier=str(row["tier"]),
        license=str(row.get("license") or "")[:60],
        author_name=str(author.get("name") or "")[:80],
        author_url=_web_url(author.get("url")),
        homepage=_web_url(row.get("homepage")),
        count=max(1, min(int(row.get("count") or 1), 500)),
        skipped=max(0, min(int(row.get("skipped") or 0), 5000)),
        featured=bool(row.get("featured")),
        url=url,
        rel=rel[:300],
        sha256=sha,
        size=size,
    )


class StoreCatalog:
    """The catalog and the packs, shared by every Brain."""

    def __init__(
        self,
        index_url: str,
        *,
        cache_hours: int = 6,
        fetcher: WebFetcher | None = None,
        bundled: Path = BUNDLED,
    ) -> None:
        self.index_url = index_url.strip()
        self.cache_seconds = cache_hours * 3600.0
        self.bundled = bundled
        self._fetcher = fetcher or WebFetcher(
            max_bytes=MAX_ZIP_BYTES + 1, ports=(443,), timeout=TIMEOUT, https_only=True
        )
        self._view: CatalogView | None = None
        self._failed_at = 0.0
        self._failure = ""

    # ------------------------------------------------------------------ catalog
    def _bundled_view(self, error: str) -> CatalogView:
        path = self.bundled / "index.json"
        try:
            items, updated = parse_index(path.read_bytes(), "bundled:///")
        except OSError as exc:
            raise StoreUnavailableError("the Store catalog is not available") from exc
        return CatalogView(items, "bundled", updated, error, "bundled:///")

    async def catalog(self, *, refresh: bool = False) -> CatalogView:
        """The catalog: from the repository (kept for the cache time), else the copy in Eve."""
        now = time.monotonic()
        view = self._view
        if view and not refresh and now - view.fetched < self.cache_seconds:
            return view
        if not self.index_url:
            self._view = self._bundled_view("")
            return self._view
        if not refresh and self._failed_at and now - self._failed_at < RETRY_AFTER:
            return view or self._bundled_view(self._failure)
        try:
            _, _, body = await self._fetcher.fetch(self.index_url)
            if len(body) > INDEX_MAX_BYTES:
                raise StoreUnavailableError("the catalog is too large")
            items, updated = parse_index(body, self.index_url)
            if not items:
                raise StoreUnavailableError("the catalog is empty")
        except (ToolError, StoreUnavailableError, httpx.HTTPError, OSError, ValueError) as exc:
            logger.warning("Eve Store catalog not reachable: %s", exc)
            self._failed_at = now
            self._failure = (str(exc) or type(exc).__name__)[:160]
            # A good copy fetched earlier stays in use; else the copy that ships with Eve.
            return view or self._bundled_view(self._failure)
        self._failed_at = 0.0
        self._view = CatalogView(items, "online", updated, "", self.index_url)
        return self._view

    # --------------------------------------------------------------------- packs
    async def pack(self, item: CatalogItem, view: CatalogView) -> bytes:
        """The zip of ``item``, checked against the digest of the catalog."""
        data: bytes | None = None
        if view.source == "bundled":
            data = self._bundled_pack(item)
            if data is None and self.index_url:
                # The copy in Eve does not hold this one: try the repository's file.
                data = await self._download(urljoin(self.index_url, item.rel), item)
        else:
            data = await self._download(item.url, item)
        if data is None:
            raise StoreUnavailableError("this pack needs the internet and cannot be reached now")
        if len(data) != item.size or hashlib.sha256(data).hexdigest() != item.sha256:
            raise PackDamagedError("the pack does not match the catalog (digest differs)")
        return data

    def in_bundle(self, item: CatalogItem) -> bool:
        """Whether the copy inside Eve holds this pack's file (no internet needed)."""
        if urlsplit(item.rel).scheme:
            return False
        path = (self.bundled / item.rel).resolve()
        return path.is_relative_to(self.bundled.resolve()) and path.is_file()

    def _bundled_pack(self, item: CatalogItem) -> bytes | None:
        if urlsplit(item.rel).scheme:  # an absolute address: it lives elsewhere
            return None
        path = (self.bundled / item.rel).resolve()
        if not path.is_relative_to(self.bundled.resolve()) or not path.is_file():
            return None
        return path.read_bytes()

    async def _download(self, url: str, item: CatalogItem) -> bytes:
        try:
            _, _, body = await self._fetcher.fetch(url)
        except (ToolError, httpx.HTTPError, OSError, ValueError) as exc:
            # The reason stays in the server log: the answer never carries exception text
            # (RSEC-N04).
            logger.warning("store download failed: %s: %s", item.id, str(exc) or type(exc).__name__)
            raise StoreUnavailableError(f"cannot download {item.id}") from exc
        if len(body) > MAX_ZIP_BYTES:
            raise StoreUnavailableError("the pack is too large")
        return body
