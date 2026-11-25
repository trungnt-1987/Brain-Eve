# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Level 1 self-learning service and the learned-memory lifecycle (EVE-042, EVE-045).

Flow: a conversation that has been idle for ``learning_idle_minutes`` and holds at least
``learning_min_user_messages`` new owner messages is sent to the extraction engine once.
Accepted memories become notes under ``memory/learned/``, one git commit each, so the owner
can edit, delete or undo every one of them (LRN-02). Nothing is written when the vault is
not a git repository (LRN-01).
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from eve.brain.store import BrainStore
from eve.chat.models import ChatMessage, Conversation
from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.engines.base import EngineRequest, Message, Role
from eve.engines.registry import EngineRegistry
from eve.learning import extract
from eve.learning.evidence import EvidenceStore
from eve.learning.models import LearnedMemory, LearningRun
from eve.learning.runtime import LEARNED_PREFIX
from eve.security.audit import AuditLog

logger = logging.getLogger("eve.learning")

#: After a failed run, wait this long before the sweep tries the conversation again.
RETRY_AFTER = timedelta(minutes=30)
#: A run still marked ``running`` after this long belongs to a process that died.
STALE_RUN = timedelta(minutes=15)
#: Run statuses that move the watermark (``partial``: some notes were written, then a
#: write failed; re-reading those messages would only produce near-duplicates).
DONE_STATUSES = ("ok", "empty", "partial")
#: How often the background loop applies evidence retention (A.8.10).
PRUNE_EVERY = timedelta(days=1)


class LearningDisabledError(EveError):
    """Learning is switched off or the vault cannot record changes."""

    status_code = 409
    code = "learning_unavailable"


