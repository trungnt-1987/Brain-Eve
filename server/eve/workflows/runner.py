# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Run a workflow: each step by its assistant, checked when it has a verifier (v0.0.3 A8).

As in ma_nguon-mau's step runner (rewritten):

* a step's task gets ``{{input}}`` (the message that started the run, with the previous result
  of the same chat appended so "viết ngắn hơn" works) and ``{{prev}}`` (the step before);
* each step runs as its assistant (its instructions, documents, memory, lessons and Model) with
  Eve's tools at the run's level;
* a step with ``verify_agent`` is checked by that assistant, told to assume the result is wrong
  and answer JSON ``{"pass": ..., "reason": ..., "fixes": ...}``. The check is fail-closed: a
  verifier that errors, answers something unreadable, or still fails after ``max_retries``
  rounds of fixes stops the workflow there;
* every run is kept (``workflow_runs``) with its steps and every tool call, and each step is
  logged in the assistant's ``runs/`` folder.

A run the owner starts on the Trợ lý page does not ask before a tool runs (Trung, K4/W1, as in
ma_nguon-mau): the run history shows every call instead (risk register R103).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import func, select

from eve.agents.models import WorkflowRun
from eve.agents.persona import PersonaService, PersonaTurn
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError
from eve.mcp.background import NO_ANSWER, BackgroundTools
from eve.mcp.types import ConfirmDecision, ConfirmRequest, Mode, Outcome, ToolContext
from eve.projects.scope import ProjectScope
from eve.providers.base import CancelToken, Message, ProviderError, ProviderRequest, Role, ToolCall
from eve.workflows.store import Step, Workflow

logger = logging.getLogger("eve.workflows")

INPUT_MAX = 4000
TASK_MAX = 2000
STEP_OUTPUT_MAX = 4000
OUTPUT_MAX = 20000
PREVIOUS_MAX = 8000
STEP_TOKENS = 4096

VERIFY_PROMPT = (
    "Bạn là người KIỂM CHỨNG độc lập. Hãy giả định kết quả dưới đây đang SAI hoặc chưa đủ, "
    "và chỉ cho qua khi chính bạn chứng minh được nó đạt yêu cầu của nhiệm vụ.\n\n"
    "# Nhiệm vụ của bước\n{task}\n\n# Kết quả cần kiểm\n{output}\n\n"
    'Chỉ trả về MỘT khối JSON: {{"pass": true hoặc false, "reason": "vì sao", '
    '"fixes": "cần sửa gì (nếu chưa đạt)"}}'
)
FIX_PROMPT = (
    "{task}\n\n# Kết quả lần trước CHƯA qua kiểm chứng\nLý do: {reason}\nCần sửa: {fixes}\n\n"
    "# Kết quả lần trước\n{output}\n\nHãy làm lại, sửa đúng các điểm trên."
)
_NO = re.compile(r"\b(chưa đạt|không đạt|fail(ed)?|false|no)\b", re.IGNORECASE)
_YES = re.compile(r"\b(đạt|pass(ed)?|true|yes)\b", re.IGNORECASE)


def fill(task: str, input_text: str, prev: str) -> str:
    return task.replace("{{input}}", input_text).replace("{{prev}}", prev)


def with_previous(message: str, previous: str) -> str:
    """The next message in the same chat still understands "sửa đoạn 2"."""
    if not previous.strip():
        return message
    return f"{message}\n\n# Kết quả lần trước\n{previous[:PREVIOUS_MAX]}"


