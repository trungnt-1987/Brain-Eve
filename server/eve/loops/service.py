# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Run loops and keep their state (v0.0.3 C8, as in ma_nguon-mau's loop runner).

* Every :data:`TICK_SECONDS` each Brain looks for its most overdue loop; only ONE round runs
  in the whole server at a time, so rounds queue instead of piling up.
* A round runs the loop's task with the tools its mode allows: ``suggest`` read only,
  ``draft`` may write notes (the Hub refuses anything above "An toàn"), ``full`` every tool,
  approved without asking because the owner confirmed "Toàn quyền" for this exact note. A call
  the taint guard holds (sending out after the round read third-party text) is never approved
  by the round itself: nobody is there to look, so it is refused and the owner is told.
* After a ``draft`` or ``full`` round a read-only check assumes the result is WRONG and answers
  JSON; anything unreadable is a fail. Three failed rounds in a row pause the loop; "Bật" or
  "Chạy ngay" lift the pause.
* Each round is logged (``loop_runs``) and, unless the note says ``notify: false``, the owner
  gets a notice in the bell (and on the phone or a channel as set in Thông báo).
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any

from sqlalchemy import delete, func, select

from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.jobs.inbox import InboxKind, InboxService, Level, error_text
from eve.loops.models import LoopRun, LoopState
from eve.loops.store import Loop, LoopMode, LoopStore, in_quiet
from eve.mcp.background import NO_ANSWER, BackgroundTools, unattended_confirm
from eve.mcp.types import Mode, ToolContext
from eve.providers.base import Message, ProviderRequest, Role
from eve.security.audit import AuditLog
from eve.workflows.runner import verdict

logger = logging.getLogger(__name__)

TICK_SECONDS = 30
#: Failed rounds in a row that pause a loop (ma_nguon-mau: 3).
PAUSE_AFTER = 3
RUNS_KEEP = 500
SUMMARY_MAX = 4000
NOTICE_MAX = 1200
NOTHING_NEW = "[KHÔNG CÓ VIỆC MỚI]"

MODE_TOOLS = {LoopMode.SUGGEST: Mode.READONLY, LoopMode.DRAFT: Mode.SAFE, LoopMode.FULL: Mode.FULL}
MODE_LABEL = {
    LoopMode.SUGGEST: "đề xuất",
    LoopMode.DRAFT: "tự làm (ghi nháp)",
    LoopMode.FULL: "toàn quyền",
}

ROUND_SYSTEM = (
    "Bạn là Eve, đang chạy một VIỆC LẶP tự động: không có ai ngồi cạnh để hỏi. Mỗi vòng làm đúng "
    "nhiệm vụ trong tin nhắn rồi dừng, không tự nghĩ thêm việc. {mode_rule} Viết ngắn gọn bằng "
    "ngôn ngữ của nhiệm vụ: đã làm gì, kết quả, việc còn lại. Nếu vòng này không có gì mới để "
    "làm, mở đầu câu trả lời bằng đúng dòng " + NOTHING_NEW + "."
)
MODE_RULES = {
    LoopMode.SUGGEST: (
        "Chế độ ĐỀ XUẤT: chỉ được đọc (ghi chú, web, dữ liệu kết nối), không ghi gì. Kết thúc "
        "bằng 2-3 đề xuất hành động cụ thể."
    ),
    LoopMode.DRAFT: (
        "Chế độ TỰ LÀM (GHI NHÁP): được đọc và ghi ghi chú nháp trong bộ não; không gửi tin, "
        "không đăng bài, không tiêu tiền, không thao tác gì ra ngoài."
    ),
    LoopMode.FULL: (
        "Chế độ TOÀN QUYỀN: được dùng mọi công cụ đã kết nối, kể cả thao tác ra ngoài, nhưng chỉ "
        "trong đúng phạm vi nhiệm vụ."
    ),
}
VERIFY_SYSTEM = (
    "Bạn là người soi kết quả một vòng việc lặp. Giả định kết quả là SAI cho tới khi tự kiểm "
    "được là đúng: đọc lại ghi chú hay tệp liên quan bằng công cụ chỉ đọc nếu cần. {criteria} "
    'Chỉ trả về JSON: {{"pass": true|false, "reason": "lý do ngắn"}}.'
)
VERIFY_CRITERIA = {
    LoopMode.DRAFT: (
        "Trượt nếu: sai mục tiêu nhiệm vụ, bịa số liệu hay nội dung, làm hỏng ghi chú, hoặc có "
        "bất kỳ hành động ra ngoài nào (gửi tin, đăng bài, đơn hàng, quảng cáo, tiền)."
    ),
    LoopMode.FULL: (
        "Hành động thật ra ngoài được phép. Chỉ trượt nếu: làm sai hay quá phạm vi nhiệm vụ, "
        "gây hại rõ ràng, bịa số liệu, hoặc đụng thứ ngoài ý chủ."
    ),
}
VERIFY_PROMPT = "# Nhiệm vụ của vòng\n{task}\n\n# Kết quả vòng vừa chạy\n{output}"


