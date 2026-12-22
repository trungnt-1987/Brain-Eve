# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Team API (v0.0.3 A4). Owner session only, with the CSRF header on every change: a line in
a chat never approves anything, changes a setting or deletes a team."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, Field

from eve.agents.store import IMPORT_MAX_BYTES, read_share
from eve.auth.routes import BackgroundSessionDep, SessionDep, StateDep
from eve.brain.notes import render_note
from eve.core.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
)
from eve.learning.extract import tokens
from eve.state import AppState
from eve.teams import share
from eve.teams.docs import MAX_DOCS, TeamDocError
from eve.teams.service import (
    ATTACH_PER_MESSAGE,
    CAP_RANGES,
    OVERLOAD_AT,
    ApprovalView,
    JobView,
    MessageView,
    StepView,
    TeamView,
)
from eve.teams.share import TeamShareError

router = APIRouter(tags=["teams"])

TeamPath = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
SlugPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
#: Row ids in a path: a too-large number is a 422, not a database error.
IdPath = Annotated[int, Path(ge=1, le=2**31 - 1)]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]


class MemberOut(BaseModel):
    slug: str
    name: str
    role: str
    leader: bool
    missing: bool


class TeamOut(BaseModel):
    id: str
    name: str
    purpose: str
    leader: str
    status: str
    approval: str
    level: int
    caps: dict[str, int | None]
    rev: int
    members: list[MemberOut]
    jobs_open: int
    approvals: int
    last_message_id: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, view: TeamView) -> TeamOut:
        data = dict(view.__dict__)
        data["members"] = [MemberOut(**m.__dict__) for m in view.members]
        return cls(**data)


class TeamList(BaseModel):
    teams: list[TeamOut]
    count: int
    overload_at: int
    cap_ranges: dict[str, list[int]]


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    purpose: str = Field(default="", max_length=2000)
    members: list[Slug] = Field(min_length=1, max_length=12)
    leader: Slug | Literal[""] = ""


class TeamPatch(BaseModel):
    rev: int
    name: str | None = Field(default=None, max_length=120)
    purpose: str | None = Field(default=None, max_length=2000)
    leader: Slug | None = None
    approval: Literal["outside", "plan", "step", "auto"] | None = None
    level: Literal[1, 2, 3] | None = None
    caps: dict[str, int | None] | None = None
    #: The owner confirmed "Team tự làm, không hỏi" or "Tự quản cả team" in the dialog.
    confirm: bool = False


class MemberIn(BaseModel):
    agent: Slug


class ArchiveIn(BaseModel):
    on: bool


class MessageOut(BaseModel):
    id: int
    author: str
    author_name: str
    kind: str
    text: str
    meta: dict[str, Any]
    job_id: int | None
    created_at: datetime

    @classmethod
    def of(cls, view: MessageView) -> MessageOut:
        return cls(**view.__dict__)


class MessagesOut(BaseModel):
    messages: list[MessageOut]
    pending: list[dict[str, Any]]


class PostIn(BaseModel):
    text: str = Field(default="", max_length=8000)
    client_msg_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")
    as_job: bool = False
    #: Brain paths sent with the message (the clip of the team box, table 5 F3): each joins
    #: the team's documents.
    attachments: list[Annotated[str, Field(min_length=1, max_length=600)]] = Field(
        default_factory=list, max_length=ATTACH_PER_MESSAGE
    )


class StepOut(BaseModel):
    id: int
    kind: str
    agent: str
    brief: str
    status: str
    output: str
    seq: int
    depth: int
    job_rev: int
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, view: StepView) -> StepOut:
        return cls(**view.__dict__)


class ApprovalOut(BaseModel):
    id: int
    job_id: int
    step_id: int | None
    kind: str
    title: str
    detail: str
    held_ops: list[dict[str, Any]]
    status: str
    note: str
    decided_by: str
    decided_at: datetime | None
    created_at: datetime
    #: The item in the shared "Phê duyệt" queue (4B).
    queue_id: str | None = None

    @classmethod
    def of(cls, view: ApprovalView) -> ApprovalOut:
        return cls(**view.__dict__)


class JobOut(BaseModel):
    id: int
    team_id: str
    title: str
    brief: str
    status: str
    blocked: str
    blocked_note: str
    prio: int
    rev: int
    opened_by: str
    result: str
    caps: dict[str, int | None]
    turns: int
    steps: int
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    step_list: list[StepOut] = []
    approval_list: list[ApprovalOut] = []

    @classmethod
    def of(cls, view: JobView) -> JobOut:
        data = dict(view.__dict__)
        data["step_list"] = [StepOut.of(s) for s in view.step_list]
        data["approval_list"] = [ApprovalOut.of(a) for a in view.approval_list]
        return cls(**data)