def verdict(text: str) -> tuple[bool, str, str]:
    """Read a verifier's answer; anything unclear is a fail (fail-closed)."""
    found = None
    for match in re.finditer(r"\{.*?\}", text, re.DOTALL):
        try:
            data = json.loads(match.group(0))
        except ValueError:
            continue
        if isinstance(data, dict) and "pass" in data:
            found = data
    if found is None:
        try:
            data = json.loads(text.strip().strip("`").removeprefix("json").strip())
            found = data if isinstance(data, dict) and "pass" in data else None
        except ValueError:
            found = None
    if found is not None:
        raw = found.get("pass")
        ok = raw is True or str(raw).strip().lower() in ("true", "pass", "yes", "đạt", "1")
        return ok, str(found.get("reason") or "")[:500], str(found.get("fixes") or "")[:1000]
    if _NO.search(text):
        return False, text.strip()[:300], ""
    if _YES.search(text):
        return True, text.strip()[:300], ""
    return False, "Trợ lý kiểm chứng không trả kết luận đọc được (cần JSON có trường pass).", ""


def _with_note(text: str, note: str) -> str:
    """The step's output with the line saying another Model answered (QA5-001)."""
    return f"{text}\n\n{note}".strip() if note else text


@dataclass
class StepRecord:
    i: int
    agent: str
    agent_name: str
    task: str
    output: str = ""
    verified: bool | None = None
    attempts: int = 0
    error: str = ""
    calls: list[dict[str, Any]] = field(default_factory=list)
    status: str = "waiting"

    def public(self) -> dict[str, Any]:
        return {
            "i": self.i,
            "agent": self.agent,
            "agent_name": self.agent_name,
            "task": self.task[:TASK_MAX],
            "output": self.output[:STEP_OUTPUT_MAX],
            "verified": self.verified,
            "attempts": self.attempts,
            "error": self.error[:1000],
            "calls": self.calls[:60],
            "status": self.status,
        }


@dataclass
class RunGuard:
    """The run's tool context, made untrusted for the rest of the run as soon as a step reads
    third-party text, and who may answer a question the taint guard asks (security review 2B)."""

    ctx: ToolContext
    owner: Callable[[ConfirmRequest], Awaitable[ConfirmDecision]] | None = None


@dataclass
class RunResult:
    run_id: str
    number: int
    status: str
    output: str
    steps: int
    seconds: int
    error: str = ""
    failed_step: int | None = None
    receipts: list[dict[str, Any]] = field(default_factory=list)


#: A Model's failure by its kind, for the Vietnamese sentences written here and by the team
#: runner (QA5-006, v0.1.28): the provider's own message is English and is not shown.
_PROVIDER_VI = {
    "limit": "Model đã hết lượt dùng (giới hạn của gói hoặc của khoá)",
    "auth": "Model từ chối đăng nhập hoặc khoá (xem Cài đặt > Models)",
    "down": "không kết nối được tới Model (mạng hoặc máy chủ của nhà cung cấp)",
    "model": "tài khoản này không được dùng Model đã chọn",
    "request": "Model từ chối yêu cầu",
    "other": "Model báo lỗi",
}


def error_text(exc: EveError) -> str:
    """How a step's failure reads in a sentence shown to the owner."""
    if isinstance(exc, ProviderError):
        text = _PROVIDER_VI.get(exc.kind, _PROVIDER_VI["other"])
        return f"{text}: {exc.detail}" if exc.detail else text
    return exc.message


def _cut(row: WorkflowRun, why: str) -> None:
    """Close a run nobody runs any more, with the step it was in and the time it took (QA3-03)."""
    row.status, row.error, row.finished_at = "stopped", why, utcnow()
    row.seconds = float(int((row.finished_at - row.started_at).total_seconds()))
    row.steps = [
        {**step, "status": "stopped"} if step.get("status") == "running" else step
        for step in row.steps
    ]


class MissingAgentsError(ConflictError):
    """A step's assistant was deleted: the run does not start (QA3-04)."""

    code = "workflow_missing_agents"


