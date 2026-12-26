# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/approvals``: the "Phê duyệt" button next to the bell (v0.0.3 Đợt 3, 3A). Owner only.

The only way anything in the queue gets approved: an owner session, a CSRF-checked POST and an
idempotency key per click. Nothing a chatbot customer or a chat says reaches this route.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field

from eve.approvals.service import ApprovalView
from eve.auth.routes import BackgroundSessionDep, SessionDep, StateDep
from eve.auth.service import SessionInfo
from eve.core.errors import PermissionDeniedError

router = APIRouter(tags=["approvals"])

IdPath = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class ApprovalOut(BaseModel):
    id: str
    source: str
    source_label: str
    kind: str
    ref: str
    title: str
    summary: str
    tool: str | None
    arguments_preview: str
    context: dict[str, Any]
    untrusted: bool
    status: str
    note: str
    result: str
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime
    expires_at: datetime | None

    @classmethod
    def of(cls, view: ApprovalView) -> ApprovalOut:
        return cls(
            id=view.id,
            source=view.source,
            source_label=view.source_label,
            kind=view.kind,
            ref=view.ref,
            title=view.title,
            summary=view.summary,
            tool=view.tool,
            arguments_preview=view.arguments_preview,
            context=view.context,
            untrusted=view.untrusted,
            status=view.status,
            note=view.note,
            result=view.result,
            decided_by=view.decided_by,
            decided_at=view.decided_at,
            created_at=view.created_at,
            expires_at=view.expires_at,
        )


class ApprovalList(BaseModel):
    items: list[ApprovalOut]
    pending: int


class CountOut(BaseModel):
    pending: int


class DecideIn(BaseModel):
    decision: Literal["approve", "request_changes", "reject", "revoke"]
    note: str = Field(default="", max_length=500)
    #: A fresh random key per click: the same click sent twice is answered the same.
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _owner(info: SessionInfo) -> None:
    if info.role != "owner":
        raise PermissionDeniedError("only the owner decides approvals")


@router.get("/api/approvals/count")
def approvals_count(state: StateDep, info: BackgroundSessionDep, response: Response) -> CountOut:
    """The number on the button (read in the background: not counted as the owner active)."""
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    return CountOut(pending=state.approvals.pending_count())


@router.get("/api/approvals")
def list_approvals(
    state: StateDep,
    info: SessionDep,
    response: Response,
    which: Annotated[Literal["pending", "done"], Query()] = "pending",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ApprovalList:
    _owner(info)
    response.headers["Cache-Control"] = "no-store"
    items = state.approvals.listing(which, limit=limit)
    return ApprovalList(
        items=[ApprovalOut.of(v) for v in items], pending=state.approvals.pending_count(fresh=True)
    )


@router.post("/api/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: IdPath, body: DecideIn, state: StateDep, info: SessionDep
) -> ApprovalOut:
    """Duyệt / Yêu cầu sửa / Từ chối / Thu hồi. 409 when someone already decided."""
    _owner(info)
    view = await state.approvals.decide(
        approval_id,
        body.decision,
        actor=info.username,
        note=body.note,
        idempotency_key=body.idempotency_key,
    )
    return ApprovalOut.of(view)
