# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Install, update and remove the packs of Eve Store inside one Brain (v0.1.24).

* **Nothing runs on install.** A pack is text: assistants become ``agents/<slug>.md`` notes and
  skills become ``skills/<slug>/`` folders, written in ONE commit so "Hoàn tác" takes the whole
  pack back.
* **Your own work is never overwritten.** A name that already exists in the Brain under
  another hand is left alone and reported; only what this pack installed is replaced by an
  update and deleted by "Gỡ".
* Assistants arrive marked as third-party text (``untrusted``) like any imported assistant.
  Skills that carry scripts arrive **switched off**; the owner reads the scripts on the
  confirm screen and switches the skill on in Kỹ năng.
* The confirm screen shows the digest (sha256) of the pack; the install only goes through when
  it still is the digest of the catalog.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from eve.agents.store import AgentStore
from eve.brain.notes import render_note
from eve.brain.store import BrainStore
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.skills.store import SkillStore
from eve.store.catalog import CatalogItem, CatalogView, StoreCatalog
from eve.store.pack import Pack, PackError, PackSkill, read_pack

logger = logging.getLogger(__name__)

PACK_KEEP_SECONDS = 600.0
PACKS_KEPT = 3


class PackChangedError(EveError):
    """The pack is not the one the confirm screen showed."""

    code = "pack_changed"
    status_code = 409


def _version_key(value: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in value.split("."))
    except ValueError:
        return (0,)


