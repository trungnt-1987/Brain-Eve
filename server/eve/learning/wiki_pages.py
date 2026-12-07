# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Learning into ``wiki/`` (v0.0.3 Đợt 5, H12 and table 5F F5 "như mẫu").

Rewritten for Eve after ma_nguon-mau's ``learn.py`` wiki branch, not copied. Pure functions on
file texts; the learning service reads the files, calls these and writes ONE commit:

* a catalogue of the pages already there: file name, ``title`` and every ``aliases`` entry,
  folded (no accents, no punctuation), sub-folders included;
* :func:`match` finds the page a name means: exact after folding, else a close match
  (ratio 0.88) between names that hold the same numbers ("IFRS 7" is never "IFRS 9");
* ``wiki/index.md`` gets a line under "## Tự học", ``wiki/log.md`` an entry per batch,
  ``wiki/_open-questions.md`` an unchecked line for what needs a human (what only the assistant
  said, a near copy of a page, a contradiction);
* a contradiction never overwrites: a "## Mâu thuẫn" section is added to the old page.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from eve.brain.notes import split_frontmatter

FOLDER = "wiki"
INDEX = f"{FOLDER}/index.md"
LOG = f"{FOLDER}/log.md"
OPEN_QUESTIONS = f"{FOLDER}/_open-questions.md"
#: Files the learner keeps up to date for every batch (never pages of their own).
SHARED = (INDEX, LOG, OPEN_QUESTIONS)
INDEX_HEAD = "# Wiki Index\n"
INDEX_SECTION = "## Tự học"
LOG_HEAD = "# Wiki Log\n"
OPEN_HEAD = "# Open Questions\n"
CONFLICT_HEAD = "## Mâu thuẫn"
CLOSE_RATIO = 0.88
#: Side files stay small (git keeps everything older): log entries, open questions kept,
#: and new views kept under "Mâu thuẫn" on one page.
LOG_ENTRIES = 300
OPEN_LINES = 300
CONFLICTS_MAX = 20
#: Size of the page list put in the learning prompt.
PROMPT_CHARS = 4000
_DIGITS = re.compile(r"\d+")


