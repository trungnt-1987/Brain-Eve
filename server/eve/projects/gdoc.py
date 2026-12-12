# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A Google Docs or Google Sheets link as a project document (v0.1.0, B9).

Pasting the link is all the owner does. Like ma_nguon-mau (``bot_linked_docs``) the address is
never fetched as given: only the document id is taken from it and Eve asks Google's own export
address for that id, so a pasted link cannot steer the request anywhere else. The document must
be shared as "Anyone with the link can view": a private one answers with a sign-in page, which
is reported as exactly that. No Google account is connected and no permission is asked.

What comes back is a ``.docx`` (Docs) or ``.xlsx`` (Sheets, every tab), checked and read by the
same code as an uploaded file. It is a copy of the document as it is now; adding the link again
after a change brings the new text (the old copy stays until the owner removes it).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote

from eve.mcp.types import ToolError
from eve.tools.web import WebFetcher

_ID = r"([A-Za-z0-9_-]{20,})"
_DOC = re.compile(r"^https://docs\.google\.com/document/(?:u/\d+/)?d/" + _ID)
_SHEET = re.compile(r"^https://docs\.google\.com/spreadsheets/(?:u/\d+/)?d/" + _ID)
_NAME = re.compile(r"""filename\*=(?:UTF-8|utf-8)''([^;]+)|filename="?([^";]+)"?""")
TIMEOUT = 25.0
ZIP_MAGIC = b"PK\x03\x04"


class GoogleLinkError(Exception):
    """``reason`` is one of ``google_link``, ``google_private``, ``google_unreachable``,
    ``too_large``: the web app words each."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class GoogleDoc:
    kind: str  # "document" or "spreadsheets"
    doc_id: str

    @property
    def extension(self) -> str:
        return "docx" if self.kind == "document" else "xlsx"

    @property
    def export_url(self) -> str:
        return f"https://docs.google.com/{self.kind}/d/{self.doc_id}/export?format={self.extension}"

    @property
    def fallback_name(self) -> str:
        label = "google-docs" if self.kind == "document" else "google-sheets"
        return f"{label}-{self.doc_id[:8]}.{self.extension}"


def parse(link: str) -> GoogleDoc:
    """The document a pasted Docs or Sheets link points at; anything else is refused."""
    text = (link or "").strip()
    for pattern, kind in ((_DOC, "document"), (_SHEET, "spreadsheets")):
        found = pattern.match(text)
        if found:
            return GoogleDoc(kind, found.group(1))
    raise GoogleLinkError("google_link")


def file_name(doc: GoogleDoc, disposition: str) -> str:
    """The document's own title from the answer's headers, or a stable name from its id."""
    found = _NAME.search(disposition or "")
    raw = (found.group(1) or found.group(2)) if found else ""
    title = unquote(raw).strip() if raw else ""
    stem = title.rsplit(".", 1)[0] if "." in title else title
    return f"{stem[:120]}.{doc.extension}" if stem else doc.fallback_name


async def download(doc: GoogleDoc, max_bytes: int) -> tuple[str, bytes]:
    """The export of ``doc`` and the file name to store it under. Raises
    :class:`GoogleLinkError`."""
    fetcher = WebFetcher(max_bytes=max_bytes + 1, ports=(443,), timeout=TIMEOUT)
    try:
        _, ctype, body, headers = await fetcher.fetch_full(doc.export_url)
    except ToolError as exc:
        # HTTP 4xx from Google: not shared, or not there. Anything else: unreachable.
        status = str(exc)
        raise GoogleLinkError(
            "google_private"
            if status in ("HTTP 401", "HTTP 403", "HTTP 404")
            else "google_unreachable"
        ) from exc
    except Exception as exc:
        raise GoogleLinkError("google_unreachable") from exc
    if len(body) > max_bytes:
        raise GoogleLinkError("too_large")
    if not body.startswith(ZIP_MAGIC):
        # A sign-in page (HTML) instead of the file: the document is private.
        raise GoogleLinkError("google_private" if "html" in ctype else "google_unreachable")
    return file_name(doc, headers.get("content-disposition", "")), body