class PostOut(BaseModel):
    message: MessageOut
    job: JobOut | None
    replies: list[str]
    created: bool


class CommandIn(BaseModel):
    action: Literal["top", "up", "down", "edit", "cancel", "retry", "extend"]
    brief: str | None = Field(default=None, max_length=8000)


class DecisionIn(BaseModel):
    action: Literal["approve", "changes", "reject"]
    note: str = Field(default="", max_length=1000)
    #: One per click on the card: the same click sent twice decides once.
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")


class ProposalIn(BaseModel):
    accept: bool


class PinIn(BaseModel):
    text: str = Field(default="", max_length=500)
    message_id: int | None = Field(default=None, ge=1, le=2**31 - 1)


class PinOut(BaseModel):
    id: int
    text: str
    message_id: int | None
    created_at: datetime


class TeamDetail(BaseModel):
    team: TeamOut
    decisions: list[PinOut]


@router.get("/api/teams")
def list_teams(state: StateDep, info: BackgroundSessionDep, archived: bool = False) -> TeamList:
    return TeamList(
        teams=[TeamOut.of(t) for t in state.teams.all(archived=archived)],
        count=state.teams.count(),
        overload_at=OVERLOAD_AT,
        cap_ranges={k: list(v) for k, v in CAP_RANGES.items()},
    )


@router.post("/api/teams", status_code=201)
def create_team(body: TeamIn, state: StateDep, info: SessionDep) -> TeamOut:
    return TeamOut.of(
        state.teams.create(
            body.name,
            purpose=body.purpose,
            members=list(body.members),
            leader=body.leader,
            actor=info.username,
        )
    )


# -- share a team (v0.1.0, F9) --------------------------------------------------------------


async def _share_body(request: Request) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > IMPORT_MAX_BYTES:
            raise TeamShareError("the file is larger than 2 MB")
        chunks.append(chunk)
    return b"".join(chunks)


def _skill_exists(state: AppState) -> Any:
    have = {s.slug for s in state.skills.all()}
    return lambda slug: slug in have


def _skill_text(state: AppState, slug: str) -> dict[str, str]:
    """A Brain skill's files for a share package; system skills stay out."""
    try:
        skill = state.skills.get(slug)
    except NotFoundError:
        return {}
    if skill.readonly:
        return {}
    note = state.brain.read(skill.path)
    files = {skill.path: render_note(note.frontmatter, note.body)}
    for ref in skill.references:
        ref_note = state.brain.read(f"skills/{slug}/{ref}")
        files[f"skills/{slug}/{ref}"] = render_note(ref_note.frontmatter, ref_note.body)
    return files


def _agent_skills(state: AppState, agent: str) -> dict[str, str]:
    files: dict[str, str] = {}
    for skill in state.agents.get(agent).skills:
        files.update(_skill_text(state, skill))
    return files


@router.get("/api/teams/{team_id}/export")
def export_team_file(
    team_id: TeamPath,
    state: StateDep,
    info: SessionDep,
    decisions: Annotated[bool, Query()] = True,
) -> Response:
    """The team as one ``.eve-team.zip``: who is in it, their instructions and skills, and the
    pinned decisions when asked. No chat, files, folder, limits or Models (see eve.teams.share)."""
    team = state.teams.get(team_id)

    def note_of(slug: str) -> tuple[dict[str, Any], str]:
        found = state.agents.get(slug)
        note = state.brain.read(found.path)
        return dict(note.frontmatter), note.body

    data = share.export_team(
        team,
        [d["text"] for d in state.teams.decisions(team_id)],
        note_of,
        lambda slug: _agent_skills(state, slug),
        with_decisions=decisions,
    )
    state.audit.record(
        "team.export", "success", actor=info.username, target=team_id, details={"bytes": len(data)}
    )
    # Accents are folded, not dropped ("Tàu cướp biển" -> tau-cuop-bien), as an assistant's
    # export does (QA5-012).
    name = re.sub(r"[^a-z0-9]+", "-", "-".join(tokens(team.name)))[:40].strip("-") or "team"
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.eve-team.zip"'},
    )


