# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""``/api/loops`` and ``/api/incidents``: the Việc định kỳ page (v0.0.3 C8). Owner session.

Loops are notes of the Brain in the URL; ``?all=true`` on the list adds every other open Brain
(each row says which). "Toàn quyền" needs ``confirm_full`` once for the note as saved (V2); a
note changed elsewhere asks again. Every change is one git commit (``commit`` in the answer).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

from eve.auth.routes import SessionDep, StateDep
from eve.core.errors import ConflictError, EveError
from eve.loops.incidents import IncidentView
from eve.loops.service import LoopView, RunView, current_round
from eve.loops.store import MAX_INTERVAL, MIN_INTERVAL, LoopMode, parse_quiet
from eve.state import AppState

router = APIRouter(tags=["loops"])

SlugPath = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]


class LoopOut(BaseModel):
    slug: str
    brain: str
    brain_label: str
    name: str
    task: str
    enabled: bool
    mode: str
    interval_minutes: int
    quiet_hours: str
    max_runs_per_day: int
    notify: bool
    untrusted: bool
    broken: str
    content_hash: str
    running: bool
    last_run_at: datetime | None
    last_status: str | None
    last_summary: str
    last_verify: str | None
    last_verify_reason: str
    fail_streak: int
    paused_at: datetime | None
    paused_reason: str
    runs_today: int
    next_at: datetime | None
    needs_confirm: bool

    @classmethod
    def of(cls, view: LoopView, brain: str, label: str) -> LoopOut:
        loop = view.loop
        quiet = f"{loop.quiet_hours[0]:02d}-{loop.quiet_hours[1]:02d}" if loop.quiet_hours else ""
        return cls(
            slug=loop.slug,
            brain=brain,
            brain_label=label,
            name=loop.name,
            task=loop.task,
            enabled=loop.enabled,
            mode=loop.mode.value,
            interval_minutes=loop.interval_minutes,
            quiet_hours=quiet,
            max_runs_per_day=loop.max_runs_per_day,
            notify=loop.notify,
            untrusted=loop.untrusted,
            broken=loop.broken,
            content_hash=loop.content_hash,
            running=view.running,
            last_run_at=view.last_run_at,
            last_status=view.last_status,
            last_summary=view.last_summary,
            last_verify=view.last_verify,
            last_verify_reason=view.last_verify_reason,
            fail_streak=view.fail_streak,
            paused_at=view.paused_at,
            paused_reason=view.paused_reason,
            runs_today=view.runs_today,
            next_at=view.next_at,
            needs_confirm=view.needs_confirm,
        )


class LoopList(BaseModel):
    loops: list[LoopOut]
    running: dict[str, str] | None


class LoopIn(BaseModel):
    name: str = Field(max_length=80)
    task: str = Field(max_length=6000)
    mode: LoopMode = LoopMode.SUGGEST
    interval_minutes: int = Field(default=120, ge=MIN_INTERVAL, le=MAX_INTERVAL)
    #: "Toàn quyền" chosen on the form: the owner confirmed it in the dialog (V2).
    confirm_full: bool = False
    base_hash: str | None = None
    quiet_hours: str | None = Field(default=None, max_length=10)
    max_runs_per_day: int | None = Field(default=None, ge=0, le=1000)
    notify: bool | None = None


class SaveOut(BaseModel):
    slug: str
    commit: str | None


class EnableIn(BaseModel):
    enabled: bool
    confirm_full: bool = False
    #: The note as the page showed it: a note changed since then is refused (409), so the
    #: owner confirms exactly the task on screen (security review 2C, L1).
    content_hash: str | None = Field(default=None, max_length=128)


class MoveIn(BaseModel):
    brain: str = Field(pattern=r"^[a-z0-9]{8}$")


class RunOut(BaseModel):
    id: int
    slug: str
    name: str
    trigger: str
    mode: str
    status: str
    summary: str
    verify: str | None
    verify_reason: str
    error: str
    refused: str
    paused: bool
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, run: RunView) -> RunOut:
        return cls(**run.__dict__)


class IncidentOut(BaseModel):
    id: int
    source: str
    ref: str
    title: str
    error: str
    cause: str
    decision: str
    by_model: bool
    retried: bool
    status: str
    note: str
    created_at: datetime
    closed_at: datetime | None

    @classmethod
    def of(cls, view: IncidentView) -> IncidentOut:
        return cls(**view.__dict__)


