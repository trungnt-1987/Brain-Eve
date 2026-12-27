# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Task and Dataview in notes (v0.0.3 C7, as ma_nguon-mau's doc 19, rewritten).

- :class:`MdIndex`: an incremental index of the Brain's ``.md`` notes (frontmatter, tags and
  ``- [ ]`` tasks with the obsidian-tasks date and priority marks) for the ``dataview`` and
  ``tasks`` blocks the web runs. Only files whose (mtime, size) changed are parsed again; the
  ETag lets the browser skip an unchanged index. Hidden folders, files over 1 MB and tasks
  inside code fences are left out; at most 20,000 notes.
- :func:`check_task`: tick or untick one task line in its own note (one commit). The line must
  still be a task with the text the page showed; if the note moved, the task is found again by
  its text, and when that is not certain the change is refused (409), never written blindly.
- :func:`add_task`: "+ Việc" appends a task to ``<dashboard folder>/Task Inbox.md``, made on
  the first use only.
- :func:`ensure_journal`: the bullet journal folders and ``Dashboard.md`` of a Brain, made only
  where nothing with that name exists.

Line numbers count the note's body (after the frontmatter), from 1, on both sides.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from eve.brain.notes import split_frontmatter
from eve.brain.store import BrainStore
from eve.core.errors import ConflictError, EveError, NotFoundError

TASK_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+\[( |x|X)\]\s+(.*)$")
TAG_RE = re.compile(r"(?<![\w#])#([^\W\d_][\w\-/]*)", re.UNICODE)
CREATED = "\u2795"  # heavy plus sign: obsidian-tasks' "created" date
DATE_KEYS = {"📅": "due", "⏳": "scheduled", "🛫": "start", "✅": "done", CREATED: "created"}
PRIORITY = {"🔺": 0, "⏫": 1, "🔼": 2, "🔽": 4, "⏬": 5}
FIELD_RE = re.compile("(📅|⏳|🛫|✅|" + CREATED + r")\s*(\d{4}-\d{2}-\d{2})")
# Starts only at the first space of a run, so a long run of spaces is not tried at every
# position (that was quadratic).
DONE_RE = re.compile(r"(?<![ \t])[ \t]*✅[ \t]*\d{4}-\d{2}-\d{2}")
#: A task with one of these marks gets "✅ <date>" when ticked (obsidian-tasks).
DATED = re.compile(r"[📅⏳🛫🔁]")
INDEX_CAP = 20_000
#: Tasks read from one note, and in one answer of the index (the rest is left out, "capped").
TASKS_PER_NOTE = 2_000
TASKS_TOTAL = 50_000
#: Frontmatter larger than this (as JSON) is not put in the index.
FRONTMATTER_MAX = 20_000
NOTE_MAX_BYTES = 1_000_000
SKIP_DIRS = {"node_modules", "__pycache__"}
DASHBOARD_RE = re.compile(r"^(\d+\s*[-_.]\s*)?dashboard$", re.IGNORECASE)
DASHBOARD_DEFAULT = "00 - Dashboard"
#: The bullet journal folders: (how an existing one is recognised, the name a new one gets).
JOURNAL = (
    (DASHBOARD_RE, DASHBOARD_DEFAULT),
    (re.compile(r"^(\d+\s*[-_.]\s*)?daily(\s*log)?$", re.IGNORECASE), "01 - Daily Log"),
    (re.compile(r"^(\d+\s*[-_.]\s*)?weekly(\s*log)?$", re.IGNORECASE), "02 - Weekly Log"),
    (re.compile(r"^(\d+\s*[-_.]\s*)?monthly(\s*log)?$", re.IGNORECASE), "03 - Monthly Log"),
    (re.compile(r"^(\d+\s*[-_.]\s*)?future(\s*log)?$", re.IGNORECASE), "04 - Future Log"),
)
DASHBOARD_SEED = (
    "# Dashboard\n\n"
    "## 🔴 Nhiệm vụ quá hạn\n\n"
    "```tasks\nnot done\ndue before today\nsort by due\nlimit 20\n```\n\n"
    "## 🟡 Nhiệm vụ hôm nay\n\n"
    "```tasks\nnot done\ndue today\n```\n\n"
    "## 🟢 Sắp tới\n\n"
    "```tasks\nnot done\ndue after today\nsort by due\nlimit 20\n```\n\n"
    "## 📥 Chưa có hạn\n\n"
    "```tasks\nnot done\nno due date\nlimit 20\n```\n"
)
INBOX_SEED = "# Task Inbox\n\nViệc thêm nhanh từ khối việc, chuyển về đúng sổ khi rảnh.\n"


