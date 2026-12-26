# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/agents``, ``/api/workflows`` and ``/api/personas``: the Trợ lý page (v0.0.3 A1,
A8). Owner session required.

Every change to an assistant or a workflow is one git commit of the Brain; the answer carries
it so the page can offer "Hoàn tác" (``/api/brain/revert``). The list of assistants carries no
instructions, so a picker (the chatbot of Đợt 3) can read it cheaply.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Path, Request, Response
from pydantic import BaseModel, Field

from eve.agents.avatar import AgentAvatars
from eve.agents.jobs import agent_jobs
from eve.agents.lessons import LessonView
from eve.agents.persona import CORE, MUTE_CHOICES
from eve.agents.store import (
    IMPORT_MAX_BYTES,
    Agent,
    InvalidAgentError,
    parse_share_note,
    read_share,
)
from eve.auth.avatar import MAX_BYTES as AVATAR_MAX_BYTES
from eve.auth.avatar import InvalidAvatarError
from eve.auth.routes import BackgroundSessionDep, SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.brain.notes import render_note
from eve.core.errors import EveError, NotFoundError
from eve.files.area import FileArea
from eve.security.web import client_ip
from eve.state import AppState
from eve.workflows.store import DEFAULT_GROUP, Step, Workflow

router = APIRouter(tags=["agents"])

SlugPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
PersonaPath = Annotated[str, Path(pattern=r"^(core|(agent|workflow):[a-z0-9][a-z0-9-]{0,63})$")]


class TooLargeError(EveError):
    code = "too_large"
    status_code = 413


# -- models ---------------------------------------------------------------------------------


class AssetFileOut(BaseModel):
    path: str
    name: str
    pinned: bool
    exists: bool


class AssetRepoOut(BaseModel):
    repo: str
    ref: str


class AssetLinkOut(BaseModel):
    url: str
    label: str
    pinned: bool


class AgentOut(BaseModel):
    """One assistant on the list (no instructions)."""

    slug: str
    name: str
    role: str
    skills: list[str]
    tags: list[str]
    provider: str
    model: str
    #: ``mascot:<set>:<shape>:<palette>:<eyes>`` or "" (letter avatar).
    avatar: str = ""
    #: Where an uploaded picture is served; it wins over ``avatar``.
    avatar_url: str | None = None
    #: Thinking level ("" follows the Model).
    reasoning: str = ""
    #: Tool use of a new chat ("" = the default, "full"; v0.1.16).
    tool_mode: str = ""
    files: int
    links: int
    last_activity: datetime | None = None
    unread: int = 0
    pinned: bool = False
    muted: bool = False
    muted_until: datetime | None = None
    mute_forever: bool = False
    #: Imported or written from a guarded chat: its text is third-party until the owner saves it.
    untrusted: bool = False


class AgentDetail(AgentOut):
    prompt: str
    content_hash: str
    file_list: list[AssetFileOut]
    link_list: list[AssetLinkOut]
    repo_list: list[AssetRepoOut] = Field(default_factory=list)
    memory: str
    memory_path: str
    workflows: list[str]
    #: Installed from Eve Store and not changed since (see ``SkillDetail.from_store``).
    from_store: bool = False


class CoreOut(BaseModel):
    provider: str | None
    model: str | None
    last_activity: datetime | None = None
    unread: int = 0
    muted: bool = False
    muted_until: datetime | None = None
    mute_forever: bool = False


class AgentsOut(BaseModel):
    agents: list[AgentOut]
    tags: list[dict[str, Any]]
    core: CoreOut


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(default="", max_length=300)
    prompt: str = Field(default="", max_length=100_000)
    skills: list[str] = Field(default_factory=list, max_length=60)
    provider: str = Field(default="", max_length=32)
    model: str = Field(default="", max_length=128)
    tags: list[str] = Field(default_factory=list, max_length=20)
    base_hash: str | None = None
    #: None keeps what is saved; "" clears it.
    avatar: str | None = Field(default=None, max_length=40)
    reasoning: str | None = Field(default=None, max_length=12)
    tool_mode: str | None = Field(default=None, max_length=12)


