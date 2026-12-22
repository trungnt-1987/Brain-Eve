# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Auto, reactions and goals (v0.0.3 Q4). Owner session only: a chat line never switches Auto,
allows a goal to write, or applies a lesson."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.resonance.auto import REACTIONS, AutoView
from eve.resonance.goals import GoalView, LessonView, TrialView

router = APIRouter(tags=["resonance"])

SlugPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]


class CheckbackOut(BaseModel):
    id: int
    due_at: datetime
    note: str
    status: str


class AutoOut(BaseModel):
    agent: str
    auto: bool
    tier: int
    interval_minutes: int | None
    next_wake_at: datetime | None
    last_wake_at: datetime | None
    last_result: str
    turns_today: int
    daily_cap: int
    score: float
    checkbacks: list[CheckbackOut]

    @classmethod
    def of(cls, view: AutoView) -> AutoOut:
        data = dict(view.__dict__)
        data["checkbacks"] = [
            CheckbackOut(id=c.id, due_at=c.due_at, note=c.note, status=c.status)
            for c in view.checkbacks
        ]
        return cls(**data)


class AutoIn(BaseModel):
    on: bool
    #: The owner confirmed in the dialog that Auto hands full tools to the assistant.
    confirm: bool = False


class ReactionIn(BaseModel):
    emoji: str | None = Field(default=None, max_length=8)
    speak: Literal["speak", "silent"] | None = None


class FeedbackIn(BaseModel):
    verdict: Literal["useful", "not_ok"] | None = None
    reason: Literal["too_long", "too_many", "unclear"] | None = None


class GoalEventOut(BaseModel):
    kind: str
    detail: str
    model_called: bool
    revision: int
    created_at: datetime


class SubmissionOut(BaseModel):
    id: str
    revision: int
    sha256: str
    size: int
    source: str
    status: str
    created_at: datetime


class TrialOut(BaseModel):
    id: int
    revision: int
    from_method: str
    to_method: str
    to_label: str
    status: str
    reason: str
    results: list[dict[str, Any]]
    calls: int

    @classmethod
    def of(cls, view: TrialView) -> TrialOut:
        return cls(**view.__dict__)


class GoalOut(BaseModel):
    id: int
    agent: str
    title: str
    criteria: list[dict[str, Any]]
    target_path: str
    revision: int
    status: str
    scope: str
    budget: int
    calls_used: int
    attempts: int
    last_score: float
    last_reason: str
    deadline: datetime | None
    next_wake_at: datetime | None
    wake_reason: str
    has_draft: bool
    untrusted: bool
    created_at: datetime
    events: list[GoalEventOut]
    frame: dict[str, Any]
    guards: list[dict[str, Any]]
    guard_state: dict[str, Any]
    block_reason: str
    health: str
    accepted_sha: str
    reviewer: str
    team: str
    maker_used: int
    reviewer_used: int
    review_rounds: int
    review_verdict: str
    review_fixes: str
    method: str
    method_label: str
    held_calls: int
    confirmations: dict[str, dict[str, str]]
    submissions: list[SubmissionOut]
    trial: TrialOut | None
    source_message_id: int | None = None

    @classmethod
    def of(cls, view: GoalView) -> GoalOut:
        data = dict(view.__dict__)
        data["events"] = [GoalEventOut(**e.__dict__) for e in view.events]
        data["submissions"] = [SubmissionOut(**s.__dict__) for s in view.submissions]
        data["trial"] = TrialOut.of(view.trial) if view.trial is not None else None
        return cls(**data)


class SubmissionTextOut(SubmissionOut):
    goal_id: int
    text: str


class CriterionParams(BaseModel):
    path: str | None = Field(default=None, max_length=260)
    min_chars: int | None = Field(default=None, ge=0, le=200_000)
    must_contain: list[str] | None = Field(default=None, max_length=10)


class CriterionIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    evaluator: Literal["artifact_contract", "human_confirmation"] = "human_confirmation"
    params: CriterionParams | None = None

    def plain(self) -> dict[str, Any]:
        params = self.params.model_dump(exclude_none=True) if self.params else {}
        return {"description": self.description, "evaluator": self.evaluator, "params": params}


class HorizonIn(BaseModel):
    kind: Literal["deadline", "review", "event", "maintain"]
    at: datetime | None = None
    event: str = Field(default="", max_length=200)
    reason: str = Field(default="", max_length=200)


class GuardIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    params: CriterionParams


class FrameIn(BaseModel):
    """The owner's frame fields on the form (all optional)."""

    understanding: str | None = Field(default=None, max_length=500)
    horizon: HorizonIn | None = None
    stage: Literal["discovery", "delivery"] | None = None
    mode: Literal["achieve", "maintain"] | None = None
    assumptions: list[str] | None = Field(default=None, max_length=20)
    constraints: list[str] | None = Field(default=None, max_length=20)
    open_questions: list[str] | None = Field(default=None, max_length=3)
    guards: list[GuardIn] | None = Field(default=None, max_length=5)

    def plain(self) -> dict[str, Any]:
        data = self.model_dump(exclude_none=True, exclude={"horizon", "guards"})
        if self.horizon is not None:
            h = self.horizon.model_dump(exclude_none=True)
            if self.horizon.at is not None:
                h["at"] = self.horizon.at.isoformat()
            data["horizon"] = h
        if self.guards is not None:
            data["guards"] = [
                {
                    "description": g.description,
                    "evaluator": "artifact_contract",
                    "params": g.params.model_dump(exclude_none=True),
                }
                for g in self.guards
            ]
        return data


