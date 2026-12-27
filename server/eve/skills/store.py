# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Where skills live and how they are read and written (v0.0.3 A8).

Layout, as in ma_nguon-mau: one folder per skill in the Brain, ``skills/<slug>/SKILL.md``, with
frontmatter ``name``, ``description`` (what it does and when to use it, at most 1,024
characters, the Agent Skills standard) and ``group``. Extra ``.md`` files in the folder are
references the skill may point to.

Differences kept on purpose in Eve:

* a skill is switched off with ``enabled: false`` in its frontmatter (Eve's convention for every
  vault file) instead of a hidden ``.disabled`` folder, which the vault does not show;
* system skills ship with Eve (``eve/skills/system``) and are read-only; a Brain skill with the
  same slug replaces one, and a system skill is switched off per Brain in the sidecar;
* counters (uses, last use, requests learned for routing) live in a sidecar file next to the
  Brain's database, never in the notes, so using a skill makes no git commit.

Older Brains kept skills as flat notes ``skills/<name>.md`` with ``triggers``; they are moved
into folders once, in one commit, with the triggers folded into the description.
"""

from __future__ import annotations

import io
import json
import logging
import re
import threading
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from eve.brain.notes import parse_note, render_note, split_frontmatter
from eve.brain.store import BrainStore
from eve.core import hostos
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.learning.extract import slugify

logger = logging.getLogger("eve.skills")

SYSTEM_DIR = Path(__file__).parent / "system"
DESC_MAX = 1024
NAME_MAX = 80
BODY_MAX = 200_000
DEFAULT_GROUP = "Chung"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
#: Openings every skill would share, so they only burn the budget (ma_nguon-mau rule).
FILLER = re.compile(
    r"^\s*(kích\s+hoạt\s+khi|sử\s+dụng\s+(skill|kỹ\s+năng)\s+này\s+khi|dùng\s+(skill|kỹ\s+năng)"
    r"\s+này\s+khi|(skill|kỹ\s+năng)\s+này\s+(dùng|được\s+dùng)|use\s+this\s+skill\s+when"
    r"|activate\s+when)",
    re.IGNORECASE,
)
#: Files a skill may carry next to SKILL.md: references and, since PR 2F (2A table K4), the
#: scripts the shared sandbox runs (eve_sandbox_run). Text only; nothing here runs on the server.
SCRIPT_SUFFIXES = (".py", ".js", ".cjs", ".mjs", ".sh")
IMPORT_SUFFIXES = (".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".toml", *SCRIPT_SUFFIXES)
REFERENCE_MAX_BYTES = 400_000
IMPORT_MAX_FILES = 40
IMPORT_MAX_BYTES = 2_000_000
LEARNED_MAX = 12
LEARNED_CHARS = 240
STALE_DAYS = 30


class InvalidSkillError(EveError):
    """A skill cannot be saved as given; the message is shown to the owner."""

    code = "invalid_skill"


@dataclass(frozen=True)
class Skill:
    """One skill as the router, the page and the tool see it."""

    slug: str
    name: str
    description: str
    group: str
    enabled: bool
    source: str  # "brain" or "system"
    path: str  # vault path, or "system:<slug>"
    body: str = field(default="", repr=False)
    when: str = field(default="", repr=False)  # the "Khi nào dùng / When to use" part
    headings: tuple[str, ...] = ()
    references: tuple[str, ...] = ()

    @property
    def readonly(self) -> bool:
        return self.source == "system"


def check_slug(slug: str) -> str:
    """Validated slug (lowercase ASCII words joined by ``-``)."""
    if not SLUG.match(slug or ""):
        raise InvalidSkillError("slug must be lowercase letters, digits and '-', up to 64")
    return slug


def system_slugs() -> frozenset[str]:
    """The slugs of the skills that ship with Eve (read-only for every Brain)."""
    return frozenset(p.parent.name for p in SYSTEM_DIR.glob("*/SKILL.md"))


def shadows_system_skill(root: Path, rel: str) -> bool:
    """Whether writing the vault path ``rel`` would put a NEW Brain skill over a system skill.

    A Brain folder ``skills/<slug>/`` hides the system skill of that slug (how an older Brain
    carries its own copy). Nothing may create one any more (QA4-008, v0.1.28): a system skill
    is changed through "Tạo bản sao", under another name."""
    parts = PurePosixPath(rel).parts
    if len(parts) < 2 or parts[0] != "skills":
        return False
    slug = parts[1].removesuffix(".md") if len(parts) == 2 else parts[1]
    return slug in system_slugs() and not (root / "skills" / slug / "SKILL.md").is_file()


def check_description(text: str) -> str | None:
    """Why a description is refused, or None (ma_nguon-mau: <= 1,024 chars, no filler)."""
    desc = (text or "").strip()
    if len(desc) > DESC_MAX:
        return (
            f"Mô tả dài {len(desc)} ký tự, vượt giới hạn {DESC_MAX}. Hãy rút gọn và đưa ví dụ "
            "xuống mục '## Khi nào dùng' trong nội dung."
        )
    if FILLER.match(desc):
        return (
            "Mô tả mở đầu bằng cụm sáo rỗng (vd 'Kích hoạt khi …'). Hãy nêu thẳng việc kỹ năng "
            "làm, vd 'Tóm tắt biên bản họp thành danh sách việc cần làm.'"
        )
    return None


_WHEN = re.compile(r"^#{2,3}\s*(khi nào dùng|when to use)\b.*$", re.IGNORECASE | re.MULTILINE)
_HEAD = re.compile(r"^#{1,3}\s+(.+)$", re.MULTILINE)


def _when(body: str) -> str:
    match = _WHEN.search(body)
    if not match:
        return ""
    rest = body[match.end() :]
    nxt = re.search(r"^#{1,3}\s", rest, re.MULTILINE)
    return rest[: nxt.start() if nxt else len(rest)].strip()[:1500]


def _skill(slug: str, text: str, source: str, path: str, refs: tuple[str, ...] = ()) -> Skill:
    frontmatter, body = split_frontmatter(text)
    body = body.strip()
    desc = str(frontmatter.get("description") or "").strip()
    if not desc and body:
        desc = body.splitlines()[0].lstrip("# ").strip()[:150]
    return Skill(
        slug=slug,
        name=str(frontmatter.get("name") or slug).strip()[:NAME_MAX],
        description=desc[:DESC_MAX],
        group=str(frontmatter.get("group") or DEFAULT_GROUP).strip()[:60] or DEFAULT_GROUP,
        enabled=frontmatter.get("enabled", True) is not False,
        source=source,
        path=path,
        body=body,
        when=_when(body),
        headings=tuple(h.strip() for h in _HEAD.findall(body))[:40],
        references=refs,
    )


def _extra_files(folder: Path) -> tuple[str, ...]:
    """The skill's files besides SKILL.md that a model may read: accepted types, no links,
    no hidden parts, at most 40."""
    found: list[str] = []
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if (
            path.name == "SKILL.md"
            or path.is_symlink()
            or not path.is_file()
            or any(p.startswith(".") for p in rel.parts)
            or not path.name.lower().endswith(IMPORT_SUFFIXES)
        ):
            continue
        found.append(rel.as_posix())
    return tuple(found[:IMPORT_MAX_FILES])


def switch_off_with_code(folder: Path) -> bool:
    """A skill in the file of a whole Brain that carries more than Markdown (a script, or code
    in a .txt, RSEC-N02) starts OFF, like an imported skill. True when it was on."""
    if not any(p.is_file() and p.suffix.lower() != ".md" for p in folder.rglob("*")):
        return False
    was_on = False
    for smd in folder.iterdir():
        if smd.name.casefold() != "skill.md" or not smd.is_file():
            continue
        frontmatter, body = split_frontmatter(smd.read_text(encoding="utf-8", errors="replace"))
        if frontmatter.get("enabled", True) is not False:
            text = render_note(frontmatter | {"enabled": False}, body)
            smd.write_text(text, encoding="utf-8", newline="\n")
            was_on = True
    return was_on


class SkillStore:
    """The skills of one Brain plus Eve's system skills."""

    def __init__(self, brain: BrainStore, state_file: Path | None = None) -> None:
        self.brain = brain
        self.state_file = state_file
        self._lock = threading.Lock()
        self._cache: tuple[tuple[Any, ...], list[Skill]] | None = None

    # ----------------------------------------------------------------- reading
    def _signature(self) -> tuple[Any, ...]:
        base = self.brain.root / "skills"
        stamps: list[Any] = []
        try:
            for item in sorted(base.glob("*/SKILL.md")):
                st = item.stat()
                stamps.append((item.parent.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
        return (tuple(stamps), self._state_stamp())

    def _state_stamp(self) -> float:
        try:
            return self.state_file.stat().st_mtime if self.state_file else 0.0
        except OSError:
            return 0.0

    def all(self) -> list[Skill]:
        """Every skill (on and off), Brain skills replacing system skills of the same slug."""
        sig = self._signature()
        cached = self._cache
        if cached is not None and cached[0] == sig:
            return cached[1]
        found: dict[str, Skill] = {}
        base = self.brain.root / "skills"
        if base.is_dir():
            for smd in sorted(base.glob("*/SKILL.md")):
                slug = smd.parent.name
                if smd.is_symlink() or smd.parent.is_symlink() or not SLUG.match(slug):
                    continue
                try:
                    text = smd.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                found[slug] = _skill(
                    slug, text, "brain", f"skills/{slug}/SKILL.md", _extra_files(smd.parent)
                )
        off = set(self.state().get("system_off", []))
        for smd in sorted(SYSTEM_DIR.glob("*/SKILL.md")):
            slug = smd.parent.name
            if slug in found:
                continue
            skill = _skill(
                slug,
                smd.read_text(encoding="utf-8"),
                "system",
                f"system:{slug}",
                _extra_files(smd.parent),
            )
            found[slug] = Skill(**{**skill.__dict__, "enabled": slug not in off})
        result = sorted(found.values(), key=lambda s: (s.group.casefold(), s.slug))
        self._cache = (sig, result)
        return result

    def enabled(self) -> list[Skill]:
        return [s for s in self.all() if s.enabled]

    def get(self, slug: str) -> Skill:
        for skill in self.all():
            if skill.slug == slug:
                return skill
        raise NotFoundError("skill not found", slug=slug)

    def folder(self, slug: str) -> Path:
        """Where the skill's files are: Eve's own folder for a system skill, else the Brain's."""
        skill = self.get(slug)
        return SYSTEM_DIR / slug if skill.readonly else self.brain.root / "skills" / slug

    def reference(self, slug: str, name: str) -> str:
        """One extra file of a skill (``references/x.md``, ``scripts/check.py``)."""
        skill = self.get(slug)
        if name not in skill.references:
            raise NotFoundError("no such file in this skill", slug=slug)
        if not skill.readonly and name.lower().endswith(".md"):
            return self.brain.read(f"skills/{slug}/{name}").body
        path = self.folder(slug) / name
        if path.is_symlink() or not path.is_file():
            raise NotFoundError("no such file in this skill", slug=slug)
        with path.open("rb") as handle:
            data = handle.read(REFERENCE_MAX_BYTES + 1)
        text = data[:REFERENCE_MAX_BYTES].decode("utf-8", errors="replace")
        return text + ("\n[...cắt bớt]" if len(data) > REFERENCE_MAX_BYTES else "")

    # ----------------------------------------------------------------- writing
    def save(
        self,
        slug: str,
        *,
        name: str,
        description: str,
        body: str,
        group: str = DEFAULT_GROUP,
        actor: str,
        create_only: bool = False,
        base_hash: str | None = None,
    ) -> str | None:
        """Create or replace a Brain skill; returns the commit (for "Hoàn tác")."""
        check_slug(slug)
        reason = check_description(description)
        if reason:
            raise InvalidSkillError(reason)
        if not description.strip():
            raise InvalidSkillError("Kỹ năng cần một mô tả: nó làm gì và khi nào dùng.")
        if len(body) > BODY_MAX:
            raise InvalidSkillError("nội dung kỹ năng quá dài")
        path = f"skills/{slug}/SKILL.md"
        frontmatter: dict[str, Any] = {}
        if shadows_system_skill(self.brain.root, path):
            raise InvalidSkillError(
                "this name belongs to a system skill; choose another name", slug=slug
            )
        if self.brain.exists(path):
            if create_only:
                raise ConflictError("a skill with this name already exists", slug=slug)
            before = self.brain.read(path)
            frontmatter = dict(before.frontmatter)
            if (
                str(frontmatter.get("name") or "") != (name or slug).strip()[:NAME_MAX]
                or str(frontmatter.get("description") or "") != description.strip()
                or before.body.strip() != body.strip()
            ):
                # Changed by the owner: no longer the Eve Store copy (kept on Gỡ, v0.1.24).
                frontmatter.pop("store", None)
        frontmatter.update(
            {
                "name": (name or slug).strip()[:NAME_MAX],
                "description": description.strip(),
                "group": (group or DEFAULT_GROUP).strip()[:60],
            }
        )
        result = self.brain.write(
            path,
            body.strip() + "\n",
            frontmatter,
            actor=actor,
            base_hash=base_hash,
            message=f"eve: skill {slug} ({actor})",
        )
        self._cache = None
        return result.commit

    def set_enabled(self, slug: str, on: bool, *, actor: str) -> str | None:
        skill = self.get(slug)
        if skill.source == "system":
            with self._lock:
                state = self.state()
                off = set(state.get("system_off", []))
                (off.discard if on else off.add)(slug)
                state["system_off"] = sorted(off)
                self._write_state(state)
            self._cache = None
            return None
        note = self.brain.read(skill.path)
        frontmatter = dict(note.frontmatter)
        if on:
            frontmatter.pop("enabled", None)
        else:
            frontmatter["enabled"] = False
        result = self.brain.write(
            skill.path,
            note.body,
            frontmatter,
            actor=actor,
            message=f"eve: skill {slug} {'on' if on else 'off'} ({actor})",
        )
        self._cache = None
        return result.commit

    def delete(self, slug: str, *, actor: str) -> str | None:
        skill = self.get(slug)
        if skill.readonly:
            raise ConflictError("system skills cannot be deleted; switch it off instead")
        commit = self.brain.remove_folder(f"skills/{slug}", actor=actor)
        self._cache = None
        return commit

    @staticmethod
    def base_slug(name: str) -> str:
        """The slug a name gives before any "-2" (what an import would replace)."""
        stem = slugify(name, 50, empty="ky-nang").strip("-")
        return re.sub(r"[^a-z0-9-]", "-", stem).strip("-") or "ky-nang"

    def age_days(self, skill: Skill) -> float:
        """Days since the skill's file last changed (0 for system skills: they ship with Eve)."""
        if skill.readonly:
            return 0.0
        try:
            changed = (self.brain.root / skill.path).stat().st_mtime
        except OSError:
            return 0.0
        return max(0.0, (time.time() - changed) / 86400)

    def free_slug(self, name: str) -> str:
        stem = self.base_slug(name)
        taken = {s.slug for s in self.all()}
        for n in range(1, 500):
            slug = stem if n == 1 else f"{stem}-{n}"
            if slug not in taken:
                return slug
        raise InvalidSkillError("too many skills with this name")

    def import_skill(
        self,
        slug: str,
        *,
        name: str,
        description: str,
        body: str,
        group: str,
        references: dict[str, str],
        actor: str,
        replace: bool = False,
    ) -> str | None:
        """A skill with its extra files, in one commit. ``replace``: write over this Brain's
        skill of the same slug (as the sample's "ghi đè").

        An imported skill arrives switched OFF, as the guide says (QA4-004, v0.1.28): it is
        outside text Eve would follow and it may carry scripts, so the owner reads it, then
        switches it on. On ``replace`` the switch of the skill stays as it was, unless the
        import brings a script that is not, byte for byte, the one already there."""
        check_slug(slug)
        reason = check_description(description) or (
            None if description.strip() else "Kỹ năng cần một mô tả: nó làm gì và khi nào dùng."
        )
        if reason:
            raise InvalidSkillError(reason)
        frontmatter: dict[str, Any] = {}
        path = f"skills/{slug}/SKILL.md"
        if shadows_system_skill(self.brain.root, path):
            raise InvalidSkillError("system skills cannot be replaced; import under a new name")
        if replace and self.brain.exists(path):
            # Stays on only when nothing the Model reads or runs changed: the same description
            # (it goes into the prompt, RD-N06), the same text and the same files, whatever
            # their names (code can sit in a .txt, RSEC-N02).
            current = self.brain.read(path)
            unchanged = (
                current.body.strip() == body.strip()
                and str(current.frontmatter.get("description") or "").strip() == description.strip()
                and self._same_files(slug, references)
            )
            if current.frontmatter.get("enabled") is False or not unchanged:
                frontmatter["enabled"] = False
        else:
            frontmatter["enabled"] = False
        frontmatter.update(
            {
                "name": (name or slug).strip()[:NAME_MAX],
                "description": description.strip(),
                "group": (group or DEFAULT_GROUP).strip()[:60],
            }
        )
        files = {path: render_note(frontmatter, body.strip() + "\n")}
        for ref, text in list(references.items())[:IMPORT_MAX_FILES]:
            if not ref.lower().endswith(IMPORT_SUFFIXES):
                raise InvalidSkillError(f"file type not accepted in a skill: {ref}")
            files[f"skills/{slug}/{ref}"] = text
        commit = self.brain.write_many(
            files,
            message=f"eve: import skill {slug} ({actor})",
            create_only=not replace,
            notes_only=False,
        )
        self._cache = None
        return commit

    def _same_files(self, slug: str, files: dict[str, str]) -> bool:
        """Whether every file of an import is, byte for byte, the one this skill has."""
        folder = self.brain.root / "skills" / slug
        for rel, text in files.items():
            target = folder / rel
            try:
                if target.is_symlink() or target.read_text(encoding="utf-8") != text:
                    return False
            except (OSError, UnicodeDecodeError):
                return False
        return True

    def text_of(self, slug: str) -> str:
        """The whole SKILL.md (for copying a system skill into the Brain)."""
        skill = self.get(slug)
        if skill.readonly:
            return (SYSTEM_DIR / slug / "SKILL.md").read_text(encoding="utf-8")
        return (self.brain.root / skill.path).read_text(encoding="utf-8")

    # ------------------------------------------------------ migration (older Brains)
    def migrate_flat(self) -> str | None:
        """Move ``skills/<name>.md`` notes into ``skills/<slug>/SKILL.md`` in one commit."""
        base = self.brain.root / "skills"
        flat = sorted(p for p in base.glob("*.md") if p.is_file() and not p.is_symlink())
        if not flat:
            return None
        moved: list[str] = []
        taken = {p.name for p in base.iterdir() if p.is_dir()}
        for old in flat:
            note = parse_note(
                f"skills/{old.name}", old.read_text(encoding="utf-8", errors="replace")
            )
            slug = re.sub(r"[^a-z0-9-]", "-", slugify(old.stem, 60, empty="ky-nang")).strip("-")
            stem, n = slug, 2
            while slug in taken:
                slug, n = f"{stem}-{n}", n + 1
            taken.add(slug)
            frontmatter = {k: v for k, v in note.frontmatter.items() if k != "triggers"}
            desc = str(frontmatter.get("description") or "").strip()
            triggers = note.frontmatter.get("triggers") or []
            if isinstance(triggers, str):
                triggers = [triggers]
            words = ", ".join(str(t) for t in triggers if str(t).strip())
            if words:
                desc = (desc + (" " if desc else "") + f"Dùng khi nhắc tới: {words}.").strip()
            if not desc:
                desc = note.title
            frontmatter["name"] = frontmatter.get("name") or note.title
            frontmatter["description"] = desc[:DESC_MAX]
            frontmatter.setdefault("group", DEFAULT_GROUP)
            target = base / slug / "SKILL.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render_note(frontmatter, note.body), encoding="utf-8", newline="\n")
            old.unlink()
            moved += [f"skills/{old.name}", f"skills/{slug}/SKILL.md"]
        commit = self.brain.repo.commit_paths(moved, "eve: move skills into folders (v0.0.3)")
        self._cache = None
        logger.info("skills moved into folders", extra={"count": len(flat)})
        return commit

    # ------------------------------------------------------------ export/import
    def export(self, slug: str) -> bytes:
        """A ``.zip`` with the skill's folder (``<slug>/SKILL.md`` and references)."""
        skill = self.get(slug)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            folder = self.folder(slug)
            archive.writestr(f"{slug}/SKILL.md", (folder / "SKILL.md").read_text(encoding="utf-8"))
            for ref in skill.references:
                archive.writestr(f"{slug}/{ref}", (folder / ref).read_text(encoding="utf-8"))
        return buffer.getvalue()

    # -------------------------------------------------------------- sidecar
    def state(self) -> dict[str, Any]:
        if self.state_file is None:
            return {}
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_state(self, data: dict[str, Any]) -> None:
        if self.state_file is None:
            return
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")
            hostos.replace(tmp, self.state_file)
        except OSError:
            logger.warning("could not write the skills sidecar", exc_info=True)

    def note_use(self, slug: str, query: str = "", *, suggested: bool = True) -> None:
        """Count one load; a load the suggestions missed teaches routing that request."""
        with self._lock:
            state = self.state()
            usage = state.setdefault("usage", {}).setdefault(slug, {"count": 0})
            usage["count"] = int(usage.get("count", 0)) + 1
            usage["last"] = int(time.time())
            text = " ".join(query.split())[:LEARNED_CHARS]
            if text and not suggested:
                learned = [t for t in state.setdefault("learned", {}).get(slug, []) if t != text]
                state["learned"][slug] = [text, *learned][:LEARNED_MAX]
            self._write_state(state)

    def usage(self) -> dict[str, dict[str, Any]]:
        data = self.state().get("usage", {})
        return data if isinstance(data, dict) else {}

    def learned(self, slug: str) -> list[str]:
        data = self.state().get("learned", {})
        return list(data.get(slug, [])) if isinstance(data, dict) else []


def read_import(data: bytes, filename: str) -> dict[str, Any]:
    """Unpack a ``.zip``/``.skill`` archive or a single ``SKILL.md`` for the preview.

    Only text files are taken (:data:`IMPORT_SUFFIXES`: references and the scripts the sandbox
    runs); anything else is listed as skipped, never written. A refusal names its reason in the
    details, for a line in the language of the page (QA2-16).
    """
    files: dict[str, str] = {}
    skipped: list[str] = []
    if filename.lower().endswith(".md"):
        files["SKILL.md"] = data.decode("utf-8", errors="replace")
    else:
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise InvalidSkillError(
                "not a skill archive (.zip, .skill or SKILL.md)", reason="not_archive"
            ) from exc
        total = 0
        infos = [i for i in archive.infolist() if not i.is_dir()]
        roots = {PurePosixPath(i.filename).parts[0] for i in infos if "/" in i.filename}
        # One top folder holding everything is dropped; a flat archive (SKILL.md beside scripts/)
        # has files at the top and keeps its paths.
        wrapped = len(roots) == 1 and all("/" in i.filename for i in infos)
        prefix = next(iter(roots)) + "/" if wrapped else ""
        for info in infos[: IMPORT_MAX_FILES * 2]:
            name = info.filename[len(prefix) :] if info.filename.startswith(prefix) else ""
            parts = PurePosixPath(name).parts
            if (
                not name
                or any(
                    p in ("", ".", "..") or p.startswith(".") or not hostos.plain_name(p)
                    for p in parts
                )
                or not name.lower().endswith(IMPORT_SUFFIXES)
                or len(files) >= IMPORT_MAX_FILES
            ):
                skipped.append(info.filename)
                continue
            total += info.file_size
            if total > IMPORT_MAX_BYTES:
                raise InvalidSkillError("the archive is too large", reason="too_large")
            try:
                text = archive.read(info)
            except (RuntimeError, zipfile.BadZipFile, zlib.error) as exc:
                # RuntimeError: a password, or a way of packing Python does not know.
                raise InvalidSkillError("the archive cannot be read", reason="locked") from exc
            files[name] = text.decode("utf-8", errors="replace")
    if "SKILL.md" not in files:
        raise InvalidSkillError("the archive has no SKILL.md", reason="no_skill")
    frontmatter, body = split_frontmatter(files["SKILL.md"])
    name = str(frontmatter.get("name") or "").strip()
    return {
        "name": name,
        "description": str(frontmatter.get("description") or "").strip(),
        "group": str(frontmatter.get("group") or DEFAULT_GROUP),
        "body": body.strip(),
        "references": {k: v for k, v in files.items() if k != "SKILL.md"},
        "skipped": skipped,
        "problem": check_description(str(frontmatter.get("description") or "")),
    }