class TagsIn(BaseModel):
    tags: list[str] = Field(default_factory=list, max_length=20)


class TagRename(BaseModel):
    old: str = Field(min_length=1, max_length=40)
    new: str = Field(min_length=1, max_length=40)


class TagDelete(BaseModel):
    tag: str = Field(min_length=1, max_length=40)


class FileIn(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    name: str = Field(default="", max_length=120)


class LinkIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    label: str = Field(default="", max_length=120)


class RepoIn(BaseModel):
    repo: str = Field(min_length=3, max_length=140)
    ref: str = Field(default="", max_length=100)


class AssetRef(BaseModel):
    kind: str = Field(pattern=r"^(file|link|repo)$")
    ref: str = Field(min_length=1, max_length=2000)
    pinned: bool = False


class LessonOut(BaseModel):
    id: int
    text: str
    scope: str
    where: str
    source: str
    created_at: datetime


class LessonIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class PinIn(BaseModel):
    pinned: bool


class MuteIn(BaseModel):
    #: 1h, 4h, morning (until 8:00), forever (until reopened); null turns notices on.
    choice: str | None = Field(default=None, pattern=r"^(1h|4h|morning|forever)$")


class ModelIn(BaseModel):
    provider: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=128)


class StepIn(BaseModel):
    agent: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    task: str = Field(min_length=1, max_length=8000)
    verify_agent: str = Field(default="", pattern=r"^([a-z0-9][a-z0-9-]{0,63})?$")
    max_retries: int = Field(default=1, ge=0, le=5)


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)
    group: str = Field(default=DEFAULT_GROUP, max_length=60)
    steps: list[StepIn] = Field(min_length=1, max_length=20)
    base_hash: str | None = None


class ActiveIn(BaseModel):
    active: bool


class WorkflowOut(BaseModel):
    slug: str
    name: str
    description: str
    group: str
    active: bool
    steps: list[dict[str, Any]]
    content_hash: str
    last_activity: datetime | None = None
    unread: int = 0
    pinned: bool = False
    missing_agents: list[str]
    untrusted: bool = False


class RunOut(BaseModel):
    id: str
    slug: str
    name: str
    number: int
    source: str
    status: str
    input: str
    output: str
    error: str
    steps: list[dict[str, Any]]
    seconds: float
    conversation_id: str | None
    started_at: datetime
    finished_at: datetime | None


# -- helpers --------------------------------------------------------------------------------


def _audit(state: AppState, request: Request, user: str, action: str, target: str) -> None:
    state.audit.record(
        action,
        "success",
        actor=user,
        target=target,
        ip=client_ip(request.scope, state.settings.trusted_proxy_header),
    )


def _agent_out(agent: Agent, summary: dict[str, Any]) -> dict[str, Any]:
    info = summary.get(f"agent:{agent.slug}", {})
    return {
        "slug": agent.slug,
        "name": agent.name,
        "role": agent.role,
        "skills": list(agent.skills),
        "tags": list(agent.tags),
        "provider": agent.provider,
        "model": agent.model,
        "avatar": agent.avatar,
        "avatar_url": f"/api/agents/avatar/{agent.avatar_image}" if agent.avatar_image else None,
        "reasoning": agent.reasoning,
        "tool_mode": agent.tool_mode,
        "files": len(agent.files),
        "links": len(agent.links),
        "last_activity": info.get("last"),
        "unread": int(info.get("unread") or 0),
        "pinned": bool(info.get("pinned")),
        "muted": bool(info.get("muted")),
        "muted_until": info.get("muted_until"),
        "mute_forever": bool(info.get("mute_forever")),
        "untrusted": bool(agent.frontmatter.get("untrusted")),
    }


def _lesson_out(view: LessonView) -> LessonOut:
    return LessonOut(
        id=view.id,
        text=view.text,
        scope=view.scope,
        where=view.where,
        source=view.source,
        created_at=view.created_at,
    )


