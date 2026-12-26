# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Brain files: write the .zip of an export, check and unpack the .zip of an import (2b-2).

A Brain file made by Eve::

    eve-brain.json     what the file is: {"format": "eve-brain", "version": 1, "kind": ...}
    vault/...          the notes folder (no .git, no hidden files, only the types below)
    projects.json      projects and their knowledge documents (round 8 Z1)
    learned.json       what "Eve đã học" lists (the notes themselves are in vault/memory/)
    brain.db           "Toàn bộ" only: the Brain's database without any secret
    mcp_servers.json   "Toàn bộ" only: external MCP servers without env or header values

A .zip without ``eve-brain.json`` is read as a folder of Markdown notes, for example an
Obsidian vault (round 8 Z3).

Everything in an uploaded file is untrusted (ISO 27001 A.8.7):

* a name that is absolute, has ``..``, a drive letter or a NUL byte, or a member that is a
  link, makes the whole file refused (zip-slip);
* only the file types of :data:`ALLOWED` are unpacked, and in the folder of a skill the files a
  skill may carry; hidden files and folders (``.git``, ``.obsidian`` with its plugins, ``.env``),
  programs and other scripts are skipped and listed;
* sizes are checked against the limits before a byte is written, and again while unpacking
  (a member cannot give more bytes than it announced, and very high compression is refused).
