# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Loops: one note per loop, ``loops/<slug>.md`` (v0.0.3 C8, as in ma_nguon-mau).

The frontmatter holds ``name``, ``enabled`` (a loop made on the page or by a chat starts OFF:
the owner reads it, then switches it on), ``mode`` (``suggest`` "Đề xuất": read only, ``draft``
"Tự làm": may write notes, never acts outside, ``full`` "Toàn quyền": every connected tool;
``suggest`` by default, V2), ``interval_minutes`` (5 at least, 120 by default) and the advanced
fields the page leaves to the note: ``quiet_hours`` (``23-07``), ``max_runs_per_day`` (0 = no
cap), ``notify`` (false = no notice per round), ``provider`` and ``model``. The body is the task
of every round. Run state lives in the database (:mod:`eve.loops.models`).
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from eve.agents.store import SLUG, check_slug
from eve.brain.notes import render_note, split_frontmatter
from eve.brain.store import BrainStore
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.learning.extract import slugify

FOLDER = "loops"
NAME_MAX = 80
TASK_MAX = 6000
MIN_INTERVAL = 5
MAX_INTERVAL = 7 * 24 * 60
DEFAULT_INTERVAL = 120
MAX_LOOPS = 100
_QUIET = re.compile(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$")


class LoopMode(StrEnum):
    """What a round may do (the three buttons of the form)."""

    SUGGEST = "suggest"
    DRAFT = "draft"
    FULL = "full"


class InvalidLoopError(EveError):
    """A loop cannot be saved as given."""

    code = "invalid_loop"
    status_code = 422


@dataclass(frozen=True)
class Loop:
    slug: str
    name: str
    task: str
    enabled: bool
    mode: LoopMode
    interval_minutes: int
    quiet_hours: tuple[int, int] | None
    max_runs_per_day: int
    notify: bool
    provider: str
    model: str
    path: str
    content_hash: str
    #: Written from a guarded chat: its task is third-party text (SR-01).
    untrusted: bool = False
    #: The note could not be read as a loop (shown, never run).
    broken: str = ""


def _bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "yes", "on", "1", "bat", "bật")


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):  # OverflowError: ``.inf``
        return default


def parse_quiet(value: Any) -> tuple[int, int] | None:
    """``23-07`` as (23, 7); whole hours only, as in ma_nguon-mau."""
    if value is None or value == "":
        return None
    match = _QUIET.match(str(value))
    if not match:
        return None
    start, end = int(match.group(1)), int(match.group(2))
    if not (0 <= start <= 23 and 0 <= end <= 23) or start == end:
        return None
    return start, end


def in_quiet(hours: tuple[int, int] | None, hour: int) -> bool:
    """Whether ``hour`` (local) falls in the quiet hours (which may wrap past midnight)."""
    if hours is None:
        return False
    start, end = hours
    return start <= hour < end if start < end else hour >= start or hour < end


def _mode(value: Any) -> LoopMode:
    try:
        return LoopMode(str(value or "").strip().lower())
    except ValueError:
        return LoopMode.SUGGEST


def parse_loop(slug: str, frontmatter: dict[str, Any], body: str, path: str, hash_: str) -> Loop:
    name = str(frontmatter.get("name") or slug).strip()[:NAME_MAX] or slug
    task = body.strip()[:TASK_MAX]
    return Loop(
        slug=slug,
        name=name,
        task=task,
        enabled=_bool(frontmatter.get("enabled"), False),
        mode=_mode(frontmatter.get("mode")),
        interval_minutes=_int(
            frontmatter.get("interval_minutes"), DEFAULT_INTERVAL, MIN_INTERVAL, MAX_INTERVAL
        ),
        quiet_hours=parse_quiet(frontmatter.get("quiet_hours")),
        max_runs_per_day=_int(frontmatter.get("max_runs_per_day"), 0, 0, 1000),
        notify=_bool(frontmatter.get("notify"), True),
        provider=str(frontmatter.get("provider") or "").strip()[:32],
        model=str(frontmatter.get("model") or "").strip()[:128],
        path=path,
        content_hash=hash_,
        untrusted=bool(frontmatter.get("untrusted")),
        broken="" if task else "Thiếu mô tả nhiệm vụ",
    )


def switched_off(text: str) -> tuple[str, bool]:
    """The note of a loop that came in a file: off, and its task marked as third-party text
    until the owner saves the loop. Also whether it was on."""
    frontmatter, body = split_frontmatter(text)
    was_on = _bool(frontmatter.get("enabled"), False)
    return render_note(frontmatter | {"enabled": False, "untrusted": True}, body), was_on


