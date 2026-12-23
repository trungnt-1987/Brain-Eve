# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Level 1 self-learning service and the learned-memory lifecycle (EVE-042, EVE-045).

Flow: a conversation that has been idle for ``learning_idle_minutes`` and holds at least
``learning_min_user_messages`` new owner messages is sent to the extraction provider once.
Accepted memories become notes under ``memory/learned/``, one git commit each, so the owner
can edit, delete or undo every one of them (LRN-02). Nothing is written when the vault is
not a git repository (LRN-01).
"""

from __future__ import annotations

import asyncio
import functools
import logging
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from eve.brain.notes import Note, parse_note, render_note
from eve.brain.store import BrainStore
from eve.chat.models import ChatMessage, Conversation
from eve.core.config import Settings
from eve.core.db import Database, utcnow
from eve.core.errors import ConflictError, EveError, NotFoundError
from eve.core.log import redact_text
from eve.jobs.models import JobRun, KanbanCard, ScheduledJob
from eve.learning import capabilities, conversation_log, extract, memory_index, wiki_pages
from eve.learning.capability_writer import CapabilityWriter
from eve.learning.curator import CURATOR_ID, Curator
from eve.learning.evidence import EvidenceStore
from eve.learning.extract import Candidate, WikiItem
from eve.learning.models import Evidence, LearnedMemory, LearningRun, LearningSettings
from eve.learning.runtime import LEARNED_PREFIX
from eve.learning.safety import screen, secret_findings
from eve.providers import catalog
from eve.providers.base import Message, ProviderRequest, Role
from eve.providers.registry import ProviderRegistry
from eve.providers.routing import Step
from eve.security.audit import AuditLog

if TYPE_CHECKING:
    from eve.learning.auto_learning import AutoLearner

logger = logging.getLogger("eve.learning")

#: How much of the memory index the extractor sees, to name a memory it replaces (H4).
KNOWN_MAX_CHARS = 6000
#: After a failed run, wait this long before the sweep tries the conversation again.
RETRY_AFTER = timedelta(minutes=30)
#: A run still marked ``running`` after this long belongs to a process that died.
STALE_RUN = timedelta(minutes=15)
#: Run statuses that move the watermark (``partial``: some notes were written, then a
#: write failed; re-reading those messages would only produce near-duplicates).
DONE_STATUSES = ("ok", "empty", "partial", "dry_run")
#: Results of a batch that called a Model (they count for the 90-second gap).
CALLED_STATUSES = ("ok", "empty", "partial", "dry_run", "error")
#: How often the background loop applies evidence retention (A.8.10).
PRUNE_EVERY = timedelta(days=1)
#: The local hour after which "Eve đã nhớ N điều hôm nay" goes out (round 11, H8).
DIGEST_HOUR = 20
#: How long the owner has to tick what Eve keeps after "Học thêm" (PR8b table, C1). Until
#: then the background sweep leaves that chat alone; afterwards the list expires.
PREVIEW_TTL = timedelta(minutes=15)
#: Lists held at once: one per chat in practice, the oldest goes first.
MAX_PREVIEWS = 20
#: A "Học thêm" choice whose write failed (M9 PR8c security review, F1). The sweep never
#: retries it by itself, since that would also write what the owner left unticked; it
#: waits until the owner presses "Học thêm" again.
UNSAVED = "unsaved"
#: Deleted or undone memories compared with new candidates, newest first (round 11, H3):
#: enough for months of use, bounded so a long history never slows a run down.
FORGOTTEN_LIMIT = 200
#: Ranges the owner may pick in the Hoạt động tab (H6). The environment may hold any value
#: the configuration accepts; it stays the default until the owner picks one of these.
IDLE_RANGE = (1, 1440)
CONFIDENCE_RANGE = (0.5, 0.95)
PER_RUN_RANGE = (1, 20)
#: Where learned wiki pages go (H20 (b)).
WIKI_FOLDER = "wiki"
#: Task results one batch reads, and characters kept of each (H3, as in ma_nguon-mau).
TASK_MAX = 5
TASK_CHARS = 1200
#: ``conversation_id`` of the runs that read task results (their watermark is a job run id).
TASKS_ID = "tasks"
#: How the loop writes (v0.0.3 Đợt 5, H20 (a), as in ma_nguon-mau): ``auto`` writes,
#: ``suggest`` sends every memory to "Chờ duyệt", ``dry_run`` only records what it would
#: have learned.
MODES = ("auto", "suggest", "dry_run")
#: What the loop learns, with the defaults of ma_nguon-mau (H20 (b)): memories and wiki on;
#: skills, assistants, workflows and tasks off (they come with part 5G).
KIND_DEFAULTS: dict[str, bool] = {
    "memory": True,
    "wiki": True,
    "skill": False,
    "agent": False,
    "workflow": False,
    "task": False,
}
#: Bounds of the yield rule (H20 (d)): owner messages a chat needs before a batch.
MIN_TURNS_RANGE = (1, 4)
#: Automatic batches remembered by the yield rule, and how many it needs to say anything.
YIELD_KEEP = 12
YIELD_NEED = 6
#: Messages "Học thêm" reads from the end of a chat (H20 (g)).
MANUAL_TAIL = 12
#: The owner's advice on what to learn (H9, like ma_nguon-mau): at most 12 lines.
GUIDANCE_LINES = 12
GUIDANCE_CHARS = 1500


def clean_guidance(text: str | None) -> str:
    """The owner's learning advice as stored: at most 12 non-empty lines and 1,500
    characters, without control characters. Text that reads like an injected instruction or
    holds a secret is refused (422): it goes into every learning prompt."""
    raw = (text or "").replace("\r\n", "\n")
    lines = [
        "".join(ch for ch in line if ch == "\t" or ord(ch) >= 32).strip()
        for line in raw.split("\n")
    ]
    lines = [line for line in lines if line]
    if len(lines) > GUIDANCE_LINES:
        raise InvalidChoiceError(f"at most {GUIDANCE_LINES} lines")
    out = "\n".join(lines)
    if len(out) > GUIDANCE_CHARS:
        raise InvalidChoiceError(f"at most {GUIDANCE_CHARS} characters")
    problems = screen(out)
    if problems:
        raise InvalidChoiceError(f"refused: {problems[0]}")
    return out


_RANGES: dict[str, tuple[float, float]] = {
    "idle_minutes": IDLE_RANGE,
    "min_confidence": CONFIDENCE_RANGE,
    "max_per_run": PER_RUN_RANGE,
}


def _usable(name: str, value: object) -> bool:
    """Whether a stored number is one the API could have saved (M9 PR8b security review).

    Anything else (a value from an imported file, text in a number column) counts as "not
    chosen", so the server default applies and the page still opens to fix it.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if name != "min_confidence" and not isinstance(value, int):
        return False
    low, high = _RANGES[name]
    return low <= value <= high  # NaN compares false


def _status_of(written: list[str], proposed: list[str], error: str | None) -> str:
    """The run status for what a write pass did."""
    if error and not (written or proposed):
        return "error"
    if error:
        return "partial"
    return "ok" if (written or proposed) else "empty"


def _local(provider: str | None) -> bool:
    """Whether ``provider`` is a card that runs on the owner's own machine (Ollama)."""
    spec = catalog.card(provider) if provider else None
    return spec is not None and spec.kind == catalog.LOCAL


class LearningDisabledError(EveError):
    """Learning is switched off or the vault cannot record changes."""

    status_code = 409
    code = "learning_unavailable"


class SecretInMemoryError(EveError):
    """The owner's edit of a memory holds something that reads like a secret (QA4-009)."""

    status_code = 422
    code = "secret_in_memory"


class PreviewGoneError(EveError):
    """The list of suggestions expired, was replaced or was already used (C1)."""

    status_code = 410
    code = "preview_expired"


class InvalidChoiceError(EveError):
    """A ticked number that is not on the list (C1)."""

    status_code = 422
    code = "invalid_choice"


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
class PreviewItem:
    """One thing Eve would remember, shown with a tick box (C1). Nothing is written yet."""

    index: int
    title: str
    category: str
    content: str
    confidence: float


@dataclass(frozen=True)
class PreviewResult:
    """What "Học thêm" found. ``status`` ``review`` means ``items`` wait for the owner's
    choice under ``preview_id``; any other status is final (as for :class:`RunResult`)."""

    conversation_id: str
    status: str
    preview_id: str | None = None
    items: list[PreviewItem] = field(default_factory=list)
    rejected: dict[str, int] = field(default_factory=dict)
    expires_at: datetime | None = None
    error: str | None = None


@dataclass
class _Preview:
    conversation_id: str
    run_id: int
    provider: str | None
    actor: str
    candidates: list[Candidate]
    rejected: dict[str, int]
    #: When the list was shown: the list and the run row expire together.
    created: datetime
    #: Everything the model proposed, kept or not (the run's ``candidates`` count).
    total: int
    #: Wiki pages proposed (H12), listed after the memories.
    wiki: list[WikiItem] = field(default_factory=list)


@dataclass(frozen=True)
class _Batch:
    """What one batch reads besides its transcript (v0.0.3 Đợt 5, H2, H3, H20 (b))."""

    #: The chat's project, if any: (id, name, keeps only its own memory).
    project: tuple[str, str, bool] | None = None
    #: Results of background tasks instead of a chat (H3): every memory goes to review.
    tasks: bool = False

    @property
    def project_id(self) -> str | None:
        return self.project[0] if self.project else None


@dataclass(frozen=True)
class LearningPrefs:
    """What this Brain's learning uses now: the owner's choice, else the server default."""

    paused: bool
    idle_minutes: int
    min_confidence: float
    max_per_run: int
    #: ``auto``, ``suggest`` or ``dry_run`` (H20 (a)).
    mode: str
    #: Switches per kind learned (H20 (b)).
    kinds: dict[str, bool]
    #: Owner messages a chat needs before an automatic batch (H20 (d)).
    min_turns: int
    #: The server defaults (``EVE_LEARNING_*``) the numbers fall back to.
    defaults: dict[str, Any]
    #: Which numbers the owner chose (the others follow the defaults).
    chosen: list[str]
    updated_at: datetime | None
    updated_by: str | None
    #: The owner's advice on what to learn (H9), "" when none.
    guidance: str = ""
    #: Curator (H13): on/off and when it last ran.
    curator_on: bool = False
    curator_at: datetime | None = None
    #: Learning from mistakes (H8): off unless the owner turns it on.
    auto_fix: bool = False
    #: Pages learned from the web on request go straight into wiki/ (v0.1.2); off by default.
    wiki_direct: bool = False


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
    #: Title of the conversation it was learned from ("Học từ: ...", H2), if it still exists.
    conversation_title: str | None = None
    #: The memory that replaced this one (H4), when ``status`` is ``superseded``.
    superseded_by: str | None = None
    #: ``eve-learned`` (background learning) or ``eve-chat`` (asked in a chat, N3).
    origin: str | None = None


@dataclass(frozen=True)
class RunView:
    """A run as the API returns it."""

    id: int
    conversation_id: str
    through_message_id: int
    status: str
    provider: str | None
    candidates: int
    written: int
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    #: Title of the chat it read (the Hoạt động tab, H6), if the chat still exists.
    conversation_title: str | None = None


