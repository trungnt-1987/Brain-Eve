# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Open an existing server folder as the notes of a new Brain (PR 2b-2, round 8 M1-M3).

* Only subfolders of ``EVE_BRAIN_OPEN_ROOTS`` can be opened (M2). The list is server
  configuration: nobody can widen it from the browser, and an empty list turns the feature
  off. The browser addresses a root by its position and a folder by its path relative to it;
  it never sees or sends a server path.
* The folder is used in place (M1): edits in Eve and outside (Obsidian, Syncthing) see each
  other. Eve keeps the Brain's database and key under ``brains/<id>/`` as usual and makes the
  folder a git repository, like every vault. Only the owner may read it (mode 700).
* Deleting the Brain leaves the folder and its notes where they are (M3).
* A folder cannot be opened twice, nor inside or around another Brain's notes, nor around
  Eve's own data, keys or backups.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from eve.core.config import Settings
from eve.core.errors import ConflictError, EveError, NotFoundError

MAX_LISTED = 500
_COUNT_LIMIT = 5000


class OpenFolderOffError(NotFoundError):
    """``EVE_BRAIN_OPEN_ROOTS`` is empty: opening a server folder is off."""

    code = "open_folder_off"


class FolderRefusedError(EveError):
    """The folder cannot become a Brain's notes."""

    status_code = 400
    code = "folder_refused"


class FolderTakenError(ConflictError):
    """Another Brain already uses this folder, or one inside or around it."""

    code = "folder_taken"


@dataclass(frozen=True)
class FolderEntry:
    name: str
    notes: int
    #: More notes than were counted (the count stopped at the limit).
    more: bool


@dataclass(frozen=True)
class FolderListing:
    roots: list[str]
    root: int
    path: str
    folders: list[FolderEntry]
    #: Markdown notes in this folder and below it.
    notes: int
    more: bool = False


def roots(settings: Settings) -> list[Path]:
    """Allowed roots that exist, resolved (links followed once, here, by the server)."""
    out: list[Path] = []
    for raw in settings.brain_open_roots:
        try:
            path = Path(raw).resolve(strict=True)
        except OSError:
            continue
        if path.is_dir():
            out.append(path)
    return out


def _root(settings: Settings, index: int) -> Path:
    found = roots(settings)
    if not found:
        raise OpenFolderOffError("opening a server folder is off (EVE_BRAIN_OPEN_ROOTS)")
    if not 0 <= index < len(found):
        raise NotFoundError("no such folder")
    return found[index]


def _clean_rel(rel: str) -> PurePosixPath:
    text = rel.replace("\\", "/").strip().strip("/")
    pure = PurePosixPath(text)
    if pure.is_absolute() or len(text) > 400 or "\x00" in text:
        raise FolderRefusedError("invalid folder path")
    if any(p in {"..", "."} or p.startswith(".") for p in pure.parts):
        raise FolderRefusedError("hidden folders and '..' are not allowed")
    return pure


def resolve(settings: Settings, index: int, rel: str) -> Path:
    """The real folder for ``rel`` under root ``index``. No link may lead outside the root."""
    root = _root(settings, index)
    pure = _clean_rel(rel)
    candidate = root.joinpath(*pure.parts)
    try:
        real = candidate.resolve(strict=True)
    except OSError as exc:
        raise NotFoundError("no such folder") from exc
    if real != candidate or (real != root and root not in real.parents):
        raise FolderRefusedError("links are not allowed in the folder path")
    if not real.is_dir():
        raise NotFoundError("no such folder")
    return real


def _count_notes(folder: Path) -> tuple[int, bool]:
    count = seen = 0
    for _dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            seen += 1
            if name.lower().endswith(".md"):
                count += 1
            if seen >= _COUNT_LIMIT:
                return count, True
    return count, False


def browse(settings: Settings, index: int, rel: str) -> FolderListing:
    """Subfolders of one folder (no files, no hidden folders), for the folder picker."""
    found = roots(settings)
    folder = resolve(settings, index, rel)
    entries: list[FolderEntry] = []
    with os.scandir(folder) as it:
        for entry in sorted(it, key=lambda e: e.name.casefold()):
            if entry.name.startswith(".") or not entry.is_dir(follow_symlinks=False):
                continue
            notes, more = _count_notes(Path(entry.path))
            entries.append(FolderEntry(entry.name, notes, more))
            if len(entries) >= MAX_LISTED:
                break
    here, more = _count_notes(folder)
    return FolderListing(
        roots=[r.name or str(i + 1) for i, r in enumerate(found)],
        root=index,
        path=_clean_rel(rel).as_posix() if rel.strip("/ ") else "",
        folders=entries,
        notes=here,
        more=more,
    )


def _overlaps(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def check_free(settings: Settings, folder: Path, others: list[Path]) -> None:
    """Refuse a folder Eve already uses for something else (round 8 M1).

    ``others`` are the notes folders of every Brain, the trash included.
    """
    own = [
        settings.data_dir,
        settings.resolved_master_key_file.parent,
        settings.resolved_backup_dir,
    ]
    for path in own:
        try:
            real = path.resolve()
        except OSError:  # pragma: no cover
            continue
        if _overlaps(folder, real):
            raise FolderRefusedError("this folder holds Eve's own data, keys or backups")
    for other in others:
        try:
            real = other.resolve()
        except OSError:  # pragma: no cover
            continue
        if _overlaps(folder, real):
            raise FolderTakenError("another Brain already uses this folder or one inside it")
    if not os.access(folder, os.R_OK | os.W_OK | os.X_OK):
        raise FolderRefusedError("Eve cannot read and write this folder")
