# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""A pack of Eve Store (v0.1.24): one ``.zip`` holding assistants or skills.

Layout (spec 1)::

    eve-pack.json            id, version, kind, tier, license, author (checked against the catalog)
    LICENSE.txt              the licence text of the original author (kept next to the work)
    NOTICE.md                where the text comes from
    agents/<slug>.md         an assistant: front matter (name, role, tags, skills) + prompt
    skills/<slug>/SKILL.md   a skill, with its text files (references, scripts)

The reader is strict: a pack comes from the internet, so the archive is never extracted to
disk. Every entry is read into memory with a size limit, names are checked, links and hidden
files are refused, and only text files of the kinds a skill may carry are accepted.
"""

from __future__ import annotations

import io
import json
import re
import stat
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from eve.brain.notes import split_frontmatter
from eve.core import hostos
from eve.core.errors import EveError
from eve.skills.store import (
    IMPORT_MAX_FILES,
    IMPORT_SUFFIXES,
    SCRIPT_SUFFIXES,
)

SPEC = 1
KINDS = ("agent", "skill")
TIERS = ("data", "code")
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}\Z")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
VERSION = re.compile(r"[0-9]{1,4}(\.[0-9]{1,4}){1,3}\Z")
#: A catalog entry may also point at the zip of a pack; these bound what Eve will unpack.
MAX_ZIP_BYTES = 12_000_000
MAX_UNPACKED_BYTES = 24_000_000
MAX_FILE_BYTES = 1_000_000
MAX_ENTRIES = 2_500
MAX_PACK_ITEMS = 200
FIXED_FILES = ("eve-pack.json", "LICENSE.txt", "NOTICE.md")


class PackError(EveError):
    """A pack is not a valid Eve Store pack."""

    code = "invalid_pack"
    status_code = 422


@dataclass(frozen=True)
class PackAgent:
    slug: str
    name: str
    role: str
    tags: tuple[str, ...]
    skills: tuple[str, ...]
    prompt: str


@dataclass(frozen=True)
class PackSkill:
    slug: str
    name: str
    description: str
    group: str
    body: str
    #: The other text files (path inside the skill folder -> text), LICENSE.txt included.
    files: dict[str, str] = field(default_factory=dict)

    @property
    def scripts(self) -> tuple[str, ...]:
        return tuple(sorted(p for p in self.files if p.lower().endswith(SCRIPT_SUFFIXES)))


@dataclass(frozen=True)
class Pack:
    id: str
    version: str
    kind: str
    tier: str
    license: str
    license_text: str
    notice: str
    agents: tuple[PackAgent, ...] = ()
    skills: tuple[PackSkill, ...] = ()

    @property
    def count(self) -> int:
        return len(self.agents) + len(self.skills)

    def code_files(self) -> list[str]:
        """Every script this pack would put in the Brain (shown on the confirm screen)."""
        return [f"{s.slug}/{p}" for s in self.skills for p in s.scripts]


def _name_ok(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return bool(
        name
        and "\\" not in name
        and not name.startswith("/")
        and len(name) <= 240
        and all(
            p not in ("", ".", "..") and not p.startswith(".") and hostos.plain_name(p)
            for p in parts
        )
        and "\x00" not in name
    )


def _text(raw: bytes, name: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PackError(f"{name} is not UTF-8 text") from exc


#: Characters a reader cannot see: zero-width and direction marks, invisible operators and the
#: Unicode tag block (U+E0000-U+E007F, used to hide text from people but not from a Model).
_HIDDEN_CHARS = r"\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\U000e0000-\U000e007f"
_HIDDEN = re.compile(f"[{_HIDDEN_CHARS}]+")
_CONTROL = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u2028\u2029"  # control characters and line breaks
    + _HIDDEN_CHARS
    + "]+"
)


def _visible(text: str) -> str:
    """Text an assistant or skill reads, without characters the owner cannot see on the confirm
    screen (SEC-05, v0.1.24): what "Xem nội dung" shows is what the Model gets. Scripts are
    left as they are (a regular expression may need such a character) and the viewer marks
    them instead."""
    return _HIDDEN.sub("", text)


def _line(value: Any, limit: int) -> str:
    """One line of plain text: control characters and line breaks become a space (these
    fields end up in the prompt, so a pack cannot start a new line there)."""
    return re.sub(r"\s+", " ", _CONTROL.sub(" ", str(value or ""))).strip()[:limit]


def _strings(value: Any, limit: int) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(t for t in (_line(v, 60) for v in value[:limit]) if t)


def read_pack(data: bytes) -> Pack:
    """Read and check a pack held in memory. Nothing touches the disk. Whatever way the
    archive is broken, the answer is a :class:`PackError`, never a server error."""
    try:
        return _read_pack(data)
    except PackError:
        raise
    except (
        RecursionError,
        zipfile.BadZipFile,
        NotImplementedError,
        RuntimeError,
        zlib.error,
        EOFError,
        ValueError,
        OSError,
    ) as exc:
        raise PackError("the pack is damaged") from exc


def _read_pack(data: bytes) -> Pack:
    if len(data) > MAX_ZIP_BYTES:
        raise PackError("the pack is too large")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PackError("the pack is not a .zip archive") from exc
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise PackError("the pack holds too many files")
    raw: dict[str, bytes] = {}
    total = 0
    for info in infos:
        if info.is_dir():
            continue
        name = info.filename
        if not _name_ok(name) or name in raw:
            raise PackError(f"a file name of the pack is not accepted: {name[:80]}")
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode) or (mode and not stat.S_ISREG(mode)):
            raise PackError(f"links are not accepted in a pack: {name[:80]}")
        if info.flag_bits & 0x1:
            raise PackError("an encrypted pack is not accepted")
        if info.file_size > MAX_FILE_BYTES:
            raise PackError(f"a file of the pack is too large: {name[:80]}")
        total += info.file_size
        if total > MAX_UNPACKED_BYTES:
            raise PackError("the pack is too large once unpacked")
        with archive.open(info) as handle:
            body = handle.read(MAX_FILE_BYTES + 1)
        if len(body) != info.file_size:  # the header lied about the size
            raise PackError(f"a file of the pack is damaged: {name[:80]}")
        raw[name] = body

    if "eve-pack.json" not in raw:
        raise PackError("the pack has no eve-pack.json")
    try:
        manifest = json.loads(_text(raw["eve-pack.json"], "eve-pack.json"))
    except ValueError as exc:
        raise PackError("eve-pack.json is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != "eve-pack":
        raise PackError("this is not an Eve Store pack")
    if manifest.get("spec") != SPEC:
        raise PackError("this pack needs a newer Eve")
    pid, version = str(manifest.get("id", "")), str(manifest.get("version", ""))
    kind, tier = str(manifest.get("kind", "")), str(manifest.get("tier", ""))
    if not ID.match(pid) or not VERSION.match(version) or kind not in KINDS or tier not in TIERS:
        raise PackError("eve-pack.json has a wrong id, version, kind or tier")

    agents: list[PackAgent] = []
    skill_files: dict[str, dict[str, str]] = {}
    for name, body in raw.items():
        if name in FIXED_FILES:
            continue
        parts = PurePosixPath(name).parts
        if parts[0] == "agents" and len(parts) == 2 and name.endswith(".md"):
            slug = parts[1][:-3]
            if not SLUG.match(slug):
                raise PackError(f"an assistant file has a wrong name: {name[:80]}")
            front, prompt = split_frontmatter(_text(body, name))
            title = _line(front.get("name"), 80)
            prompt = _visible(prompt)
            if not title or not prompt.strip():
                raise PackError(f"an assistant needs a name and a prompt: {name[:80]}")
            agents.append(
                PackAgent(
                    slug=slug,
                    name=title,
                    role=_line(front.get("role"), 300),
                    tags=_strings(front.get("tags"), 6),
                    skills=tuple(s for s in _strings(front.get("skills"), 60) if SLUG.match(s)),
                    prompt=prompt.strip(),
                )
            )
        elif parts[0] == "skills" and len(parts) >= 3:
            slug = parts[1]
            rel = "/".join(parts[2:])
            if not SLUG.match(slug) or not rel.lower().endswith(IMPORT_SUFFIXES):
                raise PackError(f"a skill file is not accepted: {name[:80]}")
            known = skill_files.setdefault(slug, {})
            if rel.lower() in {k.lower() for k in known}:
                raise PackError(f"two files of a skill differ only by case: {name[:80]}")
            text = _text(body, name)
            # Instructions and references lose hidden characters; scripts stay byte for byte.
            known[rel] = text if rel.lower().endswith(SCRIPT_SUFFIXES) else _visible(text)
        else:
            raise PackError(f"an unexpected file in the pack: {name[:80]}")

    skills: list[PackSkill] = []
    for slug in sorted(skill_files):
        files = skill_files[slug]
        if "SKILL.md" not in files:
            raise PackError(f"the skill {slug} has no SKILL.md")
        if len(files) > IMPORT_MAX_FILES + 1:
            raise PackError(f"the skill {slug} holds too many files")
        front, skill_text = split_frontmatter(files.pop("SKILL.md"))
        desc = _line(front.get("description"), 1024)
        if not desc:
            raise PackError(f"the skill {slug} has no description")
        skills.append(
            PackSkill(
                slug=slug,
                name=_line(front.get("name"), 80) or slug,
                description=desc,
                group=_line(front.get("group"), 60),
                body=skill_text.strip(),
                files=files,
            )
        )
    agents.sort(key=lambda a: a.slug)

    if len(agents) + len(skills) == 0 or len(agents) + len(skills) > MAX_PACK_ITEMS:
        raise PackError("the pack holds nothing, or too much, to install")
    if kind == "agent" and (skills or not agents):
        raise PackError("an assistant pack holds assistants only")
    if kind == "skill" and (agents or not skills):
        raise PackError("a skill pack holds skills only")
    real_tier = "code" if any(s.scripts for s in skills) else "data"
    if real_tier != tier:
        raise PackError("the pack's tier does not match what it holds")
    return Pack(
        id=pid,
        version=version,
        kind=kind,
        tier=tier,
        license=str(manifest.get("license") or "")[:60],
        license_text=_text(raw.get("LICENSE.txt", b""), "LICENSE.txt"),
        notice=_text(raw.get("NOTICE.md", b""), "NOTICE.md"),
        agents=tuple(agents),
        skills=tuple(skills),
    )