class StoreService:
    """The Store of one Brain: what is installed, and the installing itself."""

    def __init__(
        self,
        catalog: StoreCatalog,
        brain: BrainStore,
        skills: SkillStore,
        agents: AgentStore,
        *,
        on_skill_removed: Callable[[str], object] | None = None,
    ) -> None:
        self.catalog = catalog
        self.brain = brain
        self.skills = skills
        self.agents = agents
        self._on_skill_removed = on_skill_removed
        self._lock = threading.Lock()
        self._packs: dict[str, tuple[float, bytes]] = {}

    # --------------------------------------------------------------- what is installed
    def installed(self) -> dict[str, dict[str, Any]]:
        """What this Brain installed from the Store, read from the ``store`` mark that every
        installed note carries (so a "Hoàn tác", a restore or a hand edit can never leave a
        list that disagrees with the notes). ``version`` is the lowest of the notes."""
        found: dict[str, dict[str, Any]] = {}

        def note(mark: Any, slug: str, kind: str) -> None:
            if not isinstance(mark, dict) or not isinstance(mark.get("id"), str):
                return
            rec = found.setdefault(mark["id"], {"versions": [], "agents": [], "skills": []})
            rec["versions"].append(str(mark.get("version", "")))
            rec[kind].append(slug)

        for agent in self.agents.all():
            note(agent.frontmatter.get("store"), agent.slug, "agents")
        for skill in self.skills.all():
            if not skill.readonly:
                note(self.brain.read(skill.path).frontmatter.get("store"), skill.slug, "skills")
        for rec in found.values():
            rec["version"] = min(rec.pop("versions"), key=_version_key)
        return found

    # ---------------------------------------------------------------- listing
    async def listing(self, *, refresh: bool = False) -> dict[str, Any]:
        view = await self.catalog.catalog(refresh=refresh)
        # Reading every installed note takes a while on a big Brain: not on the event loop.
        done = await asyncio.to_thread(self.installed)
        rows = []
        for item in view.items:
            rec = done.get(item.id)
            rows.append(
                {
                    "id": item.id,
                    "kind": item.kind,
                    "name": item.name,
                    "description": item.description,
                    "category": item.category,
                    "version": item.version,
                    "tier": item.tier,
                    "license": item.license,
                    "author": {"name": item.author_name, "url": item.author_url},
                    "homepage": item.homepage,
                    "count": item.count,
                    "featured": item.featured,
                    "size": item.size,
                    "installed": {"version": rec["version"]} if rec else None,
                    # Only in the online catalog while Eve uses its own copy: cannot be
                    # installed until the online catalog answers.
                    "online_only": view.source == "bundled" and not self.catalog.in_bundle(item),
                    "update": bool(
                        rec and _version_key(item.version) > _version_key(rec["version"])
                    ),
                }
            )
        return {
            "source": view.source,
            "updated": view.updated,
            "error": view.error,
            "items": rows,
        }

    # ---------------------------------------------------------------- packs
    async def _pack(self, item: CatalogItem, view: CatalogView) -> Pack:
        now = time.monotonic()
        self._packs = {k: v for k, v in self._packs.items() if now - v[0] < PACK_KEEP_SECONDS}
        cached = self._packs.get(item.sha256)
        data = cached[1] if cached else await self.catalog.pack(item, view)
        if not cached:
            if len(self._packs) >= PACKS_KEPT:
                self._packs.pop(min(self._packs, key=lambda k: self._packs[k][0]))
            self._packs[item.sha256] = (now, data)
        pack = read_pack(data)
        if (
            pack.id != item.id
            or pack.version != item.version
            or pack.kind != item.kind
            or pack.tier != item.tier
        ):
            raise PackError("the pack does not match its catalog entry")
        return pack

    def _plan(self, item: CatalogItem, pack: Pack) -> dict[str, Any]:
        rec = self.installed().get(item.id) or {}
        mine_a, mine_s = set(rec.get("agents", [])), set(rec.get("skills", []))
        have_a = {a.slug for a in self.agents.all()}
        have_s = {s.slug for s in self.skills.all()}
        agents = [
            {
                "slug": a.slug,
                "name": a.name,
                "role": a.role,
                "state": (
                    "mine" if a.slug in mine_a else "conflict" if a.slug in have_a else "new"
                ),
            }
            for a in pack.agents
        ]
        skills = [
            {
                "slug": s.slug,
                "name": s.name,
                "description": s.description,
                "scripts": list(s.scripts),
                "files": len(s.files),
                "state": (
                    "mine" if s.slug in mine_s else "conflict" if s.slug in have_s else "new"
                ),
            }
            for s in pack.skills
        ]
        return {
            "id": item.id,
            "kind": item.kind,
            "version": item.version,
            "tier": item.tier,
            "sha256": item.sha256,
            "size": item.size,
            "license": pack.license,
            "license_text": pack.license_text,
            "notice": pack.notice,
            "agents": agents,
            "skills": skills,
            "code_files": pack.code_files(),
            "skipped_files": item.skipped,
            "installed_version": rec.get("version") or None,
        }

    async def preview(self, item_id: str) -> dict[str, Any]:
        """What installing ``item_id`` would write; nothing is written."""
        view = await self.catalog.catalog()
        item = view.get(item_id)
        pack = await self._pack(item, view)
        return self._plan(item, pack)

    async def content(self, item_id: str, path: str) -> dict[str, Any]:
        """The text of one part of a pack, read from the pack itself (nothing is written):
        ``agents/<slug>.md`` (the assistant's instructions), ``skills/<slug>/SKILL.md`` (the
        skill) or ``skills/<slug>/<file>`` (a reference or a script). SEC-01, v0.1.24: the
        owner can read what they are about to install."""
        view = await self.catalog.catalog()
        item = view.get(item_id)
        pack = await self._pack(item, view)
        parts = path.split("/")
        text: str | None = None
        if len(parts) == 2 and parts[0] == "agents" and parts[1].endswith(".md"):
            slug = parts[1][: -len(".md")]
            text = next((a.prompt for a in pack.agents if a.slug == slug), None)
        elif len(parts) >= 3 and parts[0] == "skills":
            skill = next((s for s in pack.skills if s.slug == parts[1]), None)
            rel = "/".join(parts[2:])
            if skill is not None:
                text = skill.body if rel == "SKILL.md" else skill.files.get(rel)
        if text is None:
            raise NotFoundError("this pack has no such file", path=path[:120])
        return {"path": path, "text": text, "sha256": item.sha256}

    # ------------------------------------------------------------- installing
    async def install(self, item_id: str, sha256: str, *, actor: str) -> dict[str, Any]:
        """Install (or update) a pack the confirm screen showed. ``sha256`` is the digest it
        showed: when the catalog has moved on since, nothing is written."""
        view = await self.catalog.catalog()
        item = view.get(item_id)
        if item.sha256 != sha256.lower():
            raise PackChangedError("this pack changed since you opened it; open it again")
        pack = await self._pack(item, view)
        return await asyncio.to_thread(self._apply, item, pack, actor)

    def _scripts_changed(self, skill: PackSkill) -> bool:
        folder = self.brain.root / "skills" / skill.slug
        for rel in skill.scripts:
            target = folder / rel
            try:
                if target.is_symlink() or target.read_text(encoding="utf-8") != skill.files[rel]:
                    return True
            except (OSError, UnicodeDecodeError):
                return True
        return False

    def _apply(self, item: CatalogItem, pack: Pack, actor: str) -> dict[str, Any]:
        with self._lock:
            rec = self.installed().get(item.id) or {}
            update = bool(rec)
            mine_a, mine_s = set(rec.get("agents", [])), set(rec.get("skills", []))
            have_a = {a.slug for a in self.agents.all()}
            have_s = {s.slug for s in self.skills.all()}
            files: dict[str, str] = {}
            skipped: list[dict[str, str]] = []
            made_a: list[str] = []
            made_s: list[str] = []
            off: list[str] = []
            stamp = {"id": item.id, "version": item.version, "license": item.license}
            if item.author_url:
                stamp["source"] = item.author_url

            for skill in pack.skills:
                path = f"skills/{skill.slug}/SKILL.md"
                if skill.slug in have_s and skill.slug not in mine_s:
                    skipped.append({"slug": skill.slug, "kind": "skill"})
                    continue
                front: dict[str, Any] = {}
                if self.brain.exists(path):
                    front = dict(self.brain.read(path).frontmatter)
                    # Scripts that are new or changed since the owner switched the skill on
                    # are not covered by that switch: it goes back to OFF.
                    if self._scripts_changed(skill):
                        front["enabled"] = False
                elif skill.scripts:
                    front["enabled"] = False
                front.update(
                    {
                        "name": skill.name,
                        "description": skill.description,
                        "group": skill.group or item.category or "Chung",
                        "store": dict(stamp),
                    }
                )
                files[path] = render_note(front, skill.body + "\n")
                for rel, text in skill.files.items():
                    files[f"skills/{skill.slug}/{rel}"] = text
                if "LICENSE.txt" not in skill.files and pack.license_text.strip():
                    files[f"skills/{skill.slug}/LICENSE.txt"] = pack.license_text
                made_s.append(skill.slug)
                if front.get("enabled") is False:
                    off.append(skill.slug)

            usable = have_s | set(made_s)
            for agent in pack.agents:
                path = f"agents/{agent.slug}.md"
                if agent.slug in have_a and agent.slug not in mine_a:
                    skipped.append({"slug": agent.slug, "kind": "agent"})
                    continue
                front = {}
                if self.brain.exists(path):
                    front = dict(self.brain.read(path).frontmatter)
                else:
                    front["tags"] = list(agent.tags)
                    front["skills"] = [s for s in agent.skills if s in usable]
                    front["assets"] = {"files": [], "links": []}
                front.update(
                    {
                        "name": agent.name,
                        "role": agent.role,
                        "untrusted": True,
                        "store": dict(stamp),
                    }
                )
                files[path] = render_note(front, agent.prompt + "\n")
                made_a.append(agent.slug)

            if not files:
                raise ConflictError(
                    "everything in this pack already exists in this Brain under your own name"
                )
            verb = "update" if update else "install"
            try:
                commit = self.brain.write_many(
                    files,
                    message=f"eve: store {verb} {item.id} {item.version} ({actor})",
                    create_only=not update,
                    notes_only=False,
                )
            except EveError as exc:
                raise PackError(f"the pack cannot be written: {exc}") from exc
        return {
            "id": item.id,
            "version": item.version,
            "update": update,
            "commit": commit,
            "agents": made_a,
            "skills": made_s,
            "switched_off": off,
            "skipped": skipped,
        }

    # --------------------------------------------------------------- removing
    def remove(self, item_id: str, *, actor: str) -> dict[str, Any]:
        """Delete what this pack installed (the notes that carry its mark, nothing else). What
        cannot go is reported."""
        with self._lock:
            rec = self.installed().get(item_id)
            if not rec:
                raise NotFoundError("this pack is not installed", id=item_id)
            removed: list[str] = []
            kept: list[dict[str, str]] = []
            commits: list[str | None] = []
            for slug in rec["agents"]:
                try:
                    commits.append(self.agents.delete(slug, actor=actor))
                    removed.append(slug)
                except ConflictError:
                    kept.append({"slug": slug, "why": "in_use"})
            for slug in rec["skills"]:
                commits.append(self.skills.delete(slug, actor=actor))
                if self._on_skill_removed:
                    self._on_skill_removed(slug)
                removed.append(slug)
        # The commits, for "Hoàn tác" (QA2-14).
        done = [c for c in commits if c]
        return {"id": item_id, "removed": removed, "kept": kept, "commits": done}
