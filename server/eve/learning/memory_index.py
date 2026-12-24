# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The memory index of a Brain: ``memory/MEMORY.md`` (v0.0.3 Đợt 5, H14, H15, N2-N4).

As in ma_nguon-mau, one short line per memory is read at the start of every chat turn, and the
detail stays in the memory's own file, which the model reads when it needs it. Eve keeps its own
folders (H15): memories the owner writes live anywhere under ``memory/``, memories Eve writes live
under ``memory/learned/``. A line looks like::

    - [Title](learned/2026-12-07-ca-phe.md) - one-line hook

A Brain with many memories can split the list: a file directly in ``memory/`` named
``muc-luc-*.md`` or with ``type: index`` in its frontmatter is a secondary index. Only
``MEMORY.md`` is read every turn; the others are read when needed.

Everything here is a pure function of the files, so the chat, the learning loop and the tests
share one code path. Writing (one commit together with the memory it lists) is the caller's job.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from typing import TYPE_CHECKING, Any

from eve.brain.logs import is_log
from eve.brain.notes import Note, render_note

if TYPE_CHECKING:
    from eve.brain.store import BrainStore

MEMORY_FOLDER = "memory/"
INDEX_PATH = "memory/MEMORY.md"
LEARNED_PREFIX = "memory/learned/"
SECONDARY_PREFIX = "muc-luc"

#: Kinds of memory, as in ma_nguon-mau (N4). ``instruction`` is not a kind: a standing
#: instruction goes to the owner's review first (decision 19/11) and is kept as ``preference``.
KINDS = ("user", "preference", "business", "decision", "reference")
#: Eve's kinds before v0.0.3 Đợt 5 and what they became (N4).
OLD_KINDS = {
    "profile": "user",
    "project": "business",
    "fact": "business",
    "preference": "preference",
}
#: Kinds about the person in general: all a chat inside a project may write here, as every
#: project reads these memories (H5).
OWNER_KINDS = ("user", "preference", "instruction")
#: Who said it: the owner, a source the owner gave, or Eve itself (never trusted as fact).
PROVENANCES = ("user", "source", "assistant")
#: ``origin`` of a memory file Eve wrote: learned in the background, or asked in a chat (N3).
ORIGIN_LEARNED = "eve-learned"
ORIGIN_CHAT = "eve-chat"
#: Kinds whose file carries "Vì sao" and "Áp dụng" lines (as in ma_nguon-mau).
REASONED_KINDS = ("preference", "decision")

HOOK_MAX = 150
TITLE_MAX = 80

SEED = (
    "# Bộ nhớ Eve: chỉ mục\n\n"
    "> Mỗi dòng là một ghi nhớ, trỏ tới tệp của nó trong thư mục memory/.\n"
    "> Eve đọc tệp này ở đầu mỗi lượt trò chuyện; chi tiết nằm trong từng tệp.\n"
)

_ITEM = re.compile(r"^(\s*-\s*\[[^\]]*\]\(([^)]*)\))\s*(?:[-\u2013\u2014]\s*)?(.*)$")
_SPACES = re.compile(r"\s+")


def _one_line(text: str, limit: int) -> str:
    flat = _SPACES.sub(" ", str(text or "")).strip()
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def is_index(note: Note) -> bool:
    """``MEMORY.md`` itself, or a secondary index directly in ``memory/``."""
    if note.path == INDEX_PATH:
        return True
    rest = note.path[len(MEMORY_FOLDER) :] if note.path.startswith(MEMORY_FOLDER) else ""
    if not rest or "/" in rest:
        return False
    return rest.casefold().startswith(SECONDARY_PREFIX) or note.frontmatter.get("type") == "index"


def is_superseded(note: Note) -> bool:
    """A memory another one replaced (H4): kept for history, left out of chats."""
    return bool(note.frontmatter.get("superseded_by")) or note.frontmatter.get("status") in (
        "superseded",
        "forgotten",
    )