class IncidentsOut(BaseModel):
    open: list[IncidentOut]
    recent: list[IncidentOut]
    by_cause: list[dict[str, Any]]


class ConfirmFullError(EveError):
    """ "Toàn quyền" without the owner's confirmation in the dialog."""

    code = "loop_full_unconfirmed"
    status_code = 409


def _label(state: AppState, brain_id: str) -> str:
    try:
        return state.core.brains.info(brain_id).label
    except EveError:
        return brain_id


def _extra(body: LoopIn) -> dict[str, Any]:
    extra: dict[str, Any] = {}
    if body.quiet_hours is not None:
        quiet = body.quiet_hours.strip()
        if quiet and parse_quiet(quiet) is None:
            raise EveError("Giờ im lặng dạng 23-07")
        extra["quiet_hours"] = quiet
    if body.max_runs_per_day is not None:
        extra["max_runs_per_day"] = body.max_runs_per_day or None
    if body.notify is not None:
        extra["notify"] = None if body.notify else False
    return extra


@router.get("/api/loops")
def list_loops(state: StateDep, info: SessionDep, all: bool = False) -> LoopList:
    """The loops of this Brain, or of every open Brain with ``all=true``."""
    states = state.core.brains.all() if all else [state]
    rows: list[LoopOut] = []
    for one in states:
        label = _label(state, one.brain_id)
        rows.extend(LoopOut.of(v, one.brain_id, label) for v in one.loops.all())
    found = current_round()
    return LoopList(loops=rows, running={"brain": found[0], "slug": found[1]} if found else None)


@router.post("/api/loops", status_code=201)
def create_loop(body: LoopIn, state: StateDep, info: SessionDep) -> SaveOut:
    """A new loop, saved OFF: the owner reads it and switches it on (as in ma_nguon-mau)."""
    if body.mode is LoopMode.FULL and not body.confirm_full:
        raise ConfirmFullError("confirm Toàn quyền")
    store = state.loops.store
    if store.find_name(body.name) is not None:
        raise ConflictError("a loop with this name already exists")
    slug = store.free_slug(body.name)
    commit, content_hash = store.save(
        slug,
        name=body.name,
        task=body.task,
        mode=body.mode,
        interval_minutes=body.interval_minutes,
        actor=info.username,
        enabled=False,
        create_only=True,
        untrusted=False,
        extra=_extra(body),
    )
    if body.mode is LoopMode.FULL:
        state.loops.confirm_full(slug, content_hash, actor=info.username)
    state.audit.record("loop.create", "success", actor=info.username, target=slug)
    return SaveOut(slug=slug, commit=commit)


@router.put("/api/loops/{slug}")
def update_loop(slug: SlugPath, body: LoopIn, state: StateDep, info: SessionDep) -> SaveOut:
    """Change a loop from the form; ``base_hash`` refuses a note changed meanwhile (409)."""
    current = state.loops.store.get(slug)
    if body.mode is LoopMode.FULL and not body.confirm_full:
        raise ConfirmFullError("confirm Toàn quyền")
    other = state.loops.store.find_name(body.name)
    if other is not None and other.slug != slug:
        raise ConflictError("a loop with this name already exists")
    commit, content_hash = state.loops.store.save(
        slug,
        name=body.name,
        task=body.task,
        mode=body.mode,
        interval_minutes=body.interval_minutes,
        actor=info.username,
        base_hash=body.base_hash,
        # Saved from the owner's form: the text is the owner's now.
        untrusted=False,
        extra=_extra(body),
    )
    if body.mode is LoopMode.FULL:
        state.loops.confirm_full(slug, content_hash, actor=info.username)
    state.audit.record(
        "loop.update", "success", actor=info.username, target=slug,
        details={"mode": body.mode.value, "was": current.mode.value},
    )  # fmt: skip
    return SaveOut(slug=slug, commit=commit)