def _workflow_out(state: AppState, wf: Workflow, summary: dict[str, Any]) -> WorkflowOut:
    info = summary.get(f"workflow:{wf.slug}", {})
    names = {a.slug: a.name for a in state.agents.all()}
    return WorkflowOut(
        slug=wf.slug,
        name=wf.name,
        description=wf.description,
        group=wf.group,
        active=wf.active,
        steps=[
            {
                "agent": s.agent,
                "agent_name": names.get(s.agent, ""),
                "task": s.task,
                "verify_agent": s.verify_agent,
                "verify_name": names.get(s.verify_agent, "") if s.verify_agent else "",
                "max_retries": s.max_retries,
            }
            for s in wf.steps
        ],
        content_hash=wf.content_hash,
        last_activity=info.get("last"),
        unread=int(info.get("unread") or 0),
        pinned=bool(info.get("pinned")),
        missing_agents=sorted(
            {a for s in wf.steps for a in (s.agent, s.verify_agent) if a and a not in names}
        ),
        untrusted=wf.untrusted,
    )


def _skill_files(state: AppState, slug: str) -> dict[str, str]:
    """A Brain skill's files for a share package; system skills stay out."""
    try:
        skill = state.skills.get(slug)
    except NotFoundError:
        return {}
    if skill.readonly:
        return {}
    files = {}
    note = state.brain.read(skill.path)
    files[skill.path] = render_note(note.frontmatter, note.body)
    for ref in skill.references:
        ref_note = state.brain.read(f"skills/{slug}/{ref}")
        files[f"skills/{slug}/{ref}"] = render_note(ref_note.frontmatter, ref_note.body)
    return files