class WorkflowRunner:
    """Runs the workflows of one Brain."""

    def __init__(
        self,
        db: Database,
        persona: PersonaService,
        registry: Any,
        tools: BackgroundTools | None,
        *,
        max_tokens: Callable[[], int] | None = None,
    ) -> None:
        self._db = db
        self.persona = persona
        self.registry = registry
        self.tools = tools
        self._max_tokens = max_tokens
        #: Runs going on now: run id -> (its stop token, the chat it answers). A run is
        #: background work (QA5-002, v0.1.28): it outlives the page that started it, so
        #: "Dừng" reaches it through here and not only through that page's socket.
        self._live: dict[str, tuple[CancelToken, str | None]] = {}

    # -------------------------------------------------------------------- history
    def _open(
        self, wf: Workflow, input_text: str, conversation_id: str | None, source: str
    ) -> tuple[str, int]:
        run_id = uuid.uuid4().hex
        with self._db.session() as session:
            number = (
                int(
                    session.scalar(
                        select(func.count(WorkflowRun.id)).where(WorkflowRun.slug == wf.slug)
                    )
                    or 0
                )
                + 1
            )
            session.add(
                WorkflowRun(
                    id=run_id,
                    slug=wf.slug,
                    name=wf.name,
                    conversation_id=conversation_id,
                    source=source,
                    input=input_text[:INPUT_MAX],
                    status="running",
                    steps=[],
                    output="",
                    error="",
                    number=number,
                )
            )
        return run_id, number

    def _save(self, run_id: str, steps: list[StepRecord], **values: Any) -> None:
        with self._db.session() as session:
            row = session.get(WorkflowRun, run_id)
            if row is None:
                return
            row.steps = [s.public() for s in steps]
            for key, value in values.items():
                setattr(row, key, value)

    def runs(self, slug: str | None = None, limit: int = 30) -> list[WorkflowRun]:
        with self._db.session() as session:
            query = select(WorkflowRun).order_by(WorkflowRun.started_at.desc()).limit(limit)
            if slug:
                query = query.where(WorkflowRun.slug == slug)
            return list(session.scalars(query).all())

    def run_of(self, run_id: str) -> WorkflowRun | None:
        with self._db.session() as session:
            return session.get(WorkflowRun, run_id)

    def _interrupted(self, run_id: str) -> None:
        with self._db.session() as session:
            row = session.get(WorkflowRun, run_id)
            if row is not None and row.status == "running":
                _cut(row, "Bị ngắt giữa chừng")

    def stop(self, run_id: str) -> bool:
        """The owner's "Dừng" for a run that is going on; False when it is not running."""
        live = self._live.get(run_id)
        if live is None:
            return False
        live[0].cancel()
        return True

    def running_in(self, conversation_id: str) -> bool:
        """Whether a run started from this chat is still going on."""
        return any(conv == conversation_id for _, conv in self._live.values())

    def recover(self) -> int:
        """Runs left "running" by a restart are marked stopped (never run again by
        themselves: a step may have changed something)."""
        with self._db.session() as session:
            rows = session.scalars(select(WorkflowRun).where(WorkflowRun.status == "running")).all()
            for row in rows:
                _cut(row, "Eve khởi động lại giữa chừng")
            return len(rows)

    # ------------------------------------------------------------------- one call
    async def _ask(
        self,
        turn: PersonaTurn,
        prompt: str,
        *,
        mode: Mode,
        guard: RunGuard,
        cancel: CancelToken,
        record: StepRecord,
        receipts: list[dict[str, Any]],
    ) -> str:
        await self._taint_if(guard, turn.untrusted)
        steps = await asyncio.to_thread(self.registry.route, pin=turn.provider, model=turn.model)
        request = ProviderRequest(
            messages=[Message(Role.USER, prompt)],
            system=self.persona_system(turn),
            max_tokens=self._max_tokens() if self._max_tokens else STEP_TOKENS,
        )
        if self.tools is None or mode is Mode.OFF:
            completion, used = await self.registry.complete(request, steps, cancel)
            spoken(completion.text, cancel)
            note = self.registry.stand_in_note(turn.provider, used, completion.model)
            return _with_note(str(completion.text).strip(), note)

        async def approve(req: ConfirmRequest) -> ConfirmDecision:
            if req.untrusted or req.owner_only:
                # The taint guard (SR-01) is not the owner's level check, and a service that asks
                # the owner (v0.1.3) means the owner: a run never answers it by itself. The owner is
                # asked when watching the chat; otherwise no.
                decision = (
                    await guard.owner(req) if guard.owner is not None else ConfirmDecision(False)
                )
                record.calls.append(
                    {
                        "tool": req.tool,
                        "confirmed": decision.approved,
                        "asked_owner": guard.owner is not None and not decision.unasked,
                        "untrusted": req.untrusted,
                        "arguments": req.arguments[:500],
                    }
                )
                return decision
            # K4/W1: a run the owner started does not stop to ask; the call is listed.
            record.calls.append(
                {"tool": req.tool, "confirmed": True, "arguments": req.arguments[:500]}
            )
            return ConfirmDecision(True)

        def seen(call: ToolCall, outcome: Outcome) -> None:
            record.calls.append(
                {
                    "tool": call.name,
                    "status": outcome.status,
                    "level": str(outcome.level) if outcome.level else None,
                    "arguments": json.dumps(call.arguments, ensure_ascii=False)[:500],
                }
            )

        result = await self.tools.complete(
            self.registry,
            steps,
            request,
            guard.ctx,
            mode=mode,
            confirm=approve,
            on_call=seen,
            stop=cancel,
        )
        receipts.extend(result.receipts)
        # A tool read third-party text in this turn: the rest of the run is guarded too.
        await self._taint_if(guard, await asyncio.to_thread(self.tools.hub.tainted, guard.ctx))
        spoken(result.text, cancel)
        note = await asyncio.to_thread(
            self.registry.stand_in_note, turn.provider, result.step, result.model
        )
        return _with_note(result.text.strip(), note)

    async def _taint_if(self, guard: RunGuard, untrusted: bool) -> None:
        if not untrusted or guard.ctx.untrusted:
            return
        guard.ctx = replace(guard.ctx, untrusted=True)
        if self.tools is not None:
            await asyncio.to_thread(self.tools.hub.mark_untrusted, guard.ctx)

    @staticmethod
    def persona_system(turn: PersonaTurn) -> str:
        return (
            "Bạn đang làm MỘT bước của một quy trình nhiều bước trong Eve. "
            "Làm đúng nhiệm vụ của bước, trả kết quả rõ ràng, đầy đủ để bước sau dùng được."
            + turn.system
        )

    def _agent_turn(self, slug: str, project_id: str | None = None) -> PersonaTurn:
        agent = self.persona.agents.get(slug)
        system, untrusted = self.persona.agent_system(
            agent, f"dm:{agent.slug}", surface="workflow", project_id=project_id
        )
        return PersonaTurn(
            f"agent:{slug}",
            system=system,
            provider=agent.provider or None,
            model=agent.model or None,
            untrusted=untrusted,
            agent=agent.slug,
            context=f"dm:{agent.slug}",
            project_id=project_id,
            name=agent.name,
        )

    # ------------------------------------------------------------------------ run
    async def run(
        self,
        wf: Workflow,
        message: str,
        *,
        conversation_id: str | None = None,
        source: str = "chat",
        previous: str = "",
        mode: Mode = Mode.SAFE,
        actor: str = "owner",
        user_id: int | None = None,
        untrusted: bool = False,
        cancel: CancelToken | None = None,
        confirm: Callable[[ConfirmRequest], Awaitable[ConfirmDecision]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Run ``wf``; yields progress events and ends with ``{"type": "workflow_done", ...}``."""
        cancel = cancel or CancelToken()
        names = {a.slug: a.name for a in await asyncio.to_thread(self.persona.agents.all)}
        gone = [
            f"bước {i} ({', '.join(missing)})"
            for i, step in enumerate(wf.steps, 1)
            if (missing := [a for a in (step.agent, step.verify_agent) if a and a not in names])
        ]
        if gone:  # said before a Model works for nothing
            raise MissingAgentsError(
                f"trợ lý của {', '.join(gone)} không còn nữa. Sửa quy trình, chọn trợ lý khác "
                "rồi gửi lại."
            )
        input_text = with_previous(message, previous)
        run_id, number = await asyncio.to_thread(
            self._open, wf, input_text, conversation_id, source
        )
        self._live[run_id] = (cancel, conversation_id)
        closed = False
        try:
            started = time.monotonic()
            records = [
                StepRecord(i, s.agent, names.get(s.agent, s.agent), s.task)
                for i, s in enumerate(wf.steps)
            ]
            receipts: list[dict[str, Any]] = []
            yield {
                "type": "workflow",
                "event": "start",
                "run_id": run_id,
                "number": number,
                "steps": [
                    {"i": r.i, "agent": r.agent, "agent_name": r.agent_name} for r in records
                ],
            }
            guard = RunGuard(
                ToolContext(
                    actor=actor,
                    user_id=user_id,
                    conversation_id=conversation_id or f"run:{run_id}",
                    untrusted=untrusted or wf.untrusted,
                ),
                confirm,
            )
            prev = ""
            status, error, failed = "done", "", None
            for step, record in zip(wf.steps, records, strict=True):
                if cancel.cancelled:
                    status, error, failed = "stopped", "Đã dừng", record.i
                    break
                record.status = "running"
                yield {
                    "type": "workflow",
                    "event": "step",
                    "i": record.i,
                    "status": "running",
                    "agent_name": record.agent_name,
                }
                await asyncio.to_thread(self._save, run_id, records)
                try:
                    output = await self._step(
                        step, record, input_text, prev, mode, guard, cancel, receipts, run_id
                    )
                except EveError as exc:
                    record.status, record.error = "error", error_text(exc)
                    status, error, failed = "error", record.error, record.i
                if record.status == "error":
                    yield {
                        "type": "workflow",
                        "event": "step",
                        "i": record.i,
                        "status": "error",
                        "error": record.error,
                    }
                    status, error, failed = "error", error or record.error, record.i
                    break
                if cancel.cancelled:  # also in the last step: half an answer is not a result
                    record.status = "stopped"
                    status, error, failed = "stopped", stopped_text(record), record.i
                    break
                record.status = "done"
                prev = output
                yield {
                    "type": "workflow",
                    "event": "step",
                    "i": record.i,
                    "status": "done",
                    "verified": record.verified,
                    "attempts": record.attempts,
                }
            seconds = int(time.monotonic() - started)
            output = prev if status == "done" else ""
            await asyncio.to_thread(
                self._save,
                run_id,
                records,
                status=status,
                output=output[:OUTPUT_MAX],
                error=error[:1000],
                finished_at=utcnow(),
                seconds=float(seconds),
            )
            closed = True
            logger.info(
                "workflow run", extra={"workflow": wf.slug, "run": run_id, "status": status}
            )
            yield {
                "type": "workflow_done",
                "result": RunResult(
                    run_id, number, status, output, len(wf.steps), seconds, error, failed, receipts
                ),
            }
        finally:
            self._live.pop(run_id, None)
            if not closed:
                # Torn down mid-run (the server is stopping, the task was cancelled): the
                # history never keeps "running" for a run nobody runs any more.
                with contextlib.suppress(Exception):
                    self._interrupted(run_id)

    async def _step(
        self,
        step: Step,
        record: StepRecord,
        input_text: str,
        prev: str,
        mode: Mode,
        guard: RunGuard,
        cancel: CancelToken,
        receipts: list[dict[str, Any]],
        run_id: str,
    ) -> str:
        view = await asyncio.to_thread(ProjectScope(self._db).view, guard.ctx)
        project = view.project_id
        turn = await asyncio.to_thread(self._agent_turn, step.agent, project)
        task = fill(step.task, input_text, prev)
        record.task = task
        prompt = task
        tries = (step.max_retries + 1) if step.verify_agent else 1
        output = ""
        for attempt in range(1, tries + 1):
            record.attempts = attempt
            raw = await self._ask(
                turn,
                prompt,
                mode=mode,
                guard=guard,
                cancel=cancel,
                record=record,
                receipts=receipts,
            )
            if cancel.cancelled:
                record.output = raw
                return raw
            learned = await asyncio.to_thread(
                self.persona.learn,
                turn,
                raw,
                # Read after the turn: a step that fetched a page learns nothing (review 2B, H2).
                tainted=guard.ctx.untrusted,
                actor="eve",
                ref=f"run:{run_id}",
                owner_rules=False,
            )
            output = learned.text
            receipts.extend(learned.receipts)
            record.output = output
            await asyncio.to_thread(self.persona.agents.log_run, step.agent, task, output)
            if not step.verify_agent:
                return output
            checker = await asyncio.to_thread(self._agent_turn, step.verify_agent, project)
            try:
                answer = await self._ask(
                    checker,
                    VERIFY_PROMPT.format(task=task, output=output[: STEP_OUTPUT_MAX * 2]),
                    mode=Mode.READONLY if mode is not Mode.OFF else Mode.OFF,
                    guard=guard,
                    cancel=cancel,
                    record=record,
                    receipts=receipts,
                )
            except EveError as exc:
                record.verified = False
                record.status, record.error = "error", f"Trợ lý kiểm chứng lỗi: {error_text(exc)}"
                return output
            await asyncio.to_thread(
                self.persona.agents.log_run, step.verify_agent, f"Kiểm chứng: {task}", answer
            )
            ok, reason, fixes = verdict(answer)
            record.verified = ok
            if ok:
                return output
            if attempt < tries:
                prompt = FIX_PROMPT.format(
                    task=task, reason=reason or "-", fixes=fixes or "-", output=output
                )
                continue
            why = f": {reason[:300]}" if reason else ""
            record.status = "error"
            record.error = (
                f"Bước {record.i + 1} ({record.agent_name}) chưa qua kiểm chứng "
                f"sau {attempt} lượt{why}. "
                "Quy trình dừng ở đây, không chạy tiếp các bước sau."
            )
        return output


def spoken(text: str, cancel: CancelToken) -> None:
    """A step whose Model wrote nothing, also when asked again, failed (RQA3-02)."""
    if not text.strip() and not cancel.cancelled:
        raise EveError(NO_ANSWER)


def stopped_text(record: StepRecord) -> str:
    """Why a run ended at "Dừng", naming a tool that was running: it may have done its work."""
    names = [str(c["tool"]) for c in record.calls if c.get("status") == "stopped"]
    if not names:
        return "Đã dừng"
    return f"Đã dừng khi công cụ {names[-1]} đang chạy: có thể nó đã chạy xong"


def done_message(result: RunResult, step_names: list[str]) -> str:
    """The answer a run leaves in the chat (a run never ends without one)."""
    if result.status == "done":
        body = result.output.strip() or "(quy trình xong nhưng không có nội dung)"
        return f"Lần chạy #{result.number} · {result.steps} bước · {result.seconds} giây\n\n{body}"
    if result.status == "stopped":
        more = f" {result.error}." if result.error not in ("", "Đã dừng") else ""
        return f"Lần chạy #{result.number} đã dừng.{more}"
    if result.failed_step is None:
        return f"Quy trình dừng vì lỗi: {result.error or 'không rõ lý do'}"
    name = step_names[result.failed_step] if result.failed_step < len(step_names) else ""
    who = f" ({name})" if name else ""
    error = result.error or "không rõ lý do"
    if error.startswith("Bước "):
        return error
    return f"Quy trình dừng ở bước {result.failed_step + 1}{who}: {error}"