class LoopBusyError(ConflictError):
    """Another round is running somewhere in Eve."""

    code = "loop_busy"


class NeedsFullConfirmError(EveError):
    """A "Toàn quyền" loop the owner has not confirmed for this version of the note."""

    code = "loop_full_unconfirmed"
    status_code = 409


@dataclass
class _Round:
    brain: str
    slug: str
    task: asyncio.Task[Any] | None = None


#: The one round running in the whole server (ma_nguon-mau: "toàn hệ thống chỉ một vòng").
_CURRENT: dict[str, _Round] = {}


def current_round() -> tuple[str, str] | None:
    """(brain id, loop slug) of the round running now, if any."""
    found = _CURRENT.get("round")
    return (found.brain, found.slug) if found else None


@dataclass(frozen=True)
class LoopView:
    loop: Loop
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
    #: "Toàn quyền" waits for the owner's confirmation on the page.
    needs_confirm: bool


@dataclass(frozen=True)
class RunView:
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


def _run_view(row: LoopRun) -> RunView:
    return RunView(
        id=row.id,
        slug=row.slug,
        name=row.name,
        trigger=row.trigger,
        mode=row.mode,
        status=row.status,
        summary=row.summary,
        verify=row.verify,
        verify_reason=row.verify_reason,
        error=row.error,
        refused=row.refused,
        paused=row.paused,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _cancelling() -> bool:
    """Whether the task awaiting the round is itself being cancelled (Eve shutting down), not
    only the round ("Dừng vòng")."""
    task = asyncio.current_task()
    return bool(task is not None and task.cancelling())


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=utcnow().tzinfo)


