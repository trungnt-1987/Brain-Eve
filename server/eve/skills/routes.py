# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/skills``: the Kỹ năng page (v0.0.3 A8). Owner session required.

Every change to a Brain skill is one git commit; the answer carries it so the page can offer
"Hoàn tác" (``/api/brain/revert``). Imports are previewed first and only text (``.md``) files
are taken.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import EveError
from eve.security.web import client_ip
from eve.skills.store import (
    DEFAULT_GROUP,
    IMPORT_MAX_BYTES,
    IMPORT_SUFFIXES,
    STALE_DAYS,
    InvalidSkillError,
    Skill,
    read_import,
)
from eve.state import AppState

router = APIRouter(prefix="/api/skills", tags=["skills"])

SlugPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]


class TooLargeError(EveError):
    """The uploaded file is too large."""

    code = "too_large"
    status_code = 413


class SkillOut(BaseModel):
    """One skill on the list."""

    slug: str
    name: str
    description: str
    group: str
    enabled: bool
    source: str
    readonly: bool
    uses: int
    last_used: int | None
    stale: bool
    references: list[str]


class SkillDetail(SkillOut):
    """One skill with its instructions."""

    body: str
    content_hash: str | None
    #: Installed from Eve Store and not changed since: saving another text from the form
    #: makes it the owner's own (the Store no longer updates or removes it; QA4-007).
    from_store: bool = False


class SkillIn(BaseModel):
    """Create or change a skill."""

    name: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=4000)
    group: str = Field(default=DEFAULT_GROUP, max_length=60)
    body: str = Field(max_length=200_000)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    base_hash: str | None = None


class ImportIn(BaseModel):
    """A previewed import the owner confirmed."""

    name: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=4000)
    group: str = Field(default=DEFAULT_GROUP, max_length=60)
    body: str = Field(max_length=200_000)
    references: dict[str, str] = Field(default_factory=dict, max_length=40)
    #: Write over this Brain's skill of the same name (the sample asks "ghi đè?").
    replace: bool = False


class EnabledIn(BaseModel):
    enabled: bool


def _out(state: AppState, skill: Skill) -> dict[str, Any]:
    usage = state.skills.usage().get(skill.slug, {})
    last = usage.get("last")
    uses = int(usage.get("count", 0))
    # "Chưa thấy dùng" (as the sample): never used, and the file is older than 30 days. A skill
    # used once is never stale. Only a hint: Eve never switches it off by itself.
    stale = uses == 0 and state.skills.age_days(skill) > STALE_DAYS
    return {
        "slug": skill.slug,
        "name": skill.name,
        "description": skill.description,
        "group": skill.group,
        "enabled": skill.enabled,
        "source": skill.source,
        "readonly": skill.readonly,
        "uses": uses,
        "last_used": last,
        "stale": stale,
        "references": list(skill.references),
    }


def _audit(state: AppState, request: Request, user: str, action: str, slug: str) -> None:
    state.audit.record(
        action,
        "success",
        actor=user,
        target=slug,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )


@router.get("")
def list_skills(state: StateDep, _: SessionDep) -> list[SkillOut]:
    """Every skill of this Brain and Eve's system skills."""
    return [SkillOut(**_out(state, s)) for s in state.skills.all()]


@router.get("/{slug}")
def get_skill(slug: SlugPath, state: StateDep, _: SessionDep) -> SkillDetail:
    """One skill with its instructions."""
    skill = state.skills.get(slug)
    note = None if skill.readonly else state.brain.read(skill.path)
    return SkillDetail(
        **_out(state, skill),
        body=skill.body,
        content_hash=note.content_hash if note else None,
        from_store=bool(note and isinstance(note.frontmatter.get("store"), dict)),
    )