def norm_name(text: str) -> str:
    """Lower case, no Vietnamese accents, punctuation as spaces: the first, cheap filter."""
    folded = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    folded = "".join(c for c in folded if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", folded)).strip()


def is_page(path: str) -> bool:
    """A wiki page (not the index, the log or a ``_`` file the learner keeps)."""
    if not path.startswith(f"{FOLDER}/") or not path.endswith(".md"):
        return False
    stem = path.rsplit("/", 1)[-1][:-3]
    return not stem.startswith("_") and stem not in ("index", "log")


@dataclass(frozen=True)
class Page:
    path: str
    title: str
    names: tuple[str, ...]
    hook: str


def page_of(path: str, text: str) -> Page:
    """:func:`page_from` on a file's text (just the file name when the YAML is broken)."""
    try:
        front, body = split_frontmatter(text)
    except Exception:  # broken YAML: the file name still counts
        front, body = {}, text
    return page_from(path, front, body)


def page_from(path: str, front: Mapping[str, Any], body: str) -> Page:
    """File name, ``title`` and ``aliases`` of one page, and a one-line hook."""
    stem = path.rsplit("/", 1)[-1][:-3]
    names = [stem]
    title = stem
    hook = ""
    raw_title = front.get("title")
    if isinstance(raw_title, str) and raw_title.strip():
        title = raw_title.strip()
        names.append(title)
    aliases = front.get("aliases")
    if isinstance(aliases, str):
        aliases = [aliases]
    if isinstance(aliases, list):
        names += [str(a) for a in aliases if str(a).strip()]
    raw_hook = front.get("hook") or front.get("description")
    if isinstance(raw_hook, str):
        hook = raw_hook.strip()
    if not hook:
        for line in body.splitlines():
            line = line.strip().lstrip("#>-* ").strip()
            if line:
                hook = line
                break
    return Page(path, title, tuple(dict.fromkeys(names)), hook[:120])


def catalogue(pages: Iterable[Page]) -> dict[str, Page]:
    """{folded name -> page} for every name of every page; the first page keeps a name."""
    out: dict[str, Page] = {}
    for page in sorted(pages, key=lambda p: p.path):
        for name in page.names:
            key = norm_name(name)
            if key:
                out.setdefault(key, page)
    return out


def match(names: dict[str, Page], title: str) -> Page | None:
    """The page ``title`` means, or None: exact after folding, else close (0.88) when both
    names hold the same numbers. Set high on purpose: a wrong match here drops new knowledge,
    which is worse than a duplicate the owner can merge."""
    key = norm_name(title)
    if not key:
        return None
    if key in names:
        return names[key]
    digits = set(_DIGITS.findall(key))
    best: tuple[float, Page] | None = None
    for other, page in names.items():
        if set(_DIGITS.findall(other)) != digits:
            continue
        ratio = difflib.SequenceMatcher(None, key, other).ratio()
        if ratio >= CLOSE_RATIO and (best is None or ratio > best[0]):
            best = (ratio, page)
    return best[1] if best else None


def for_prompt(pages: Iterable[Page], limit: int = PROMPT_CHARS) -> str:
    """One line per page for the learning prompt: name, other names, hook."""
    lines: list[str] = []
    used = 0
    ordered = sorted(pages, key=lambda p: p.title.lower())
    for page in ordered:
        others = [n for n in page.names[1:] if n != page.title][:4]
        line = f"- {page.title}"
        if others:
            line += f" (còn gọi: {', '.join(others)})"
        if page.hook:
            line += f": {page.hook}"
        if used + len(line) + 1 > limit:
            lines.append(f"- … và {len(ordered) - len(lines)} trang khác")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def link(path: str, title: str) -> str:
    """``[[wiki/<slug>|Title]]``: the link Eve's other wiki tools understand."""
    target = path[:-3] if path.endswith(".md") else path
    return f"[[{target}|{title}]]" if title else f"[[{target}]]"


def _one_line(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def index_add(text: str | None, path: str, title: str, hook: str) -> str:
    """``wiki/index.md`` with the page listed under "## Tự học" (unchanged if listed)."""
    current = text if text is not None else INDEX_HEAD
    target = path[:-3]
    if f"[[{target}|" in current or f"[[{target}]]" in current:
        return current
    if INDEX_SECTION not in current:
        current = current.rstrip() + f"\n\n{INDEX_SECTION}\n"
    line = f"- {link(path, title)} - {_one_line(hook, 150)}".rstrip(" -")
    return current.rstrip() + "\n" + line + "\n"


def index_drop(text: str, paths: Iterable[str]) -> str:
    """``wiki/index.md`` without the lines that link to ``paths`` (after an undo)."""
    targets = [p[:-3] for p in paths if p.endswith(".md")]
    kept = [
        line
        for line in text.splitlines()
        if not any(f"[[{t}|" in line or f"[[{t}]]" in line for t in targets)
    ]
    return "\n".join(kept).rstrip() + "\n"


def log_add(text: str | None, day: str, created: list[str], changed: list[str], what: str) -> str:
    """``wiki/log.md`` with one entry for this batch."""
    current = text if text is not None else LOG_HEAD
    entry = f"\n## [{day}] {what}\n"
    if created:
        entry += "\nĐã tạo:\n" + "".join(f"- {item}\n" for item in created)
    if changed:
        entry += "\nĐã thêm mục Mâu thuẫn:\n" + "".join(f"- {item}\n" for item in changed)
    text = current.rstrip() + "\n" + entry
    parts = re.split(r"(?m)^(?=## \[)", text)
    if len(parts) - 1 > LOG_ENTRIES:
        text = parts[0].rstrip() + "\n\n" + "".join(parts[-LOG_ENTRIES:])
    return text


def open_question(text: str | None, day: str, subject: str, reason: str) -> str:
    """``wiki/_open-questions.md`` with one more unchecked line."""
    current = text if text is not None else OPEN_HEAD
    line = f"- [ ] ({day}) {subject}: {_one_line(reason, 300)} - status: open"
    if line in current:
        return current
    lines = (current.rstrip() + "\n" + line).split("\n")
    items = [i for i, row in enumerate(lines) if row.startswith("- [")]
    if len(items) > OPEN_LINES:
        drop = set(items[: len(items) - OPEN_LINES])
        lines = [row for i, row in enumerate(lines) if i not in drop]
    return "\n".join(lines) + "\n"


def add_conflict(text: str, day: str, view: str) -> str:
    """The old page with the new view under "## Mâu thuẫn" (never overwritten)."""
    entry = (
        f"- Quan điểm mới (chat {day}): {_one_line(view, 500)}\n"
        "- Cần xác minh (xem _open-questions).\n"
    )
    if CONFLICT_HEAD in text:
        if text.count("- Quan điểm mới (chat ") >= CONFLICTS_MAX:
            return text  # enough open views on this page: the open question still records it
        return text.rstrip() + "\n" + entry
    return text.rstrip() + f"\n\n{CONFLICT_HEAD}\n" + entry