class LearningService:
    """Extraction, scheduling and owner review of learned memories."""

    def __init__(
        self,
        db: Database,
        brain: BrainStore,
        registry: ProviderRegistry,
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
        #: Puts the daily "Eve đã nhớ N điều hôm nay" in the inbox: (title, body) (H8).
        self.notify_digest: Callable[[str, str], object] | None = None
        #: The owner's time zone, for "today" and the digest hour (wired in AppState).
        self.zone: Callable[[], ZoneInfo] = lambda: ZoneInfo(settings.timezone)
        #: Text of deleted or undone memories at the commit that created them (immutable).
        self._forgotten: dict[int, Note | None] = {}
        #: Suggestions waiting for the owner's ticks, by preview id (C1). In memory only: a
        #: restart drops them and the run row expires with :meth:`reset_stale_runs`.
        self._previews: dict[str, _Preview] = {}
        self._previews_lock = threading.Lock()
        #: When the last automatic batch called a Model (H20 (f): at least 90 s apart).
        self._last_batch: datetime | None = None
        #: () -> why automatic batches must wait now ("" = they may run), e.g. the Models
        #: the loop runs on are resting after hitting their limit (H20 (f)).
        self.side_work_paused: Callable[[], str] | None = None
        #: Tells the owner the loop moved its own threshold (H20 (d)): (title, body).
        self.notify: Callable[[str, str], object] | None = None
        #: The periodic tidy-up (H13), off until the owner turns it on.
        self.curator = Curator(self)
        #: Skills, assistants, workflows and tasks learned as proposals (5G, H5; AppState).
        self.capability_writer: CapabilityWriter | None = None
        #: Learning from mistakes (5G, H8), wired by the app.
        self.auto: AutoLearner | None = None
        #: The batch running now, so "Dừng" can stop it (H20 (j)).
        self._current: asyncio.Task[RunResult] | None = None
        #: "Dừng" while a batch writes: the write ends whole, then the sweep stops (review 5F).
        self._writing = False
        self._stop_asked = False
        self._hold_logged = ""
        #: (project id) -> (name, keeps only its own memory) or None when gone (H2).
        self.project_info: Callable[[str], tuple[str, bool] | None] | None = None
        #: (project id, text, conversation id) -> "saved", "duplicate", "full" or "refused".
        self.project_remember: Callable[[str, str, str], str] | None = None
        #: (project id, candidate, conversation id) -> proposal id or None (5F table F8).
        self.project_propose: Callable[[str, extract.Candidate, str], str | None] | None = None

    # ------------------------------------------------------------- settings (H6)
    def _defaults(self) -> dict[str, Any]:
        s = self._settings
        return {
            "idle_minutes": s.learning_idle_minutes,
            "min_confidence": s.learning_min_confidence,
            "max_per_run": s.learning_max_per_run,
        }

    def _prefs_of(self, row: LearningSettings | None) -> LearningPrefs:
        defaults = self._defaults()
        chosen = {
            name: getattr(row, name)
            for name in defaults
            if row is not None and _usable(name, getattr(row, name))
        }
        values = {**defaults, **chosen}
        mode = row.mode if row is not None and row.mode in MODES else "auto"
        stored = row.kinds if row is not None and isinstance(row.kinds, dict) else {}
        kinds = {
            k: stored[k] if isinstance(stored.get(k), bool) else v for k, v in KIND_DEFAULTS.items()
        }
        turns = row.min_turns if row is not None else None
        low, high = MIN_TURNS_RANGE
        if isinstance(turns, bool) or not isinstance(turns, int) or not low <= turns <= high:
            turns = self._settings.learning_min_user_messages
        return LearningPrefs(
            paused=bool(row.paused) if row is not None else False,
            idle_minutes=int(values["idle_minutes"]),
            min_confidence=float(values["min_confidence"]),
            max_per_run=int(values["max_per_run"]),
            mode=mode,
            kinds=kinds,
            min_turns=int(turns),
            defaults=defaults,
            chosen=sorted(chosen),
            updated_at=row.updated_at if row is not None else None,
            updated_by=row.updated_by if row is not None else None,
            guidance=(row.guidance or "") if row is not None else "",
            curator_on=bool(row.curator_on) if row is not None else False,
            curator_at=row.curator_at if row is not None else None,
            auto_fix=bool(row.auto_fix) if row is not None else False,
            wiki_direct=bool(row.wiki_direct) if row is not None else False,
        )

    @staticmethod
    def _settings_row(session: Session) -> LearningSettings:
        """Row 1, made if missing. One statement, so two saves at once never both insert it
        (security review); the insert also starts the write, so the save is serialised."""
        session.execute(
            sqlite_insert(LearningSettings)
            .values(id=1, paused=False)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        row = session.get(LearningSettings, 1, populate_existing=True)
        if row is None:  # pragma: no cover - the insert above made it
            raise NotFoundError("learning settings row missing")
        return row

    def audit_wiki(self, path: str, *, actor: str) -> None:
        """A wiki page written without review is on record."""
        self._audit.record("wiki.write", "success", actor=actor, target=path[:128])

    def prefs(self) -> LearningPrefs:
        """The pause switch and the three numbers this Brain uses now."""
        with self._db.session() as session:
            return self._prefs_of(session.get(LearningSettings, 1))

    def update_prefs(self, change: dict[str, Any], *, actor: str) -> LearningPrefs:
        """Save what ``change`` names; a number given as ``None`` goes back to the default.

        Audited with every value before and after (ISO 27001 A.8.15): the switch decides
        whether Eve keeps writing to the owner's vault. Both are read in the same write, so
        the audit never shows a change someone else made at the same moment.
        """
        with self._db.session() as session:
            row = self._settings_row(session)
            before = self._prefs_of(row)
            for name, value in change.items():
                if name == "guidance":
                    value = clean_guidance(value) or None
                if name == "kinds":
                    current = row.kinds if isinstance(row.kinds, dict) else {}
                    value = {**current, **{k: bool(v) for k, v in (value or {}).items()
                                           if k in KIND_DEFAULTS}}  # fmt: skip
                setattr(row, name, value)
            row.updated_at = utcnow()
            row.updated_by = actor
            session.flush()
            after = self._prefs_of(row)
        changed = {
            name: [getattr(before, name), getattr(after, name)]
            for name in (
                "paused",
                "idle_minutes",
                "min_confidence",
                "max_per_run",
                "mode",
                "kinds",
                "min_turns",
                "curator_on",
                "auto_fix",
                "wiki_direct",
            )
            if getattr(before, name) != getattr(after, name)
        }
        if before.guidance != after.guidance:
            # the text itself stays out of the audit log: only that it changed
            changed["guidance"] = [len(before.guidance), len(after.guidance)]
        changed = {**changed}
        self._audit.record(
            "learning.settings", "success", actor=actor, details={"changed": changed}
        )
        return after

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, object]:
        """Switches and counters for the learning page (the summary line of H1)."""
        prefs = self.prefs()
        with self._db.session() as session:
            memories = session.scalar(select(func.count()).select_from(LearnedMemory)) or 0
            kept = (
                session.scalar(
                    select(func.count())
                    .select_from(LearnedMemory)
                    .where(LearnedMemory.status.in_(("active", "edited")))
                )
                or 0
            )
            runs = session.scalar(select(func.count()).select_from(LearningRun)) or 0
            last_run = session.scalar(select(func.max(LearningRun.finished_at)))
        return {
            "enabled": self._settings.learning_enabled,
            "paused": prefs.paused,
            "level": 1,
            "vault_is_git": self.brain.is_git(),
            "provider": self._settings.learning_provider,
            "idle_minutes": prefs.idle_minutes,
            "min_confidence": prefs.min_confidence,
            "max_per_run": prefs.max_per_run,
            "mode": prefs.mode,
            "kinds": prefs.kinds,
            "min_turns": prefs.min_turns,
            "running": sorted(self._running),
            "memories": int(memories),
            "memories_kept": int(kept),
            "runs": int(runs),
            "last_run_at": last_run,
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
        cutoff = now - timedelta(minutes=self.prefs().idle_minutes)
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
                # "review": the owner is ticking what to keep from this chat (C1);
                # "unsaved": the owner's choice could not be written, only they retry it.
                (
                    LearningRun.status.in_(("error", "running", "review", "stopped"))
                    & (LearningRun.started_at > cutoff_retry)
                )
                | (LearningRun.status == UNSAVED),
            )
            .correlate(Conversation)
            .exists()
        )
        query = (
            select(Conversation.id)
            .where(
                # Project chats are learned once the project hooks are wired (v0.0.3 Đợt 5,
                # H2); before that they never fed the Brain's memory (round 5, W2).
                Conversation.project_id.is_(None) | (self.project_info is not None),
                Conversation.updated_at <= cutoff,
                new_user >= self.prefs().min_turns,
                ~paused,
            )
            .order_by(Conversation.updated_at)
            .limit(200)
        )
        with self._db.session() as session:
            return list(session.scalars(query).all())

    async def sweep(self, *, now: datetime | None = None) -> list[RunResult]:
        """Run the pending conversations, one batch at a time.

        Automatic batches are at least ``learning_min_interval_seconds`` apart and wait while
        :attr:`side_work_paused` gives a reason (H20 (f)); the rest stays queued for the next
        sweep. One conversation failing (deleted meanwhile, provider down, vault error) is
        recorded and the sweep carries on with the rest.
        """
        if not self._settings.learning_enabled:
            return []
        prefs = await asyncio.to_thread(self.prefs)
        if prefs.paused:
            return []  # "Tạm dừng tự học" (H6): the owner can still ask for one chat by hand
        if not (prefs.kinds.get("memory") or prefs.kinds.get("wiki")):
            return []  # nothing the loop learns is switched on (H20 (b))
        if not await asyncio.to_thread(self.brain.is_git):
            return []  # LRN-01: nothing is written; status page shows vault_is_git = false
        hold = self._hold_reason()
        if hold:
            if self._hold_logged != hold:
                self._hold_logged = hold
                logger.info("automatic learning waits", extra={"reason": hold})
            return []
        self._hold_logged = ""
        self._stop_asked = False
        conversations = await asyncio.to_thread(self.pending, now=now)
        gap = timedelta(seconds=self._settings.learning_min_interval_seconds)
        results = []
        for conv_id in conversations:
            if self._last_batch is not None and utcnow() - self._last_batch < gap:
                break  # the next sweep goes on (H20 (f))
            try:
                task = asyncio.create_task(self.extract(conv_id, trigger="auto"))
                self._current = task
                try:
                    result = await task
                finally:
                    self._current = None
                results.append(result)
                if self._stop_asked:
                    self._stop_asked = False
                    break  # "Dừng" came while this batch wrote: it ended whole, stop here
            except asyncio.CancelledError:
                me = asyncio.current_task()
                if me is not None and me.cancelling():
                    raise  # the loop itself is stopping
                results.append(RunResult(conv_id, "stopped"))
                break  # "Dừng" (H20 (j)): nothing more this sweep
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
            if results[-1].status in CALLED_STATUSES:
                self._last_batch = utcnow()
        if prefs.kinds.get("memory") and (
            self._last_batch is None or utcnow() - self._last_batch >= gap
        ):
            # Results of background tasks (H3, as in ma_nguon-mau): one batch per sweep.
            task = asyncio.create_task(self.learn_tasks(now=now))
            self._current = task
            try:
                result = await task
            except asyncio.CancelledError:
                me = asyncio.current_task()
                if me is not None and me.cancelling():
                    raise
                result = RunResult(TASKS_ID, "stopped")
            except Exception:
                logger.exception("learning from task results failed")
                result = RunResult(TASKS_ID, "error", error="internal")
            finally:
                self._current = None
            if result.status != "nothing_new":
                results.append(result)
                if result.status in CALLED_STATUSES:
                    self._last_batch = utcnow()
        return results

    def pending_tasks(
        self, *, now: datetime | None = None
    ) -> tuple[list[tuple[int, str, str, str]], int | None, str | None]:
        """Finished task runs not read yet and quiet for the idle time: (run id, task name,
        status, output) of those worth reading (at most ``TASK_MAX``), the last run id looked
        at (the watermark moves past short ones too; ``None`` when nothing is new) and the
        project they belong to. One batch never mixes projects: it ends before the first run
        of another one, and the next batch goes on from there (H5)."""
        now = now or utcnow()
        cutoff = now - timedelta(minutes=self.prefs().idle_minutes)
        with self._db.session() as session:
            mark = self._watermark(session, TASKS_ID)
            busy = session.scalar(
                select(LearningRun.id).where(
                    LearningRun.conversation_id == TASKS_ID,
                    LearningRun.status.in_(("running", "error", "stopped")),
                    LearningRun.started_at > now - RETRY_AFTER,
                )
            )
            if busy is not None:
                return [], None, None
            if mark == 0 and not session.scalar(
                select(LearningRun.id).where(LearningRun.conversation_id == TASKS_ID).limit(1)
            ):
                # First look after the upgrade: start from now, never from every old result
                # (security review 5F, #4). The empty run marks where reading starts.
                last = session.scalar(select(func.max(JobRun.id)))
                return [], (int(last) if last else None), None
            rows = session.execute(
                select(
                    JobRun.id,
                    ScheduledJob.name,
                    JobRun.status,
                    JobRun.output,
                    ScheduledJob.provider,
                    func.coalesce(ScheduledJob.project_id, KanbanCard.project_id),
                )
                .join(ScheduledJob, ScheduledJob.id == JobRun.job_id)
                .outerjoin(KanbanCard, KanbanCard.id == ScheduledJob.card_id)
                .where(
                    JobRun.id > mark,
                    JobRun.finished_at.is_not(None),
                    JobRun.finished_at <= cutoff,
                    JobRun.status.in_(("ok", "error")),
                    ScheduledJob.action != "site_sync",  # its lines only count pages
                )
                .order_by(JobRun.id)
                .limit(50)
            ).all()
        if not rows:
            return [], None, None
        picked: list[tuple[int, str, str, str]] = []
        project: str | None = None
        looked = 0
        through = rows[-1][0]
        learner = self._settings.learning_provider or self.registry.main() or ""
        for run_id, name, status, output, provider, of_project in rows:
            if len(picked) >= TASK_MAX:
                through = picked[-1][0]
                break
            if picked and of_project != project:
                through = looked
                break
            looked = int(run_id)
            if provider and _local(provider) and not _local(learner):
                continue  # a task kept on the owner's machine never goes to the cloud (R52)
            if of_project and (self.project_info is None or not self.project_info(of_project)):
                continue  # a project in the trash teaches nothing
            if len(str(name or "")) + len(str(output or "").strip()) >= 40:
                picked.append((int(run_id), str(name or ""), str(status), str(output or "")))
                project = of_project
        return picked, int(through), project

    async def learn_tasks(self, *, now: datetime | None = None) -> RunResult:
        """One batch over the newest results of background tasks (H3). Learned like a chat, as in
        ma_nguon-mau (5F keep/remove table, F3); their memories carry provenance "source".
        What the tasks of a project found is remembered in that project only (H5)."""
        picked, through, project_id = await asyncio.to_thread(self.pending_tasks, now=now)
        if through is None:
            return RunResult(TASKS_ID, "nothing_new")
        provider = self._settings.learning_provider or self.registry.main()
        run_id = await asyncio.to_thread(self._start_run, TASKS_ID, through, provider, "auto")
        if run_id is None:
            return RunResult(TASKS_ID, "busy")
        if not picked:
            await asyncio.to_thread(self._finish_run, run_id, "empty", 0, 0, None)
            return RunResult(TASKS_ID, "empty")
        project = None
        if project_id is not None and self.project_info is not None:
            info = await asyncio.to_thread(self.project_info, project_id)
            if info is None:
                await asyncio.to_thread(self._finish_run, run_id, "empty", 0, 0, None)
                return RunResult(TASKS_ID, "empty")
            project = (project_id, info[0], True)
        lines = []
        sources: dict[int, str] = {}
        for job_run, name, status, output in picked:
            text = redact_text(output.strip()).replace("[#", "[ #")
            if len(text) > TASK_CHARS:
                text = text[:TASK_CHARS] + "…"
            state = "xong" if status == "ok" else "vướng"
            lines.append(f"[#{job_run} task] Việc nền {state}: {name[:200]}\nKết quả: {text}")
            sources[job_run] = f"{name}\n{output}"
        try:
            return await self._run(
                TASKS_ID,
                None,
                run_id,
                "\n\n".join(lines),
                sources,
                "eve",
                trigger="auto",
                batch=_Batch(project=project, tasks=True),
            )  # type: ignore[return-value]
        except asyncio.CancelledError:
            self._abort_run(run_id, "stopped", "stopped")
            raise
        except BaseException:
            self._abort_run(run_id)
            raise

    def _hold_reason(self) -> str:
        """Why automatic batches wait now ("" = they may run). A broken hook never stops
        learning for good."""
        if self.side_work_paused is None:
            return ""
        try:
            return str(self.side_work_paused() or "")
        except Exception:
            logger.debug("side work check failed", exc_info=True)
            return ""

    def stop(self, *, actor: str) -> bool:
        """ "Dừng" (H20 (j)): stop the batch running now; False when none runs."""
        task = self._current
        if task is None or task.done():
            return False
        if self._writing:
            self._stop_asked = True  # never cut a write in half: stop after it
        else:
            task.cancel()
        self._audit.record("learning.stop", "success", actor=actor)
        return True

    def _note_yield(self, learned: bool) -> None:
        """Remember whether an automatic batch learned something and move ``min_turns`` by
        the rule of ma_nguon-mau (H20 (d)): three in four batches empty, wait for one more
        owner message (up to 4); nearly all learned something, lower it again. The owner gets
        a notice when it moves."""
        moved: tuple[int, int, str] | None = None
        with self._db.session() as session:
            row = self._settings_row(session)
            history = [int(bool(v)) for v in (row.yields or []) if isinstance(v, int)]
            history = [*history, int(learned)][-YIELD_KEEP:]
            current = self._prefs_of(row).min_turns
            low, high = MIN_TURNS_RANGE
            if len(history) >= YIELD_NEED:
                empty = history.count(0)
                if empty * 4 >= len(history) * 3 and current < high:
                    why = f"{empty}/{len(history)} lần học gần nhất không rút ra được gì"
                    moved = (current, current + 1, why)
                elif empty * 4 <= len(history) and low < current:
                    why = f"{len(history) - empty}/{len(history)} lần học gần nhất đều có điều mới"
                    moved = (current, current - 1, why)
            if moved:
                row.min_turns = moved[1]
                history = []  # the evidence was about the old value: start over
            row.yields = history
        if moved is None:
            return
        before, after, why = moved
        self._audit.record(
            "learning.threshold",
            "success",
            actor="eve-learning",
            details={"min_turns": [before, after], "why": why},
        )
        if self.notify is not None:
            try:
                self.notify(
                    "Tự học đã chỉnh ngưỡng",
                    f"Cuộc trò chuyện cần ít nhất {after} tin của bạn trước khi Eve học "
                    f"(trước là {before}) vì {why}.",
                )
            except Exception:
                logger.warning("learning threshold notice failed", exc_info=True)

    def reset_stale_runs(self, *, now: datetime | None = None) -> int:
        """Close runs left ``running`` by a process that stopped mid-run, and lists of
        suggestions nobody ticked in time (C1)."""
        now = now or utcnow()
        cutoff = now - STALE_RUN
        self._purge(now)
        with self._db.session() as session:
            result = session.execute(
                update(LearningRun)
                .where(LearningRun.status == "running", LearningRun.started_at < cutoff)
                .values(status="error", error="interrupted", finished_at=utcnow())
            )
            session.execute(
                update(LearningRun)
                .where(LearningRun.status == "review", LearningRun.started_at < now - PREVIEW_TTL)
                .values(status="expired", finished_at=utcnow())
            )
            return int(getattr(result, "rowcount", 0) or 0)

    async def loop(self) -> None:
        """Background task started by the app lifespan."""
        last_prune: datetime | None = None
        try:
            # N4, H14: Eve's own memories move to the new layout once; the index lists all.
            await asyncio.to_thread(self.migrate)
            await asyncio.to_thread(self.sync_index)
        except Exception:
            logger.exception("memory index setup failed")
        while True:
            await asyncio.sleep(self._settings.learning_sweep_seconds)
            try:
                await asyncio.to_thread(self.reset_stale_runs)
                await asyncio.to_thread(self.sync_index)
                if last_prune is None or utcnow() - last_prune >= PRUNE_EVERY:
                    removed = await asyncio.to_thread(self.evidence.prune)
                    last_prune = utcnow()
                    if removed:
                        logger.info("evidence pruned", extra={"rows": removed})
                await self.sweep()
            except Exception:
                logger.exception("learning sweep failed")
            try:
                await self.curator.tick()
            except Exception:
                logger.exception("curator failed")
            if self.auto is not None:
                try:
                    await self.auto.tick()
                except Exception:
                    logger.exception("learning from mistakes failed")
            try:
                await asyncio.to_thread(self.digest)
            except Exception:
                logger.exception("learning digest failed")

    def mark_curator(self, when: datetime) -> None:
        """When the curator last ran on schedule (H13): the next run is 24 hours later."""
        with self._db.session() as session:
            row = self._settings_row(session)
            row.curator_at = when

    # ----------------------------------------------------------- daily digest (H8)
    def digest(self, *, now: datetime | None = None) -> int:
        """After ``DIGEST_HOUR`` local time, one notice a day with what Eve learned today.

        Nothing is sent on a day Eve learned nothing. Returns how many memories it counted
        (0 when nothing went out).
        """
        if self.notify_digest is None:
            return 0
        tz = self.zone()
        local = (now or utcnow()).astimezone(tz)
        if local.hour < DIGEST_HOUR:
            return 0
        today = local.date().isoformat()
        since = datetime.combine(local.date(), time(0), tzinfo=tz)
        with self._db.session() as session:
            row = session.get(LearningSettings, 1)
            if row is not None and row.digest_on == today:
                return 0
            titles = list(
                session.scalars(
                    select(LearnedMemory.title)
                    .where(
                        LearnedMemory.created_at >= since,
                        LearnedMemory.status.in_(("active", "edited")),
                    )
                    .order_by(LearnedMemory.id)
                ).all()
            )
            if not titles:
                return 0
            row = self._settings_row(session)
            if row.digest_on == today:  # another digest went out meanwhile
                return 0
            row.digest_on = today
        shown = "\n".join(f"- {t}" for t in titles[:10])
        if len(titles) > 10:
            shown += f"\n- và {len(titles) - 10} điều khác"
        self.notify_digest(f"Eve đã nhớ {len(titles)} điều hôm nay", shown)
        return len(titles)

    # -------------------------------------------------------------- extraction
    def _load(
        self, conversation_id: str, tail: int | None = None
    ) -> tuple[Conversation, int, list[extract.TranscriptMessage]]:
        """The conversation, its watermark and the messages to read: the new part, or with
        ``tail`` its last ``tail`` messages ("Học thêm", H20 (g))."""
        with self._db.session() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                raise NotFoundError("conversation not found")
            mark = self._watermark(session, conversation_id)
            query = select(ChatMessage).where(
                ChatMessage.conversation_id == conversation_id,
                ChatMessage.status == "complete",
            )
            if tail is None:
                rows = session.scalars(
                    query.where(ChatMessage.id > mark).order_by(ChatMessage.id)
                ).all()
            else:
                newest = session.scalars(query.order_by(ChatMessage.id.desc()).limit(tail)).all()
                rows = list(reversed(newest))
            messages = [extract.TranscriptMessage(m.id, m.role, m.content) for m in rows]
            session.expunge(conv)
            return conv, mark, messages

    def _start_run(
        self, conversation_id: str, through: int, provider: str | None, trigger: str = "manual"
    ) -> int | None:
        """Claim the conversation in the database; ``None`` if another process holds it.

        A list of suggestions lives only in this process's memory, so a ``review`` row with
        no list here (Eve restarted meanwhile) is closed as expired instead of holding the
        chat for the rest of its 15 minutes (M9 PR8c security review, F4).
        """
        with self._previews_lock:
            held = {p.run_id for p in self._previews.values()}
        with self._db.session() as session:
            now = utcnow()
            busy = session.scalar(
                select(LearningRun.id).where(
                    LearningRun.conversation_id == conversation_id,
                    LearningRun.status == "running",
                    LearningRun.started_at > now - STALE_RUN,
                )
            )
            if busy is not None:
                return None
            reviews = session.scalars(
                select(LearningRun.id).where(
                    LearningRun.conversation_id == conversation_id,
                    LearningRun.status == "review",
                )
            ).all()
            if any(run_id in held for run_id in reviews):
                return None
            if reviews:
                session.execute(
                    update(LearningRun)
                    .where(LearningRun.id.in_(reviews), LearningRun.status == "review")
                    .values(status="expired", finished_at=now)
                )
            run = LearningRun(
                conversation_id=conversation_id,
                through_message_id=through,
                status="running",
                provider=provider,
                trigger=trigger,
            )
            session.add(run)
            session.flush()
            return run.id

    def _abort_run(self, run_id: int, status: str = "error", error: str = "internal") -> None:
        with self._db.session() as session:
            run = session.get(LearningRun, run_id)
            if run is not None and run.status == "running":
                run.status = status
                run.error = error
                run.finished_at = utcnow()

    def _finish_run(
        self,
        run_id: int,
        status: str,
        candidates: int,
        written: int,
        error: str | None,
        *,
        tokens: int = 0,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self._db.session() as session:
            run = session.get(LearningRun, run_id)
            if run is not None:
                run.status = status
                run.candidates = candidates
                run.written = written
                run.error = error
                run.finished_at = utcnow()
                if tokens:
                    run.tokens = int(run.tokens or 0) + tokens
                if details:
                    run.details = {**(run.details or {}), **details}

    def _add_tokens(self, run_id: int, tokens: int) -> None:
        with self._db.session() as session:
            run = session.get(LearningRun, run_id)
            if run is not None and tokens:
                run.tokens = int(run.tokens or 0) + tokens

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

    def _write_one(
        self,
        conv_id: str,
        candidate: extract.Candidate,
        *,
        origin: str = memory_index.ORIGIN_LEARNED,
        actor: str = "eve-learning",
        run_id: int | None = None,
    ) -> str:
        """Reserve a path (unique index, so two processes cannot both get it), then write the
        memory, the one it replaces (H4) and the index (H14) as one commit."""
        created = utcnow()
        frontmatter, body = extract.note_for(
            candidate, conversation_id=conv_id, created=created, origin=origin
        )
        for _ in range(5):
            try:
                with self._db.session() as session:
                    path = self._claim_path(session, candidate.title, created)
                    row = LearnedMemory(
                        path=path,
                        title=candidate.title,
                        category=frontmatter["type"],
                        confidence=candidate.confidence,
                        conversation_id=conv_id,
                        message_ids=list(candidate.message_ids),
                        run_id=run_id,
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
            files, replaced = self.memory_files(path, frontmatter, body, candidate.supersedes)
            commit = self.brain.write_many(
                files,
                message=f"{actor}: remember {path} (conversation {conv_id})",
                create_only=False,
            )
        except BaseException:
            self._release(path, row_id)
            raise
        with self._db.session() as session:
            saved = session.get(LearnedMemory, row_id)
            if saved is not None:
                saved.commit = commit
            if replaced:
                session.execute(
                    update(LearnedMemory)
                    .where(LearnedMemory.path == replaced, LearnedMemory.status != "deleted")
                    .values(status="superseded", updated_at=utcnow())
                )
        self.evidence.record(
            "memory.extracted",
            path,
            source=conv_id,
            data={
                "messages": list(candidate.message_ids),
                "confidence": candidate.confidence,
                "commit": commit,
                "origin": origin,
                **({"supersedes": replaced} if replaced else {}),
            },
        )
        return path

    # ------------------------------------------------------------- index (H14)
    def index_text(self) -> str:
        """``memory/MEMORY.md`` as it is on disk, or empty."""
        return memory_index.read_index(self.brain) or ""

    def index_after(self, added: list[Note], removed: list[str]) -> str | None:
        """The index text after writing ``added`` and dropping ``removed``, or None when it
        stays the same."""
        notes = self.brain.notes("memory") if self.brain.root.is_dir() else []
        current = next((n for n in notes if n.path == memory_index.INDEX_PATH), None)
        secondary = [
            n.body for n in notes if memory_index.is_index(n) and n.path != memory_index.INDEX_PATH
        ]
        raw = self.index_text() if current is not None else None
        return memory_index.rebuild(
            raw,
            [n for n in notes if not memory_index.is_index(n)],
            secondary=secondary,
            added=added,
            removed=removed,
        )

    def memory_files(
        self,
        path: str,
        frontmatter: dict[str, Any],
        body: str,
        supersedes: str = "",
    ) -> tuple[dict[str, str], str | None]:
        """Rendered files for one commit: the memory, the one it replaces and the index."""
        text = render_note(frontmatter, body)
        files = {path: text}
        removed: list[str] = []
        replaced: str | None = None
        if supersedes and supersedes != path and supersedes.startswith(LEARNED_PREFIX):
            try:
                old = self.brain.read(supersedes)
            except EveError:
                old = None
            if old is not None and not memory_index.is_superseded(old):
                today = utcnow().astimezone(self.zone()).date().isoformat()
                front = dict(old.frontmatter)
                front["superseded_by"] = path
                front["status"] = "superseded"
                front["updated"] = today
                history = "" if "## Lịch sử" in old.body else "\n\n## Lịch sử"
                stem = path.rsplit("/", 1)[-1].removesuffix(".md")
                files[supersedes] = render_note(
                    front, f"{old.body.rstrip()}{history}\n- [{today}] Được thay bằng [[{stem}]].\n"
                )
                removed.append(supersedes)
                replaced = supersedes
        index = self.index_after([parse_note(path, text)], removed)
        if index is not None:
            files[memory_index.INDEX_PATH] = index
        return files, replaced

    def remove_files(self, paths: list[str], *, actor: str) -> str | None:
        """Delete memories and drop their index lines, as one commit."""
        with self._write_lock:
            files: dict[str, str | None] = dict.fromkeys(paths)
            index = self.index_after([], list(paths))
            if index is not None:
                files[memory_index.INDEX_PATH] = index
            files.update(self._wiki_after(files, [wiki_pages.INDEX], "xoá"))
            return self.brain.apply(files, message=f"eve: forget {', '.join(paths)} ({actor})")

    def _wiki_after(
        self, files: dict[str, str | None], shared: list[str], what: str
    ) -> dict[str, str | None]:
        """The wiki's index without the pages ``files`` removes, and a log entry (H12)."""
        gone = [p for p, t in files.items() if t is None and wiki_pages.is_page(p)]
        if not gone:
            return {}
        out: dict[str, str | None] = {}
        index = self._text(wiki_pages.INDEX)
        if index is not None:
            kept = wiki_pages.index_drop(index, gone)
            if kept != index:
                out[wiki_pages.INDEX] = kept
        if wiki_pages.LOG in shared or self._text(wiki_pages.LOG) is not None:
            day = utcnow().astimezone(self.zone()).date().isoformat()
            out[wiki_pages.LOG] = wiki_pages.log_add(
                self._text(wiki_pages.LOG),
                day,
                [],
                [],
                f"{what} | " + ", ".join(p[:-3] for p in gone),
            )
        return out

    def undo_commit(self, sha: str, *, actor: str) -> str:
        """Take back one memory commit: its files go back to how they were before it, and the
        index is drawn again instead of reverted, so later memories never block an undo.

        Refused (409) when a file of that commit changed since (the owner edited it)."""
        repo = self.brain.repo
        with self._write_lock:
            parent = repo.parent(sha)
            files: dict[str, str | None] = {}
            shared: list[str] = []
            for path in repo.changed_paths(sha):
                if path == memory_index.INDEX_PATH:
                    continue
                if path in wiki_pages.SHARED:
                    # the wiki's index, log and open questions grow with every batch: they
                    # are drawn again below instead of reverted (H12)
                    shared.append(path)
                    continue
                if not path.startswith((memory_index.MEMORY_FOLDER, f"{WIKI_FOLDER}/")):
                    raise ConflictError("this change is not a memory")
                after = repo.show_file(sha, path)
                full = self.brain.root / path
                now = full.read_text(encoding="utf-8", errors="replace") if full.is_file() else None
                if now != after:
                    raise ConflictError(
                        "the memory changed after this; delete it instead", path=path
                    )
                files[path] = repo.show_file(parent, path) if parent else None
            if not files:
                raise ConflictError("nothing to undo")
            added = [parse_note(p, t) for p, t in files.items() if t is not None]
            index = self.index_after(added, [p for p, t in files.items() if t is None])
            if index is not None:
                files[memory_index.INDEX_PATH] = index
            files.update(self._wiki_after(files, shared, f"hoàn tác | {sha[:12]}"))
            commit = self.brain.apply(
                files, message=f"eve: undo memory change {sha[:12]} ({actor})"
            )
        if commit is None:
            raise ConflictError("nothing to undo")
        with self._db.session() as session:
            # every learned file of that commit is gone again (a wiki batch has several)
            session.execute(
                update(LearnedMemory)
                .where(LearnedMemory.commit == sha, LearnedMemory.status == "active")
                .values(status="reverted", updated_at=utcnow())
            )
            for path, text in files.items():
                if path == memory_index.INDEX_PATH or text is None:
                    continue
                # a memory this one had replaced is back in use
                session.execute(
                    update(LearnedMemory)
                    .where(LearnedMemory.path == path, LearnedMemory.status == "superseded")
                    .values(status="active", updated_at=utcnow())
                )
        return commit

    def undo_chat(self, sha: str, *, actor: str) -> str:
        """ "Hoàn tác" under an answer after ``eve_memory`` (v0.0.3 Đợt 5, H1): the change of
        that commit is taken back and the learned memories it touched follow."""
        paths = [p for p in self.brain.repo.changed_paths(sha) if p != memory_index.INDEX_PATH]
        commit = self.undo_commit(sha, actor=actor)
        now = utcnow()
        with self._db.session() as session:
            for row in session.scalars(select(LearnedMemory).where(LearnedMemory.path.in_(paths))):
                if row.commit == sha:
                    row.status = "reverted"  # written by that commit: as never learned
                elif row.status == "deleted" and self.brain.exists(row.path):
                    row.status = "active"  # a "quên" taken back
                row.updated_at = now
        self._audit.record("learning.memory.undo", "success", actor=actor, target=",".join(paths))
        return commit

    def sync_index(self, *, actor: str = "eve-learning") -> str | None:
        """List every memory in the index and drop lines of gone ones; one commit if changed.

        Runs at start and after each learning sweep, so a memory the owner wrote by hand is
        listed too (N4: "chỉ mục tự đọc tiêu đề của chúng")."""
        if not self.brain.root.is_dir() or not self.brain.is_git():
            return None
        with self._write_lock:
            index = self.index_after([], [])
            if index is None:
                return None
            if index.strip() == memory_index.SEED.strip() and not self.brain.exists(
                memory_index.INDEX_PATH
            ):
                return None  # nothing remembered yet: no commit at every first start
            return self.brain.write_many(
                {memory_index.INDEX_PATH: index},
                message=f"{actor}: update memory/MEMORY.md",
                create_only=False,
            )

    def migrate(self, *, actor: str = "eve-learning") -> int:
        """Move Eve's own memories to the new kinds and frontmatter (N4), once, as ONE commit
        that the owner can take back (:meth:`undo_migration`). The owner's own files under
        ``memory/`` are never changed. Returns how many files moved."""
        if not self.brain.root.is_dir() or not self.brain.is_git() or self.migration() is not None:
            return 0
        today = utcnow().astimezone(self.zone()).date()
        with self._write_lock:
            files: dict[str, str] = {}
            kinds: dict[str, str] = {}
            for note in self.brain.notes("memory/learned"):
                text = memory_index.migrated(note, today)
                if text is not None:
                    files[note.path] = text
                    kinds[note.path] = parse_note(note.path, text).frontmatter["type"]
            if not files:
                return 0
            notes = [parse_note(p, t) for p, t in files.items()]
            index = self.index_after(notes, [])
            if index is not None:
                files[memory_index.INDEX_PATH] = index
            commit = self.brain.write_many(
                files,
                message=f"{actor}: move learned memories to the new kinds ({len(kinds)} files)",
                create_only=False,
            )
            with self._db.session() as session:
                for path, kind in kinds.items():
                    session.execute(
                        update(LearnedMemory)
                        .where(LearnedMemory.path == path)
                        .values(category=kind)
                    )
        self.evidence.record(
            "memory.migrated", "memory/learned", data={"commit": commit, "files": len(kinds)}
        )
        self._audit.record(
            "learning.migrate",
            "success",
            actor=actor,
            target="memory/learned",
            details={"files": len(kinds)},
        )
        return len(kinds)

    def migration(self) -> dict[str, Any] | None:
        """The last move to the new kinds (N4): commit, files, when, and whether it was undone."""
        with self._db.session() as session:
            row = session.scalars(
                select(Evidence)
                .where(Evidence.kind.in_(("memory.migrated", "memory.migration_undone")))
                .order_by(Evidence.id.desc())
                .limit(1)
            ).first()
            if row is None or not row.data:
                return None
            return {
                "commit": str(row.data.get("commit") or ""),
                "files": int(row.data.get("files") or 0),
                "at": row.created_at,
                "undone": row.kind == "memory.migration_undone",
            }

    def undo_migration(self, *, actor: str) -> None:
        """Take the move to the new kinds back (N4: "có Hoàn tác"). Learning stays on, so the
        move runs once per Brain, so the files stay as they were; new memories still use the new
        layout."""
        last = self.migration()
        if last is None or last["undone"] or not last["commit"]:
            raise ConflictError("nothing to undo")
        with self._write_lock:
            try:
                self.brain.revert(last["commit"])
            except EveError as exc:
                raise ConflictError("a memory changed after the move; undo it by hand") from exc
            with self._db.session() as session:
                for note in self.brain.notes("memory/learned"):
                    old = note.frontmatter.get("category")
                    if isinstance(old, str) and old:
                        session.execute(
                            update(LearnedMemory)
                            .where(LearnedMemory.path == note.path)
                            .values(category=old)
                        )
        self.evidence.record(
            "memory.migration_undone",
            "memory/learned",
            data={"commit": last["commit"], "files": last["files"]},
        )
        self._audit.record("learning.migrate_undo", "success", actor=actor, target="memory/learned")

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

    def _forgotten_notes(self) -> list[Note]:
        """What the owner deleted or undid, as Eve first wrote it (round 11, H3).

        A candidate close to one of these is not written again: deleting a memory means
        "do not learn this", not "learn it again from the next chat".
        """
        with self._db.session() as session:
            rows = session.execute(
                select(LearnedMemory.id, LearnedMemory.path, LearnedMemory.commit)
                .where(
                    LearnedMemory.status.in_(("deleted", "reverted")),
                    LearnedMemory.commit.is_not(None),
                )
                .order_by(LearnedMemory.id.desc())
                .limit(FORGOTTEN_LIMIT)
            ).all()
        known = self._forgotten
        window: dict[int, Note | None] = {}
        for row_id, path, commit in rows:
            if not commit:  # pragma: no cover - the query keeps only committed rows
                continue
            if row_id in known:
                window[row_id] = known[row_id]
                continue
            try:
                window[row_id] = self.brain.read_at(path, commit)
            except EveError:
                window[row_id] = None  # history rewritten or file too large: for good
            except Exception:
                # git was slow or could not run: try again next time, never stop this run
                logger.warning("could not read a forgotten memory", exc_info=True)
        # Only the current window is kept, so the cache never outgrows FORGOTTEN_LIMIT.
        self._forgotten = window
        return [note for note in window.values() if note is not None]

    def wiki_catalogue(self) -> list[wiki_pages.Page]:
        """Every page under ``wiki/`` with its names (file, title, aliases)."""
        if not (self.brain.root / WIKI_FOLDER).is_dir():
            return []
        return [
            wiki_pages.page_from(n.path, n.frontmatter, n.body)
            for n in self.brain.notes(WIKI_FOLDER)
            if wiki_pages.is_page(n.path)
        ]

    @property
    def write_lock(self) -> threading.Lock:
        """Held while the wiki and its index are read and written (also by the site sync)."""
        return self._write_lock

    def _text(self, path: str) -> str | None:
        full = self.brain.root / path
        return full.read_text(encoding="utf-8", errors="replace") if full.is_file() else None

    def _write_wiki(
        self,
        conv_id: str,
        items: list[WikiItem],
        rejected: dict[str, int],
        *,
        run_id: int | None,
    ) -> list[str]:
        """Learn into ``wiki/`` like ma_nguon-mau (H12, F5): new pages, a "Mâu thuẫn" section
        on a page the chat contradicts, open questions for what needs a human, the index and
        the log, all as ONE commit. Returns the pages written (new and contradicted)."""
        if not items:
            return []
        day = utcnow().astimezone(self.zone()).date().isoformat()

        def skip(reason: str) -> None:
            rejected[reason] = rejected.get(reason, 0) + 1

        with self._write_lock:
            pages = self.wiki_catalogue()
            names = wiki_pages.catalogue(pages)
            files: dict[str, str] = {}

            def current(path: str) -> str | None:
                return files[path] if path in files else self._text(path)

            def ask(subject: str, reason: str) -> None:
                files[wiki_pages.OPEN_QUESTIONS] = wiki_pages.open_question(
                    current(wiki_pages.OPEN_QUESTIONS), day, subject, reason
                )

            created: list[tuple[str, extract.WikiItem]] = []
            changed: list[str] = []
            with self._db.session() as session:
                known = set(
                    session.scalars(
                        select(LearnedMemory.path).where(
                            LearnedMemory.path.like(f"{WIKI_FOLDER}/%")
                        )
                    ).all()
                )
            for item in items:
                if item.provenance == "assistant":
                    # only the assistant said it: a question to check, never knowledge
                    ask(item.title, "chỉ trợ lý nói, chưa có nguồn, cần xác minh")
                    skip("assistant_only")
                    continue
                if item.conflict_with:
                    page = wiki_pages.match(names, item.conflict_with)
                    old = current(page.path) if page is not None else None
                    if page is not None and old is not None:
                        files[page.path] = wiki_pages.add_conflict(old, day, item.body)
                        title = wiki_pages.link(page.path, page.title)
                        ask(title, "mâu thuẫn với quan điểm mới")
                        if page.path not in changed:
                            changed.append(page.path)
                        continue
                if item.same_as:
                    page = wiki_pages.match(names, item.same_as)
                    if page is not None:
                        ask(
                            wiki_pages.link(page.path, page.title),
                            f"đề xuất bổ sung từ {conversation_log.link(day)} ({item.title})",
                        )
                    else:
                        ask(
                            item.title,
                            f"Model báo trùng với '{item.same_as}' nhưng không tìm thấy trang đó",
                        )
                    skip("duplicate")
                    continue
                if wiki_pages.match(names, item.title) is not None:
                    skip("duplicate")
                    continue
                slug = extract.slugify(item.title)
                path = f"{WIKI_FOLDER}/{slug}.md"
                if path in known and not self.brain.exists(path):
                    skip("forgotten")  # a page Eve wrote before and the owner removed
                    continue
                number = 2
                while self.brain.exists(path) or path in files or path in known:
                    path = f"{WIKI_FOLDER}/{slug}-{number}.md"
                    number += 1
                front: dict[str, Any] = {
                    "title": item.title,
                    "type": "wiki",
                    "status": "active",
                    "hook": item.hook or item.title,
                    "origin": memory_index.ORIGIN_LEARNED,
                    "provenance": item.provenance,
                    "created": day,
                    "updated": day,
                    "source": conversation_log.link(day),
                    "conversation": conv_id,
                    "messages": list(item.message_ids),
                    "tags": ["wiki", "eve-learned"],
                }
                files[path] = render_note(front, item.body + "\n")
                files[wiki_pages.INDEX] = wiki_pages.index_add(
                    current(wiki_pages.INDEX), path, item.title, item.hook or item.title
                )
                page = wiki_pages.page_from(path, front, item.body)
                for name in page.names:
                    names.setdefault(wiki_pages.norm_name(name), page)
                created.append((path, item))
            if not files:
                return []
            if created or changed:
                files[wiki_pages.LOG] = wiki_pages.log_add(
                    current(wiki_pages.LOG),
                    day,
                    [wiki_pages.link(p, i.title) for p, i in created],
                    [p[:-3] for p in changed],
                    "ingest | tự học từ chat",
                )
            row_ids: list[int] = []
            with self._db.session() as session:
                for path, item in created:
                    row = LearnedMemory(
                        path=path, title=item.title, category="wiki",
                        confidence=item.density / 3, conversation_id=conv_id,
                        message_ids=list(item.message_ids), run_id=run_id,
                    )  # fmt: skip
                    session.add(row)
                    session.flush()
                    row_ids.append(row.id)
            try:
                commit = self.brain.write_many(
                    files,
                    message=(
                        f"eve-learning: wiki +{len(created)} page, {len(changed)} conflict "
                        f"(conversation {conv_id})"
                    ),
                    create_only=False,
                )
            except BaseException:
                for (path, _), row_id in zip(created, row_ids, strict=True):
                    self._release(path, row_id)
                raise
            with self._db.session() as session:
                session.execute(
                    update(LearnedMemory).where(LearnedMemory.id.in_(row_ids)).values(commit=commit)
                )
        for path, _ in created:
            self.evidence.record("wiki.extracted", path, source=conv_id, data={"commit": commit})
        for path in changed:
            self.evidence.record("wiki.conflict", path, source=conv_id, data={"commit": commit})
        return [p for p, _ in created] + changed

    def _write(
        self,
        conv_id: str,
        accepted: list[extract.Candidate],
        rejected: dict[str, int],
        *,
        run_id: int | None = None,
        suggest: bool = False,
        project: tuple[str, str, bool] | None = None,
    ) -> tuple[list[str], list[str], str | None]:
        """Write accepted candidates; stop at the first failure and report what got in.

        Returns written paths, ids of proposals made for "instruction" memories, and the
        error code that stopped the run (``None`` if all went through).
        """
        written: list[str] = []
        proposed: list[str] = []
        # Read before taking the lock: after a restart this can be many git reads.
        forgotten = self._forgotten_notes()
        with self._write_lock:
            existing = [n for n in self.brain.notes("memory") if memory_index.is_active(n)]
            for candidate in accepted:
                if extract.find_duplicate(candidate, forgotten):
                    rejected["forgotten"] = rejected.get("forgotten", 0) + 1
                    continue
                duplicate = extract.find_duplicate(candidate, existing)
                if duplicate:
                    rejected["duplicate"] = rejected.get("duplicate", 0) + 1
                    self.evidence.record(
                        "memory.duplicate", duplicate, source=conv_id, data={"category": "dup"}
                    )
                    continue
                try:
                    # Only what the Model clearly calls the owner's own goes into the common
                    # memory every project reads; anything unclear stays here (H5).
                    if project is not None and (project[2] or candidate.scope != "user"):
                        if suggest or candidate.category == "instruction":
                            # "Đề xuất" and instructions wait in "Chờ duyệt", as a memory of
                            # the project itself (5F keep/remove table, F8)
                            proposal = (
                                self.project_propose(project[0], candidate, conv_id)
                                if self.project_propose is not None
                                else None
                            )
                            if proposal is None:
                                rejected["needs_review"] = rejected.get("needs_review", 0) + 1
                            else:
                                proposed.append(proposal)
                            continue
                        # H2: about the project's own work, or a project that keeps only its
                        # own memory: into the project's memory (deleted there to undo).
                        saved = (
                            self.project_remember(project[0], candidate.content, conv_id)
                            if self.project_remember is not None
                            else "refused"
                        )
                        if saved == "saved":
                            written.append(f"project:{project[0]}")
                        else:
                            rejected[f"project_{saved}"] = rejected.get(f"project_{saved}", 0) + 1
                        continue
                    if candidate.category == "instruction" or suggest:
                        # "Đề xuất" mode (H20 (a)) sends every memory to "Chờ duyệt".
                        proposal = self.proposer(conv_id, candidate) if self.proposer else None
                        if proposal is None:
                            # No proposer wired (CLI tests) or an open proposal says the same.
                            reason = "duplicate" if self.proposer else "needs_review"
                            rejected[reason] = rejected.get(reason, 0) + 1
                        else:
                            proposed.append(proposal)
                        continue
                    path = self._write_one(conv_id, candidate, run_id=run_id)
                except EveError as exc:
                    logger.warning(
                        "learning could not write a memory",
                        extra={"conversation": conv_id, "code": exc.code},
                    )
                    return written, proposed, exc.code
                existing.append(self.brain.read(path))
                written.append(path)
        return written, proposed, None

    async def extract(
        self, conversation_id: str, *, actor: str = "eve", trigger: str = "manual"
    ) -> RunResult:
        """Run Level 1 extraction on the new part of one conversation."""
        result = await self._guarded(conversation_id, actor, preview=False, trigger=trigger)
        if isinstance(result, PreviewResult):  # pragma: no cover - preview=False never holds
            raise EveError("internal")
        return result

    async def preview(self, conversation_id: str, *, actor: str) -> PreviewResult:
        """ "Học thêm" with a choice (PR8b table, C1): what Eve would keep from the new part
        of one chat, with nothing written yet. The owner ticks what to keep with
        :meth:`keep`. A new ask for the same chat replaces a list still open."""
        await asyncio.to_thread(self._drop_previews, conversation_id, actor)
        result = await self._guarded(conversation_id, actor, preview=True, trigger="manual")
        if isinstance(result, PreviewResult):
            return result
        return PreviewResult(
            conversation_id, result.status, rejected=result.rejected, error=result.error
        )

    async def _guarded(
        self, conversation_id: str, actor: str, *, preview: bool, trigger: str = "manual"
    ) -> RunResult | PreviewResult:
        if not self._settings.learning_enabled:
            raise LearningDisabledError("learning is disabled (EVE_LEARNING_ENABLED)")
        if not await asyncio.to_thread(self.brain.is_git):
            raise LearningDisabledError("the vault is not a git repository; nothing is written")
        if conversation_id in self._running:
            return RunResult(conversation_id, "busy")
        self._running.add(conversation_id)
        try:
            return await self._extract(conversation_id, actor, preview, trigger)
        finally:
            self._running.discard(conversation_id)

    async def _extract(
        self, conversation_id: str, actor: str, preview: bool, trigger: str = "manual"
    ) -> RunResult | PreviewResult:
        auto = trigger == "auto"
        conv, _, messages = await asyncio.to_thread(
            self._load, conversation_id, MANUAL_TAIL if preview else None
        )
        batch = _Batch()
        if conv.project_id is not None:
            info = self.project_info(conv.project_id) if self.project_info else None
            if info is None:
                # No project hooks (CLI) or the project is gone: nothing is learned (W2).
                return RunResult(conversation_id, "project_chat")
            batch = _Batch(project=(conv.project_id, info[0], info[1]))
        if not any(m.role == "user" for m in messages):
            return RunResult(conversation_id, "nothing_new")
        if auto:
            # Greetings, "ok" and thanks hold nothing to learn (H20 (c)).
            real = [m for m in messages if m.role == "user" and not extract.trivial(m.content)]
            if not real:
                through_all = max(m.id for m in messages)
                run_id = await asyncio.to_thread(
                    self._start_run, conversation_id, through_all, None, trigger
                )
                if run_id is not None:
                    await asyncio.to_thread(
                        self._finish_run, run_id, "empty", 0, 0, None,
                        details={"skipped": "trivial"},
                    )  # fmt: skip
                return RunResult(conversation_id, "trivial")
            if len(real) < (await asyncio.to_thread(self.prefs)).min_turns:
                return RunResult(conversation_id, "waiting")
        transcript, kept = extract.build_transcript(
            messages,
            self._settings.learning_transcript_chars,
            self._settings.learning_message_chars,
        )
        # Only messages the model actually saw may be cited, and the watermark moves only
        # past them; anything cut by the size limit is read on the next run.
        sources = {m.id: m.content for m in kept if m.role == "user"}
        through = max(m.id for m in kept)
        provider_id = self._settings.learning_provider or conv.provider
        if conv.provider and _local(conv.provider) and not _local(provider_id):
            provider_id = conv.provider  # kept on the owner's machine (see _learning_steps)
        run_id = await asyncio.to_thread(
            self._start_run, conversation_id, through, provider_id, trigger
        )
        if run_id is None:
            return RunResult(conversation_id, "busy")
        if not sources:
            # Only assistant text fit this time: nothing can be cited, skip the provider call.
            await asyncio.to_thread(self._finish_run, run_id, "empty", 0, 0, None)
            return RunResult(conversation_id, "empty")
        try:
            return await self._run(
                conversation_id,
                conv,
                run_id,
                transcript,
                sources,
                actor,
                preview=preview,
                trigger=trigger,
                batch=batch,
            )
        except asyncio.CancelledError:
            # "Dừng" (H20 (j)) or shutdown: never leave the row "running". The watermark
            # stays, so the same messages are read again by a later batch.
            self._abort_run(run_id, "stopped", "stopped")
            raise
        except BaseException:
            # Unexpected error: never leave the row "running".
            self._abort_run(run_id)
            raise

    def _learning_steps(self, conv: Conversation | None, *, stronger: bool = False) -> list[Step]:
        """Where a chat is learned from: ``EVE_LEARNING_PROVIDER``, else the card that
        answered the chat last (its pin, else MAIN). Only that card's accounts are tried: the
        transcript never goes to another provider (risk R52). On Automatic it runs the light
        pick of that card; after the owner said Eve learned something wrong it runs the
        card's own model once instead (one step up, H20 (k)). Task results (no chat) are
        learned on ``EVE_LEARNING_PROVIDER`` or MAIN."""
        own = (conv.provider or self._last_card(conv)) if conv is not None else None
        provider_id = self._settings.learning_provider or own
        if own and provider_id != own and _local(own) and not _local(provider_id):
            # A chat kept on the owner's machine is learned there too: EVE_LEARNING_PROVIDER
            # never sends it to the cloud (Trung, table (a) B2; risk R52).
            provider_id = own
        provider_id = provider_id or self.registry.main()
        if not provider_id:
            return []
        model = conv.model if conv is not None and provider_id == conv.provider else None
        if stronger:
            model = None  # the card's default model, not the light pick
        elif model is None and provider_id != self._settings.learning_provider:
            doc = self.registry.models.doc()
            picks = doc.picks.get(provider_id)
            if doc.background.auto and picks is not None and picks.light:
                model = picks.light
        return self.registry.single(provider_id, model=model, effort="off")

    def _wrong_pending(self) -> bool:
        """Whether the owner said Eve learned something wrong (``learning.wrong``) after the
        last batch that already ran on the stronger model (H20 (k))."""
        with self._db.session() as session:
            wrong = session.scalar(
                select(func.max(Evidence.created_at)).where(Evidence.kind == "learning.wrong")
            )
            if wrong is None:
                return False
            recent = session.scalars(
                select(LearningRun)
                .where(LearningRun.started_at >= wrong)
                .order_by(LearningRun.id.desc())
                .limit(50)
            ).all()
            return not any((r.details or {}).get("stronger") for r in recent)

    def _last_card(self, conv: Conversation) -> str | None:
        with self._db.session() as session:
            return session.scalar(
                select(ChatMessage.provider)
                .where(
                    ChatMessage.conversation_id == conv.id,
                    ChatMessage.role == "assistant",
                    ChatMessage.provider.is_not(None),
                )
                .order_by(ChatMessage.id.desc())
                .limit(1)
            )

    async def _run(
        self,
        conversation_id: str,
        conv: Conversation | None,
        run_id: int,
        transcript: str,
        sources: dict[int, str],
        actor: str,
        *,
        preview: bool = False,
        trigger: str = "manual",
        batch: _Batch | None = None,
    ) -> RunResult | PreviewResult:
        prefs = await asyncio.to_thread(self.prefs)
        auto = trigger == "auto"
        batch = batch or _Batch()
        # A project that keeps only its own memory feeds no page the others read (H5).
        alone = batch.project is not None and batch.project[2]
        wiki = bool(prefs.kinds.get("wiki")) and not batch.tasks and not alone
        extra = ""
        if batch.project is not None:
            extra += extract.PROJECT_ONLY_RULES if batch.project[2] else extract.PROJECT_RULES
        if wiki:
            day = utcnow().astimezone(self.zone()).date().isoformat()
            extra += extract.WIKI_RULES.replace("{today}", day)
            if batch.project is not None:
                extra += extract.PROJECT_WIKI_RULES
        if batch.tasks:
            extra += extract.TASK_RULES
        cap_kinds = (
            [k for k in capabilities.KINDS if prefs.kinds.get(k)]
            if self.capability_writer is not None and not batch.tasks
            else []
        )
        existing: capabilities.Existing | None = None
        if cap_kinds:
            extra += capabilities.rules(cap_kinds)
            writer = self.capability_writer
            if writer is not None:
                existing = await asyncio.to_thread(writer.existing)
        stronger = await asyncio.to_thread(self._wrong_pending)
        try:
            steps = await asyncio.to_thread(self._learning_steps, conv, stronger=stronger)
            known = await asyncio.to_thread(self.index_text)
            pages = await asyncio.to_thread(self.wiki_catalogue) if wiki else []
            system, user = extract.build_prompt(
                transcript,
                prefs.max_per_run,
                memory_index.fit(known, KNOWN_MAX_CHARS),
                extra=extra,
                project=batch.project[1] if batch.project else "",
                wiki=wiki_pages.for_prompt(pages) if wiki else None,
                guidance=prefs.guidance,
                capabilities=(
                    capabilities.listing(existing, cap_kinds) if existing is not None else None
                ),
            )
            completion, used = await self.registry.complete(
                ProviderRequest(
                    messages=[Message(Role.USER, user)],
                    system=system,
                    max_tokens=extract.EXTRACT_MAX_TOKENS,
                ),
                steps,
            )
            provider_id = used.provider
            tokens = int(completion.usage.input_tokens + completion.usage.output_tokens)
        except EveError as exc:
            await asyncio.to_thread(self._finish_run, run_id, "error", 0, 0, exc.code)
            logger.warning(
                "learning run failed", extra={"conversation": conversation_id, "code": exc.code}
            )
            return RunResult(conversation_id, "error", error=exc.code)
        accepted, rejected_items = extract.parse_candidates(
            completion.text,
            set(sources),
            min_confidence=prefs.min_confidence,
            max_items=prefs.max_per_run,
            sources=sources,
            categories=(("business", "reference") if batch.tasks else extract.CATEGORIES),
            provenance="source" if batch.tasks else "",
        )
        wiki_items: list[WikiItem] = []
        if wiki:
            wiki_items, wiki_rejected = extract.parse_wiki(
                completion.text, set(sources), max_items=prefs.max_per_run, sources=sources
            )
            rejected_items = [*rejected_items, *wiki_rejected]
        manifest = (
            capabilities.parse(completion.text, cap_kinds, existing)
            if existing is not None
            else capabilities.Manifest()
        )
        rejected: dict[str, int] = {}
        if manifest.blocked:
            rejected["capability_blocked"] = len(manifest.blocked)
        for item in rejected_items:
            rejected[item.reason] = rejected.get(item.reason, 0) + 1
            if item.reason.startswith("secret:") or item.reason == "injection":
                self.evidence.record(
                    "memory.refused",
                    f"conversation/{conversation_id}",
                    source=conversation_id,
                    data={"reason": item.reason},
                )
        candidates = (
            len(accepted) + len(wiki_items) + len(rejected_items)
            + len(manifest.items) + len(manifest.tasks) + len(manifest.blocked)
        )  # fmt: skip
        if auto and not prefs.kinds.get("memory"):
            # Memories switched off (H20 (b)): only wiki pages stay (instructions are
            # memories too).
            if accepted:
                rejected["kind_off"] = rejected.get("kind_off", 0) + len(accepted)
            accepted = []
        if auto and prefs.mode == "dry_run":
            # "Chạy thử" (H20 (a)): record what would have been learned, write nothing.
            tried = [f"{c.category}: {c.title}" for c in accepted]
            tried += [f"wiki: {w.title}" for w in wiki_items]
            tried += [f"{i.kind}: {i.name}" for i in manifest.items]
            tried += [f"task: {t.title}" for t in manifest.tasks]
            tried = tried[:20]
            await asyncio.to_thread(
                self._finish_run, run_id, "dry_run", candidates, 0, None,
                tokens=tokens,
                details={"rejected": rejected, "tried": tried, "blocked": manifest.blocked[:20]},
            )  # fmt: skip
            self._audit.record(
                "learning.extract", "success", actor=actor, target=conversation_id,
                details={"dry_run": len(tried), "rejected": rejected, "provider": provider_id},
            )  # fmt: skip
            await asyncio.to_thread(self._note_yield, bool(tried))
            return RunResult(conversation_id, "dry_run", [], candidates, rejected)
        if preview:
            if manifest.items or manifest.tasks:
                # Like ma_nguon-mau's "Học ngay" (table 5G, G7): skills, assistants, workflows
                # and tasks go the same way as in an automatic batch (Chờ duyệt, Phê duyệt);
                # the box only ticks memories and wiki pages.
                _more, _cards, used_tokens = await self._learn_capabilities(
                    conversation_id, manifest, transcript, steps, batch.project_id
                )
                tokens += used_tokens
            await asyncio.to_thread(self._add_tokens, run_id, tokens)
            return await asyncio.to_thread(
                self._hold,
                conversation_id,
                run_id,
                provider_id,
                actor,
                accepted,
                rejected,
                candidates,
                wiki_items,
            )
        self._writing = True
        try:
            written, proposed, error = await asyncio.shield(
                asyncio.to_thread(
                    functools.partial(
                        self._write,
                        conversation_id,
                        accepted,
                        rejected,
                        run_id=run_id,
                        suggest=auto and prefs.mode == "suggest",
                        project=batch.project,
                    )
                )
            )
            if wiki_items and error is None:
                if auto and prefs.mode == "suggest":
                    # "Đề xuất" keeps the wiki as it is (pages are not proposals)
                    rejected["needs_review"] = rejected.get("needs_review", 0) + len(wiki_items)
                else:
                    try:
                        written += await asyncio.shield(
                            asyncio.to_thread(
                                functools.partial(
                                    self._write_wiki,
                                    conversation_id,
                                    wiki_items,
                                    rejected,
                                    run_id=run_id,
                                )
                            )
                        )
                    except EveError as exc:
                        logger.warning(
                            "learning could not write the wiki",
                            extra={"conversation": conversation_id, "code": exc.code},
                        )
                        error = exc.code
            cards: list[str] = []
            if (manifest.items or manifest.tasks) and error is None:
                more, cards, used_tokens = await self._learn_capabilities(
                    conversation_id, manifest, transcript, steps, batch.project_id
                )
                proposed = [*proposed, *more]
                tokens += used_tokens
        finally:
            self._writing = False
        status = _status_of(written, proposed, error)
        await asyncio.to_thread(
            functools.partial(
                self._finish_run,
                run_id,
                status,
                candidates,
                len(written),
                error,
                tokens=tokens,
                details={
                    "rejected": rejected,
                    "proposed": proposed,
                    **({"tasks": cards} if cards else {}),
                    **({"blocked": manifest.blocked[:20]} if manifest.blocked else {}),
                    **({"stronger": True} if stronger else {}),
                },
            )
        )
        if auto and status != "error":
            await asyncio.to_thread(self._note_yield, bool(written or proposed))
        self._audit.record(
            "learning.extract",
            "failure" if error else "success",
            actor=actor,
            target=conversation_id,
            details={
                "written": written,
                "proposed": proposed,
                "rejected": rejected,
                "provider": provider_id,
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

    async def _learn_capabilities(
        self,
        conv_id: str,
        manifest: capabilities.Manifest,
        transcript: str,
        steps: list[Step],
        project_id: str | None = None,
    ) -> tuple[list[str], list[str], int]:
        """Skills, assistants and workflows as proposals after a second, independent look;
        tasks as cards for the owner (5G, H5, H20 (h)(i)). Returns proposal ids, card ids
        and the tokens the second look used."""
        writer = self.capability_writer
        if writer is None:
            return [], [], 0
        day = utcnow().astimezone(self.zone()).date().isoformat()
        proposed: list[str] = []
        tokens = 0
        items = manifest.items
        if items:
            try:
                completion, _ = await self.registry.complete(
                    ProviderRequest(
                        messages=[
                            Message(Role.USER, capabilities.verify_prompt(items, transcript))
                        ],
                        system=capabilities.VERIFY_SYSTEM,
                        max_tokens=400,
                    ),
                    steps,
                )
                tokens = int(completion.usage.input_tokens + completion.usage.output_tokens)
                keep = capabilities.kept(completion.text, items)
            except EveError as exc:
                logger.warning("second look failed", extra={"code": exc.code})
                keep = []  # fail closed: nothing is proposed without the second look
            for item in items:
                if item not in keep:
                    manifest.blocked.append(f"{item.kind} {item.slug}: vòng kiểm tra thứ hai bỏ")
            for item in keep:
                try:
                    ids = await asyncio.to_thread(
                        functools.partial(writer.propose, item, conversation_id=conv_id, day=day)
                    )
                except (EveError, OSError) as exc:
                    manifest.blocked.append(f"{item.kind} {item.slug}: {exc}")
                    continue
                proposed.extend(ids)
                for pid in ids:
                    self.evidence.record(
                        f"{item.kind}.proposed", item.slug, source=conv_id, data={"proposal": pid}
                    )
        cards: list[str] = []
        for task in manifest.tasks[: capabilities.TASKS_PER_BATCH]:
            try:
                card = await asyncio.to_thread(
                    functools.partial(
                        writer.task, task, conversation_id=conv_id, project_id=project_id
                    )
                )
            except EveError as exc:
                manifest.blocked.append(f"task {task.title[:40]}: {exc.code}")
                continue
            if card:
                cards.append(card)
                self.evidence.record("task.proposed", card, source=conv_id)
        return proposed, cards, tokens

    # ------------------------------------------------------- "Học thêm" with ticks (C1)
    def _hold(
        self,
        conv_id: str,
        run_id: int,
        provider_id: str | None,
        actor: str,
        accepted: list[Candidate],
        rejected: dict[str, int],
        total: int,
        wiki: list[WikiItem] | None = None,
    ) -> PreviewResult:
        """Keep what Eve would write for the owner's ticks; write nothing yet.

        Something the owner deleted before, or a memory Eve already has, is left off the
        list, as a run would leave it out. The 15 minutes count from now, when the list is
        shown, not from the start of the run (security review F11).
        """
        self._purge()
        forgotten = self._forgotten_notes()
        existing = [n for n in self.brain.notes("memory") if memory_index.is_active(n)]
        shown: list[Candidate] = []
        for candidate in accepted:
            if extract.find_duplicate(candidate, forgotten):
                reason = "forgotten"
            elif extract.find_duplicate(candidate, existing):
                reason = "duplicate"
            else:
                shown.append(candidate)
                continue
            rejected[reason] = rejected.get(reason, 0) + 1
        # What only the assistant said is never a page: left off the list (H12)
        proposed_pages = wiki or []
        pages = [w for w in proposed_pages if w.provenance != "assistant"]
        if len(pages) < len(proposed_pages):
            missing = len(proposed_pages) - len(pages)
            rejected["assistant_only"] = rejected.get("assistant_only", 0) + missing
        if not shown and not pages:
            self._finish_run(run_id, "empty", total, 0, None)
            self._audit.record(
                "learning.extract",
                "success",
                actor=actor,
                target=conv_id,
                details={"written": [], "proposed": [], "rejected": rejected,
                         "provider": provider_id, "error": None, "preview": True,
                         "run": run_id},
            )  # fmt: skip
            return PreviewResult(conv_id, "empty", rejected=rejected)
        created = utcnow()
        with self._db.session() as session:
            # Only a run still ours: a very slow model call may have outlived STALE_RUN and
            # been closed as interrupted meanwhile.
            claimed = session.execute(
                update(LearningRun)
                .where(LearningRun.id == run_id, LearningRun.status == "running")
                .values(status="review", candidates=total, started_at=created)
            )
            if not getattr(claimed, "rowcount", 0):
                return PreviewResult(conv_id, "error", rejected=rejected, error="interrupted")
        preview_id = secrets.token_urlsafe(16)
        held = _Preview(conv_id, run_id, provider_id, actor, shown, rejected, created, total, pages)
        dropped: list[_Preview] = []
        with self._previews_lock:
            self._previews[preview_id] = held
            while len(self._previews) > MAX_PREVIEWS:
                oldest = min(self._previews, key=lambda k: self._previews[k].created)
                dropped.append(self._previews.pop(oldest))
        for old in dropped:
            self._closed(old, "cancelled", "evicted", "eve")
        self._audit.record(
            "learning.preview",
            "success",
            actor=actor,
            target=conv_id,
            details={
                "shown": len(shown) + len(pages),
                "rejected": rejected,
                "provider": provider_id,
                "run": run_id,
            },
        )
        items = [
            PreviewItem(i, c.title, c.category, c.content, c.confidence)
            for i, c in enumerate(shown)
        ]
        items += [
            PreviewItem(len(shown) + i, w.title, "wiki", w.hook or w.body[:500], w.density / 3)
            for i, w in enumerate(pages)
        ]
        return PreviewResult(conv_id, "review", preview_id, items, rejected, created + PREVIEW_TTL)

    def _close_review(self, run_id: int, status: str) -> bool:
        """Move a run out of ``review``; False if it had already left it.

        A run claimed for writing (``running``) starts its clock again, so the sweep's
        stale-run check cannot close it mid-write (security review F3).
        """
        now = utcnow()
        values: dict[str, Any] = {"status": status, "finished_at": now}
        if status == "running":
            values = {"status": status, "finished_at": None, "started_at": now}
        with self._db.session() as session:
            result = session.execute(
                update(LearningRun)
                .where(LearningRun.id == run_id, LearningRun.status == "review")
                .values(**values)
            )
            return bool(getattr(result, "rowcount", 0))

    def _closed(self, held: _Preview, status: str, reason: str, actor: str) -> None:
        """Close a list nobody chose from and say why in the audit log (F9): counts only."""
        if self._close_review(held.run_id, status):
            self._audit.record(
                "learning.preview.close",
                "success",
                actor=actor,
                target=held.conversation_id,
                details={"run": held.run_id, "reason": reason, "shown": len(held.candidates)},
            )

    def _purge(self, now: datetime | None = None) -> None:
        """Forget lists past their 15 minutes. Called on every use, not only by the sweep,
        so a paused Brain does not keep chat text in memory (security review F5)."""
        now = now or utcnow()
        with self._previews_lock:
            gone = [k for k, v in self._previews.items() if now - v.created >= PREVIEW_TTL]
            held = [self._previews.pop(k) for k in gone]
        for old in held:
            self._closed(old, "expired", "expired", "eve")

    def _drop_previews(self, conversation_id: str, actor: str) -> None:
        self._purge()
        with self._previews_lock:
            gone = [k for k, v in self._previews.items() if v.conversation_id == conversation_id]
            held = [self._previews.pop(k) for k in gone]
        for old in held:
            self._closed(old, "cancelled", "replaced", actor)

    def preview_conversation(self, preview_id: str) -> str | None:
        """The chat a list of suggestions came from (for the caller's ownership check)."""
        self._purge()
        with self._previews_lock:
            held = self._previews.get(preview_id)
            return held.conversation_id if held is not None else None

    def _learnable(self, conversation_id: str) -> bool:
        """Whether the chat may still feed the Brain: not deleted, not moved into a project
        (round 5, W2) since the list was shown (security review F2)."""
        with self._db.session() as session:
            conv = session.get(Conversation, conversation_id)
            return conv is not None and conv.project_id is None

    async def keep(self, preview_id: str, chosen: list[int], *, actor: str) -> RunResult:
        """Write what the owner ticked from a list of suggestions (C1).

        What was not ticked is not learned. The chat counts as read up to the same message
        either way, so the background sweep does not bring those suggestions back. If the
        write fails before anything got in, the run ends ``unsaved``: the sweep leaves the
        chat alone and the owner presses "Học thêm" again (security review F1).
        """
        if not self._settings.learning_enabled:
            raise LearningDisabledError("learning is disabled (EVE_LEARNING_ENABLED)")
        await asyncio.to_thread(self._purge)
        # From here to the first await nothing else runs on the event loop, so the check
        # and the claim on ``_running`` cannot interleave with another run (F10).
        with self._previews_lock:
            held = self._previews.get(preview_id)
            if held is None or held.actor != actor:
                raise PreviewGoneError("this list has expired; press Học thêm again")
            if any(not 0 <= i < len(held.candidates) + len(held.wiki) for i in chosen):
                raise InvalidChoiceError("a ticked item is not on the list")
            conv_id = held.conversation_id
            if conv_id in self._running:
                return RunResult(conv_id, "busy")
            del self._previews[preview_id]
        self._running.add(conv_id)
        try:
            return await self._keep(held, chosen, actor)
        finally:
            self._running.discard(conv_id)

    async def _keep(self, held: _Preview, chosen: list[int], actor: str) -> RunResult:
        conv_id = held.conversation_id
        if not await asyncio.to_thread(self.brain.is_git):
            await asyncio.to_thread(self._closed, held, "cancelled", "no_vault", actor)
            raise LearningDisabledError("the vault is not a git repository; nothing is written")
        if not await asyncio.to_thread(self._learnable, conv_id):
            await asyncio.to_thread(self._closed, held, "cancelled", "not_learnable", actor)
            raise PreviewGoneError("this chat can no longer be learned from")
        if not await asyncio.to_thread(self._close_review, held.run_id, "running"):
            raise PreviewGoneError("this list has expired; press Học thêm again")
        count = len(held.candidates)
        ticked = sorted(set(chosen))
        picked = [held.candidates[i] for i in ticked if i < count]
        pages = [held.wiki[i - count] for i in ticked if i >= count]
        rejected = dict(held.rejected)
        if len(picked) + len(pages) < count + len(held.wiki):
            rejected["not_chosen"] = count + len(held.wiki) - len(picked) - len(pages)
        try:
            written, proposed, error = await asyncio.to_thread(
                functools.partial(self._write, conv_id, picked, rejected, run_id=held.run_id)
            )
            if pages and error is None:
                try:
                    written += await asyncio.to_thread(
                        functools.partial(
                            self._write_wiki, conv_id, pages, rejected, run_id=held.run_id
                        )
                    )
                except EveError as exc:
                    error = exc.code
        except BaseException:
            self._abort_run(held.run_id, UNSAVED)
            raise
        status = _status_of(written, proposed, error)
        if status == "error":
            status = UNSAVED
        await asyncio.to_thread(
            functools.partial(
                self._finish_run,
                held.run_id,
                status,
                held.total,
                len(written),
                error,
                details={"rejected": rejected, "proposed": proposed},
            )
        )
        self._audit.record(
            "learning.extract",
            "failure" if error else "success",
            actor=actor,
            target=conv_id,
            details={
                "written": written,
                "proposed": proposed,
                "rejected": rejected,
                "provider": held.provider,
                "error": error,
                "chosen": len(picked) + len(pages),
                "preview": True,
                "run": held.run_id,
            },
        )
        return RunResult(conv_id, status, written, held.total, rejected, error, proposed)

    def cancel_preview(self, preview_id: str, *, actor: str) -> None:
        """The owner closed the list without choosing: nothing is written and the chat is
        left as it was, so a later run reads it as usual (C1)."""
        self._purge()
        with self._previews_lock:
            held = self._previews.get(preview_id)
            if held is None or held.actor != actor:
                return
            del self._previews[preview_id]
        self._closed(held, "cancelled", "closed", actor)

    def runs(self, limit: int = 50) -> list[RunView]:
        """Newest runs first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(LearningRun).order_by(LearningRun.id.desc()).limit(min(limit, 200))
            ).all()
            titles = self._titles(session, {r.conversation_id for r in rows})
            return [
                RunView(
                    r.id,
                    r.conversation_id,
                    r.through_message_id,
                    r.status,
                    r.provider,
                    r.candidates,
                    r.written,
                    r.error,
                    r.started_at,
                    r.finished_at,
                    titles.get(r.conversation_id),
                )
                for r in rows
            ]

    # ------------------------------------------- the Hoạt động tab (v0.0.3 Đợt 5, H20 (j))
    def undo_last_run(self, *, actor: str) -> dict[str, Any]:
        """ "Hoàn tác lần học gần nhất": take back every memory the newest run that wrote
        any still has, newest first. A memory the owner edited since is kept (and counted)."""
        with self._db.session() as session:
            run_id = session.scalar(
                select(LearnedMemory.run_id)
                .where(
                    LearnedMemory.run_id.is_not(None),
                    LearnedMemory.status.in_(("active", "edited", "superseded")),
                )
                .order_by(LearnedMemory.run_id.desc())
                .limit(1)
            )
            if run_id is None:
                raise NotFoundError("no learning run left to undo")
            rows = session.scalars(
                select(LearnedMemory)
                .where(
                    LearnedMemory.run_id == run_id,
                    LearnedMemory.status.in_(("active", "edited", "superseded")),
                )
                .order_by(LearnedMemory.id.desc())
            ).all()
            todo = [(r.id, r.path, r.commit, r.status) for r in rows]
        undone: list[str] = []
        kept: list[str] = []
        done: set[str] = set()
        for row_id, path, commit, status in todo:
            if status == "edited" or not commit:
                kept.append(path)
                continue
            if commit not in done:
                # wiki pages of one batch share one commit (H12): taken back once
                try:
                    self.undo_commit(commit, actor=actor)
                except EveError:
                    kept.append(path)
                    continue
                done.add(commit)
            undone.append(path)
            with self._db.session() as session:
                row = session.get(LearnedMemory, row_id)
                if row is not None:
                    row.status = "reverted"
                    row.updated_at = utcnow()
            self.evidence.record("memory.reverted", path, source="undo_run", data={"run": run_id})
        self._audit.record(
            "learning.run.undo",
            "success",
            actor=actor,
            target=str(run_id),
            details={"undone": undone, "kept": kept},
        )
        return {"run": run_id, "undone": undone, "kept": kept}

    def metrics(self) -> dict[str, int]:
        """The figures line: memories kept, wiki pages learned, tokens, learning commits."""
        since = datetime.combine(utcnow().astimezone(self.zone()).date(), time(0), self.zone())
        with self._db.session() as session:
            memories = session.scalar(
                select(func.count())
                .select_from(LearnedMemory)
                .where(LearnedMemory.status.in_(("active", "edited")))
            )
            commits = session.scalar(
                select(func.count(func.distinct(LearnedMemory.commit))).where(
                    LearnedMemory.commit.is_not(None)
                )
            )
            tokens = session.scalar(select(func.coalesce(func.sum(LearningRun.tokens), 0)))
            today = session.scalar(
                select(func.coalesce(func.sum(LearningRun.tokens), 0)).where(
                    LearningRun.started_at >= since.astimezone(UTC)
                )
            )
        wiki = 0
        if (self.brain.root / "wiki").is_dir():
            wiki = sum(
                1
                for n in self.brain.notes("wiki")
                if n.frontmatter.get("origin") == memory_index.ORIGIN_LEARNED
            )
        return {
            "memories": int(memories or 0),
            "wiki": wiki,
            "tokens": int(tokens or 0),
            "tokens_today": int(today or 0),
            "commits": int(commits or 0),
        }

    def commits(self, limit: int = 30) -> list[dict[str, Any]]:
        """Learning commits, newest first, with the memories each wrote."""
        with self._db.session() as session:
            rows = session.scalars(
                select(LearnedMemory)
                .where(LearnedMemory.commit.is_not(None))
                .order_by(LearnedMemory.id.desc())
                .limit(min(limit, 100) * 3)
            ).all()
            out: dict[str, dict[str, Any]] = {}
            for row in rows:
                sha = str(row.commit)
                entry = out.setdefault(
                    sha,
                    {"commit": sha, "at": row.created_at, "run_id": row.run_id, "titles": [],
                     "status": row.status},
                )  # fmt: skip
                entry["titles"].append(row.title)
        return list(out.values())[: min(limit, 100)]

    def log(self, days: int = 14) -> list[dict[str, Any]]:
        """The learning diary by local day, newest first: runs, what was written, proposed or
        only tried, and what was refused ("Bị chặn") with its reason."""
        zone = self.zone()
        start = utcnow() - timedelta(days=max(1, min(days, 90)))
        with self._db.session() as session:
            runs = session.scalars(
                select(LearningRun)
                .where(LearningRun.started_at >= start)
                .order_by(LearningRun.id.desc())
            ).all()
            written = session.scalars(
                select(LearnedMemory).where(LearnedMemory.created_at >= start)
            ).all()
            titles_by_run: dict[int, list[str]] = {}
            for row in written:
                if row.run_id is not None:
                    titles_by_run.setdefault(row.run_id, []).append(row.title)
            days_out: dict[str, dict[str, Any]] = {}
            for run in runs:
                at = run.started_at.astimezone(zone)
                day = days_out.setdefault(
                    at.date().isoformat(),
                    {"day": at.date().isoformat(), "runs": 0, "written": [], "proposed": 0,
                     "tried": [], "blocked": {}, "errors": 0, "tokens": 0},
                )  # fmt: skip
                day["runs"] += 1
                day["tokens"] += int(run.tokens or 0)
                if run.conversation_id == CURATOR_ID:
                    # the curator's suggestions go to "Hoạt động" (H13), nothing was written
                    info = run.details or {}
                    day.setdefault("curator", []).append(
                        {
                            "at": at.isoformat(timespec="minutes"),
                            "memory": info.get("memory", ""),
                            "wiki": info.get("wiki_reason", ""),
                            "issues": list(info.get("issues") or []),
                            "error": run.error,
                        }
                    )
                    continue
                if run.status in ("error", UNSAVED):
                    day["errors"] += 1
                details = run.details or {}
                day["written"].extend(titles_by_run.get(run.id, []))
                day["proposed"] += len(details.get("proposed") or [])
                day["tried"].extend(str(t) for t in (details.get("tried") or [])[:20])
                # what the gates refused, by name (5G, "Bị chặn")
                day.setdefault("blocked_items", []).extend(
                    str(b) for b in (details.get("blocked") or [])[:20]
                )
                day["tasks"] = day.get("tasks", 0) + len(details.get("tasks") or [])
                for reason, count in (details.get("rejected") or {}).items():
                    if isinstance(count, int):
                        day["blocked"][reason] = day["blocked"].get(reason, 0) + count
        return list(days_out.values())

    # ------------------------------------------------------ owner review (LRN-02)
    def _view(self, row: LearnedMemory, conversation_title: str | None = None) -> MemoryView:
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
            conversation_title=conversation_title,
            superseded_by=(
                str(note.frontmatter.get("superseded_by") or "") or None
                if note is not None and status == "superseded"
                else None
            ),
            origin=str(note.frontmatter.get("origin") or "") or None if note else None,
        )

    @staticmethod
    def _titles(session: Session, ids: set[str]) -> dict[str, str]:
        if not ids:
            return {}
        rows = session.execute(
            select(Conversation.id, Conversation.title).where(Conversation.id.in_(ids))
        ).all()
        # An untitled chat gives "" (the page says "chưa đặt tên"); a deleted one is absent.
        return {str(cid): str(title or "") for cid, title in rows}

    def memories(
        self, *, include_removed: bool = False, conversation_id: str | None = None
    ) -> list[MemoryView]:
        """Learned memories, newest first; ``conversation_id`` keeps those learned from one
        chat (the chat's side panel, H7)."""
        with self._db.session() as session:
            query = select(LearnedMemory).order_by(LearnedMemory.id.desc())
            if not include_removed:
                # H4: a replaced memory stays listed (marked) next to the one that replaced it
                query = query.where(LearnedMemory.status.in_(("active", "edited", "superseded")))
            if conversation_id is not None:
                query = query.where(LearnedMemory.conversation_id == conversation_id)
            rows = session.scalars(query).all()
            titles = self._titles(session, {r.conversation_id for r in rows if r.conversation_id})
        return [self._view(r, titles.get(r.conversation_id or "")) for r in rows]

    def _row(self, session: Session, memory_id: int) -> LearnedMemory:
        row = session.get(LearnedMemory, memory_id)
        if row is None:
            raise NotFoundError("learned memory not found")
        return row

    def memory(self, memory_id: int) -> MemoryView:
        """One learned memory."""
        with self._db.session() as session:
            row = self._row(session, memory_id)
            titles = self._titles(session, {row.conversation_id} if row.conversation_id else set())
        return self._view(row, titles.get(row.conversation_id or ""))

    def edit(self, memory_id: int, body: str, base_hash: str, *, actor: str) -> MemoryView:
        """Owner correction; keeps frontmatter, records positive evidence.

        The text passes the same secret check as everything else learning writes to the
        notes (QA4-009, v0.1.28): a memory is a note in git, it may travel with a sync, so
        a password or a token is refused here too. Only the pattern names go back, never the
        text."""
        found = secret_findings(body)
        if found:
            self._audit.record(
                "learning.memory.edit",
                "failure",
                actor=actor,
                target=str(memory_id),
                details={"reason": "secret", "found": found},
            )
            raise SecretInMemoryError(
                "the text looks like it holds a secret; never store one in a memory", found=found
            )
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
                self.remove_files([row.path], actor=actor)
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
            sha = self.undo_commit(row.commit, actor=actor)
            row.status = "reverted"
            row.updated_at = utcnow()
            path = row.path
        self.evidence.record("memory.reverted", path, source=actor, data={"commit": sha})
        self._audit.record(
            "learning.memory.undo", "success", actor=actor, target=path, details={"commit": sha}
        )
        return sha