@router.post("", status_code=201)
def create_skill(
    body: SkillIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """A new skill (never replaces one)."""
    slug = body.slug or state.skills.free_slug(body.name)
    commit = state.skills.save(
        slug,
        name=body.name,
        description=body.description,
        body=body.body,
        group=body.group,
        actor=info.username,
        create_only=True,
    )
    _audit(state, request, info.username, "skill.create", slug)
    return {"slug": slug, "commit": commit}


@router.put("/{slug}")
def update_skill(
    slug: SlugPath, body: SkillIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Change a Brain skill. A system skill is copied into the Brain first (``/copy``)."""
    if state.skills.get(slug).readonly:
        raise InvalidSkillError("system skills are read-only; make a copy to change it")
    commit = state.skills.save(
        slug,
        name=body.name,
        description=body.description,
        body=body.body,
        group=body.group,
        actor=info.username,
        base_hash=body.base_hash,
    )
    _audit(state, request, info.username, "skill.update", slug)
    return {"slug": slug, "commit": commit}


@router.post("/{slug}/copy", status_code=201)
def copy_skill(
    slug: SlugPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Copy a skill (a system one, to change it) under a new name in this Brain."""
    skill = state.skills.get(slug)
    new = state.skills.free_slug(skill.slug if skill.readonly else f"{skill.slug}-ban-sao")
    if skill.readonly and new != skill.slug:
        new = state.skills.free_slug(f"{skill.slug}-rieng")
    commit = state.skills.save(
        new,
        name=skill.name,
        description=skill.description,
        body=skill.body,
        group=skill.group,
        actor=info.username,
        create_only=True,
    )
    _audit(state, request, info.username, "skill.copy", new)
    return {"slug": new, "commit": commit}


@router.post("/{slug}/enabled")
def set_enabled(
    slug: SlugPath, body: EnabledIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Switch a skill on or off (off: never suggested or loaded)."""
    commit = state.skills.set_enabled(slug, body.enabled, actor=info.username)
    if not body.enabled:
        state.improvement.skills.suspend_source(slug)  # 5H: an applied version stops too
    _audit(state, request, info.username, "skill.enable" if body.enabled else "skill.disable", slug)
    return {"slug": slug, "commit": commit}


@router.delete("/{slug}")
def delete_skill(
    slug: SlugPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Delete a Brain skill (one commit; "Hoàn tác" brings it back)."""
    commit = state.skills.delete(slug, actor=info.username)
    state.improvement.skills.suspend_source(slug)  # 5H: never revived
    _audit(state, request, info.username, "skill.delete", slug)
    return {"slug": slug, "commit": commit}


@router.get("/{slug}/export")
def export_skill(slug: SlugPath, state: StateDep, _: SessionDep) -> Response:
    """The skill folder as a ``.zip``."""
    data = state.skills.export(slug)
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{slug}.zip"'},
    )


@router.post("/import/preview")
async def preview_import(
    request: Request,
    state: StateDep,
    _: SessionDep,
    name: Annotated[str, Query(min_length=1, max_length=200)],
) -> dict[str, Any]:
    """Read an uploaded ``.zip``/``.skill``/``SKILL.md`` (raw body) and show what it holds,
    and whether this Brain already has a skill of that name. Nothing is written."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > IMPORT_MAX_BYTES:
            raise TooLargeError("the file is larger than 2 MB")
        chunks.append(chunk)
    found = read_import(b"".join(chunks), name)
    slug = state.skills.base_slug(found["name"] or "ky-nang")
    same = next((s for s in state.skills.all() if s.slug == slug), None)
    found["slug"] = slug
    found["exists"] = same is not None and not same.readonly
    found["system"] = same is not None and same.readonly
    return found


@router.post("/import", status_code=201)
def import_skill(
    body: ImportIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """Save a previewed skill as a new skill of this Brain (one commit)."""
    if sum(len(v) for v in body.references.values()) > IMPORT_MAX_BYTES:
        raise TooLargeError("the reference files are larger than 2 MB")
    for ref in body.references:
        if (
            len(ref) > 200
            or not ref.lower().endswith(IMPORT_SUFFIXES)
            or ref == "SKILL.md"
            or ref.startswith(("/", "."))
            or any(p in ("", ".", "..") or p.startswith(".") for p in ref.split("/"))
        ):
            raise InvalidSkillError(
                "only text references and scripts (" + " ".join(IMPORT_SUFFIXES) + ") "
                "can be imported"
            )
    slug = state.skills.base_slug(body.name) if body.replace else state.skills.free_slug(body.name)
    if body.replace and not any(s.slug == slug and not s.readonly for s in state.skills.all()):
        slug = state.skills.free_slug(body.name)
    commit = state.skills.import_skill(
        slug,
        name=body.name,
        description=body.description,
        body=body.body,
        group=body.group,
        references=body.references,
        actor=info.username,
        replace=body.replace,
    )
    _audit(state, request, info.username, "skill.import", slug)
    # ``enabled``: False when the import carries scripts (it arrives OFF, QA4-004).
    return {"slug": slug, "commit": commit, "enabled": state.skills.get(slug).enabled}