"""

from __future__ import annotations

import contextlib
import errno
import json
import lzma
import os
import stat
import struct
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from eve import __version__
from eve.core import hostos
from eve.core.errors import EveError
from eve.skills.store import IMPORT_SUFFIXES as SKILL_SUFFIXES

MANIFEST = "eve-brain.json"
FORMAT = "eve-brain"
VERSION = 1
VAULT = "vault/"
PROJECTS = "projects.json"
LEARNED = "learned.json"
MCP_SERVERS = "mcp_servers.json"
DATABASE = "brain.db"
KINDS = ("knowledge", "full")

#: Pictures, sound and video beside the notes; Eve shows or downloads them, nothing runs them.
MEDIA: frozenset[str] = frozenset(
    {
        "png", "jpg", "jpeg", "gif", "webp", "bmp", "avif", "ico", "heic", "svg",
        "mp3", "wav", "m4a", "aac", "ogg", "oga", "opus", "flac",
        "mp4", "m4v", "webm", "mov", "mkv",
    }
)  # fmt: skip
#: File types a Brain file may carry into the notes folder. Everything else is skipped.
ALLOWED: frozenset[str] = MEDIA | frozenset(
    {
        "md", "markdown", "txt", "csv", "tsv", "canvas",
        "pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp",
    }
)  # fmt: skip
#: Hidden files of Eve, git and the system: made again where they are needed, never missed.
_OWN_HIDDEN = frozenset({".git", ".gitignore", ".gitkeep", ".trash", ".DS_Store"})
MAX_FILES = 200_000
#: A member that shrank more than this is refused (zip bomb), above 1 MiB.
MAX_RATIO = 200
MAX_JSON = 64 * 1024 * 1024
#: What reading a .zip somebody else wrote may raise when its bytes are not what they say.
_DAMAGED = (
    zipfile.BadZipFile,
    zlib.error,
    lzma.LZMAError,
    struct.error,
    EOFError,
    OverflowError,
    RuntimeError,  # also NotImplementedError and RecursionError
    ValueError,
)
#: What the disk says to names of a file that cannot stand beside each other.
_BAD_NAMES = frozenset(
    {errno.EEXIST, errno.ENOTDIR, errno.EISDIR, errno.ENAMETOOLONG, errno.EINVAL, errno.EILSEQ}
)
_COPY = 1 << 20


class BadBundleError(EveError):
    """The uploaded file is not a Brain file Eve can read, or it breaks a safety rule."""

    status_code = 400
    code = "bad_file"


class NewerBundleError(BadBundleError):
    """A Brain file written by a later version of Eve: nothing is wrong with the file."""

    code = "newer_eve"


def allowed(rel: str) -> bool:
    """Whether a vault-relative path may travel in a Brain file."""
    parts = PurePosixPath(rel).parts
    if not parts or any(
        p.startswith(".") or p in {"", ".."} or not hostos.plain_name(p) for p in parts
    ):
        return False
    if len(rel) > 400 or _long_name(rel):
        return False
    suffix = PurePosixPath(rel).suffix.lower()
    if parts[0] == "skills" and len(parts) > 2 and suffix in SKILL_SUFFIXES:
        return True  # scripts too: the skill arrives switched off (eve.brains.transfer)
    return suffix.lstrip(".") in ALLOWED


def _long_name(rel: str) -> bool:
    """Whether a name in ``rel`` is longer than a disk takes."""
    return any(len(part.encode("utf-8", "replace")) > 255 for part in rel.split("/"))


# ----------------------------------------------------------------------------------- export
def vault_files(
    vault_dir: Path, *, skip_dirs: Iterable[str] = (), left_out: list[str] | None = None
) -> Iterator[tuple[Path, str]]:
    """Files of the notes folder that go into an export, with their vault-relative path.

    Links are not followed; hidden folders are not entered. ``skip_dirs`` are vault-relative
    folders left out (the folders of projects in the project trash). ``left_out`` gets every
    other file and hidden folder that stays behind, so the owner can be told (QA2-18).
    """
    missed = [] if left_out is None else left_out
    skip = {s.strip("/") for s in skip_dirs}
    if not vault_dir.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(vault_dir, followlinks=False):
        here = Path(dirpath)
        rel_dir = here.relative_to(vault_dir).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir
        prefix = f"{rel_dir}/" if rel_dir else ""
        missed += [
            f"{prefix}{d}/" for d in sorted(dirnames) if d.startswith(".") and d not in _OWN_HIDDEN
        ]
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and f"{prefix}{d}" not in skip
        )
        for name in sorted(filenames):
            full = here / name
            rel = f"{prefix}{name}"
            if full.is_symlink() or not full.is_file() or not allowed(rel):
                if name not in _OWN_HIDDEN:
                    missed.append(rel)
                continue
            yield full, rel


def write_zip(
    target: Path,
    *,
    kind: str,
    label: str,
    vault: Iterable[tuple[Path, str]],
    documents: dict[str, Any],
    database: Path | None = None,
) -> dict[str, Any]:
    """Write a Brain file. ``documents`` are JSON members (projects.json...). Returns the
    manifest."""
    manifest: dict[str, Any] = {
        "format": FORMAT,
        "version": VERSION,
        "kind": kind,
        "label": label,
        "eve_version": __version__,
    }
    fd = hostos.open_fd(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    count = 0
    with (
        os.fdopen(fd, "wb") as raw,
        zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf,
    ):
        for source, rel in vault:
            # Sound and video are packed already: another round costs time and saves nothing.
            packed = source.suffix.lower().lstrip(".") in MEDIA - {"svg", "bmp", "wav"}
            zf.write(source, VAULT + rel, zipfile.ZIP_STORED if packed else None)
            count += 1
        for name, value in documents.items():
            zf.writestr(name, json.dumps(value, ensure_ascii=False, indent=1, default=str))
        if database is not None:
            zf.write(database, DATABASE)
        manifest["files"] = count
        zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
    return manifest


# ----------------------------------------------------------------------------------- import
@dataclass
class Inspection:
    """What a checked .zip holds and how to unpack it."""

    #: ``knowledge``, ``full`` (Eve files) or ``notes`` (a plain Markdown .zip).
    kind: str
    manifest: dict[str, Any]
    #: (member of the .zip, vault-relative path) of every file to unpack. The member itself, not
    #: its name: a .zip may hold two of the same name.
    vault: list[tuple[zipfile.ZipInfo, str]] = field(default_factory=list)
    #: Canonical name -> member (``./a.md`` and ``a//b.md`` happen).
    members: dict[str, zipfile.ZipInfo] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    has_database: bool = False
    total: int = 0

    @property
    def label(self) -> str:
        value = self.manifest.get("label")
        return value if isinstance(value, str) else ""


def _member_name(info: zipfile.ZipInfo) -> str:
    """Canonical member name, or :class:`BadBundleError` for anything that could escape."""
    name = info.filename
    if not info.flag_bits & 0x800:
        # No UTF-8 flag: zipfile read the name as cp437. Info-ZIP on Linux and macOS (``zip -r``)
        # writes UTF-8 names without the flag, so Vietnamese names came out garbled (RC-N02).
        with contextlib.suppress(UnicodeError):
            name = name.encode("cp437").decode("utf-8")
    if "\x00" in name or "\\" in name or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        raise BadBundleError("the file has an unsafe path", member=name[:200])
    parts = PurePosixPath(name).parts
    if any(p == ".." for p in parts):
        raise BadBundleError("the file has an unsafe path", member=name[:200])
    mode = (info.external_attr >> 16) & 0o170000
    if mode and mode not in (stat.S_IFREG, stat.S_IFDIR):
        raise BadBundleError("the file holds a link or a device", member=name[:200])
    return "/".join(p for p in parts if p not in {"", "."})


def _common_folder(names: list[str]) -> str:
    """The one top folder every file of a plain .zip sits in (``Vault/``), or ""."""
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) == 1 and all("/" in n for n in names):
        return next(iter(tops)) + "/"
    return ""


def inspect(path: Path, *, sealed: bool, max_bytes: int) -> Inspection:
    """Check every member of the .zip at ``path`` before anything is unpacked.

    ``sealed`` says the .zip came out of a password-sealed file: only those may be "Toàn bộ"
    (Eve never writes a plain one). ``max_bytes`` caps the unpacked size.
    """
    try:
        zf = zipfile.ZipFile(path)
    except (*_DAMAGED, OSError) as exc:
        raise BadBundleError("this is not a .zip file") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise BadBundleError("the file holds too many entries", max=MAX_FILES)
        files: list[tuple[str, zipfile.ZipInfo]] = []
        members: dict[str, zipfile.ZipInfo] = {}
        doubles: list[str] = []
        for info in infos:
            name = _member_name(info)
            if info.is_dir() or not name or name.startswith("__MACOSX/"):
                continue
            if name in members:  # the same canonical name twice: keep the first
                doubles.append(name)
                continue
            members[name] = info
            if info.flag_bits & 0x1:
                raise BadBundleError("password-protected .zip files are not supported")
            if info.file_size > _COPY and info.file_size > MAX_RATIO * max(info.compress_size, 1):
                raise BadBundleError("a member is compressed too much", member=name[:200])
            files.append((name, info))
        names = set(members)
        if MANIFEST in names:
            manifest = _read_json(zf, members[MANIFEST])
            kind = manifest.get("kind")
            if manifest.get("format") != FORMAT or kind not in KINDS:
                raise BadBundleError("unknown Brain file format")
            if not isinstance(manifest.get("version"), int):
                raise BadBundleError("unknown Brain file format")
            if manifest["version"] > VERSION:
                raise NewerBundleError("this Brain file is from a newer Eve", version=VERSION)
            if kind == "full" and not sealed:
                raise BadBundleError("a full Brain file must be sealed with a password")
            prefix = VAULT
        else:
            kind, manifest = "notes", {}
            prefix = _common_folder(sorted(names))
        report = Inspection(kind=kind, manifest=manifest, members=members, skipped=doubles)
        for name, info in files:
            if kind == "full" and name == DATABASE:
                report.has_database = True
                report.total += info.file_size
                continue
            if kind != "notes" and name in {MANIFEST, PROJECTS, LEARNED, MCP_SERVERS}:
                continue
            if not name.startswith(prefix):
                report.skipped.append(name)
                continue
            rel = name[len(prefix) :]
            if not allowed(rel):
                report.skipped.append(name)
                continue
            report.vault.append((info, rel))
            report.total += info.file_size
        if report.total > max_bytes:
            raise BadBundleError("the unpacked Brain is larger than allowed", max=max_bytes)
        if kind == "full" and not report.has_database:
            raise BadBundleError("the Brain file has no database")
        if kind == "notes" and not any(r.lower().endswith(".md") for _, r in report.vault):
            raise BadBundleError("the .zip has no Markdown note")
        return report


def _read_json(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> dict[str, Any]:
    """The JSON object stored in one member."""
    name = info.filename[:200]
    if info.file_size > MAX_JSON:
        raise BadBundleError("a description file is too large", member=name)
    try:
        value = json.loads(zf.read(info))
    except _DAMAGED as exc:
        raise BadBundleError("a description file is damaged", member=name) from exc
    if not isinstance(value, dict):
        raise BadBundleError("a description file is damaged", member=name)
    return value


def read_document(path: Path, report: Inspection, name: str) -> dict[str, Any]:
    """One JSON member (projects.json...), or ``{}`` when the file has none."""
    stored = report.members.get(name)
    if stored is None:
        return {}
    with zipfile.ZipFile(path) as zf:
        return _read_json(zf, stored)


def _copy(source: Any, target: Path, limit: int) -> None:
    fd = hostos.open_fd(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    written = 0
    with os.fdopen(fd, "wb") as out:
        while block := source.read(_COPY):
            written += len(block)
            if written > limit:
                raise BadBundleError("a member is larger than it says")
            out.write(block)


def extract(path: Path, report: Inspection, vault_dir: Path, database: Path | None) -> None:
    """Unpack the checked members: notes into ``vault_dir``, the database to ``database``.

    Files are written owner-only and never executable; folders are created inside
    ``vault_dir`` only (the names were checked by :func:`inspect`, and each target is
    checked again against the resolved folder).
    """
    vault_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = vault_dir.resolve()
    with zipfile.ZipFile(path) as zf:
        for info, rel in report.vault:
            target = (vault_dir / rel).resolve()
            if root not in target.parents:
                raise BadBundleError("the file has an unsafe path", member=rel[:200])
            with _readable(rel):
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if target.is_file():  # one name in two spellings (Windows): keep the first
                    continue
                with zf.open(info) as source:
                    _copy(source, target, info.file_size)
        if database is not None and report.has_database:
            info = report.members[DATABASE]
            with _readable(DATABASE), zf.open(info) as source:
                _copy(source, database, info.file_size)


@contextlib.contextmanager
def _readable(name: str) -> Iterator[None]:
    """A member that cannot be read or written as it says makes the file a bad one; a full disk
    does not."""
    try:
        yield
    except _DAMAGED as exc:
        raise BadBundleError("a member is damaged", member=name[:200]) from exc
    except OSError as exc:
        # bz2 says a damaged member with an OSError that has no number.
        if exc.errno is not None and exc.errno not in _BAD_NAMES:
            raise
        raise BadBundleError("a member cannot be written", member=name[:200]) from exc