def is_active(note: Note) -> bool:
    """A memory that belongs in the index and in chats."""
    return (
        note.path.startswith(MEMORY_FOLDER)
        and not is_index(note)
        and not is_log(note.path)
        and not is_superseded(note)
        and note.frontmatter.get("enabled", True) is not False
    )


def link_of(path: str) -> str:
    """The link an index line uses: the path inside ``memory/``."""
    return path[len(MEMORY_FOLDER) :] if path.startswith(MEMORY_FOLDER) else path


def path_of(link: str) -> str:
    """The vault path an index line points to (links are relative to ``memory/``)."""
    link = link.strip().split("#", 1)[0]
    if link.startswith(("./", "/")):
        link = link.lstrip("./")
    return link if link.startswith(MEMORY_FOLDER) else MEMORY_FOLDER + link


def hook_of(note: Note) -> str:
    """The short description after the link: the ``hook`` field, else the first body line."""
    raw = note.frontmatter.get("hook")
    if isinstance(raw, str) and raw.strip():
        return _one_line(raw, HOOK_MAX)
    for line in note.body.splitlines():
        line = line.strip().lstrip("#>-* ").strip()
        if line and not line.startswith(("**Vì sao", "**Áp dụng", "## ")):
            return _one_line(line, HOOK_MAX)
    return ""


def line_for(note: Note) -> str:
    """One index line for a memory."""
    title = _one_line(note.title, TITLE_MAX).replace("[", "(").replace("]", ")")
    link = link_of(note.path).replace(")", "%29").replace(" ", "%20")
    hook = hook_of(note)
    return f"- [{title}]({link})" + (f" - {hook}" if hook else "")


def without_logs(text: str) -> str:
    """The index without lines to raw logs: one drawn before v0.1.29 may still name them."""
    kept = []
    for line in text.splitlines():
        match = _ITEM.match(line)
        if match and is_log(path_of(match.group(2).replace("%20", " ").replace("%29", ")"))):
            continue
        kept.append(line)
    return "\n".join(kept)


def listed(texts: Iterable[str]) -> set[str]:
    """Vault paths that the given index texts list."""
    found: set[str] = set()
    for text in texts:
        for line in text.splitlines():
            match = _ITEM.match(line)
            if match:
                found.add(path_of(match.group(2).replace("%20", " ").replace("%29", ")")))
    return found


def rebuild(
    current: str | None,
    notes: list[Note],
    *,
    secondary: Iterable[str] = (),
    added: Iterable[Note] = (),
    removed: Iterable[str] = (),
) -> str | None:
    """``MEMORY.md`` after a change, or None when it stays the same.

    ``notes`` are the files under ``memory/`` as they are now; ``added`` are memories about to
    be written in the same commit and ``removed`` paths about to go (forgotten or replaced).
    Lines the owner wrote that are not memory links stay as they are. A line whose file is
    gone, replaced or switched off is dropped, and every active memory not listed in this
    index or a secondary one is appended at the end.
    """
    gone = set(removed)
    by_path: dict[str, Note] = {n.path: n for n in notes}
    fresh = {n.path: n for n in added}
    by_path.update(fresh)
    active = {p: n for p, n in by_path.items() if p not in gone and is_active(n)}
    text = SEED if current is None else current
    kept: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        match = _ITEM.match(line)
        if not match:
            kept.append(line)
            continue
        path = path_of(match.group(2).replace("%20", " ").replace("%29", ")"))
        if path not in active or path in seen:
            continue
        seen.add(path)
        # a memory rewritten now (an edit from a chat) gets its line redrawn
        kept.append(line_for(fresh[path]) if path in fresh else line)
    elsewhere = listed(secondary)
    missing = [
        n
        for p, n in sorted(active.items(), key=lambda item: item[0])
        if p not in seen and p not in elsewhere
    ]
    while kept and not kept[-1].strip():
        kept.pop()
    lines = kept + [line_for(n) for n in missing]
    result = "\n".join(lines) + "\n"
    return None if current is not None and result == current else result