class GoalIn(BaseModel):
    agent: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    title: str = Field(min_length=1, max_length=200)
    criteria: list[str | CriterionIn] = Field(min_length=1, max_length=8)
    target_path: str = Field(default="", max_length=300)
    deadline: datetime | None = None
    budget: int = Field(default=6, ge=1, le=30)
    #: "Cho phép ghi" ticked on the owner's form.
    allow_write: bool = False
    frame: FrameIn | None = None


class GoalCommandIn(BaseModel):
    action: Literal[
        "approve_scope",
        "deny_scope",
        "revoke",
        "pause",
        "resume",
        "cancel",
        "feedback",
        "revise",
        "add_budget",
        "confirm",
        "drop_guard",
        "drop_deadline",
        "detach_review",
        "revert_method",
    ]
    note: str = Field(default="", max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    criteria: list[str | CriterionIn] | None = Field(default=None, max_length=8)
    target_path: str | None = Field(default=None, max_length=300)
    criterion: str = Field(default="", max_length=8)
    verdict: Literal["met", "not_met", ""] = ""
    guard_id: str = Field(default="", max_length=12)
    frame: FrameIn | None = None


class ReviewerIn(BaseModel):
    #: The assistant that reviews this one's new goals; "" removes the pair.
    reviewer: str = Field(default="", pattern=r"^([a-z0-9][a-z0-9-]{0,63})?$")


def _criteria(items: list[str | CriterionIn] | None) -> list[Any] | None:
    if items is None:
        return None
    return [x.plain() if isinstance(x, CriterionIn) else x for x in items]


class LessonOut(BaseModel):
    id: int
    agent: str
    rule: str
    text: str
    status: str
    evidence: dict[str, Any]
    created_at: datetime

    @classmethod
    def of(cls, view: LessonView) -> LessonOut:
        return cls(**view.__dict__)


class GoalRequestIn(BaseModel):
    conversation_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    message_id: int = Field(ge=1)


class GoalRequestOut(BaseModel):
    goal: GoalOut
    created: bool


class GoalAssignIn(BaseModel):
    agent: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    expected_revision: int = Field(ge=1)


class LessonIn(BaseModel):
    action: Literal["apply", "dismiss", "revoke"]


# -- Auto ------------------------------------------------------------------------------------


@router.get("/api/auto/{slug}")
def auto_view(slug: SlugPath, state: StateDep, info: SessionDep) -> AutoOut:
    """The "Nhịp chủ động" panel of an assistant."""
    return AutoOut.of(state.auto.view(slug))


@router.post("/api/auto/{slug}")
def auto_switch(slug: SlugPath, body: AutoIn, state: StateDep, info: SessionDep) -> AutoOut:
    """Switch Auto. On needs ``confirm`` (the page asks every time)."""
    return AutoOut.of(
        state.auto.set_auto(slug, body.on, confirmed=body.confirm, actor=info.username)
    )


@router.delete("/api/auto/{slug}/checkbacks/{checkback_id}")
def cancel_checkback(
    slug: SlugPath, checkback_id: int, state: StateDep, info: SessionDep
) -> CheckbackOut:
    view = state.auto.cancel_checkback(slug, checkback_id)
    return CheckbackOut(id=view.id, due_at=view.due_at, note=view.note, status=view.status)


# -- reactions and "Tin này thế nào?" -----------------------------------------------------------


@router.get("/api/reactions")
def reactions(
    state: StateDep,
    info: SessionDep,
    conversation_id: Annotated[str, Query(pattern=r"^[0-9a-f]{32}$")],
) -> dict[str, Any]:
    """Reactions and feedback of one chat (the conversation must be the owner's)."""
    state.chat.get(info.user_id, conversation_id)
    return {
        "choices": list(REACTIONS),
        "reactions": {str(k): v for k, v in state.auto.reactions(conversation_id).items()},
        "feedback": {str(k): v for k, v in state.goals.feedback_of(conversation_id).items()},
        "pursued": {str(k): v for k, v in state.goals.pursued_of(conversation_id).items()},
    }


@router.post("/api/reactions/{message_id}")
def react(message_id: int, body: ReactionIn, state: StateDep, info: SessionDep) -> dict[str, Any]:
    """An emoji on an answer (``null`` takes it away); "Đáng lẽ nên nói" / "Nên im"."""
    return state.auto.react(info.user_id, message_id, body.emoji, body.speak)


@router.post("/api/goals/feedback/{message_id}")
def goal_feedback(
    message_id: int, body: FeedbackIn, state: StateDep, info: SessionDep
) -> dict[str, Any]:
    return state.goals.feedback(info.user_id, message_id, body.verdict, body.reason)


# -- goals -----------------------------------------------------------------------------------


@router.get("/api/goals")
def goals(
    state: StateDep,
    info: SessionDep,
    agent: Annotated[str | None, Query(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")] = None,
) -> list[GoalOut]:
    return [GoalOut.of(g) for g in state.goals.all(agent)]


@router.post("/api/goals", status_code=201)
def create_goal(body: GoalIn, state: StateDep, info: SessionDep) -> GoalOut:
    return GoalOut.of(
        state.goals.create(
            body.agent,
            title=body.title,
            criteria=_criteria(body.criteria) or [],
            target_path=body.target_path,
            deadline=body.deadline,
            budget=body.budget,
            allow_write=body.allow_write,
            actor=info.username,
            proposal=body.frame.plain() if body.frame else None,
            once=True,  # a double press of "Giao" is one goal (QA5-004)
        )
    )


@router.post("/api/goals/{goal_id}/commands")
def goal_command(goal_id: int, body: GoalCommandIn, state: StateDep, info: SessionDep) -> GoalOut:
    """Cho phép, Không, Thu hồi quyền, Tạm dừng, Làm tiếp, Huỷ, Góp ý, Sửa cách hiểu,
    Nới hạn mức, Đạt / Cần chỉnh, Bỏ điều kiện bảo vệ, Bỏ hạn chót, Bỏ yêu cầu review,
    Quay lại cách cũ."""
    return GoalOut.of(
        state.goals.command(
            goal_id,
            body.action,
            actor=info.username,
            note=body.note,
            title=body.title,
            criteria=_criteria(body.criteria),
            target_path=body.target_path,
            criterion=body.criterion,
            verdict=body.verdict,
            guard_id=body.guard_id,
            proposal=body.frame.plain() if body.frame else None,
        )
    )


@router.post("/api/goal-requests")
async def goal_request(body: GoalRequestIn, state: StateDep, info: SessionDep) -> GoalRequestOut:
    """ "Theo đuổi tin này": one goal from one of the owner's messages in an assistant's
    chat (the same message again gives back its goal, without a Model call)."""
    view, created = await state.goals.pursue_message(
        info.user_id, body.conversation_id, body.message_id, actor=info.username
    )
    return GoalRequestOut(goal=GoalOut.of(view), created=created)


@router.post("/api/goals/{goal_id}/assign")
def goal_assign(goal_id: int, body: GoalAssignIn, state: StateDep, info: SessionDep) -> GoalOut:
    """ "Gán cho trợ lý": a goal whose assistant was deleted goes to another one, once
    (compare-and-set on ``expected_revision``)."""
    return GoalOut.of(
        state.goals.assign(goal_id, body.agent, body.expected_revision, actor=info.username)
    )


@router.get("/api/goals/{goal_id}/drafts/{submission_id}")
def goal_draft(
    goal_id: int,
    submission_id: Annotated[str, Path(pattern=r"^sub_[0-9a-f]{16}$")],
    state: StateDep,
    info: SessionDep,
) -> SubmissionTextOut:
    """ "Xem trước": one product version of a goal, as it was handed in."""
    return SubmissionTextOut(**state.goals.submission(goal_id, submission_id))


@router.get("/api/goals/reviewer/{slug}")
def goal_reviewer(slug: SlugPath, state: StateDep, info: SessionDep) -> dict[str, str]:
    return {"agent": slug, "reviewer": state.goals.reviewer_of(slug)}


@router.put("/api/goals/reviewer/{slug}")
def set_goal_reviewer(
    slug: SlugPath, body: ReviewerIn, state: StateDep, info: SessionDep
) -> dict[str, str]:
    """ "Người review": who reviews the NEW goals of this assistant (owner only)."""
    return {
        "agent": slug,
        "reviewer": state.goals.set_reviewer(slug, body.reviewer, actor=info.username),
    }


@router.get("/api/goals/methods")
def method_lessons(
    state: StateDep,
    info: SessionDep,
    agent: Annotated[str, Query(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")],
) -> list[TrialOut]:
    """ "Bài học" cách làm of an assistant: method trials and what came of them."""
    return [TrialOut.of(x) for x in state.goals.method_lessons(agent)]


@router.get("/api/goals/lessons")
def lessons(
    state: StateDep,
    info: SessionDep,
    agent: Annotated[str, Query(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")],
) -> list[LessonOut]:
    """ "Bài học" trình bày of an assistant: proposals, applied and past ones."""
    return [LessonOut.of(x) for x in state.goals.lessons(agent)]


@router.post("/api/goals/lessons/{lesson_id}", status_code=204)
def decide_lesson(lesson_id: int, body: LessonIn, state: StateDep, info: SessionDep) -> None:
    state.goals.decide_lesson(lesson_id, body.action, actor=info.username)