@dataclass(frozen=True)
class RunResult:
    """Outcome of one extraction pass."""

    conversation_id: str
    status: str
    written: list[str] = field(default_factory=list)
    candidates: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    error: str | None = None
    proposed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class MemoryView:
    """A learned memory with its current state in the vault."""

    id: int
    path: str
    title: str
    category: str
    confidence: float
    conversation_id: str | None
    message_ids: list[int]
    commit: str | None
    status: str
    exists: bool
    body: str | None
    content_hash: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RunView:
    """A run as the API returns it."""

    id: int
    conversation_id: str
    through_message_id: int
    status: str
    engine: str | None
    candidates: int
    written: int
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class LearningService:
    """Extraction, scheduling and owner review of learned memories."""

    def __init__(
        self,
        db: Database,
        brain: BrainStore,
        registry: EngineRegistry,
        evidence: EvidenceStore,
        audit: AuditLog,
        settings: Settings,
    ) -> None:
        self._db = db
        self.brain = brain
        self.registry = registry
        self.evidence = evidence
        self._audit = audit
        self._settings = settings
        self._running: set[str] = set()
        self._write_lock = threading.Lock()
        #: Receives "instruction" memories as improvement proposals (wired in AppState).
        #: Standing instructions change how Eve behaves, so they always wait for the owner.
        self.proposer: Callable[[str, extract.Candidate], str | None] | None = None

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, object]:
        """Switches and counters for the learning page."""
        with self._db.session() as session:
            memories = session.scalar(select(func.count()).select_from(LearnedMemory)) or 0
            runs = session.scalar(select(func.count()).select_from(LearningRun)) or 0
        return {
            "enabled": self._settings.learning_enabled,
            "level": 1,
            "vault_is_git": self.brain.is_git(),
            "engine": self._settings.learning_engine,
            "idle_minutes": self._settings.learning_idle_minutes,
            "min_confidence": self._settings.learning_min_confidence,
            "memories": int(memories),
            "runs": int(runs),
            "evidence": self.evidence.counts(),
        }

    # ------------------------------------------------------------- scheduling
    @staticmethod
    def _watermark(session: Session, conversation_id: str) -> int:
        value = session.scalar(
            select(func.max(LearningRun.through_message_id)).where(
                LearningRun.conversation_id == conversation_id,
                LearningRun.status.in_(DONE_STATUSES),
            )
        )
        return int(value or 0)

    def pending(self, *, now: datetime | None = None) -> list[str]:
        """Idle conversations with enough new owner messages, oldest first.

        Every condition is part of the query, so the 200-row limit only ever holds
        conversations that are really due (finished ones cannot crowd out newer ones).
        """
        now = now or utcnow()
        cutoff = now - timedelta(minutes=self._settings.learning_idle_minutes)
        cutoff_retry = now - RETRY_AFTER
        mark = (
            select(func.coalesce(func.max(LearningRun.through_message_id), 0))
            .where(
                LearningRun.conversation_id == Conversation.id,
                LearningRun.status.in_(DONE_STATUSES),
            )
            .correlate(Conversation)
            .scalar_subquery()
        )
        new_user = (
            select(func.count())
            .select_from(ChatMessage)
            .where(
                ChatMessage.conversation_id == Conversation.id,
                ChatMessage.role == "user",
                ChatMessage.id > mark,
            )
            .correlate(Conversation)
            .scalar_subquery()
        )
        last_run = (
            select(func.max(LearningRun.id))
            .where(LearningRun.conversation_id == Conversation.id)
            .correlate(Conversation)
            .scalar_subquery()
        )
        paused = (
            select(LearningRun.id)
            .where(
                LearningRun.id == last_run,
                LearningRun.status.in_(("error", "running")),
                LearningRun.started_at > cutoff_retry,
            )
            .correlate(Conversation)
            .exists()
        )
        query = (
            select(Conversation.id)
            .where(
                # Chats inside a project never feed the Brain's memory (round 5, W2).
                Conversation.project_id.is_(None),
                Conversation.updated_at <= cutoff,
                new_user >= self._settings.learning_min_user_messages,
                ~paused,
            )
            .order_by(Conversation.updated_at)
            .limit(200)
        )
        with self._db.session() as session:
            return list(session.scalars(query).all())

    async def sweep(self, *, now: datetime | None = None) -> list[RunResult]:
        """Process every pending conversation once.

        One conversation failing (deleted meanwhile, engine down, vault error) is recorded
        and the sweep carries on with the rest.
        """
        if not self._settings.learning_enabled:
            return []
        if not await asyncio.to_thread(self.brain.is_git):
            return []  # LRN-01: nothing is written; status page shows vault_is_git = false
        conversations = await asyncio.to_thread(self.pending, now=now)
        results = []
        for conv_id in conversations:
            try:
                results.append(await self.extract(conv_id))
            except EveError as exc:
                logger.warning(
                    "learning skipped a conversation",
                    extra={"conversation": conv_id, "code": exc.code},
                )
                results.append(RunResult(conv_id, "error", error=exc.code))
            except Exception:
                logger.exception(
                    "learning failed on a conversation", extra={"conversation": conv_id}
                )
                results.append(RunResult(conv_id, "error", error="internal"))
        return results

    def reset_stale_runs(self, *, now: datetime | None = None) -> int:
        """Close runs left ``running`` by a process that stopped mid-run."""
        cutoff = (now or utcnow()) - STALE_RUN
        with self._db.session() as session:
            result = session.execute(
                update(LearningRun)
                .where(LearningRun.status == "running", LearningRun.started_at < cutoff)
                .values(status="error", error="interrupted", finished_at=utcnow())
            )
            return int(getattr(result, "rowcount", 0) or 0)

    async def loop(self) -> None:
        """Background task started by the app lifespan."""
        last_prune: datetime | None = None
        while True:
            await asyncio.sleep(self._settings.learning_sweep_seconds)
            try:
                await asyncio.to_thread(self.reset_stale_runs)
                if last_prune is None or utcnow() - last_prune >= PRUNE_EVERY:
                    removed = await asyncio.to_thread(self.evidence.prune)
                    last_prune = utcnow()
                    if removed:
                        logger.info("evidence pruned", extra={"rows": removed})
                await self.sweep()
            except Exception:
                logger.exception("learning sweep failed")

    # -------------------------------------------------------------- extraction
    def _load(
        self, conversation_id: str
    ) -> tuple[Conversation, int, list[extract.TranscriptMessage]]:
        with self._db.session() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                raise NotFoundError("conversation not found")
            mark = self._watermark(session, conversation_id)
            rows = session.scalars(
                select(ChatMessage)
                .where(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.id > mark,
                    ChatMessage.status == "complete",
                )
                .order_by(ChatMessage.id)
            ).all()
            messages = [extract.TranscriptMessage(m.id, m.role, m.content) for m in rows]
            session.expunge(conv)
            return conv, mark, messages

    def _start_run(self, conversation_id: str, through: int, engine: str | None) -> int | None:
        """Claim the conversation in the database; ``None`` if another process holds it."""
        with self._db.session() as session:
            busy = session.scalar(
                select(LearningRun.id).where(
                    LearningRun.conversation_id == conversation_id,
                    LearningRun.status == "running",
                    LearningRun.started_at > utcnow() - STALE_RUN,
                )
            )
            if busy is not None:
                return None
            run = LearningRun(
                conversation_id=conversation_id,
                through_message_id=through,
                status="running",
                engine=engine,
            )
            session.add(run)
            session.flush()
            return run.id

    def _abort_run(self, run_id: int) -> None:
        with self._db.session() as session:
            run = session.get(LearningRun, run_id)
            if run is not None and run.status == "running":
                run.status = "error"
                run.error = "internal"
                run.finished_at = utcnow()

    def _finish_run(
        self, run_id: int, status: str, candidates: int, written: int, error: str | None
    ) -> None:
        with self._db.session() as session:
            run = session.get(LearningRun, run_id)
            if run is not None:
                run.status = status
                run.candidates = candidates
                run.written = written
                run.error = error
                run.finished_at = utcnow()

    def _claim_path(self, session: Session, title: str, created: datetime) -> str:
        """A path no file and no learned memory (ever) has used.

        Evidence is keyed by path, so reusing the path of a deleted or undone memory would
        hand the new note the old one's negative signal.
        """
        stem = f"{LEARNED_PREFIX}{created:%Y-%m-%d}-{extract.slugify(title)}"
        n = 1
        while True:
            path = f"{stem}.md" if n == 1 else f"{stem}-{n}.md"
            n += 1
            used = session.scalar(select(LearnedMemory.id).where(LearnedMemory.path == path))
            if used is None and not self.brain.exists(path):
                return path

    def _write_one(self, conv_id: str, candidate: extract.Candidate) -> str:
        """Reserve a path (unique index, so two processes cannot both get it), then commit."""
        created = utcnow()
        frontmatter, body = extract.note_for(candidate, conversation_id=conv_id, created=created)
        for _ in range(5):
            try:
                with self._db.session() as session:
                    path = self._claim_path(session, candidate.title, created)
                    row = LearnedMemory(
                        path=path,
                        title=candidate.title,
                        category=candidate.category,
                        confidence=candidate.confidence,
                        conversation_id=conv_id,
                        message_ids=list(candidate.message_ids),
                    )
                    session.add(row)
                    session.flush()
                    row_id = row.id
                break
            except IntegrityError:
                continue  # another process took the same path a moment ago
        else:
            raise ConflictError("could not reserve a file name for the memory")
        try:
            result = self.brain.write(
                path,
                body,
                frontmatter,
                actor="eve-learning",
                message=f"eve-learning: remember {path} (conversation {conv_id})",
            )
        except BaseException:
            self._release(path, row_id)
            raise
        with self._db.session() as session:
            saved = session.get(LearnedMemory, row_id)
            if saved is not None:
                saved.commit = result.commit
        self.evidence.record(
            "memory.extracted",
            path,
            source=conv_id,
            data={
                "messages": list(candidate.message_ids),
                "confidence": candidate.confidence,
                "commit": result.commit,
            },
        )
        return path

    def _release(self, path: str, row_id: int) -> None:
        """Undo a reservation whose write failed: no row, no uncommitted file left behind."""
        with self._db.session() as session:
            stale = session.get(LearnedMemory, row_id)
            if stale is not None:
                session.delete(stale)
        try:
            (self.brain.root / path).unlink(missing_ok=True)  # path was free when reserved
            self.brain.repo.run("reset", "--quiet", "--", path, check=False)
        except (OSError, EveError):
            logger.warning("could not clean up a failed memory write", exc_info=True)

    def _write(
        self, conv_id: str, accepted: list[extract.Candidate], rejected: dict[str, int]
    ) -> tuple[list[str], list[str], str | None]:
        """Write accepted candidates; stop at the first failure and report what got in.

        Returns written paths, ids of proposals made for "instruction" memories, and the
        error code that stopped the run (``None`` if all went through).
        """
        written: list[str] = []
        proposed: list[str] = []
        with self._write_lock:
            existing = self.brain.notes("memory")
            for candidate in accepted:
                duplicate = extract.find_duplicate(candidate, existing)
                if duplicate:
                    rejected["duplicate"] = rejected.get("duplicate", 0) + 1
                    self.evidence.record(
                        "memory.duplicate", duplicate, source=conv_id, data={"category": "dup"}
                    )
                    continue
                try:
                    if candidate.category == "instruction":
                        proposal = self.proposer(conv_id, candidate) if self.proposer else None
                        if proposal is None:
                            # No proposer wired (CLI tests) or an open proposal says the same.
                            reason = "duplicate" if self.proposer else "needs_review"
                            rejected[reason] = rejected.get(reason, 0) + 1
                        else:
                            proposed.append(proposal)
                        continue
                    path = self._write_one(conv_id, candidate)
                except EveError as exc:
                    logger.warning(
                        "learning could not write a memory",
                        extra={"conversation": conv_id, "code": exc.code},
                    )
                    return written, proposed, exc.code
                existing.append(self.brain.read(path))
                written.append(path)
        return written, proposed, None

    async def extract(self, conversation_id: str, *, actor: str = "eve") -> RunResult:
        """Run Level 1 extraction on the new part of one conversation."""
        if not self._settings.learning_enabled:
            raise LearningDisabledError("learning is disabled (EVE_LEARNING_ENABLED)")
        if not await asyncio.to_thread(self.brain.is_git):
            raise LearningDisabledError("the vault is not a git repository; nothing is written")
        if conversation_id in self._running:
            return RunResult(conversation_id, "busy")
        self._running.add(conversation_id)
        try:
            return await self._extract(conversation_id, actor)
        finally:
            self._running.discard(conversation_id)

    async def _extract(self, conversation_id: str, actor: str) -> RunResult:
        conv, _, messages = await asyncio.to_thread(self._load, conversation_id)
        if conv.project_id is not None:
            # Project chats keep what Eve learns inside the project (round 5, W2).
            return RunResult(conversation_id, "project_chat")
        if not any(m.role == "user" for m in messages):
            return RunResult(conversation_id, "nothing_new")
        transcript, kept = extract.build_transcript(
            messages, self._settings.learning_transcript_chars
        )
        # Only messages the model actually saw may be cited, and the watermark moves only
        # past them; anything cut by the size limit is read on the next run.
        sources = {m.id: m.content for m in kept if m.role == "user"}
        through = max(m.id for m in kept)
        engine_id = self._settings.learning_engine or conv.engine
        run_id = await asyncio.to_thread(self._start_run, conversation_id, through, engine_id)
        if run_id is None:
            return RunResult(conversation_id, "busy")
        if not sources:
            # Only assistant text fit this time: nothing can be cited, skip the engine call.
            await asyncio.to_thread(self._finish_run, run_id, "empty", 0, 0, None)
            return RunResult(conversation_id, "empty")
        try:
            return await self._run(conversation_id, conv, run_id, transcript, sources, actor)
        except BaseException:
            # Unexpected error or shutdown (CancelledError): never leave the row "running".
            self._abort_run(run_id)
            raise

    async def _run(
        self,
        conversation_id: str,
        conv: Conversation,
        run_id: int,
        transcript: str,
        sources: dict[int, str],
        actor: str,
    ) -> RunResult:
        engine_id = self._settings.learning_engine or conv.engine
        try:
            engine = await asyncio.to_thread(self.registry.get, engine_id)
            system, user = extract.build_prompt(transcript, self._settings.learning_max_per_run)
            completion = await engine.complete(
                EngineRequest(
                    messages=[Message(Role.USER, user)],
                    system=system,
                    model=conv.model if engine_id == conv.engine else None,
                    max_tokens=extract.EXTRACT_MAX_TOKENS,
                )
            )
        except EveError as exc:
            await asyncio.to_thread(self._finish_run, run_id, "error", 0, 0, exc.code)
            logger.warning(
                "learning run failed", extra={"conversation": conversation_id, "code": exc.code}
            )
            return RunResult(conversation_id, "error", error=exc.code)
        accepted, rejected_items = extract.parse_candidates(
            completion.text,
            set(sources),
            min_confidence=self._settings.learning_min_confidence,
            max_items=self._settings.learning_max_per_run,
            sources=sources,
        )
        rejected: dict[str, int] = {}
        for item in rejected_items:
            rejected[item.reason] = rejected.get(item.reason, 0) + 1
            if item.reason.startswith("secret:") or item.reason == "injection":
                self.evidence.record(
                    "memory.refused",
                    f"conversation/{conversation_id}",
                    source=conversation_id,
                    data={"reason": item.reason},
                )
        written, proposed, error = await asyncio.to_thread(
            self._write, conversation_id, accepted, rejected
        )
        candidates = len(accepted) + len(rejected_items)
        if error and not (written or proposed):
            status = "error"
        elif error:
            status = "partial"
        else:
            status = "ok" if (written or proposed) else "empty"
        await asyncio.to_thread(self._finish_run, run_id, status, candidates, len(written), error)
        self._audit.record(
            "learning.extract",
            "failure" if error else "success",
            actor=actor,
            target=conversation_id,
            details={
                "written": written,
                "proposed": proposed,
                "rejected": rejected,
                "engine": engine_id,
                "error": error,
            },
        )
        logger.info(
            "learning run",
            extra={
                "conversation": conversation_id,
                "status": status,
                "written": len(written),
                "candidates": candidates,
            },
        )
        return RunResult(conversation_id, status, written, candidates, rejected, error, proposed)

    def runs(self, limit: int = 50) -> list[RunView]:
        """Newest runs first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(LearningRun).order_by(LearningRun.id.desc()).limit(min(limit, 200))
            ).all()
            return [
                RunView(
                    r.id,
                    r.conversation_id,
                    r.through_message_id,
                    r.status,
                    r.engine,
                    r.candidates,
                    r.written,
                    r.error,
                    r.started_at,
                    r.finished_at,
                )
                for r in rows
            ]

    # ------------------------------------------------------ owner review (LRN-02)
    def _view(self, row: LearnedMemory) -> MemoryView:
        exists = self.brain.root.is_dir() and self.brain.exists(row.path)
        note = self.brain.read(row.path) if exists else None
        status = row.status
        if status in ("active", "edited") and not exists:
            status = "missing"
        return MemoryView(
            id=row.id,
            path=row.path,
            title=row.title,
            category=row.category,
            confidence=row.confidence,
            conversation_id=row.conversation_id,
            message_ids=list(row.message_ids or []),
            commit=row.commit,
            status=status,
            exists=exists,
            body=note.body if note else None,
            content_hash=note.content_hash if note else None,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def memories(self, *, include_removed: bool = False) -> list[MemoryView]:
        """Learned memories, newest first."""
        with self._db.session() as session:
            query = select(LearnedMemory).order_by(LearnedMemory.id.desc())
            if not include_removed:
                query = query.where(LearnedMemory.status.in_(("active", "edited")))
            rows = session.scalars(query).all()
        return [self._view(r) for r in rows]

    def _row(self, session: Session, memory_id: int) -> LearnedMemory:
        row = session.get(LearnedMemory, memory_id)
        if row is None:
            raise NotFoundError("learned memory not found")
        return row

    def memory(self, memory_id: int) -> MemoryView:
        """One learned memory."""
        with self._db.session() as session:
            row = self._row(session, memory_id)
        return self._view(row)

    def edit(self, memory_id: int, body: str, base_hash: str, *, actor: str) -> MemoryView:
        """Owner correction; keeps frontmatter, records positive evidence."""
        with self._db.session() as session:
            row = self._row(session, memory_id)
            note = self.brain.read(row.path)
            frontmatter = dict(note.frontmatter)
            frontmatter["reviewed_by"] = actor
            self.brain.write(
                row.path,
                body,
                frontmatter,
                actor=actor,
                base_hash=base_hash,
                message=f"eve: owner edited learned memory {row.path}",
            )
            row.status = "edited"
            row.updated_at = utcnow()
        self.evidence.record("memory.edited", row.path, source=actor)
        self._audit.record("learning.memory.edit", "success", actor=actor, target=row.path)
        return self._view(row)

    def delete(self, memory_id: int, *, actor: str) -> None:
        """Remove the note (git keeps history); negative evidence."""
        with self._db.session() as session:
            row = self._row(session, memory_id)
            if row.status in ("deleted", "reverted") and not self.brain.exists(row.path):
                return  # already gone: no second negative signal
            if self.brain.exists(row.path):
                self.brain.delete(row.path, actor=actor)
            row.status = "deleted"
            row.updated_at = utcnow()
            path = row.path
        self.evidence.record("memory.deleted", path, source=actor)
        self._audit.record("learning.memory.delete", "success", actor=actor, target=path)

    def undo(self, memory_id: int, *, actor: str) -> str:
        """Revert the commit that created the memory. Edited memories must be deleted instead."""
        with self._db.session() as session:
            row = self._row(session, memory_id)
            if row.status != "active" or not row.commit:
                raise ConflictError(
                    "only an unedited, active memory can be undone; delete it instead"
                )
            sha = self.brain.revert(row.commit)
            row.status = "reverted"
            row.updated_at = utcnow()
            path = row.path
        self.evidence.record("memory.reverted", path, source=actor, data={"commit": sha})
        self._audit.record(
            "learning.memory.undo", "success", actor=actor, target=path, details={"commit": sha}
        )
        return sha