@router.post("/api/loops/{slug}/enabled")
def enable_loop(slug: SlugPath, body: EnableIn, state: StateDep, info: SessionDep) -> SaveOut:
    """ "Bật" / "Tắt". Bật lifts an automatic pause; a "Toàn quyền" loop needs the confirmation
    for the note as it is now."""
    loop = state.loops.store.get(slug)
    view = state.loops.get(slug)
    if body.enabled and view.needs_confirm and not body.confirm_full:
        raise ConfirmFullError("confirm Toàn quyền")
    if body.enabled and body.content_hash is None and loop.mode is LoopMode.FULL:
        raise ConfirmFullError("confirm Toàn quyền for the note as shown")
    content_hash = state.loops.store.set_enabled(
        slug, body.enabled, actor=info.username, base_hash=body.content_hash
    )
    if loop.mode is LoopMode.FULL and (body.confirm_full or not view.needs_confirm):
        # Switching does not change the task: a confirmation already given stays.
        state.loops.confirm_full(slug, content_hash, actor=info.username)
    if body.enabled:
        state.loops.resume(slug)
    state.audit.record(
        "loop.on" if body.enabled else "loop.off", "success", actor=info.username, target=slug
    )
    return SaveOut(slug=slug, commit=None)


@router.post("/api/loops/{slug}/run", status_code=202)
async def run_loop(slug: SlugPath, state: StateDep, info: SessionDep) -> SaveOut:
    """ "Chạy ngay": one round now (the note as saved), lifting an automatic pause. The round
    runs in the background; the list shows it running and the log gets its result."""
    await state.loops.start(slug)
    state.audit.record("loop.run_now", "success", actor=info.username, target=slug)
    return SaveOut(slug=slug, commit=None)


@router.post("/api/loops/stop", status_code=204)
def stop_round(state: StateDep, info: SessionDep) -> None:
    """ "Dừng vòng đang chạy": cancel the round running now, whichever Brain it is in. The loop
    stays on."""
    found = current_round()
    if found is None:
        return
    target = state.core.brains.get(found[0])
    target.loops.stop()
    state.audit.record("loop.stop", "success", actor=info.username, target=found[1])


@router.delete("/api/loops/{slug}")
def delete_loop(slug: SlugPath, state: StateDep, info: SessionDep) -> SaveOut:
    """ "Xoá" (after the page asked): the note goes, the log stays."""
    found = current_round()
    if found == (state.brain_id, slug):
        raise ConflictError("the loop is running")
    commit = state.loops.store.delete(slug, actor=info.username)
    state.loops.forget(slug)
    state.audit.record("loop.delete", "success", actor=info.username, target=slug)
    return SaveOut(slug=slug, commit=commit)


@router.post("/api/loops/{slug}/move")
def move_loop(slug: SlugPath, body: MoveIn, state: StateDep, info: SessionDep) -> SaveOut:
    """ "Chuyển brain…": the same note and run state in another Brain. A name or slug already
    there is refused, never overwritten; a running loop waits."""
    if body.brain == state.brain_id:
        return SaveOut(slug=slug, commit=None)
    if current_round() == (state.brain_id, slug):
        raise ConflictError("the loop is running; try again later")
    target = state.core.brains.get(body.brain)
    loop = state.loops.store.get(slug)
    if target.loops.store.find_name(loop.name) is not None or target.brain.exists(loop.path):
        raise ConflictError("the other Brain has a loop with this name")
    text = state.loops.store.raw(slug)
    commit = target.loops.store.put_raw(slug, text, actor=info.username)
    data = state.loops.move_state(slug)
    target.loops.adopt_state(slug, data)
    state.loops.store.delete(slug, actor=info.username)
    state.audit.record(
        "loop.move", "success", actor=info.username, target=slug, details={"to": body.brain}
    )
    return SaveOut(slug=slug, commit=commit)


@router.get("/api/loops/runs")
def loop_runs(
    state: StateDep,
    info: SessionDep,
    slug: Annotated[str | None, Query(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")] = None,
) -> list[RunOut]:
    """The "Nhật ký" tab: the newest 200 rounds of this Brain (or of one loop)."""
    return [RunOut.of(r) for r in state.loops.runs(slug)]


@router.get("/api/incidents")
def incidents(state: StateDep, info: SessionDep) -> IncidentsOut:
    """The "Sự cố" tab: open incidents, the last ones, and the last 24 hours by cause."""
    service = state.incidents
    return IncidentsOut(
        open=[IncidentOut.of(i) for i in service.all(open_only=True)],
        recent=[IncidentOut.of(i) for i in service.all(limit=50)],
        by_cause=service.summary(),
    )


@router.post("/api/incidents/{incident_id}/close")
def close_incident(incident_id: int, state: StateDep, info: SessionDep) -> IncidentOut:
    """ "Đã xử lý"."""
    view = state.incidents.close(incident_id)
    state.audit.record("incident.close", "success", actor=info.username, target=str(incident_id))
    return IncidentOut.of(view)