def _run_out(row: Any) -> RunOut:
    return RunOut(
        id=row.id,
        slug=row.slug,
        name=row.name,
        number=row.number,
        source=row.source,
        status=row.status,
        input=row.input,
        output=row.output,
        error=row.error,
        steps=list(row.steps or []),
        seconds=row.seconds,
        conversation_id=row.conversation_id,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


# -- assistants -----------------------------------------------------------------------------


@router.get("/api/agents")
def list_agents(state: StateDep, info: SessionDep) -> AgentsOut:
    """Every assistant (without instructions), the tags in use and Eve Core's state."""
    summary = state.persona.summary(info.user_id)
    core = summary.get(CORE, {})
    provider, model = state.persona.core_model()
    return AgentsOut(
        agents=[AgentOut(**_agent_out(a, summary)) for a in state.agents.all()],
        tags=[{"name": name, "count": count} for name, count in state.agents.tags()],
        core=CoreOut(
            provider=provider,
            model=model,
            last_activity=core.get("last"),
            unread=int(core.get("unread") or 0),
            muted=bool(core.get("muted")),
            muted_until=core.get("muted_until"),
            mute_forever=bool(core.get("mute_forever")),
        ),
    )


@router.get("/api/agents/{slug}")
def get_agent(slug: SlugPath, state: StateDep, info: SessionDep) -> AgentDetail:
    agent = state.agents.get(slug)
    summary = state.persona.summary(info.user_id)
    return AgentDetail(
        **_agent_out(agent, summary),
        prompt=agent.prompt,
        content_hash=agent.content_hash,
        file_list=[
            AssetFileOut(
                path=f.path, name=f.name, pinned=f.pinned, exists=state.brain.exists(f.path)
            )
            for f in agent.files
        ],
        link_list=[AssetLinkOut(url=x.url, label=x.label, pinned=x.pinned) for x in agent.links],
        repo_list=[AssetRepoOut(repo=r.repo, ref=r.ref) for r in agent.repos],
        from_store=isinstance(agent.frontmatter.get("store"), dict),
        memory=state.agents.memory(slug),
        memory_path=state.agents.memory_path(slug),
        workflows=state.workflows.using(slug),
    )


@router.post("/api/agents", status_code=201)
def create_agent(
    body: AgentIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    if body.provider:
        state.chat.check_provider(body.provider)
    slug = state.agents.free_slug(body.name)
    commit = state.agents.save(
        slug,
        name=body.name,
        role=body.role,
        prompt=body.prompt,
        skills=body.skills,
        provider=body.provider,
        model=body.model,
        tags=body.tags,
        actor=info.username,
        create_only=True,
        untrusted=False,
        avatar=body.avatar,
        reasoning=body.reasoning,
        tool_mode=body.tool_mode,
    )
    _audit(state, request, info.username, "agent.create", slug)
    return {"slug": slug, "commit": commit}


@router.put("/api/agents/{slug}")
def update_agent(
    slug: SlugPath, body: AgentIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    state.agents.get(slug)
    if body.provider:
        state.chat.check_provider(body.provider)
    commit = state.agents.save(
        slug,
        name=body.name,
        role=body.role,
        prompt=body.prompt,
        skills=body.skills,
        provider=body.provider,
        model=body.model,
        actor=info.username,
        base_hash=body.base_hash,
        untrusted=False,
        avatar=body.avatar,
        reasoning=body.reasoning,
        tool_mode=body.tool_mode,
    )
    _audit(state, request, info.username, "agent.update", slug)
    return {"slug": slug, "commit": commit}


def _avatars(state: AppState) -> AgentAvatars:
    return AgentAvatars(state.settings.data_dir / "agent-avatars")


@router.put("/api/agents/{slug}/avatar")
async def upload_agent_avatar(
    slug: SlugPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Use a picture for the assistant: the raw bytes of a square PNG the web app made."""
    await asyncio.to_thread(state.agents.get, slug)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "image/png":
        raise InvalidAvatarError("picture must be a PNG file")
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > AVATAR_MAX_BYTES:
        raise InvalidAvatarError(f"picture must be at most {AVATAR_MAX_BYTES // 1024} KB")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > AVATAR_MAX_BYTES:
            raise InvalidAvatarError(f"picture must be at most {AVATAR_MAX_BYTES // 1024} KB")
        chunks.append(chunk)
    return await asyncio.to_thread(_keep_avatar, state, request, info, slug, b"".join(chunks))


def _keep_avatar(
    state: AppState, request: Request, info: SessionInfo, slug: str, data: bytes
) -> dict[str, str | None]:
    store = _avatars(state)
    name = store.save(data)
    try:
        commit, before = state.agents.set_avatar_image(slug, name, actor=info.username)
    except BaseException:
        store.remove(name)
        raise
    store.remove(before)
    _audit(state, request, info.username, "agent.avatar", slug)
    return {"slug": slug, "commit": commit, "avatar_url": f"/api/agents/avatar/{name}"}


@router.delete("/api/agents/{slug}/avatar")
def remove_agent_avatar(
    slug: SlugPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Drop the uploaded picture (the mascot, or the letter, shows again)."""
    state.agents.get(slug)
    commit, before = state.agents.set_avatar_image(slug, "", actor=info.username)
    _avatars(state).remove(before)
    _audit(state, request, info.username, "agent.avatar_remove", slug)
    return {"slug": slug, "commit": commit}


@router.get("/api/agents/avatar/{name}")
def get_agent_avatar(
    state: StateDep,
    _: BackgroundSessionDep,
    name: Annotated[str, Path(max_length=40)],
) -> Response:
    """An uploaded picture; its name changes with every upload."""
    path = _avatars(state).path(name)
    try:
        data = path.read_bytes() if path is not None else None
    except OSError:
        data = None
    if data is None:
        raise NotFoundError("no such picture")
    return Response(
        data,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": "inline",
        },
    )


@router.delete("/api/agents/{slug}")
def delete_agent(
    slug: SlugPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Delete the assistant's note (its memory folder and lessons stay)."""
    commit = state.agents.delete(slug, actor=info.username)
    # Its Auto rhythm and check-backs go with it (ma_nguon-mau voids its signals).
    state.auto.forget(slug)
    # Its unfinished goals stop: a new assistant with the same slug must not inherit them.
    state.goals.forget_agent(slug)
    _audit(state, request, info.username, "agent.delete", slug)
    return {"slug": slug, "commit": commit}


@router.put("/api/agents/{slug}/tags")
def set_tags(
    slug: SlugPath, body: TagsIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.agents.set_tags(slug, body.tags, actor=info.username)
    _audit(state, request, info.username, "agent.tags", slug)
    return {"slug": slug, "commit": commit}


@router.post("/api/agents/tags/rename")
def rename_tag(
    body: TagRename, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.agents.rename_tag(body.old, body.new, actor=info.username)
    _audit(state, request, info.username, "agent.tag_rename", body.old)
    return {"commit": commit}


@router.post("/api/agents/tags/delete")
def delete_tag(
    body: TagDelete, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.agents.delete_tag(body.tag, actor=info.username)
    _audit(state, request, info.username, "agent.tag_delete", body.tag)
    return {"commit": commit}


@router.post("/api/agents/{slug}/files")
def add_file(
    slug: SlugPath, body: FileIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.agents.add_file(slug, body.path, actor=info.username, name=body.name)
    _audit(state, request, info.username, "agent.file_add", slug)
    return {"slug": slug, "commit": commit}


@router.post("/api/agents/{slug}/links")
def add_link(
    slug: SlugPath, body: LinkIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.agents.add_link(slug, body.url, actor=info.username, label=body.label)
    _audit(state, request, info.username, "agent.link_add", slug)
    return {"slug": slug, "commit": commit}


@router.post("/api/agents/{slug}/upload-folder")
def agent_upload_folder(slug: SlugPath, state: StateDep, _: SessionDep) -> dict[str, str]:
    """Make the folder of the files uploaded for this assistant (``agent-files/<slug>``), before
    the page sends them; each one is then attached with ``/files``."""
    state.agents.get(slug)
    rel = f"agent-files/{slug}"
    full = FileArea(state.brain).resolve(rel)[1]
    full.mkdir(parents=True, exist_ok=True, mode=0o700)
    return {"path": rel}


@router.get("/api/agents/{slug}/jobs")
def list_agent_jobs(slug: SlugPath, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """The "Công việc" tab: jobs of Teams, goals and Quy trình runs this assistant works in."""
    state.agents.get(slug)
    return {"jobs": agent_jobs(state.db, slug)}


@router.post("/api/agents/{slug}/repos")
def add_repo(
    slug: SlugPath, body: RepoIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """A GitHub repository every chat with the assistant reads (a snapshot, on its own branch
    of the chat; it is downloaded when a chat starts, not now)."""
    commit = state.agents.add_repo(slug, body.repo, body.ref, actor=info.username)
    _audit(state, request, info.username, "agent.repo_add", slug)
    return {"slug": slug, "commit": commit}


@router.post("/api/agents/{slug}/assets/remove")
def remove_asset(
    slug: SlugPath, body: AssetRef, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    """Take a file or link off the assistant (the file stays in the Brain)."""
    commit = state.agents.remove_asset(slug, body.kind, body.ref, actor=info.username)
    _audit(state, request, info.username, "agent.asset_remove", slug)
    return {"slug": slug, "commit": commit}


@router.post("/api/agents/{slug}/assets/pin")
def pin_asset(
    slug: SlugPath, body: AssetRef, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.agents.pin_asset(slug, body.kind, body.ref, body.pinned, actor=info.username)
    _audit(state, request, info.username, "agent.asset_pin", slug)
    return {"slug": slug, "commit": commit}


@router.get("/api/agents/{slug}/lessons")
def list_lessons(slug: SlugPath, state: StateDep, _: SessionDep) -> list[LessonOut]:
    """The "Đã học" tab: lessons in use, the owner's first."""
    state.agents.get(slug)
    return [_lesson_out(v) for v in state.lessons.listing(slug)]


@router.post("/api/agents/{slug}/lessons", status_code=201)
def add_lesson(
    slug: SlugPath, body: LessonIn, request: Request, state: StateDep, info: SessionDep
) -> LessonOut:
    """A lesson the owner adds applies everywhere (scope ``*``), as in ma_nguon-mau."""
    state.agents.get(slug)
    view = state.lessons.add(slug, "*", body.text, source="owner", by=info.username)
    _audit(state, request, info.username, "agent.lesson_add", slug)
    return _lesson_out(view)


@router.put("/api/agents/{slug}/lessons/{lesson_id}")
def edit_lesson(
    slug: SlugPath,
    lesson_id: int,
    body: LessonIn,
    request: Request,
    state: StateDep,
    info: SessionDep,
) -> LessonOut:
    view = state.lessons.edit(slug, lesson_id, body.text, by=info.username)
    _audit(state, request, info.username, "agent.lesson_edit", f"{slug}:{lesson_id}")
    return _lesson_out(view)


@router.delete("/api/agents/{slug}/lessons/{lesson_id}")
def revoke_lesson(
    slug: SlugPath, lesson_id: int, request: Request, state: StateDep, info: SessionDep
) -> LessonOut:
    """Revoke: no longer loaded, kept in the history, not learned again."""
    view = state.lessons.revoke(slug, lesson_id, by=info.username)
    _audit(state, request, info.username, "agent.lesson_revoke", f"{slug}:{lesson_id}")
    return _lesson_out(view)


@router.post("/api/agents/{slug}/lessons/{lesson_id}/restore")
def restore_lesson(
    slug: SlugPath, lesson_id: int, request: Request, state: StateDep, info: SessionDep
) -> LessonOut:
    view = state.lessons.restore(slug, lesson_id, by=info.username)
    _audit(state, request, info.username, "agent.lesson_restore", f"{slug}:{lesson_id}")
    return _lesson_out(view)


@router.get("/api/agents/{slug}/export")
def export_agent(slug: SlugPath, state: StateDep, _: SessionDep) -> Response:
    data = state.agents.export(slug, lambda s: _skill_files(state, s))
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{slug}.eve.zip"'},
    )


# -- personas (list state) ------------------------------------------------------------------


@router.put("/api/personas/{persona}/pin", status_code=204)
def pin_persona(persona: PersonaPath, body: PinIn, state: StateDep, _: SessionDep) -> None:
    state.persona.check(persona)
    state.persona.set_pinned(persona, body.pinned)


@router.put("/api/personas/{persona}/mute", status_code=204)
def mute_persona(persona: PersonaPath, body: MuteIn, state: StateDep, _: SessionDep) -> None:
    """Silence notices of an assistant: messages still reach its chat and the bell."""
    state.persona.check(persona)
    if body.choice is not None and body.choice not in MUTE_CHOICES:
        raise InvalidAgentError("unknown mute choice")
    state.persona.mute(persona, body.choice, state.jobs.tasks.tz)


@router.post("/api/personas/{persona}/opened", status_code=204)
def opened_persona(persona: PersonaPath, state: StateDep, _: SessionDep) -> None:
    state.persona.check(persona)
    state.persona.opened(persona)


@router.put("/api/personas/core/model", status_code=204)
def set_core_model(body: ModelIn, request: Request, state: StateDep, info: SessionDep) -> None:
    """Eve Core's Model for all its chats; empty follows the main chat."""
    if body.provider:
        state.chat.check_provider(body.provider)
    state.persona.set_core_model(body.provider, body.model)
    _audit(state, request, info.username, "core.model", body.provider or "-")


# -- workflows ------------------------------------------------------------------------------


@router.get("/api/workflows")
def list_workflows(state: StateDep, info: SessionDep) -> list[WorkflowOut]:
    summary = state.persona.summary(info.user_id)
    return [_workflow_out(state, wf, summary) for wf in state.workflows.all()]


@router.get("/api/workflows/runs/{run_id}")
def get_run(
    run_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")], state: StateDep, _: SessionDep
) -> RunOut:
    row = state.workflow_runner.run_of(run_id)
    if row is None:
        raise NotFoundError("run not found")
    return _run_out(row)


@router.post("/api/workflows/runs/{run_id}/stop")
def stop_run(
    run_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    request: Request,
    state: StateDep,
    info: SessionDep,
) -> dict[str, bool]:
    """ "Dừng" for a run that goes on in the background (after its page was closed or
    reloaded, QA5-002): the step in hand is cut and the run ends as "stopped"."""
    row = state.workflow_runner.run_of(run_id)
    if row is None:
        raise NotFoundError("run not found")
    stopped = state.workflow_runner.stop(run_id)
    if stopped:
        _audit(state, request, info.username, "workflow.run.stop", row.slug)
    return {"stopped": stopped}


@router.get("/api/workflows/{slug}")
def get_workflow(slug: SlugPath, state: StateDep, info: SessionDep) -> WorkflowOut:
    return _workflow_out(state, state.workflows.get(slug), state.persona.summary(info.user_id))


def _steps(body: WorkflowIn) -> list[Step]:
    return [Step(s.agent, s.task, s.verify_agent, s.max_retries) for s in body.steps]


@router.post("/api/workflows", status_code=201)
def create_workflow(
    body: WorkflowIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    slug = state.workflows.free_slug(body.name)
    commit = state.workflows.save(
        slug,
        name=body.name,
        description=body.description,
        group=body.group,
        steps=_steps(body),
        actor=info.username,
        agent_exists=state.agents.exists,
        active=True,
        create_only=True,
        untrusted=False,
    )
    _audit(state, request, info.username, "workflow.create", slug)
    return {"slug": slug, "commit": commit}


@router.put("/api/workflows/{slug}")
def update_workflow(
    slug: SlugPath, body: WorkflowIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    state.workflows.get(slug)
    commit = state.workflows.save(
        slug,
        name=body.name,
        description=body.description,
        group=body.group,
        steps=_steps(body),
        actor=info.username,
        agent_exists=state.agents.exists,
        base_hash=body.base_hash,
        untrusted=False,
    )
    _audit(state, request, info.username, "workflow.update", slug)
    return {"slug": slug, "commit": commit}


@router.post("/api/workflows/{slug}/active")
def set_workflow_active(
    slug: SlugPath, body: ActiveIn, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.workflows.set_active(slug, body.active, actor=info.username)
    _audit(
        state, request, info.username, "workflow.active" if body.active else "workflow.off", slug
    )
    return {"slug": slug, "commit": commit}


@router.delete("/api/workflows/{slug}")
def delete_workflow(
    slug: SlugPath, request: Request, state: StateDep, info: SessionDep
) -> dict[str, str | None]:
    commit = state.workflows.delete(slug, actor=info.username)
    _audit(state, request, info.username, "workflow.delete", slug)
    return {"slug": slug, "commit": commit}


@router.get("/api/workflows/{slug}/runs")
def list_runs(slug: SlugPath, state: StateDep, _: SessionDep) -> list[RunOut]:
    return [_run_out(r) for r in state.workflow_runner.runs(slug)]


@router.get("/api/workflows/{slug}/export")
def export_workflow(slug: SlugPath, state: StateDep, _: SessionDep) -> Response:
    def agent_note(agent: str) -> tuple[str, str] | None:
        if not state.agents.exists(agent):
            return None
        found = state.agents.get(agent)
        note = state.brain.read(found.path)
        return found.path, render_note(note.frontmatter, note.body)

    data = state.workflows.export(slug, agent_note, lambda s: _skill_files(state, s))
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{slug}.eve.zip"'},
    )


# -- share (import) -------------------------------------------------------------------------


async def _body(request: Request) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > IMPORT_MAX_BYTES:
            raise TooLargeError("the file is larger than 2 MB")
        chunks.append(chunk)
    return b"".join(chunks)


PREVIEW_MAX = 1500


def _excerpt(text: str) -> str:
    text = (text or "").strip()
    return text if len(text) <= PREVIEW_MAX else text[:PREVIEW_MAX] + "…"


def _plan(state: AppState, data: bytes) -> dict[str, Any]:
    """What the package would add, with the text the owner should read first: the
    instructions of an assistant, the tasks of a workflow, the text of a skill (review 2B, M3)."""
    package = read_share(data)
    agents = []
    for slug, text in package.agents.items():
        fm, body = parse_share_note(slug, text)
        raw_assets = fm.get("assets")
        assets: dict[str, Any] = raw_assets if isinstance(raw_assets, dict) else {}
        listed = assets.get("files")
        listed = listed if isinstance(listed, list) else []
        files = [str(f.get("path") or "") for f in listed if isinstance(f, dict)]
        agents.append(
            {
                "slug": slug,
                "name": str(fm.get("name") or slug),
                "exists": state.agents.exists(slug),
                "role": str(fm.get("role") or "")[:300],
                "text": _excerpt(body),
                "files": files[:20],
            }
        )
    workflows = []
    for slug, text in package.workflows.items():
        fm, _ = parse_share_note(slug, text)
        raw_steps = fm.get("steps")
        steps: list[Any] = raw_steps if isinstance(raw_steps, list) else []
        tasks = [f"{s.get('agent', '')}: {s.get('task', '')}" for s in steps if isinstance(s, dict)]
        workflows.append(
            {
                "slug": slug,
                "name": str(fm.get("name") or slug),
                "exists": state.brain.exists(f"workflows/{slug}.md"),
                "role": str(fm.get("description") or "")[:300],
                "text": _excerpt("\n".join(tasks)),
                "files": [],
            }
        )
    have = {s.slug for s in state.skills.all()}
    skills = []
    for slug, parts in package.skills.items():
        main = parts.get("SKILL.md", "")
        fm, body = parse_share_note(slug, main) if main else ({}, "")
        skills.append(
            {
                "slug": slug,
                "exists": slug in have,
                "role": str(fm.get("description") or "")[:300],
                "text": _excerpt(body),
            }
        )
    return {"kind": package.kind, "agents": agents, "workflows": workflows, "skills": skills}


@router.post("/api/agents/import/preview")
async def preview_import(request: Request, state: StateDep, _: SessionDep) -> dict[str, Any]:
    """What an uploaded ``.zip`` holds; nothing is written. What already exists in this Brain
    is kept as it is (the receiver's version wins, as in ma_nguon-mau)."""
    return await asyncio.to_thread(_plan, state, await _body(request))


@router.post("/api/agents/import", status_code=201)
async def import_package(request: Request, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """Add what the package holds and this Brain lacks, in one commit."""
    return await asyncio.to_thread(_import, state, request, info, await _body(request))


def _import(state: AppState, request: Request, info: SessionInfo, data: bytes) -> dict[str, Any]:
    package = read_share(data)
    plan = _plan(state, data)
    files: dict[str, str] = {}
    # Everything imported is someone else's text: marked untrusted (a chat that uses it is
    # guarded) until the owner saves it from the form; pins are dropped, so a package cannot
    # make an assistant load a private note into its prompt; skills arrive switched off
    # (security review 2B, M3).
    for slug, text in package.agents.items():
        if not state.agents.exists(slug):
            frontmatter, body = parse_share_note(slug, text)
            frontmatter["untrusted"] = True
            assets = frontmatter.get("assets")
            if isinstance(assets, dict):
                for key in ("files", "links"):
                    listed = assets.get(key)
                    for item in listed if isinstance(listed, list) else []:
                        if isinstance(item, dict):
                            item["pinned"] = False
            files[f"agents/{slug}.md"] = render_note(frontmatter, body)
    for slug, text in package.workflows.items():
        if not state.brain.exists(f"workflows/{slug}.md"):
            frontmatter, body = parse_share_note(slug, text)
            frontmatter["untrusted"] = True
            files[f"workflows/{slug}.md"] = render_note(frontmatter, body)
    have = {s.slug for s in state.skills.all()}
    for slug, parts in package.skills.items():
        if slug in have:
            continue
        for name, text in parts.items():
            frontmatter, body = parse_share_note(slug, text)
            # Imported text is someone else's: it never says it came from the owner.
            frontmatter.pop("created_by", None)
            frontmatter["untrusted"] = True
            if name == "SKILL.md":
                frontmatter["enabled"] = False
            files[f"skills/{slug}/{name}"] = render_note(frontmatter, body)
    if not files:
        return {"commit": None, **plan}
    commit = state.brain.write_many(files, message=f"eve: import Trợ lý ({info.username})")
    _audit(state, request, info.username, "agent.import", ",".join(sorted(files))[:200])
    return {"commit": commit, **plan}