def fit(text: str, cap: int) -> str:
    """Bring the index under ``cap`` characters, losing as little as possible.

    Step down: whole lines, hooks cut to 100 characters, to 60, titles and links only, and
    only then drop the last lines, naming the hidden files so the model can still read them.
    """
    if cap <= 0 or len(text) <= cap:
        return text
    lines = text.splitlines()

    def shortened(limit: int | None) -> list[str]:
        out: list[str] = []
        for line in lines:
            match = _ITEM.match(line)
            if not match:
                out.append(line)
                continue
            head, hook = match.group(1), match.group(3).strip()
            if limit is None or not hook:
                out.append(head)
            else:
                out.append(f"{head} - {_one_line(hook, limit)}")
        return out

    for limit in (100, 60, None):
        candidate = "\n".join(shortened(limit))
        note = (
            "\n\n> (Mô tả trong chỉ mục đã được rút gọn cho vừa. Chi tiết đầy đủ của mỗi ghi nhớ "
            "nằm trong tệp của nó trong memory/.)"
        )
        if len(candidate) + len(note) <= cap:
            return candidate + note
    bare = shortened(None)
    names_budget = min(1200, cap // 5)
    room = max(0, cap - 300 - names_budget)
    kept: list[str] = []
    used = 0
    for line in bare:
        if used + len(line) + 1 > room:
            break
        kept.append(line)
        used += len(line) + 1
    hidden: list[str] = []
    spent = 0
    for line in bare[len(kept) :]:
        match = _ITEM.match(line)
        if not match:
            continue
        name = link_of(path_of(match.group(2)))
        if spent + len(name) + 2 > names_budget:
            hidden.append("…")
            break
        hidden.append(name)
        spent += len(name) + 2
    count = sum(1 for line in bare[len(kept) :] if _ITEM.match(line))
    names = f" Tên tệp: {', '.join(hidden)}." if hidden else ""
    return "\n".join(kept) + (
        f"\n\n> (Chỉ mục quá dài nên {count} ghi nhớ không được liệt kê ở đây.{names} "
        "Đọc memory/MEMORY.md để xem đủ danh sách, và tệp của từng ghi nhớ để xem chi tiết.)"
    )


def migrated(note: Note, today: date) -> str | None:
    """A ``memory/learned/`` file in the new layout (N4), or None when it already is.

    Only files Eve wrote are changed; the owner's own files are never touched.
    """
    if not note.path.startswith(LEARNED_PREFIX) or "type" in note.frontmatter:
        return None
    old: dict[str, Any] = dict(note.frontmatter)
    category = str(old.pop("category", "") or "")
    kind = OLD_KINDS.get(category, "business")
    old.pop("source", None)
    tags = [t for t in (old.pop("tags", None) or []) if t not in OLD_KINDS and t != "instruction"]
    front: dict[str, Any] = {"title": old.pop("title", note.title), "type": kind}
    front["provenance"] = "user"
    front["origin"] = ORIGIN_LEARNED
    front["status"] = "active"
    created = old.pop("created", None)
    if created:
        front["created"] = created
    front["updated"] = today.isoformat()
    front.update(old)
    front["tags"] = [*tags, kind] if tags else ["eve-learned", kind]
    return render_note(front, note.body)


def read_index(store: BrainStore) -> str | None:
    """``memory/MEMORY.md`` as on disk, None when there is none. Read through the vault's own
    path check (no symlink, inside the vault) and capped like a note (security review 5F, #3):
    the file goes into every prompt, so it must never pull in a file from outside."""
    from eve.brain.store import MAX_NOTE_BYTES  # eve.brain imports this module
    from eve.core.errors import EveError

    try:
        _, full = store._file(INDEX_PATH)
    except EveError:
        return None
    try:
        if not full.is_file() or full.stat().st_size > MAX_NOTE_BYTES:
            return None
        return full.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
