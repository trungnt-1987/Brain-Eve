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
from eve.resonance.goals import GoalView, LessonView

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


class GoalOut(BaseModel):
    id: int
    agent: str
    title: str
    criteria: list[str]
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

    @classmethod
    def of(cls, view: GoalView) -> GoalOut:
        data = dict(view.__dict__)
        data["events"] = [GoalEventOut(**e.__dict__) for e in view.events]
        return cls(**data)


class GoalIn(BaseModel):
    agent: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    title: str = Field(min_length=1, max_length=200)
    criteria: list[str] = Field(min_length=1, max_length=8)
    target_path: str = Field(default="", max_length=300)
    deadline: datetime | None = None
    budget: int = Field(default=6, ge=1, le=30)
    #: "Cho phép ghi" ticked on the owner's form.
    allow_write: bool = False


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
    ]
    note: str = Field(default="", max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    criteria: list[str] | None = Field(default=None, max_length=8)
    target_path: str | None = Field(default=None, max_length=300)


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
            criteria=body.criteria,
            target_path=body.target_path,
            deadline=body.deadline,
            budget=body.budget,
            allow_write=body.allow_write,
            actor=info.username,
        )
    )


@router.post("/api/goals/{goal_id}/commands")
def goal_command(goal_id: int, body: GoalCommandIn, state: StateDep, info: SessionDep) -> GoalOut:
    """Cho phép, Không, Thu hồi quyền, Tạm dừng, Làm tiếp, Huỷ, Góp ý, Sửa cách hiểu,
    Nới hạn mức."""
    return GoalOut.of(
        state.goals.command(
            goal_id,
            body.action,
            actor=info.username,
            note=body.note,
            title=body.title,
            criteria=body.criteria,
            target_path=body.target_path,
        )
    )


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