def task_fields(text: str) -> tuple[str, dict[str, Any]]:
    """The task text without its marks, and the marks: dates and priority (3 when none)."""
    fields: dict[str, Any] = {"priority": 3}

    def take(m: re.Match[str]) -> str:
        fields[DATE_KEYS[m.group(1)]] = m.group(2)
        return ""

    clean = FIELD_RE.sub(take, text)
    for mark, level in PRIORITY.items():
        if mark in clean:
            fields["priority"] = level
            clean = clean.replace(mark, "")
    return " ".join(clean.split()), fields


def _plain(value: Any) -> Any:
    """A frontmatter value the page can read as JSON (dates become ISO text)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None  # ``.nan`` and ``.inf``: JSON has no such numbers
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def scan(text: str) -> tuple[dict[str, Any], list[str], list[dict[str, Any]]]:
    """(frontmatter, tags, tasks) of one note. Lines inside code fences are skipped."""
    meta, body = split_frontmatter(text)
    frontmatter = _plain(meta) if isinstance(meta, dict) else {}
    if len(json.dumps(frontmatter, ensure_ascii=False, default=str)) > FRONTMATTER_MAX:
        frontmatter = {}
    tags: set[str] = set()
    raw_tags = frontmatter.get("tags") or frontmatter.get("tag")
    if isinstance(raw_tags, str):
        raw_tags = [t for t in re.split(r"[,\s]+", raw_tags) if t]
    if isinstance(raw_tags, list):
        tags.update("#" + str(t).lstrip("#") for t in raw_tags if str(t).strip("#"))
    tasks: list[dict[str, Any]] = []
    fence = False
    for i, line in enumerate(body.split("\n")):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        tags.update("#" + m.group(1) for m in TAG_RE.finditer(line))
        found = TASK_RE.match(line) if len(tasks) < TASKS_PER_NOTE else None
        if found:
            raw = found.group(4).rstrip("\r").strip()
            clean, fields = task_fields(raw)
            task = {
                "line": i + 1,
                "raw": line.rstrip("\r").strip(),
                "text": clean,
                "checked": found.group(3).lower() == "x",
                "tags": ["#" + m.group(1) for m in TAG_RE.finditer(raw)],
            }
            task.update(fields)
            tasks.append(task)
    return frontmatter, sorted(tags), tasks


@dataclass
class _Cached:
    mtime: float
    size: int
    entry: dict[str, Any]


class MdIndex:
    """The notes index of one Brain, kept in memory and refreshed file by file."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._cache: dict[str, _Cached] = {}
        self._lock = threading.Lock()

    def _bases(self, prefixes: list[str]) -> list[Path]:
        root = self.root.resolve()
        if not prefixes:
            return [root]
        bases: list[Path] = []
        for prefix in prefixes:
            if any(part.startswith(".") for part in Path(prefix).parts):
                continue
            cand = (root / prefix).resolve()
            if (cand == root or root in cand.parents) and cand.is_dir() and not cand.is_symlink():
                bases.append(cand)
        return bases

    def collect(self, prefixes: list[str]) -> tuple[list[dict[str, Any]], str, bool]:
        """(notes, etag, capped) under ``prefixes`` (folders of the Brain; empty = all)."""
        root = self.root.resolve()
        seen: dict[str, tuple[float, int]] = {}
        capped = False
        for base in self._bases(prefixes):
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [
                    d
                    for d in dirnames
                    if not d.startswith(".")
                    and d not in SKIP_DIRS
                    and not (Path(dirpath) / d).is_symlink()
                ]
                for name in filenames:
                    if not name.lower().endswith(".md") or name.startswith("."):
                        continue
                    if len(seen) >= INDEX_CAP:
                        capped = True
                        break
                    full = Path(dirpath) / name
                    if full.is_symlink():
                        continue
                    try:
                        st = full.stat()
                    except OSError:
                        continue
                    if st.st_size > NOTE_MAX_BYTES:
                        continue
                    seen[full.relative_to(root).as_posix()] = (st.st_mtime, st.st_size)
        digest = hashlib.sha256()
        digest.update("|".join(sorted(prefixes)).encode())
        for rel in sorted(seen):
            digest.update(f"\n{rel}\x00{seen[rel][0]!r}\x00{seen[rel][1]}".encode())
        etag = f'"{digest.hexdigest()[:32]}"'
        out: list[dict[str, Any]] = []
        total = 0
        with self._lock:
            for rel in sorted(seen):
                mtime, size = seen[rel]
                hit = self._cache.get(rel)
                if hit is None or hit.mtime != mtime or hit.size != size:
                    try:
                        text = (root / rel).read_text(encoding="utf-8", errors="ignore")
                    except (OSError, ValueError):
                        continue
                    frontmatter, tags, tasks = scan(text)
                    folder, _, name = rel.rpartition("/")
                    hit = _Cached(
                        mtime,
                        size,
                        {
                            "path": rel,
                            "name": name,
                            "folder": folder,
                            "mtime": mtime,
                            "fm": frontmatter,
                            "tags": tags,
                            "tasks": tasks,
                        },
                    )
                    self._cache[rel] = hit
                entry = hit.entry
                if total + len(entry["tasks"]) > TASKS_TOTAL:
                    capped = True
                    entry = {**entry, "tasks": entry["tasks"][: max(0, TASKS_TOTAL - total)]}
                total += len(entry["tasks"])
                out.append(entry)
            if not prefixes:  # only a walk of the whole Brain knows which notes are gone
                for rel in [r for r in self._cache if r not in seen]:
                    self._cache.pop(rel, None)
        return out, etag, capped