class LoopService:
    """Loops of one Brain: their state, their rounds and the scheduler tick."""

    def __init__(
        self,
        db: Database,
        store: LoopStore,
        audit: AuditLog,
        inbox: InboxService,
        *,
        brain_id: str,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db = db
        self.store = store
        self._audit = audit
        self._inbox = inbox
        self.brain_id = brain_id
        self._clock = clock
        #: Set by the app: the model registry, Eve's tools, the owner's time zone, whether the
        #: Brain is paused, and who hears about a failure (incidents).
        self.providers: Any = None
        self.tools: BackgroundTools | None = None
        self.zone: Callable[[], tzinfo] | None = None
        self.paused: Callable[[], bool] = lambda: False
        self.on_paused: Callable[[Loop, RunView], Awaitable[None]] | None = None
        self.max_tokens: Callable[[], int] = lambda: 4096
        self._background: set[asyncio.Task[None]] = set()

    # ------------------------------------------------------------------ state
    def _local(self, when: datetime) -> datetime:
        zone = self.zone() if self.zone is not None else None
        return when.astimezone(zone) if zone is not None else when

    def _state(self, session: Any, slug: str) -> LoopState:
        row: LoopState | None = session.get(LoopState, slug)
        if row is None:
            row = LoopState(slug=slug)
            session.add(row)
            session.flush()
        return row

    def _view(self, loop: Loop, row: LoopState | None) -> LoopView:
        now = self._clock()
        today = self._local(now).strftime("%Y-%m-%d")
        last = _aware(row.last_run_at) if row else None
        paused_at = _aware(row.paused_at) if row else None
        confirmed = row is not None and row.full_ok_hash == loop.content_hash
        needs = loop.mode is LoopMode.FULL and not confirmed
        next_at: datetime | None = None
        if loop.enabled and not loop.broken and paused_at is None and not needs:
            next_at = last + timedelta(minutes=loop.interval_minutes) if last else now
        running = _CURRENT.get("round")
        return LoopView(
            loop=loop,
            running=bool(running and running.brain == self.brain_id and running.slug == loop.slug),
            last_run_at=last,
            last_status=row.last_status if row else None,
            last_summary=row.last_summary if row else "",
            last_verify=row.last_verify if row else None,
            last_verify_reason=row.last_verify_reason if row else "",
            fail_streak=row.fail_streak if row else 0,
            paused_at=paused_at,
            paused_reason=row.paused_reason if row else "",
            runs_today=(row.runs_today if row and row.day == today else 0),
            next_at=next_at,
            needs_confirm=needs,
        )

    def all(self) -> list[LoopView]:
        loops = self.store.all()
        with self._db.session() as session:
            rows = {r.slug: r for r in session.scalars(select(LoopState))}
            return [self._view(lp, rows.get(lp.slug)) for lp in loops]

    def get(self, slug: str) -> LoopView:
        loop = self.store.get(slug)
        with self._db.session() as session:
            return self._view(loop, session.get(LoopState, slug))

    def _view_of(self, loop: Loop) -> LoopView:
        with self._db.session() as session:
            return self._view(loop, session.get(LoopState, loop.slug))

    def confirm_full(self, slug: str, content_hash: str, *, actor: str) -> None:
        """The owner confirmed "Toàn quyền" for this version of the note (V2: once)."""
        with self._db.session() as session:
            self._state(session, slug).full_ok_hash = content_hash
        self._audit.record("loop.full_confirmed", "success", actor=actor, target=slug)

    def resume(self, slug: str) -> None:
        """Lift an automatic pause and forget the failed streak ("Bật", "Chạy ngay")."""
        with self._db.session() as session:
            row = self._state(session, slug)
            row.paused_at, row.paused_reason, row.fail_streak = None, "", 0

    def forget(self, slug: str) -> None:
        """Drop the state of a deleted loop (its log stays)."""
        with self._db.session() as session:
            session.execute(delete(LoopState).where(LoopState.slug == slug))

    def move_state(self, slug: str) -> dict[str, Any]:
        """The state that travels with a loop moved to another Brain."""
        with self._db.session() as session:
            row = session.get(LoopState, slug)
            if row is None:
                return {}
            data = {
                "last_run_at": row.last_run_at,
                "last_status": row.last_status,
                "last_summary": row.last_summary,
                "last_verify": row.last_verify,
                "last_verify_reason": row.last_verify_reason,
                "fail_streak": row.fail_streak,
                "paused_at": row.paused_at,
                "paused_reason": row.paused_reason,
                "day": row.day,
                "runs_today": row.runs_today,
            }
            session.delete(row)
            return data

    def adopt_state(self, slug: str, data: dict[str, Any]) -> None:
        with self._db.session() as session:
            row = self._state(session, slug)
            for key, value in data.items():
                setattr(row, key, value)

    def runs(self, slug: str | None = None, limit: int = 200) -> list[RunView]:
        with self._db.session() as session:
            stmt = select(LoopRun)
            if slug:
                stmt = stmt.where(LoopRun.slug == slug)
            rows = session.scalars(stmt.order_by(LoopRun.started_at.desc(), LoopRun.id.desc()))
            return [_run_view(r) for r in list(rows)[:limit]]

    def recover(self) -> int:
        """At start-up: rounds still marked running were cut off by a restart. The next one
        comes at its usual time: what this one already sent out is not sent again at once."""
        with self._db.session() as session:
            rows = list(session.scalars(select(LoopRun).where(LoopRun.status == "running")))
            for row in rows:
                row.status, row.error = "stopped", "Eve dừng khi vòng đang chạy"
                row.finished_at = self._clock()
                self._count(self._state(session, row.slug), row.started_at)
            return len(rows)

    def _count(self, state: LoopState, when: datetime) -> None:
        """A round ran at ``when``: the next one waits for its interval, today has one more."""
        today = self._local(when).strftime("%Y-%m-%d")
        state.last_run_at = when
        if state.day != today:
            state.day, state.runs_today = today, 0
        state.runs_today += 1

    # ------------------------------------------------------------------ choosing a round
    def due(self) -> Loop | None:
        """The most overdue loop that may run now, or None."""
        views = self.all()
        now = self._clock()
        local = self._local(now)
        best: tuple[datetime, Loop] | None = None
        for view in views:
            loop = view.loop
            if view.next_at is None or view.next_at > now:
                continue
            if in_quiet(loop.quiet_hours, local.hour):
                continue
            if loop.max_runs_per_day and view.runs_today >= loop.max_runs_per_day:
                continue
            if best is None or view.next_at < best[0]:
                best = (view.next_at, loop)
        return best[1] if best else None

    async def tick(self) -> bool:
        """Start the most overdue round if no round runs anywhere. True when one ran."""
        if _CURRENT or self.paused():
            return False
        loop = await asyncio.to_thread(self.due)
        if loop is None:
            return False
        try:
            await self.run(loop.slug, manual=False)
        except LoopBusyError:
            return False
        return True

    async def loop_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("loop tick failed", extra={"brain": self.brain_id})
            await asyncio.sleep(TICK_SECONDS)

    def stop(self) -> bool:
        """ "Dừng vòng đang chạy": cancel the round running now (if it is this Brain's)."""
        found = _CURRENT.get("round")
        if found is None or found.brain != self.brain_id or found.task is None:
            return False
        found.task.cancel()
        return True

    # ------------------------------------------------------------------ one round
    def _claim(self, slug: str) -> _Round:
        """Take the one round of the server before anything awaits, so two Brains never start
        a round at the same moment."""
        if _CURRENT:
            raise LoopBusyError("another round is running")
        record = _Round(self.brain_id, slug)
        _CURRENT["round"] = record
        return record

    @staticmethod
    def _release(record: _Round) -> None:
        if _CURRENT.get("round") is record:
            _CURRENT.pop("round", None)

    async def _ready(self, slug: str, manual: bool) -> Loop:
        loop = await asyncio.to_thread(self.store.get, slug)
        # The confirmation is checked against the very note this round runs (2C review L1).
        view = await asyncio.to_thread(self._view_of, loop)
        if loop.broken:
            raise NotFoundError(loop.broken, slug=slug)
        if view.needs_confirm:
            raise NeedsFullConfirmError("confirm Toàn quyền first", slug=slug)
        if manual:
            await asyncio.to_thread(self.resume, slug)
        return loop

    async def run(self, slug: str, *, manual: bool) -> RunView:
        """Run one round and wait for it (the scheduler, tests)."""
        record = self._claim(slug)
        try:
            loop = await self._ready(slug, manual)
            return await self._finish(loop, manual, record)
        finally:
            self._release(record)

    async def start(self, slug: str) -> None:
        """ "Chạy ngay": check, then run the round in the background (the page follows it
        through the list and the log)."""
        record = self._claim(slug)
        try:
            loop = await self._ready(slug, manual=True)
        except BaseException:
            self._release(record)
            raise

        async def go() -> None:
            try:
                await self._finish(loop, True, record)
            except Exception:
                logger.exception("loop round failed", extra={"loop": slug})
            finally:
                self._release(record)

        task = asyncio.ensure_future(go())
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _finish(self, loop: Loop, manual: bool, record: _Round) -> RunView:
        result = await self._run(loop, manual, record)
        if result.paused and self.on_paused is not None:
            try:
                await self.on_paused(loop, result)
            except Exception:
                logger.warning("incident after a paused loop failed", exc_info=True)
        return result

    async def _run(self, loop: Loop, manual: bool, record: _Round) -> RunView:
        slug = loop.slug
        run_id = await asyncio.to_thread(self._open, loop, manual)
        record.task = asyncio.ensure_future(self._checked(loop))
        try:
            output, refused, untrusted, verify, reason = await record.task
        except asyncio.CancelledError:
            # "Dừng vòng" cancelled the round: log it as stopped. Eve shutting down cancels
            # this task too: the round stays "running" and recover() marks it at start-up.
            if _cancelling():
                raise
            return await asyncio.to_thread(
                self._close, loop, run_id, "stopped", "", None, "", "", ""
            )
        except Exception as exc:
            error = (str(exc) or type(exc).__name__)[:500]
            logger.warning("loop round failed", extra={"loop": slug, "error": error})
            return await asyncio.to_thread(
                self._close, loop, run_id, "error", "", None, "", error, ""
            )
        if not output:
            return await asyncio.to_thread(
                self._close,
                loop,
                run_id,
                "error",
                "",
                None,
                "",
                NO_ANSWER,
                ", ".join(sorted(set(refused))),
                untrusted,
            )
        return await asyncio.to_thread(
            self._close,
            loop,
            run_id,
            "ok",
            output,
            verify,
            reason,
            "",
            ", ".join(sorted(set(refused))),
            untrusted,
        )

    async def _checked(self, loop: Loop) -> tuple[str, list[str], bool, str | None, str]:
        """The round and the check of its result: "Dừng vòng" stops either."""
        output, refused, untrusted = await self._round(loop)
        if not output or loop.mode is LoopMode.SUGGEST or output.lstrip().startswith(NOTHING_NEW):
            return output, refused, untrusted, None, ""
        ok, reason = await self._verify(loop, output, untrusted)
        return output, refused, untrusted, "pass" if ok else "fail", reason

    async def _round(self, loop: Loop) -> tuple[str, list[str], bool]:
        if self.providers is None:
            raise EveError("chưa có Model nào kết nối")
        steps = await asyncio.to_thread(
            self.providers.background, "mid", pin=loop.provider or None, model=loop.model or None
        )
        request = ProviderRequest(
            messages=[Message(Role.USER, loop.task)],
            system=ROUND_SYSTEM.format(mode_rule=MODE_RULES[loop.mode]),
            max_tokens=self.max_tokens(),
        )
        if self.tools is None:
            completion, _ = await self.providers.complete(request, steps)
            return completion.text.strip(), [], loop.untrusted
        # Each round is its own "chat" for the taint guard: what one round read does not
        # follow the loop into the next one.
        ctx = ToolContext(
            actor="eve",
            conversation_id=f"loop:{self.brain_id}:{loop.slug}:{uuid.uuid4().hex[:12]}",
            untrusted=loop.untrusted,
        )
        # "Toàn quyền" confirmed for this note: full tools run without a question while the
        # round is clean; never after it read third-party text (security review 2B H1, 2C L4).
        result = await self.tools.complete(
            self.providers,
            steps,
            request,
            ctx,
            mode=MODE_TOOLS[loop.mode],
            confirm=unattended_confirm(self.tools.hub, ctx) if loop.mode is LoopMode.FULL else None,
        )
        tainted = await asyncio.to_thread(self.tools.hub.tainted, ctx)
        return (result.text or "").strip(), result.refused, bool(tainted or loop.untrusted)

    async def _verify(self, loop: Loop, output: str, untrusted: bool) -> tuple[bool, str]:
        steps = await asyncio.to_thread(
            self.providers.background, "mid", pin=loop.provider or None, model=loop.model or None
        )
        request = ProviderRequest(
            messages=[
                Message(
                    Role.USER,
                    VERIFY_PROMPT.format(task=loop.task, output=output[:SUMMARY_MAX]),
                )
            ],
            system=VERIFY_SYSTEM.format(criteria=VERIFY_CRITERIA[loop.mode]),
            max_tokens=800,
        )
        try:
            if self.tools is not None:
                ctx = ToolContext(
                    actor="eve",
                    conversation_id=f"loop-check:{self.brain_id}:{loop.slug}",
                    untrusted=untrusted,
                )
                result = await self.tools.complete(
                    self.providers, steps, request, ctx, mode=Mode.READONLY
                )
                text = result.text
            else:
                completion, _ = await self.providers.complete(request, steps)
                text = completion.text
        except EveError as exc:
            return False, f"Không kiểm chứng được: {exc.message}"[:300]
        except Exception as exc:  # a check that breaks is a failed one: three pause the loop
            logger.warning("loop check failed", exc_info=True, extra={"loop": loop.slug})
            return False, f"Không kiểm chứng được: {type(exc).__name__}"[:300]
        ok, reason, _ = verdict(text)
        return ok, reason[:300]

    def _open(self, loop: Loop, manual: bool) -> int:
        with self._db.session() as session:
            row = LoopRun(
                slug=loop.slug,
                name=loop.name,
                trigger="manual" if manual else "schedule",
                mode=loop.mode.value,
                status="running",
                started_at=self._clock(),
            )
            session.add(row)
            session.flush()
            return int(row.id)

    def _close(
        self,
        loop: Loop,
        run_id: int,
        status: str,
        output: str,
        verify: str | None,
        reason: str,
        error: str,
        refused: str,
        untrusted: bool = False,
    ) -> RunView:
        now = self._clock()
        failed = status == "error" or verify == "fail"
        with self._db.session() as session:
            run = session.get(LoopRun, run_id)
            if run is None:
                raise NotFoundError("loop run not found")
            run.status, run.summary = status, output[:SUMMARY_MAX]
            run.verify, run.verify_reason = verify, reason[:300]
            run.error, run.refused = error[:500], refused[:500]
            run.finished_at = now
            state = self._state(session, loop.slug)
            # A stopped round says nothing about the loop, but it does not start over at once.
            self._count(state, now)
            if status != "stopped":
                state.last_status = status
                state.last_summary = (error or output)[:600]
                state.last_verify, state.last_verify_reason = verify, reason[:300]
                state.fail_streak = state.fail_streak + 1 if failed else 0
                if failed and state.fail_streak >= PAUSE_AFTER and state.paused_at is None:
                    local = self._local(now)
                    state.paused_at = now
                    state.paused_reason = (
                        f"Tự tạm dừng {local:%d/%m %H:%M}: {PAUSE_AFTER} lần lỗi/kiểm chứng "
                        "không đạt liên tiếp"
                    )
                    run.paused = True
            view = _run_view(run)
            # Keep the newest rounds only.
            count = session.scalar(select(func.count(LoopRun.id))) or 0
            if count > RUNS_KEEP:
                keep = select(LoopRun.id).order_by(LoopRun.id.desc()).limit(RUNS_KEEP)
                session.execute(delete(LoopRun).where(LoopRun.id.not_in(keep)))
        self._audit.record(
            "loop.run",
            "success" if status == "ok" and not failed else "failure",
            actor="manual" if view.trigger == "manual" else "scheduler",
            target=loop.slug,
            details={"status": status, "verify": verify},
        )
        if status != "stopped":
            self._write_log(loop, view, now)
            self._notify(loop, view, untrusted)
        return view

    def _write_log(self, loop: Loop, run: RunView, now: datetime) -> None:
        """One block per round in ``loops/log/<day>.md`` (2C table K4). A log that cannot be
        written never fails the round: the database keeps it too."""
        local = self._local(now)
        state = {"ok": "xong", "error": "lỗi"}.get(run.status, run.status)
        lines = [f"## {local:%H:%M} · {loop.name} (`{loop.slug}`) · {state}"]
        if run.trigger == "manual":
            lines[0] += " · chạy tay"
        lines.append("")
        lines.append((run.error or run.summary or "(trống)").strip()[:4000])
        if run.verify == "pass":
            lines.append(f"\nKiểm chứng: ✓ Đạt. {run.verify_reason}")
        elif run.verify == "fail":
            lines.append(f"\nKiểm chứng: ✗ Chưa đạt. {run.verify_reason}")
        if run.refused:
            lines.append(f"\nCần thêm quyền: {run.refused}")
        try:
            self.store.append_log(f"{local:%Y-%m-%d}", "\n".join(lines))
        except (OSError, EveError):
            logger.warning("loop log not written", exc_info=True)

    def _notify(self, loop: Loop, run: RunView, untrusted: bool = False) -> None:
        """``untrusted``: the round read third-party text, so its summary is marked as such
        and stays off lock screens and channels as Eve's own words (2C review L5)."""
        ref = f"loop:{loop.slug}"
        tainted = loop.untrusted or untrusted
        if run.paused:
            self._inbox.add(
                InboxKind.JOB,
                f"⚠ Việc lặp '{loop.name}' tự tạm dừng",
                f"{PAUSE_AFTER} vòng liên tiếp lỗi hoặc kiểm chứng không đạt. Lần cuối: "
                f"{(run.error or run.verify_reason or run.summary)[:400]}\nĐọc nhật ký, sửa mô tả "
                "nhiệm vụ rồi bấm Bật hoặc Chạy ngay.",
                level=Level.WARNING,
                source_ref=ref,
                untrusted=tainted,
            )
        if run.refused:
            self._inbox.add(
                InboxKind.JOB,
                f"Cần thêm quyền: {loop.name}",
                f"Vòng này cần {run.refused} nhưng chế độ "
                f"'{MODE_LABEL[LoopMode(run.mode)]}' không cho phép, hoặc lời gọi cần người duyệt "
                "vì vòng đã đọc nội dung bên ngoài. Hãy làm phần đó trong khung chat.",
                level=Level.WARNING,
                source_ref=ref,
            )
        if not loop.notify:
            return
        if run.status == "error":
            title, body, level = f"⚠ Việc lặp '{loop.name}' lỗi", error_text(run.error), Level.ERROR
        else:
            if run.summary.lstrip().startswith(NOTHING_NEW):
                return  # nothing new: no notice (the log still has the round)
            title, level = f"✅ Việc lặp '{loop.name}' vừa chạy", Level.INFO
            body = run.summary[:NOTICE_MAX]
            if run.verify == "pass":
                body += f"\n\nKiểm chứng: ✓ Đạt. {run.verify_reason}"
            elif run.verify == "fail":
                body += f"\n\nKiểm chứng: ✗ Chưa đạt. {run.verify_reason}"
                level = Level.WARNING
        self._inbox.add(
            InboxKind.LOOP,
            title,
            body,
            level=level,
            source_ref=ref,
            untrusted=tainted,
            # A round's report is new each time; the same error or failed check again is one
            # alarm (QA3-001).
            repeat=run.status != "error" and run.verify != "fail",
        )


def clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", name or "").strip()
