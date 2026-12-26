# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""What may leave Eve inside a shared assistant (v0.1.0, F9 and B5).

One set of rules for an assistant shared on its own and for the members of a shared Team: its
note loses the Models it uses, its switches, local pins and paths, and a text that looks like
a credential stops the export (nothing is sent half-clean). No import from the stores, so
both can use it.
"""

from __future__ import annotations

from typing import Any

from eve.brain.notes import render_note
from eve.core.log import redact_text

#: What an assistant's own note may not carry out: the Models it uses, its switches, local
#: pins and paths. The importer re-checks everything it reads; this keeps the file small and
#: leaves nothing about the sender's setup in it.
DROP_KEYS = frozenset(
    {
        "model",
        "provider",
        "model_provider",
        "reasoning",
        "tool_mode",
        "effort",
        "auto",
        "auto_enabled",
        "auto_max_per_day",
        "pinned",
        "avatar",
        "avatar_image",
        "workspace",
        "untrusted",
        "created_by",
    }
)


def secret_in(text: str) -> bool:
    """Whether ``text`` looks like it holds a key, token or password."""
    return redact_text(text) != text


def clean_assets(raw: Any) -> dict[str, Any] | None:
    """Links only (addresses, never pinned); files are local paths and never travel."""
    if not isinstance(raw, dict):
        return None
    links = []
    links_raw = raw.get("links")
    for item in links_raw if isinstance(links_raw, list) else []:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            links.append({"url": item["url"][:500], "label": str(item.get("label") or "")[:120]})
    return {"links": links[:20]} if links else None


def clean_note(frontmatter: Any, body: str) -> str:
    """The text of an assistant's note as it may be shared (secrets are checked by the caller)."""
    kept = {k: v for k, v in dict(frontmatter).items() if k not in DROP_KEYS}
    assets = clean_assets(kept.pop("assets", None))
    if assets:
        kept["assets"] = assets
    return render_note(kept, body)