_INDEXES: dict[str, MdIndex] = {}
_INDEXES_LOCK = threading.Lock()


def index_of(root: Path) -> MdIndex:
    key = str(root.resolve())
    with _INDEXES_LOCK:
        found = _INDEXES.get(key)
        if found is None:
            found = _INDEXES[key] = MdIndex(root)
        return found


def _md_path(path: str) -> str:
    if not path.lower().endswith(".md"):
        raise EveError("tasks live in .md notes")
    return path


def check_task(
    store: BrainStore,
    path: str,
    line: int,
    checked: bool,
    *,
    expect: str,
    today: date,
    actor: str,
) -> dict[str, Any]:
    """Tick (``checked``) or untick one task line of a note, as one commit."""
    _md_path(path)
    if not store.exists(path):
        raise NotFoundError("note not found")
    note = store.read(path)
    lines = note.body.split("\n")
    want = " ".join((expect or "").split())
    idx: int | None = None

    def same(text: str) -> bool:
        return not want or " ".join(text.split()) == want

    if 1 <= line <= len(lines) and TASK_RE.match(lines[line - 1]) and same(lines[line - 1]):
        idx = line - 1
    elif want:
        hits = [i for i, x in enumerate(lines) if TASK_RE.match(x) and same(x)]
        if len(hits) == 1:
            idx = hits[0]
    if idx is None:
        raise ConflictError("the note changed; reload it, then tick again", path=path)
    found = TASK_RE.match(lines[idx])
    if found is None:  # pragma: no cover - idx always points at a task line
        raise ConflictError("the note changed; reload it, then tick again", path=path)
    cr = "\r" if lines[idx].endswith("\r") else ""
    body = found.group(4).rstrip("\r")
    if checked:
        if DATED.search(body) and "✅" not in body:
            body = f"{body.rstrip()} ✅ {today.isoformat()}"
    else:
        body = DONE_RE.sub("", body).rstrip()
    mark = "x" if checked else " "
    lines[idx] = f"{found.group(1)}{found.group(2)} [{mark}] {body}{cr}"
    result = store.write(
        note.path,
        "\n".join(lines),
        note.frontmatter,
        actor=actor,
        base_hash=note.content_hash,
        message=f"eve: {'tick' if checked else 'untick'} task in {note.path} ({actor})",
    )
    return {
        "path": note.path,
        "line": idx + 1,
        "raw": lines[idx].rstrip("\r").strip(),
        "checked": checked,
        "commit": result.commit,
    }