class LoopStore:
    """The loops of one Brain."""

    def __init__(self, brain: BrainStore) -> None:
        self.brain = brain
        self._lock = threading.Lock()

    def append_log(self, day: str, block: str) -> str:
        """Add one round to ``loops/log/<day>.md``, the daily log of ma_nguon-mau (2C table K4).

        The folder is kept out of git (one commit per round would bury the history)."""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise EveError("invalid day")
        folder = self.brain.root / FOLDER / "log"
        for part in (self.brain.root / FOLDER, folder):
            if part.is_symlink():
                raise EveError("the loop log folder is a link")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{day}.md"
        if path.is_symlink():
            raise EveError("the loop log is a link")
        with self._lock:
            head = "" if path.exists() else f"# Nhật ký việc lặp {day}\n"
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(f"{head}\n{block.rstrip()}\n")
        return f"{FOLDER}/log/{day}.md"

    def all(self) -> list[Loop]:
        found: list[Loop] = []
        base = self.brain.root / FOLDER
        if not base.is_dir() or base.is_symlink():
            return found
        for item in sorted(base.glob("*.md")):
            if item.is_symlink() or not SLUG.match(item.stem):
                continue
            rel = f"{FOLDER}/{item.name}"
            try:
                note = self.brain.read(rel)
            except (EveError, OSError):
                continue
            found.append(parse_loop(item.stem, note.frontmatter, note.body, rel, note.content_hash))
        found.sort(key=lambda lp: lp.name.casefold())
        return found

    def get(self, slug: str) -> Loop:
        check_slug(slug)
        path = f"{FOLDER}/{slug}.md"
        try:
            note = self.brain.read(path)
        except NotFoundError:
            raise NotFoundError("loop not found", slug=slug) from None
        return parse_loop(slug, note.frontmatter, note.body, path, note.content_hash)

    def free_slug(self, name: str) -> str:
        base = slugify(name, 50, empty="viec-lap")
        slug, n = base, 2
        while self.brain.exists(f"{FOLDER}/{slug}.md"):
            slug, n = f"{base}-{n}", n + 1
        return slug

    def find_name(self, name: str) -> Loop | None:
        """The loop with this name (ignoring case and spaces), to refuse a duplicate."""
        want = " ".join(name.split()).casefold()
        return next((lp for lp in self.all() if lp.name.casefold() == want), None)

    def save(
        self,
        slug: str,
        *,
        name: str,
        task: str,
        mode: LoopMode,
        interval_minutes: int,
        actor: str,
        enabled: bool | None = None,
        create_only: bool = False,
        base_hash: str | None = None,
        untrusted: bool | None = None,
        extra: dict[str, Any] | None = None,
    ) -> tuple[str | None, str]:
        """Create or update a loop; the advanced fields already in the note stay as they are.
        Returns the commit and the new content hash."""
        check_slug(slug)
        name = re.sub(r"\s+", " ", name or "").strip()
        if not name:
            raise InvalidLoopError("Nhập tên")
        if len(name) > NAME_MAX:
            raise InvalidLoopError("Tên quá dài")
        if not (task or "").strip():
            raise InvalidLoopError("Nhập mô tả nhiệm vụ (Eve cần biết mỗi vòng làm gì)")
        if len(task) > TASK_MAX:
            raise InvalidLoopError("Mô tả nhiệm vụ quá dài")
        if not MIN_INTERVAL <= interval_minutes <= MAX_INTERVAL:
            interval_minutes = max(MIN_INTERVAL, min(MAX_INTERVAL, interval_minutes))
        path = f"{FOLDER}/{slug}.md"
        with self._lock:
            exists = self.brain.exists(path)
            frontmatter: dict[str, Any] = {}
            if exists:
                if create_only:
                    raise ConflictError("a loop with this name already exists", slug=slug)
                frontmatter = dict(self.brain.read(path).frontmatter)
            elif len(self.all()) >= MAX_LOOPS:
                raise InvalidLoopError(f"Tối đa {MAX_LOOPS} việc lặp mỗi bộ não")
            frontmatter.update(
                {"name": name, "mode": mode.value, "interval_minutes": interval_minutes}
            )
            if enabled is not None:
                frontmatter["enabled"] = enabled
            frontmatter.setdefault("enabled", False)
            for key, value in (extra or {}).items():
                if value is None or value == "":
                    frontmatter.pop(key, None)
                else:
                    frontmatter[key] = value
            if untrusted:
                frontmatter["untrusted"] = True
            elif untrusted is False:
                frontmatter.pop("untrusted", None)
            result = self.brain.write(
                path,
                task.strip() + "\n",
                frontmatter,
                actor=actor,
                base_hash=base_hash,
                message=f"eve: loop {slug} {'update' if exists else 'create'} ({actor})",
                create_only=create_only and not exists,
            )
        return result.commit, result.note.content_hash

    def set_enabled(self, slug: str, on: bool, *, actor: str, base_hash: str | None = None) -> str:
        """Switch a loop on or off; returns the new content hash. ``base_hash``: the note the
        owner saw, refused when it changed since."""
        loop = self.get(slug)
        note = self.brain.read(loop.path)
        frontmatter = dict(note.frontmatter)
        frontmatter["enabled"] = on
        result = self.brain.write(
            loop.path,
            note.body,
            frontmatter,
            actor=actor,
            base_hash=base_hash,
            message=f"eve: loop {slug} {'on' if on else 'off'} ({actor})",
        )
        return result.note.content_hash

    def delete(self, slug: str, *, actor: str) -> str | None:
        loop = self.get(slug)
        return self.brain.delete(loop.path, actor=actor)

    def raw(self, slug: str) -> str:
        """The whole note, to move it to another Brain."""
        loop = self.get(slug)
        note = self.brain.read(loop.path)
        return render_note(note.frontmatter, note.body)

    def put_raw(self, slug: str, text: str, *, actor: str) -> str | None:
        """Write a note moved from another Brain (refused when the slug is taken)."""
        check_slug(slug)
        path = f"{FOLDER}/{slug}.md"
        return self.brain.write_many(
            {path: text}, message=f"eve: loop {slug} moved here ({actor})", create_only=True
        )