@router.post("/api/teams/import/preview")
async def preview_team_import(
    request: Request, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    """What an uploaded team file would add. Nothing is written."""
    package = read_share(await _share_body(request))
    return share.plan(package, state.agents.exists, _skill_exists(state))


@router.post("/api/teams/import", status_code=201)
async def import_team_file(
    request: Request,
    state: StateDep,
    info: SessionDep,
    decisions: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    """Add the assistants and skills this Brain lacks, then the team. Pinned decisions only
    with ``decisions=true``. Assistants arrive as someone else's text (``untrusted``) and skills
    switched off; the team starts at the safest level."""
    package = read_share(await _share_body(request))
    block = share.read_team(package)
    files = share.files_to_write(package, state.agents.exists, _skill_exists(state))
    if files:
        state.brain.write_many(files, message=f"eve: import team ({info.username})")
    members = [m for m in block["members"] if state.agents.exists(m)]
    if not members:
        raise TeamShareError("none of the assistants of this team could be added")
    leader = block["leader"] if block["leader"] in members else members[0]
    team = state.teams.create(
        block["name"], purpose=block["purpose"], members=members, leader=leader, actor=info.username
    )
    pinned = 0
    if decisions:
        for text in block["decisions"]:
            state.teams.pin(team.id, actor="import", text=text)
            pinned += 1
    state.audit.record(
        "team.import",
        "success",
        actor=info.username,
        target=team.id,
        details={"members": members, "added": sorted(files)[:50], "decisions": pinned},
    )
    return {
        "team": TeamOut.of(team).model_dump(mode="json"),
        "added": sorted(files),
        "missing": [m for m in block["members"] if m not in members],
        "decisions": pinned,
    }


@router.get("/api/teams/approvals")
def all_approvals(state: StateDep, info: BackgroundSessionDep) -> list[ApprovalOut]:
    """What waits for the owner in every team (the shared "Phê duyệt" list comes later)."""
    return [ApprovalOut.of(a) for a in state.teams.approvals()]


@router.get("/api/teams/{team_id}")
def get_team(team_id: TeamPath, state: StateDep, info: BackgroundSessionDep) -> TeamDetail:
    return TeamDetail(
        team=TeamOut.of(state.teams.get(team_id)),
        decisions=[PinOut(**d) for d in state.teams.decisions(team_id)],
    )


@router.patch("/api/teams/{team_id}")
def update_team(team_id: TeamPath, body: TeamPatch, state: StateDep, info: SessionDep) -> TeamOut:
    """ "Cài đặt Team": name, purpose, coordinator, approval mode, level and limits."""
    return TeamOut.of(
        state.teams.update(
            team_id,
            body.rev,
            actor=info.username,
            name=body.name,
            purpose=body.purpose,
            leader=body.leader,
            approval=body.approval,
            level=body.level,
            caps=body.caps,
            confirm=body.confirm,
        )
    )


@router.post("/api/teams/{team_id}/members")
def add_member(team_id: TeamPath, body: MemberIn, state: StateDep, info: SessionDep) -> TeamOut:
    return TeamOut.of(state.teams.add_member(team_id, body.agent, actor=info.username))


@router.delete("/api/teams/{team_id}/members/{slug}")
def remove_member(team_id: TeamPath, slug: SlugPath, state: StateDep, info: SessionDep) -> TeamOut:
    return TeamOut.of(state.teams.remove_member(team_id, slug, actor=info.username))


@router.post("/api/teams/{team_id}/archive")
def archive_team(team_id: TeamPath, body: ArchiveIn, state: StateDep, info: SessionDep) -> TeamOut:
    return TeamOut.of(state.teams.archive(team_id, body.on, actor=info.username))


@router.delete("/api/teams/{team_id}", status_code=204)
def delete_team(
    team_id: TeamPath, state: StateDep, info: SessionDep, confirm: bool = False
) -> None:
    state.teams.delete(team_id, confirm=confirm, actor=info.username)


@router.get("/api/teams/{team_id}/messages")
def messages(
    team_id: TeamPath,
    state: StateDep,
    info: BackgroundSessionDep,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> MessagesOut:
    rows = state.teams.messages(team_id, after=after, limit=limit)
    return MessagesOut(
        messages=[MessageOut.of(m) for m in rows],
        pending=state.teams.pending_replies(team_id),
    )


@router.post("/api/teams/{team_id}/messages")
def post_message(team_id: TeamPath, body: PostIn, state: StateDep, info: SessionDep) -> PostOut:
    # Each message can start several model turns: the same per-user limit as the chat.
    wait = state.chat_limiter.hit(f"chat:{info.user_id}")
    if wait:
        raise RateLimitedError("too many messages", retry_after=wait)
    files = []
    for path in dict.fromkeys(body.attachments):
        doc = state.team_docs.add_path(team_id, path, actor=info.username)
        files.append({"name": doc.name, "path": doc.path, "kind": doc.kind, "doc": doc.id})
    result = state.teams.post(
        team_id,
        body.text,
        client_msg_id=body.client_msg_id,
        as_job=body.as_job,
        actor=info.username,
        attachments=files,
    )
    return PostOut(
        message=MessageOut.of(result.message),
        job=JobOut.of(result.job) if result.job else None,
        replies=result.replies,
        created=result.created,
    )


@router.post("/api/teams/{team_id}/stop")
def stop(team_id: TeamPath, state: StateDep, info: SessionDep) -> dict[str, int]:
    """ "Dừng trả lời": replies that have not started are dropped."""
    return {"stopped": state.teams.stop_replies(team_id, actor=info.username)}


@router.post("/api/teams/{team_id}/proposals/{message_id}")
def proposal(
    team_id: TeamPath, message_id: IdPath, body: ProposalIn, state: StateDep, info: SessionDep
) -> MessageOut:
    return MessageOut.of(
        state.teams.proposal(team_id, message_id, body.accept, actor=info.username)
    )


@router.get("/api/teams/{team_id}/jobs")
def jobs(team_id: TeamPath, state: StateDep, info: BackgroundSessionDep) -> list[JobOut]:
    return [JobOut.of(j) for j in state.teams.jobs(team_id)]


@router.get("/api/teams/{team_id}/jobs/{job_id}")
def job(team_id: TeamPath, job_id: IdPath, state: StateDep, info: BackgroundSessionDep) -> JobOut:
    return JobOut.of(state.teams.job(team_id, job_id))


@router.post("/api/teams/{team_id}/jobs/{job_id}/commands")
def job_command(
    team_id: TeamPath, job_id: IdPath, body: CommandIn, state: StateDep, info: SessionDep
) -> JobOut:
    """Ưu tiên, Sửa yêu cầu, Huỷ, Thử lại, Cho thêm lượt."""
    return JobOut.of(
        state.teams.command(team_id, job_id, body.action, actor=info.username, brief=body.brief)
    )


@router.get("/api/teams/{team_id}/approvals")
def team_approvals(
    team_id: TeamPath, state: StateDep, info: BackgroundSessionDep, all: bool = False
) -> list[ApprovalOut]:
    state.teams.get(team_id)
    return [ApprovalOut.of(a) for a in state.teams.approvals(team_id, pending=not all)]


@router.post("/api/teams/{team_id}/approvals/{approval_id}")
async def decide(
    team_id: TeamPath, approval_id: IdPath, body: DecisionIn, state: StateDep, info: SessionDep
) -> ApprovalOut:
    """ "Duyệt", "Yêu cầu sửa", "Từ chối": once per card, through the shared "Phê duyệt"
    queue (compare-and-set and the click's key). Only the owner decides."""
    if info.role != "owner":
        raise PermissionDeniedError("only the owner decides approvals")
    return ApprovalOut.of(
        await state.teams.decide_card(
            team_id, approval_id, body.action, actor=info.username, key=body.key, note=body.note
        )
    )


@router.post("/api/teams/{team_id}/decisions", status_code=201)
def pin(team_id: TeamPath, body: PinIn, state: StateDep, info: SessionDep) -> PinOut:
    return PinOut(
        **state.teams.pin(team_id, actor=info.username, text=body.text, message_id=body.message_id)
    )


@router.delete("/api/teams/{team_id}/decisions/{decision_id}", status_code=204)
def unpin(team_id: TeamPath, decision_id: IdPath, state: StateDep, info: SessionDep) -> None:
    state.teams.unpin(team_id, decision_id, actor=info.username)


# -- documents, links and the working folder (4C, F4) ----------------------------------------


class DocOut(BaseModel):
    id: int
    kind: str
    name: str
    path: str
    url: str
    chars: int
    truncated: bool
    untrusted: bool
    added_by: str
    added_at: datetime


class DocsOut(BaseModel):
    docs: list[DocOut]
    folder: str | None
    #: The team's own folder of the Brain where the page uploads files.
    upload_folder: str
    max_docs: int


class DocIn(BaseModel):
    path: str = Field(default="", max_length=600)
    url: str = Field(default="", max_length=2000)
    name: str = Field(default="", max_length=200)


class FolderIn(BaseModel):
    path: str | None = Field(default=None, max_length=600)


def _docs_out(state: Any, team_id: str) -> DocsOut:
    docs, folder = state.team_docs.all(team_id)
    return DocsOut(
        docs=[DocOut(**d.__dict__) for d in docs],
        folder=folder,
        upload_folder=state.team_docs.upload_folder(team_id),
        max_docs=MAX_DOCS,
    )


@router.get("/api/teams/{team_id}/docs")
def team_docs(team_id: TeamPath, state: StateDep, info: SessionDep) -> DocsOut:
    return _docs_out(state, team_id)


@router.post("/api/teams/{team_id}/docs", status_code=201)
def add_doc(team_id: TeamPath, body: DocIn, state: StateDep, info: SessionDep) -> DocOut:
    """Attach a file or folder of the Brain (``path``) or a link (``url``)."""
    if body.url:
        view = state.team_docs.add_link(team_id, body.url, body.name, actor=info.username)
    elif body.path:
        view = state.team_docs.add_path(team_id, body.path, actor=info.username)
    else:
        raise TeamDocError("give a path or a link")
    state.audit.record(
        "team.doc",
        "success",
        actor=info.username,
        target=team_id,
        details={"kind": view.kind, "path": view.path, "url": view.url[:300]},
    )
    return DocOut(**view.__dict__)


class AssetOut(BaseModel):
    kind: str
    name: str
    path: str
    url: str
    exists: bool
    message_id: int
    at: datetime


class AssetsOut(BaseModel):
    files: list[AssetOut]
    links: list[AssetOut]


@router.get("/api/teams/{team_id}/assets")
def team_assets(team_id: TeamPath, state: StateDep, info: SessionDep) -> AssetsOut:
    """Files the assistants named and links sent in the team chat (shown only, F4)."""
    files, links = state.team_docs.assets(team_id)
    return AssetsOut(
        files=[AssetOut(**f.__dict__) for f in files],
        links=[AssetOut(**x.__dict__) for x in links],
    )


class UploadFolderOut(BaseModel):
    path: str


@router.post("/api/teams/{team_id}/docs/upload-folder")
def upload_folder(team_id: TeamPath, state: StateDep, info: SessionDep) -> UploadFolderOut:
    """Make the team's upload folder before the page sends files into it."""
    return UploadFolderOut(path=state.team_docs.upload_folder(team_id, make=True))


@router.delete("/api/teams/{team_id}/docs/{doc_id}", status_code=204)
def remove_doc(team_id: TeamPath, doc_id: IdPath, state: StateDep, info: SessionDep) -> None:
    view = state.team_docs.remove(team_id, doc_id)
    state.audit.record(
        "team.doc_remove",
        "success",
        actor=info.username,
        target=team_id,
        details={"kind": view.kind, "path": view.path, "url": view.url[:300]},
    )


@router.put("/api/teams/{team_id}/folder")
def set_folder(team_id: TeamPath, body: FolderIn, state: StateDep, info: SessionDep) -> DocsOut:
    folder = state.team_docs.set_folder(team_id, body.path or None)
    state.audit.record(
        "team.folder", "success", actor=info.username, target=team_id, details={"path": folder}
    )
    return _docs_out(state, team_id)


# ---------------------------------------------------------------------- 4D: judge and emoji
class JudgeMemberOut(BaseModel):
    agent: str
    name: str
    eagerness: str
    offset: float
    threshold: float
    #: Auto of the assistant is on: labels move its threshold (else they are only kept).
    resonance: bool


class JudgeDecisionOut(BaseModel):
    id: int
    agent: str
    name: str
    message_id: int
    root_id: int
    kind: str
    verdict: str
    score: float | None
    threshold: float | None
    reason: str
    code: str
    volunteer: bool
    reply_id: int | None
    ask_clarify: str
    react: str
    react_note: str
    features: dict[str, Any]
    excerpt: str
    label: str
    label_effect: str
    created_at: datetime


class JudgeOut(BaseModel):
    members: list[JudgeMemberOut]
    decisions: list[JudgeDecisionOut]


class EagernessIn(BaseModel):
    eagerness: Literal["low", "medium", "high"]


class LabelIn(BaseModel):
    label: Literal["should_speak", "should_silent", ""]


class ReactionOut(BaseModel):
    id: int
    message_id: int
    reactor: str
    name: str
    value: str
    emoji: str
    source: str


def _decision_out(state: Any, view: Any) -> JudgeDecisionOut:
    return JudgeDecisionOut(name=state.teams.author_name(f"agent:{view.agent}"), **view.__dict__)


@router.get("/api/teams/{team_id}/judge")
def judge(
    team_id: TeamPath,
    state: StateDep,
    info: BackgroundSessionDep,
    agent: Annotated[str | None, Query(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")] = None,
    before: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> JudgeOut:
    """ "Lên tiếng": each member's eagerness and threshold, and the decisions, newest first."""
    team = state.teams.get(team_id)
    slugs = [m.slug for m in team.members]
    names = {m.slug: m.name for m in team.members}
    return JudgeOut(
        members=[
            JudgeMemberOut(name=names.get(p["agent"], p["agent"]), **p)
            for p in state.teams.judge.profiles(team_id, slugs)
        ],
        decisions=[
            _decision_out(state, d)
            for d in state.teams.judge.decisions(team_id, agent=agent, limit=limit, before=before)
        ],
    )


@router.put("/api/teams/{team_id}/judge/members/{slug}")
def set_eagerness(
    team_id: TeamPath, slug: SlugPath, body: EagernessIn, state: StateDep, info: SessionDep
) -> dict[str, str]:
    """How readily an assistant speaks up by itself (all its teams, like ma_nguon-mau)."""
    team = state.teams.get(team_id)
    if slug not in {m.slug for m in team.members}:
        raise NotFoundError("not a member")
    value = state.teams.judge.set_eagerness(slug, body.eagerness, by=info.username)
    state.audit.record(
        "team.judge_eagerness",
        "success",
        actor=info.username,
        target=team_id,
        details={"agent": slug, "eagerness": value},
    )
    return {"agent": slug, "eagerness": value}


@router.post("/api/teams/{team_id}/judge/decisions/{decision_id}/label")
def label_decision(
    team_id: TeamPath, decision_id: IdPath, body: LabelIn, state: StateDep, info: SessionDep
) -> JudgeDecisionOut:
    """ "Đáng lẽ nên nói" / "Nên im (chen ngang)"; an empty label takes it back."""
    state.teams.get(team_id)
    view = state.teams.judge.label(team_id, decision_id, body.label, by=info.username)
    state.audit.record(
        "team.judge_label",
        "success",
        actor=info.username,
        target=team_id,
        details={"decision": decision_id, "label": body.label, "effect": view.label_effect},
    )
    return _decision_out(state, view)


@router.get("/api/teams/{team_id}/reactions")
def reactions(
    team_id: TeamPath,
    state: StateDep,
    info: BackgroundSessionDep,
    after: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
) -> list[ReactionOut]:
    """Emoji the assistants put on messages, after a reaction id (the page polls this)."""
    state.teams.get(team_id)
    return [
        ReactionOut(name=state.teams.author_name(r["reactor"]), **r)
        for r in state.teams.judge.reactions(team_id, after=after)
    ]


class OwnerReactionIn(BaseModel):
    #: like, love, haha, wow, sad or angry; null takes the owner's emoji away.
    emoji: str | None = Field(default=None, max_length=8)


@router.put("/api/teams/{team_id}/messages/{message_id}/reaction")
def owner_reaction(
    team_id: TeamPath,
    message_id: IdPath,
    body: OwnerReactionIn,
    state: StateDep,
    info: SessionDep,
) -> list[ReactionOut]:
    """The owner's emoji on an assistant's message (v0.1.0, F5). One per message, the same one
    again changes nothing, ``null`` takes it away. No Model is called."""
    state.teams.get(team_id)
    rows = state.teams.judge.owner_react(team_id, message_id, body.emoji)
    state.audit.record(
        "team.owner_react",
        "success",
        actor=info.username,
        target=team_id,
        details={"message": message_id, "emoji": body.emoji},
    )
    return [ReactionOut(name=state.teams.author_name(r["reactor"]), **r) for r in rows]


# ---------------------------------------------------------------------- 4D: department goal
class MandateIn(BaseModel):
    outcome: str = Field(min_length=1, max_length=1000)
    metrics: list[Annotated[str, Field(max_length=300)]] = Field(
        default_factory=list, max_length=12
    )
    sources: list[Annotated[str, Field(max_length=420)]] = Field(min_length=1, max_length=20)
    scope: str = Field(default="", max_length=1000)
    budget: dict[str, int] = Field(default_factory=dict)
    cadence_min: int = Field(default=60, ge=5, le=7 * 24 * 60)
    autonomy: dict[Literal["act", "approve", "propose"], list[str]] = Field(default_factory=dict)
    stop: dict[Literal["max_open_jobs"], int | None] = Field(default_factory=dict)


class MandateOut(BaseModel):
    team_id: str
    version: int
    status: str
    outcome: str
    metrics: list[str]
    sources: list[str]
    scope: str
    budget: dict[str, int]
    cadence_min: int
    autonomy: dict[str, list[str]]
    stop: dict[str, int]
    updated_by: str
    updated_at: datetime
    observed_at: datetime | None


class OpportunityOut(BaseModel):
    id: str
    version: int
    source: str
    ref: str
    kind: str
    reason: str
    benefit: str
    evidence: list[str]
    decision: str
    status: str
    job_id: int | None
    message_id: int | None
    decided_by: str
    created_at: datetime
    expires_at: datetime


class ObservationOut(BaseModel):
    id: int
    source: str
    ref: str
    ok: bool
    summary: dict[str, Any]
    observed_at: datetime


class MandatePage(BaseModel):
    mandate: MandateOut | None
    opportunities: list[OpportunityOut]
    observations: list[ObservationOut]
    versions: list[dict[str, Any]]


class MandateStatusIn(BaseModel):
    status: Literal["active", "paused", "off"]


class OpportunityIn(BaseModel):
    accept: bool


def _mandate_page(state: Any, team_id: str) -> MandatePage:
    goals = state.team_mandates
    view = goals.get(team_id)
    return MandatePage(
        mandate=MandateOut(**view.__dict__) if view is not None else None,
        opportunities=[OpportunityOut(**o.__dict__) for o in goals.opportunities(team_id)],
        observations=[ObservationOut(**o.__dict__) for o in goals.observations(team_id)],
        versions=goals.versions(team_id),
    )


@router.get("/api/teams/{team_id}/mandate")
def mandate(team_id: TeamPath, state: StateDep, info: BackgroundSessionDep) -> MandatePage:
    return _mandate_page(state, team_id)


@router.put("/api/teams/{team_id}/mandate")
def put_mandate(
    team_id: TeamPath, body: MandateIn, state: StateDep, info: SessionDep
) -> MandatePage:
    """Only the owner writes the goal (a check command too, Đợt 4 S3); never a chat command."""
    state.team_mandates.put(team_id, body.model_dump(), by=info.username)
    return _mandate_page(state, team_id)


@router.post("/api/teams/{team_id}/mandate/status")
def mandate_status(
    team_id: TeamPath, body: MandateStatusIn, state: StateDep, info: SessionDep
) -> MandatePage:
    state.team_mandates.set_status(team_id, body.status, by=info.username)
    return _mandate_page(state, team_id)


@router.post("/api/teams/{team_id}/mandate/revoke")
def revoke_mandate(team_id: TeamPath, state: StateDep, info: SessionDep) -> MandatePage:
    state.team_mandates.revoke(team_id, by=info.username)
    return _mandate_page(state, team_id)


@router.post("/api/teams/{team_id}/opportunities/{opp_id}")
def decide_opportunity(
    team_id: TeamPath,
    opp_id: Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")],
    body: OpportunityIn,
    state: StateDep,
    info: SessionDep,
) -> OpportunityOut:
    view = state.team_mandates.decide(team_id, opp_id, body.accept, by=info.username)
    return OpportunityOut(**view.__dict__)


# -- acceptance (4E) --------------------------------------------------------------------------
class CriterionIn(BaseModel):
    kind: Literal["file_exists", "file_contains", "json_keys", "command_ok", "owner_confirm"]
    label: str = Field(default="", max_length=200)
    path: str = Field(default="", max_length=400)
    min_chars: int = Field(default=0, ge=0, le=10_000_000)
    must_contain: list[Annotated[str, Field(max_length=200)]] = Field(default=[], max_length=10)
    keys: list[Annotated[str, Field(max_length=100)]] = Field(default=[], max_length=20)
    command: str = Field(default="", max_length=400)


class AcceptanceIn(BaseModel):
    criteria: list[CriterionIn] = Field(min_length=1, max_length=12)
    fix_rounds: int = Field(default=2, ge=0, le=5)


class AcceptanceDecideIn(BaseModel):
    decision: Literal["accept", "reject"]
    note: str = Field(default="", max_length=2000)
    revision: int | None = Field(default=None, ge=0, le=2**31 - 1)
    round: int | None = Field(default=None, ge=0, le=2**31 - 1)
    contract_version: int | None = Field(default=None, ge=0, le=2**31 - 1)
    manifest_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    decision_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")


class AcceptanceOut(BaseModel):
    acceptance: dict[str, Any] | None


DECIDE_ERRORS = {
    "not_found": "Việc này chưa có tiêu chí nghiệm thu",
    "not_waiting": "Việc không ở bước chờ nghiệm thu",
    "product_changed": "Sản phẩm đã đổi sau lần kiểm, cần kiểm lại",
    "objective_failed": "Có tiêu chí chưa đạt nên không xác nhận đạt được",
    "note_required": "Ghi điều cần sửa",
    "stale_card": "Thẻ này đã cũ, xem thẻ nghiệm thu mới nhất",
    "decision_key_conflict": "Quyết định này đã gửi với nội dung khác",
    "no_member": "Team không còn ai để sửa",
    "bad_decision": "Quyết định không hợp lệ",
    "snapshot_required": "Tải lại thẻ nghiệm thu rồi quyết lại",
}


@router.get("/api/teams/{team_id}/jobs/{job_id}/acceptance")
def acceptance(
    team_id: TeamPath, job_id: IdPath, state: StateDep, info: BackgroundSessionDep
) -> AcceptanceOut:
    return AcceptanceOut(acceptance=state.teams.acceptance.view(team_id, job_id))


@router.put("/api/teams/{team_id}/jobs/{job_id}/acceptance")
def put_acceptance(
    team_id: TeamPath, job_id: IdPath, body: AcceptanceIn, state: StateDep, info: SessionDep
) -> AcceptanceOut:
    """Only the owner sets the criteria (a check command too, Đợt 4 S3); no team command or
    chat line reaches this."""
    view = state.teams.acceptance.set(
        team_id,
        job_id,
        [c.model_dump() for c in body.criteria],
        body.fix_rounds,
        actor=info.username,
    )
    return AcceptanceOut(acceptance=view)


@router.post("/api/teams/{team_id}/jobs/{job_id}/acceptance/decide")
def decide_acceptance(
    team_id: TeamPath,
    job_id: IdPath,
    body: AcceptanceDecideIn,
    state: StateDep,
    info: SessionDep,
) -> AcceptanceOut:
    """The owner's "Đạt" or "Chưa đạt" on the acceptance card, once per ``decision_key``."""
    out = state.teams.acceptance.decide(
        team_id,
        job_id,
        body.decision,
        note=body.note,
        revision=body.revision,
        round_=body.round,
        contract_version=body.contract_version,
        manifest_hash=body.manifest_hash,
        decision_key=body.decision_key,
        actor=info.username,
    )
    if not out.get("ok"):
        code = str(out.get("error") or "")
        text = DECIDE_ERRORS.get(code, "Không quyết được")
        if code == "not_found":
            raise NotFoundError(text)
        raise ConflictError(text, error=code, path=str(out.get("path") or ""))
    return AcceptanceOut(acceptance=state.teams.acceptance.view(team_id, job_id))


# -- quality policy and template (4E, owner table 7 E4) ---------------------------------------
class QualityPolicyIn(BaseModel):
    enabled: bool | None = None
    limit_migration: Literal["retain", "observe"] | None = None
    #: Sent as null: no reference amount.
    reference_usd: float | None = Field(default=None, ge=0, le=1_000_000_000)


class OutputIn(BaseModel):
    target: Literal["file", "message"] = "file"
    path: str = Field(default="", max_length=400)
    label: str = Field(default="", max_length=200)


class TemplateIn(BaseModel):
    expected_version: int = Field(ge=0, le=2**31 - 1)
    criteria: list[CriterionIn] = Field(min_length=1, max_length=12)
    fix_rounds: int = Field(default=2, ge=0, le=5)
    expected_outputs: list[OutputIn] = Field(default=[], max_length=12)
    source_refs: list[OutputIn] = Field(default=[], max_length=12)


class QualityOut(BaseModel):
    policy: dict[str, Any]
    template: dict[str, Any] | None
    usage: dict[str, Any]


def _quality(state: Any, team_id: str) -> QualityOut:
    q = state.teams.quality
    return QualityOut(
        policy=q.policy(team_id), template=q.template(team_id), usage=q.usage(team_id)
    )


@router.get("/api/teams/{team_id}/quality")
def get_quality(team_id: TeamPath, state: StateDep, info: BackgroundSessionDep) -> QualityOut:
    return _quality(state, team_id)


@router.put("/api/teams/{team_id}/quality-policy")
def put_quality_policy(
    team_id: TeamPath, body: QualityPolicyIn, state: StateDep, info: SessionDep
) -> QualityOut:
    """Only the owner turns the quality policy on or off."""
    state.teams.quality.set_policy(
        team_id, body.model_dump(exclude_unset=True), actor=info.username
    )
    return _quality(state, team_id)


@router.put("/api/teams/{team_id}/acceptance-template")
def put_acceptance_template(
    team_id: TeamPath, body: TemplateIn, state: StateDep, info: SessionDep
) -> QualityOut:
    """Only the owner saves the team's default criteria (a check command too, Đợt 4 S3)."""
    data = body.model_dump()
    state.teams.quality.set_template(team_id, data, actor=info.username)
    return _quality(state, team_id)


@router.get("/api/teams/{team_id}/jobs/{job_id}/usage")
def job_usage(
    team_id: TeamPath, job_id: IdPath, state: StateDep, info: BackgroundSessionDep
) -> dict[str, Any]:
    state.teams.job(team_id, job_id)  # 404 for a job of another team
    return state.teams.quality.usage(team_id, job_id)