def dashboard_folder(root: Path) -> str:
    """The Brain's top-level dashboard folder ("00 - Dashboard", "Dashboard"...), or the default
    name when there is none."""
    try:
        names = sorted(p.name for p in root.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        names = []
    hits = [n for n in names if DASHBOARD_RE.match(n.strip())]
    if DASHBOARD_DEFAULT in hits:
        return DASHBOARD_DEFAULT
    return hits[0] if hits else DASHBOARD_DEFAULT


def add_task(
    store: BrainStore, text: str, *, due: str = "", path: str = "", actor: str
) -> dict[str, Any]:
    """ "+ Việc": add "- [ ] text" (with "📅 due") at the end of a note; by default the
    Task Inbox of the dashboard folder, made on the first use."""
    text = " ".join((text or "").split())[:500]
    if not text:
        raise EveError("the task text is empty")
    target = path.strip().strip("/") if path else f"{dashboard_folder(store.root)}/Task Inbox.md"
    _md_path(target)
    line = f"- [ ] {text}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", (due or "").strip()) and "📅" not in text:
        line += f" 📅 {due.strip()}"
    if store.exists(target):
        note = store.read(target)
        body = note.body.rstrip("\n")
        body = f"{body}\n{line}\n" if body.strip() else f"{line}\n"
        result = store.write(
            note.path,
            body,
            note.frontmatter,
            actor=actor,
            base_hash=note.content_hash,
            message=f"eve: add task to {note.path} ({actor})",
        )
    else:
        result = store.write(
            target,
            f"{INBOX_SEED}\n{line}\n",
            {},
            actor=actor,
            create_only=True,
            message=f"eve: add task to {target} ({actor})",
        )
    return {"path": result.note.path, "raw": line, "commit": result.commit}


def journal_missing(root: Path) -> list[str]:
    """Paths :func:`ensure_journal` would create: a bullet journal folder whose kind has no
    folder yet (any spelling), and ``Dashboard.md`` in the dashboard folder when missing."""
    try:
        names = [p.name for p in root.iterdir() if p.is_dir() and not p.is_symlink()]
    except OSError:
        names = []
    out: list[str] = []
    for pattern, default in JOURNAL:
        if not any(pattern.match(n.strip()) for n in names):
            out.append(f"{default}/.gitkeep")
    dash = dashboard_folder(root)
    if not (root / dash / "Dashboard.md").exists():
        out.append(f"{dash}/Dashboard.md")
    return out


def ensure_journal(root: Path) -> list[str]:
    """Create what :func:`journal_missing` names (the caller commits). Never overwrites."""
    made: list[str] = []
    for rel in journal_missing(root):
        full = root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        if full.exists():
            continue
        if rel.endswith("Dashboard.md"):
            full.write_text(DASHBOARD_SEED, encoding="utf-8", newline="\n")
        else:
            full.touch()
        made.append(rel)
    return made
