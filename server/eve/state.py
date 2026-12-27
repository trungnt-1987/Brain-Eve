# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Service containers (ADR 0012).

* :class:`CoreState`: one per process, on ``app.state.eve``. Accounts, sessions, audit trail,
  server-wide secrets, Web Push devices and the Brain list.
* :class:`AppState`: one per open Brain. Everything that reads or writes a Brain's data. A
  route gets the one for the Brain in its URL from :func:`get_state`; ``state.db`` there is
  always that Brain's own database.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import Request
from sqlalchemy import select
from starlette.requests import HTTPConnection

from eve import __version__
from eve.agents.lessons import LessonStore
from eve.agents.persona import PersonaService
from eve.agents.reaction_lessons import ReactionLessons
from eve.agents.store import AgentStore
from eve.agents.tools import AgentTools
from eve.approvals.service import ApprovalService
from eve.audit.tools import DELEGATE_ROUNDS as AUDIT_DELEGATE_ROUNDS
from eve.audit.tools import AuditTools
from eve.audit.workspace import AuditWorkspaces
from eve.auth.models import User
from eve.auth.service import AuthService
from eve.backup.cloud import CloudBackup
from eve.backup.github_sync import GitHubSync
from eve.backup.screen import BackupScreen
from eve.backup.service import BackupService
from eve.brain.context import BrainContext
from eve.brain.notes import render_note
from eve.brain.store import BrainStore, InvalidPathError
from eve.brains.layout import BrainPaths
from eve.brains.manager import BrainManager
from eve.brains.registry import BrainNotFoundError, BrainRegistry
from eve.brains.transfer import TransferService
from eve.channels.service import ChannelService
from eve.channels.zalo_personal import ZaloPersonalAdapter
from eve.chat.attachments import AttachmentStore
from eve.chat.models import Conversation
from eve.chat.service import ChatService
from eve.chatbots.docs import BotDocs
from eve.chatbots.inbox import Inbox
from eve.chatbots.judge.mirror import JudgeMirror
from eve.chatbots.judge.store import JudgeStore
from eve.chatbots.judge.tools import JudgeTools
from eve.chatbots.look import MediaDesk
from eve.chatbots.media import MediaStore, SeenNotes
from eve.chatbots.messenger import MessengerChatbots
from eve.chatbots.runtime import ChatbotRuntime
from eve.chatbots.service import Chatbots
from eve.chatbots.store import ChatbotStore
from eve.chatbots.telegram import TelegramChatbots, token_secret
from eve.chatbots.zalo import ZaloChatbots
from eve.core import load
from eve.core import notify as notify_mod
from eve.core.config import Settings
from eve.core.db import Database
from eve.core.errors import EveError, NotFoundError
from eve.core.log import redact_text
from eve.core.notify_policy import NotifyPolicy, describe, digest_text
from eve.desktop.helpers import Helpers
from eve.desktop.host import Desktop
from eve.documents.tool import DocumentTools
from eve.files.area import FileArea
from eve.github.oauth import DeviceFlow
from eve.github.service import GitHubService
from eve.github.tool import tool as repo_tool
from eve.gworkspace.service import GoogleWorkspace
from eve.help.docs import HelpDocs
from eve.help.tool import before_turn as help_before_turn
from eve.help.tool import tool as help_tool
from eve.improvement.blobs import Blobs
from eve.improvement.service import Improvement
from eve.jobs.inbox import InboxKind, Level
from eve.jobs.module import JobsModule
from eve.jobs.presence import Presence
from eve.jobs.push import PushMessage, PushService
from eve.jobs.service import JobView
from eve.learning import conversation_log
from eve.learning.auto_learning import AutoLearner
from eve.learning.capability_writer import APPROVAL_SOURCE, CapabilityWriter
from eve.learning.chat_memory import MEMORY_OFF_NOTE, ChatMemory, memory_tool
from eve.learning.chat_memory import Wiring as MemoryWiring
from eve.learning.eveone import EveOneSync
from eve.learning.evidence import EvidenceStore
from eve.learning.improve import Improvements, ImproveTool, improve_tool
from eve.learning.improve import Wiring as ImproveWiring
from eve.learning.runtime import ContextRuntime
from eve.learning.sandbox import ImprovementService, ProposalView
from eve.learning.service import LearningService
from eve.learning.skill_runs import SkillRuns
from eve.learning.wiki_direct import DirectWiki
from eve.loops.incidents import IncidentService
from eve.loops.service import LoopService, RunView
from eve.loops.store import Loop, LoopStore
from eve.loops.tools import LoopTools
from eve.mcp.background import BackgroundTools
from eve.mcp.setup import Tooling, build_tooling
from eve.media.eyes import BorrowedEyes
from eve.media.gc import PictureSweeper
from eve.media.image_gen import ImageSettingsStore, Painter
from eve.media.tool import image_tool
from eve.meetings.carriers import GmailCarrier, ZaloCarrier
from eve.meetings.listen import CARD as LISTEN_CARD
from eve.meetings.listen import Listener
from eve.meetings.mind import ModelMind
from eve.meetings.service import Limits, MeetingService
from eve.meetings.store import SoundStore
from eve.meetings.worker import MeetingWorker
from eve.meta.graph import Graph
from eve.meta.hub import MetaHub
from eve.meta.pages import MetaPages
from eve.meta.threads import ThreadsAccounts
from eve.meta.tools import PageTools
from eve.projects.scope import ProjectScope
from eve.projects.service import ProjectService
from eve.providers import catalog
from eve.providers.registry import ProviderRegistry
from eve.providers.service import ModelsService
from eve.remote.tunnel import RemoteAccess
from eve.resonance.auto import AutoService
from eve.resonance.goals import GoalService
from eve.resonance.tools import ResonanceTools
from eve.sandbox.client import SandboxClient
from eve.sandbox.tools import SandboxTools
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.vault import Vault
from eve.security.web import RateLimiter
from eve.skills.finder import SkillFinder
from eve.skills.store import SkillStore
from eve.skills.tools import SkillTools
from eve.store.catalog import StoreCatalog
from eve.store.service import StoreService
from eve.system import updates as updates_mod
from eve.system.updates import UpdateService
from eve.teams.docs import TeamDocs
from eve.teams.mandate import MandateService as TeamMandates
from eve.teams.runner import TeamRunner
from eve.teams.service import TeamService
from eve.teams.tools import TeamTools, chat_reporter
from eve.tools.brain import BrainTools
from eve.tools.notify import NotifyTools
from eve.tools.plan import tool as plan_tool
from eve.tools.zalo import ZaloTools
from eve.usage.ledger import UsageLedger
from eve.voice.service import VoiceService
from eve.wiki.recall import WikiRecall
from eve.work.service import WorkService
from eve.workflows.runner import WorkflowRunner
from eve.workflows.store import WorkflowStore

logger = logging.getLogger("eve.brains")

#: Learning from the pushes nobody opened runs once an hour (digest loop ticks every minute).
LEARN_EVERY_TICKS = 60
#: Eve for Windows: how long to wait for the Zalo program, and how long it stays after its last use.
ZALO_START_S, ZALO_LINGER_S = 20.0, 60.0


@dataclass
class CoreState:
    """Shared by every Brain. Built once in ``build_app``."""

    settings: Settings
    db: Database
    vault: Vault
    audit: AuditLog
    secrets: SecretStore
    auth: AuthService
    api_limiter: RateLimiter
    login_limiter: RateLimiter
    chat_limiter: RateLimiter
    push: PushService
    registry: BrainRegistry
    #: The Models page (EVE-100): cards, accounts, order of use. Shared by every Brain.
    models: ModelsService
    brains: BrainManager = field(init=False)
    transfers: TransferService = field(init=False)
    #: Backup screen (EVE-106): one archive holds every Brain, so it is server-wide.
    backup: BackupScreen = field(init=False)
    updates: UpdateService = field(init=False)
    #: The notification filter of the account (2E): every Brain's inbox asks it.
    notify_policy: NotifyPolicy = field(init=False)
    #: Two-way sync of every Brain with a private GitHub repository (2E).
    github_sync: GitHubSync = field(init=False)
    #: One-click cloud backup to Google Drive and OneDrive (v0.0.3 A5).
    cloud: CloudBackup = field(init=False)
    #: Which chat the owner reads right now, on any device (2E table N4).
    presence: Presence = field(init=False)
    #: The shared eve-sandbox container (2F, V5): skill scripts, audit checks, Team commands.
    sandbox: SandboxClient = field(init=False)
    #: Voice (v0.0.3 Đợt 5, 5E): speech to text and reading aloud, shared by every Brain.
    voice: VoiceService = field(init=False)
    #: Cài đặt > Tạo ảnh (5D, K2): shared by every Brain; each Brain counts its own pictures.
    image_settings: ImageSettingsStore = field(init=False)
    #: Cài đặt > Truy cập từ xa (v0.1.0): the Cloudflare Tunnel run by the tunnel container.
    remote: RemoteAccess = field(init=False)
    #: Eve Store (v0.1.24): the catalog of packs, fetched once for every Brain.
    store_catalog: StoreCatalog = field(init=False)
    #: The window that started this server: only in Eve for Windows (ADR 0029).
    desktop: Desktop | None = None
    #: Zalo cá nhân and the tunnel as programs of this computer: only in Eve for Windows.
    helpers: Helpers | None = None
    #: When somebody last wanted something of the Zalo program (monotonic).
    zalo_asked: float = 0.0
    #: Meetings (v0.1.30): one worker converts and hears the sound of every Brain, one at a time.
    meetings: MeetingWorker = field(init=False)

    def __post_init__(self) -> None:
        self.store_catalog = StoreCatalog(
            self.settings.store_index_url, cache_hours=self.settings.store_cache_hours
        )
        self.notify_policy = NotifyPolicy(
            self.auth.owner_notify_state,
            self.auth.save_owner_notify_state,
            timezone=lambda: self.auth.owner_timezone() or self.settings.timezone,
        )
        self.notify_policy.on_change = self._policy_changed
        self.presence = Presence()
        self.sandbox = SandboxClient(
            self.settings.sandbox_socket, max_timeout=self.settings.sandbox_timeout_s
        )
        self.voice = VoiceService(self.settings, self.db, self.secrets, self.models, self.audit)
        self.image_settings = ImageSettingsStore(self.db)
        self.remote = RemoteAccess(self.settings, self.secrets, self.audit)
        self.meetings = MeetingWorker(
            lambda: [state.meetings for state in self.brains.all()],
            self.settings.ffmpeg_bin,
            Listener(self.models, self.settings.meeting_listen_model),
        )
        self.brains = BrainManager(self, AppState.build)
        self.transfers = TransferService(self)
        # A local card (Ollama) answers again: each Brain tells the chats that left it (B2).
        self.models.on_local_back = self._local_back
        # A Claude plan token runs out within a week: the default Brain's bell says so (part (c)).
        self.models.on_token_soon = self._token_soon
        self.backup = BackupScreen(
            self.settings,
            self.audit,
            BackupService(self.settings, self.audit, core_db=self.db),
        )
        self.updates = UpdateService(
            self.settings.updater_state_dir, self.settings.updater_requests_dir
        )
        self.github_sync = GitHubSync(self)
        self.cloud = CloudBackup(self.settings, self.secrets, self.audit)
        self.backup.cloud = self.cloud
        # Two-factor on/off, recovery codes used or renewed: the default Brain's bell (5B).
        self.auth.alert = self._security_alert

    def _security_alert(self, title: str, body: str, warn: bool) -> None:
        self.brains.default().jobs.inbox.add(
            InboxKind.SYSTEM,
            title,
            body,
            level=Level.WARNING if warn else Level.INFO,
            source_ref="settings:account",
            priority="urgent" if warn else None,
        )

    def _token_soon(self, provider: str, account: str, ends: date) -> None:
        spec = catalog.card(provider)
        label = spec.label if spec else provider
        day = ends.strftime("%d/%m/%Y")
        self.brains.default().jobs.inbox.add(
            InboxKind.SYSTEM,
            f"Token {label} sắp hết hạn",
            f"Token của {account} trên thẻ {label} hết hạn ngày {day}. Vào trang Models, thẻ "
            f'{label}, bấm "Lấy token mới" ở {account} (đăng nhập claude.ai một lần) để '
            f"{label} không bị dừng.",
            level=Level.WARNING,
            source_ref=f"models:{provider}",
        )

    def _local_back(self, provider: str) -> None:
        for state in self.brains.all():
            try:
                state.local_back(provider)
            except EveError:
                logger.warning("local model back: a Brain could not be told", exc_info=True)

    def announce_update(self) -> bool:
        """Tell the owner once about each new release: a notice on the bell of the default
        Brain (round 13 U3, U8; the red dot in the menu shows on every Brain). The audit trail
        records that it was sent, so a restart does not ring again. Every newer release not
        told yet counts, not only the newest: one that was told already never hides a later
        one (security review PR11a, M1). The record is written once the notice is stored, so
        a notice that could not be stored is tried again next round (N7)."""
        view = self.updates.view()
        fresh = [r for r in view.newer if not updates_mod.announced(self.db, r.tag)]
        if not fresh:
            return False
        newest = fresh[0]
        title, body = updates_mod.notice_text(
            newest, len(view.newer), on_windows=self.desktop is not None
        )
        try:
            self.brains.default().jobs.inbox.add(
                InboxKind.SYSTEM, title, body, source_ref=f"update:{newest.tag}"
            )
        except EveError:
            logger.warning("update notice could not be stored")
            return False
        for release in fresh:
            self.audit.record(
                "system.update_available",
                "success",
                actor="updater",
                target=release.tag,
                details={"running": view.running.version, "newer": len(view.newer)},
            )
        return True

    def announce_apply(self) -> bool:
        """Tell the owner once how the last "Cập nhật ngay" or "Quay lại bản trước" ended: an
        audit record ``system.update_result`` and a bell notice with Eve's own fixed words
        (M9 PR11b). Only the newest entry, and only within a day: after a rollback brought
        back older data, an earlier run is not told again."""
        history = self.updates.view().apply.history
        if not history:
            return False
        entry = history[0]
        if entry.finished_at is None or datetime.now(UTC) - entry.finished_at > timedelta(days=1):
            return False
        if updates_mod.result_announced(self.db, entry.id):
            return False
        title, body = updates_mod.result_text(entry)
        try:
            self.brains.default().jobs.inbox.add(
                InboxKind.SYSTEM, title, body, source_ref=f"update-run:{entry.id}"
            )
        except EveError:
            logger.warning("update result notice could not be stored")
            return False
        self.audit.record(
            "system.update_result",
            "success" if entry.result == "success" else "failure",
            actor="updater",
            target=entry.id,
            details={
                "action": entry.action,
                "result": entry.result,
                "error": entry.error,
                "to": entry.target.version,
            },
        )
        return True

    def _policy_changed(self, change: dict[str, Any]) -> None:
        """Eve moved a group or muted a kind by itself (N11): the audit trail keeps it."""
        self.audit.record(
            "notify.policy",
            "success",
            actor="eve",
            target=str(change.get("target") or "")[:100],
            details={
                "kind": change.get("kind"),
                "from": change.get("from"),
                "to": change.get("to"),
            },
        )

    def migrate_notify(self) -> None:
        """Once: a category whose bell the owner turned off before 2E becomes "Chỉ tin khẩn"
        for its group."""
        try:
            if self.notify_policy.migrate(notify_mod.bell_off(self.auth.owner_notify())):
                logger.info("notification choices carried over to the filter")
        except Exception:
            logger.warning("notification choices not carried over", exc_info=True)

    def take_digest(self) -> PushMessage | None:
        """At 11:30 and 17:30 (owner's zone) one push counts the notices that did not buzz
        (N12). Only group names and counts: no notice text reaches the lock screen. None when
        no slot is due, nothing waited or the owner turned digests off."""
        slot = self.notify_policy.digest_due()
        if not slot:
            return None
        items = self.notify_policy.take_digest(slot)
        if not items or not self.auth.owner_notify().digest:
            return None
        title, body = digest_text(items)
        brains = {str(i.get("b") or "") for i in items}
        prefix = brains.pop() if len(brains) == 1 else ""
        nid = self.notify_policy.record_push("digest", title, kind="digest")
        return PushMessage(
            title, body, url=f"{prefix}/notifications?view=filtered", tag="digest", nid=nid
        )

    def _seen_elsewhere(self, row: dict[str, Any]) -> bool:
        """A chat-answer push whose chat the owner read on some device afterwards: not
        ignored, read another way (N2)."""
        conv = str(row.get("conv") or "")
        return bool(
            row.get("kind") == "answer"
            and conv
            and self.presence.seen_after(conv, float(row.get("ts") or 0))
        )

    def learn_from_pushes(self) -> list[dict[str, Any]]:
        """Mute the kinds the owner keeps ignoring on the phone (2E table N2, as ma_nguon-mau
        push_policy): rules set by Eve, undoable in "Thay đổi gần đây"; the default Brain's
        bell says what changed."""
        changes = self.notify_policy.apply_learning(self._seen_elsewhere)
        if changes:
            text = "\n".join(describe(c) for c in changes)
            try:
                self.brains.default().jobs.inbox.add(
                    InboxKind.SYSTEM,
                    "Eve đã tắt báo loại tin bạn hay bỏ qua",
                    f"{text}\nHoàn tác ở Cài đặt > Thông báo > Thay đổi gần đây.",
                    source_ref="settings:notify",
                )
            except EveError:
                logger.warning("learned mute not shown on the bell", exc_info=True)
        return changes

    async def digest_loop(self, every: float = 60.0) -> None:
        """Background task of the server: the phone's digest (N12), and once an hour learning
        from the pushes nobody opened (N2)."""
        await asyncio.to_thread(self.migrate_notify)
        ticks = 0
        while True:
            try:
                message = await asyncio.to_thread(self.take_digest)
                if message is not None:
                    await self.push.send_all(message)
                if ticks % LEARN_EVERY_TICKS == 0:
                    await asyncio.to_thread(self.learn_from_pushes)
            except Exception:  # pragma: no cover - logged, tried next minute
                logger.exception("notification digest failed")
            ticks += 1
            await asyncio.sleep(every)

    async def zalo_address(self) -> str | None:
        """Where the Zalo program answers. On Windows it starts when it is asked for, so this
        waits for it: accounts can be added and looked at while the channel is off."""
        if self.helpers is None:
            return self.settings.zalo_personal_url
        self.zalo_asked = began = time.monotonic()
        while True:
            found = self.helpers.address("zalo-personal")
            waited = time.monotonic() - began
            if found or waited > ZALO_START_S or self.helpers.failing("zalo-personal"):
                return found
            await asyncio.sleep(0.25)

    def zalo_on(self) -> bool:
        """Whether Zalo cá nhân is in use: as the owner's channel, for a chatbot, or looked at
        a moment ago."""
        if self.zalo_asked and time.monotonic() - self.zalo_asked < ZALO_LINGER_S:
            return True
        for info in self.brains.infos():
            try:
                brain = self.brains.get(info.id)
            except BrainNotFoundError:  # closed or deleted while we looked
                continue
            if brain.channels.get("zalo_personal").enabled or any(
                account.channel == "zalo_personal" for account in brain.chatbots.store.accounts()
            ):
                return True
        return False

    def _backup_due(self, now: datetime) -> str | None:
        """The slot of the daily backup to run now, or None (reads files and the log)."""
        if self.cloud.due(now, None) is None:  # off, or done for today: no look at the log
            return None
        good = [
            e
            for e in self.audit.latest(("backup.create",))
            if e.action == "backup.create" and e.outcome == "success"
        ]
        last = None
        if good:
            ts = good[0].ts
            last = ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts
        return self.cloud.due(now, last)

    async def scheduled_backup(self, now: datetime | None = None) -> bool:
        """Start the daily backup chosen on the Backup screen when its time came (A5, D1). A
        machine that was off at that time runs it once when it is back."""
        slot = await asyncio.to_thread(self._backup_due, now or datetime.now(UTC))
        if slot is None:
            return False
        self.cloud.mark_slot(slot)
        try:
            self.backup.start("backup", actor="lich-sao-luu")
        except EveError:
            logger.warning("scheduled backup could not start", exc_info=True)
            return False
        return True

    async def backup_loop(self, every: float = 60.0) -> None:
        """Background task of the server: the in-server backup schedule (A5, D1)."""
        while True:
            try:
                await self.scheduled_backup()
            except Exception:  # pragma: no cover - logged, tried next minute
                logger.exception("backup schedule failed")
            await asyncio.sleep(every)

    async def remote_loop(self, every: float = 5.0, without: float = 60.0) -> None:
        """Background task of the server: when the public address changes (Remote access turned
        on, off, or a quick tunnel restarted with a new address), Telegram and Zalo Bot register
        their webhook at the new one; without an address they go back to polling by themselves.
        ``without``: the pause of an install that has no tunnel, whose address never changes."""
        last: str | None = None
        while True:
            try:
                current = await asyncio.to_thread(self.remote.public_url)
                if current != last:
                    if current is not None:
                        logger.info("public address changed: registering webhooks again")
                        for brain in self.brains.all():
                            await brain.channels.address_changed()
                    last = current
            except Exception:  # pragma: no cover - logged, tried again next round
                logger.exception("remote access check failed")
            pause = every if self.remote.available else without
            await asyncio.sleep(load.look_again(pause))

    def update_busy(self) -> bool:
        """A run is in progress or a request waits: the page and the bell follow it closely."""
        apply = self.updates.view().apply
        return apply.pending or (apply.run is not None and apply.run.state == "running")

    async def update_loop(self, every: float = 300.0, busy_every: float = 15.0) -> None:
        """Background task of the server: look at the updater's state files now and then, every
        15 s while an update runs."""
        while True:
            busy = False
            try:
                await asyncio.to_thread(self.announce_update)
                await asyncio.to_thread(self.announce_apply)
                busy = await asyncio.to_thread(self.update_busy)
            except Exception:  # pragma: no cover - logged, retried next round
                logger.exception("update announcement failed")
            await asyncio.sleep(busy_every if busy else every)

    @classmethod
    def build(cls, settings: Settings, db: Database, vault: Vault) -> CoreState:
        """Wire the shared services. Brains are opened afterwards by ``brains.open_all()``."""
        audit = AuditLog(db)
        secrets = SecretStore(db, vault, audit)
        return cls(
            settings=settings,
            db=db,
            vault=vault,
            audit=audit,
            secrets=secrets,
            auth=AuthService(db, vault, audit, settings),
            api_limiter=RateLimiter(settings.rate_limit_per_minute),
            login_limiter=RateLimiter(settings.login_rate_limit_per_minute),
            chat_limiter=RateLimiter(settings.chat_sends_per_minute),
            push=PushService(
                db,
                secrets,
                subject=settings.resolved_push_subject,
                allowed_hosts=settings.push_allowed_hosts,
            ),
            registry=BrainRegistry(db, audit, max_brains=settings.max_brains),
            models=ModelsService(settings, secrets, db=db, audit=audit),
        )


def _log_turn(brain: BrainStore, learning: LearningService, request: str, answer: str) -> None:
    """The daily conversation log the Wiki cites (5G, table 5G G1, like ma_nguon-mau)."""
    try:
        when = datetime.now(learning.zone())
    except Exception:  # no time zone yet: UTC
        when = datetime.now(UTC)
    conversation_log.append(brain.root, when, request, answer)


def _answered(auto: AutoLearner, log: Callable[[str, str], None], **turn: Any) -> None:
    """A finished owner turn: the daily conversation log, and learning from mistakes (5G)."""
    log(str(turn.get("request") or ""), str(turn.get("answer") or ""))
    workflow = turn.get("workflow")
    if workflow and workflow[0] and workflow[1]:
        auto.observe_workflow(
            conversation_id=turn["conversation_id"],
            slug=str(workflow[0]),
            run_id=str(workflow[1]),
            request=turn["request"],
            output=turn["answer"],
        )
        return
    auto.observe_turn(
        conversation_id=turn["conversation_id"],
        persona=turn.get("persona"),
        request=turn["request"],
        answer=turn["answer"],
        message_id=int(turn.get("message_id") or 0),
    )


@dataclass
class AppState:
    """Everything a request handler may need inside one Brain."""

    core: CoreState
    brain_id: str
    paths: BrainPaths
    db: Database
    vault: Vault
    audit: AuditLog
    secrets: SecretStore
    brain: BrainStore
    skills: SkillStore
    brain_context: BrainContext
    chat: ChatService
    tooling: Tooling
    context_runtime: ContextRuntime
    learning: LearningService
    improvements: ImprovementService
    #: Changes eve_improve made on the owner's word, numbered #N (v0.0.3 Đợt 5, H18).
    improve: Improvements
    #: "Cải tiến" a skill with examples and a sealed verdict (5G, H7).
    skill_runs: SkillRuns
    jobs: JobsModule
    channels: ChannelService
    projects: ProjectService
    agents: AgentStore
    lessons: LessonStore
    workflows: WorkflowStore
    persona: PersonaService
    workflow_runner: WorkflowRunner
    loops: LoopService
    incidents: IncidentService
    auto: AutoService
    goals: GoalService
    #: Code uploaded for the security-audit skill (2F, V4), outside the vault.
    audit_workspaces: AuditWorkspaces
    #: The "Phê duyệt" queue next to the bell (v0.0.3 Đợt 3, 3A): chatbots and Team steps.
    approvals: ApprovalService
    #: The Chatbot page (v0.0.3 Đợt 3, 3A): customer bots on Telegram and Zalo cá nhân.
    chatbots: Chatbots
    #: Google accounts connected through Google's MCP servers (v0.1.3).
    google: GoogleWorkspace
    #: Facebook Pages connected once for the Chatbots, the owner's channel and the chat (v0.1.3).
    meta: MetaHub
    threads: ThreadsAccounts
    #: Team (v0.0.3 A4): group chats of assistants and the jobs they work on.
    teams: TeamService
    team_runner: TeamRunner
    team_docs: TeamDocs
    #: Department goals of the teams (4D, M2): watched sources and the jobs they open.
    team_mandates: TeamMandates
    _tasks: list[asyncio.Task[None]] = field(default_factory=list, repr=False)
    #: Pictures Eve draws with the ChatGPT plan (5D, G5).
    painter: Painter = field(init=False)
    #: The eve_use_skill tool, served an applied skill version per assistant (5H).
    skill_tools: SkillTools | None = None
    #: "Cải tiến có kiểm chứng" (v0.0.3 Đợt 5, 5H, M0-M8): versions, cases, comparisons.
    improvement: Improvement = field(init=False)
    #: "Cập nhật dự án EveOne" (v0.1.2): copies eveone.vn into the wiki when switched on.
    eveone: EveOneSync = field(init=False)
    #: Eve Store (v0.1.24): what this Brain installed from the catalog.
    store: StoreService = field(init=False)
    #: Meetings (v0.1.30): recordings, their sound outside the vault, the member directory.
    meetings: MeetingService = field(init=False)

    def __post_init__(self) -> None:
        self.jobs.bind_providers(self.chat.registry.metered("background"))
        self.painter = Painter(
            self.chat.registry,
            self.brain.root,
            self.paths.root / "image-usage.json",
            self.core.image_settings,
            self.audit,
        )
        self.painter.ledger = self.chat.registry.ledger
        self.painter.zone = lambda: self.jobs.tasks.tz
        self.tooling.hub.register(image_tool(self.painter, self.chat.image_file))
        self.learning.proposer = self.improvements.propose_learned
        self._wire_improvement()
        # Projects (EVE-095): chats load project context; facts about the owner become
        # proposals (round 5 W2); purged projects drop their scheduler triggers.
        self.chat.projects = self.projects
        # "Hỏi Eve về ghi chú này" (M9 PR5, N7): a question can carry one note of this Brain.
        self.chat.notes = self.brain.read
        # Files attached to a message, staged outside the vault for 3 days (v0.0.3 Wiki).
        self.chat.attachments = AttachmentStore(
            self.paths.root / "staging",
            max_bytes=self.settings.project_max_file_mb * 1024 * 1024,
        )
        self.chat.brain = self.brain
        # Old chat pictures are cleaned like a cache (5D, D1), except while GitHub sync keeps
        # pictures.
        self.chat.pictures = PictureSweeper(
            self.brain.root,
            max_age_days=self.settings.media_max_age_days,
            max_mb=self.settings.media_max_mb,
            keep_all=lambda: bool(self.core.github_sync.config().get("sync_images")),
        )
        self.painter.sweeper = self.chat.pictures
        self.chat.eyes = BorrowedEyes(self.chat.registry)
        # Trợ lý, Eve Core and Quy trình (v0.0.3 A1, A8).
        self.chat.persona = self.persona
        self.chat.workflows = self.workflow_runner
        self.workflow_runner.registry = self.chat.registry.metered("workflow")
        self.chat.skill_command = self._skill_command
        self.persona.learning_on = lambda: not self.learning.prefs().paused
        # Task cards link notes and chats of this Brain (M9 PR6, C4).
        self.jobs.tasks.note_title = self._note_title
        self.eveone = EveOneSync(
            self.brain,
            self.learning.write_lock,
            lambda: self.jobs.tasks.tz,
            audit=lambda path: self.learning.audit_wiki(path, actor="eve"),
        )
        self.jobs.jobs.site_sync = self.eveone.run
        self.store = StoreService(
            self.core.store_catalog,
            self.brain,
            self.skills,
            self.agents,
            on_skill_removed=lambda slug: self.improvement.skills.suspend_source(slug),
        )
        if self.settings.chat_tools_enabled:
            # Scheduled prompts may look things up, never change them (v0.0.3 B4).
            self.jobs.jobs.background_tools = BackgroundTools(self.tooling.hub)
        # Việc định kỳ (v0.0.3 C8): loops run with Eve's tools at their own mode; failed
        # background work goes to Eve Core, which retries once, tells the owner or stays quiet.
        self.loops.providers = self.chat.registry.metered("background")
        self.loops.tools = (
            BackgroundTools(self.tooling.hub) if self.settings.chat_tools_enabled else None
        )
        self.loops.zone = lambda: self.jobs.tasks.tz
        self.loops.paused = lambda: self.paused
        self.loops.max_tokens = lambda: self.settings.chat_max_output_tokens
        self.loops.on_paused = self._loop_paused
        self.incidents.providers = self.chat.registry.metered("background")
        self.incidents.retry = self._retry_job
        self.jobs.jobs.on_error = self._job_failed
        # Auto and Cộng hưởng (v0.0.3 Q4): assistants that look around by themselves and goals
        # worked on in the background, in each assistant's own chat.
        resonance_tools = (
            BackgroundTools(self.tooling.hub) if self.settings.chat_tools_enabled else None
        )
        for service in (self.auto, self.goals):
            service.providers = self.chat.registry.metered("background")
            service.tools = resonance_tools
            service.persona = self.persona
            service.zone = lambda: self.jobs.tasks.tz
            service.paused = lambda: self.paused
            service.max_tokens = lambda: self.settings.chat_max_output_tokens
        self.auto.owner_id = self._owner_user_id
        # The owner's emoji teaches the assistant a short lesson (v0.1.0, B6).
        taught = ReactionLessons(self.lessons)
        self.auto.on_owner_emoji = taught.apply
        self.teams.judge.on_owner_emoji = taught.apply
        self.team_runner.providers = self.chat.registry
        self.team_runner.hub = self.tooling.hub
        self.team_runner.persona = self.persona
        self.team_runner.paused = lambda: self.paused
        self.team_runner.tools_enabled = lambda: self.settings.chat_tools_enabled
        self.team_runner.max_tokens = lambda: self.settings.chat_max_output_tokens
        # Team cards go to the shared "Phê duyệt" queue; the owner decides there (4B).
        self.teams.queue = self.approvals
        self.approvals.register("team", on_decided=self.teams.on_queue_decided, label="Team")
        # Tasks Eve learned wait in the same queue; approving one hands its card to Eve (5G, G2).
        writer = self.learning.capability_writer
        if writer is not None:
            writer.approvals = self.approvals
            writer.delegate = lambda card_id, actor: self.jobs.tasks.delegate(
                card_id, at_due=False, actor=actor
            )
            self.approvals.register(
                APPROVAL_SOURCE, on_decided=writer.on_task_decided, label="Tự học"
            )
        self.team_runner.skill_text = self._skill_command
        self.team_runner.docs = self.team_docs
        # 4D: the judge's labels move thresholds only while the assistant's Auto is on (like
        # ma_nguon-mau's Cộng hưởng); department goals are watched by the team runner.
        self.teams.judge.resonance_on = lambda slug: self.auto.view(slug).auto
        self.team_mandates.root = lambda: self.brain.root
        self.team_mandates.mcp_status = self._mcp_status
        self.team_mandates.run_test = self._team_test
        self.team_runner.mandates = self.team_mandates
        self.teams.acceptance.root = lambda: self.brain.root
        self.teams.acceptance.run_command = self._team_check
        self.team_runner.report = chat_reporter(self.teams, self.db, self.channels.send_owner)
        self.jobs.tasks.chat_title = self.chat.title_of
        self.jobs.tasks.owner_zone = self.core.auth.owner_timezone
        # Each notice reaches the bell, the phone and this Brain's paired channels as the
        # owner chose in Settings > Thông báo (M9 PR8, round 11 T4).
        self.jobs.notify_owner = self.channels.notify_owner
        self.jobs.prefs = self.core.auth.owner_notify
        self.jobs.policy = self.core.notify_policy
        self.jobs.presence = self.core.presence
        self.jobs.url_prefix = f"/b/{self.brain_id}"
        # Self-learning tells the owner through the same inbox (M9 PR8b, round 11 H8): a
        # learned instruction waiting for approval, and once a day what Eve remembered.
        self.improvements.on_proposed = self._proposal_notice
        self.learning.notify_digest = self._learning_digest
        # v0.0.3 Đợt 5, H20 (d), (f): the threshold notice, and wait while the Model rests.
        self.learning.notify = self._learning_notice
        self.learning.side_work_paused = self._learning_hold
        self.learning.project_info = self.projects.learning_info
        self.learning.project_remember = lambda pid, text, conv: (
            self.projects.remember(pid, text, conversation_id=conv, about_owner=False).status
        )
        self.learning.project_propose = self._project_propose
        self.learning.zone = lambda: self.jobs.tasks.tz
        self.projects.proposer = self.improvements.propose_learned
        self.projects.provider_check = self.chat.check_provider
        self.projects.on_jobs_removed = self.jobs.jobs.forget
        self._wire_meetings()
        self.channels.peers = self._channel_peers
        self.channels.bot_in_use = self._chatbot_on_bot
        self.channels.wake_ups_wanted = self._chatbot_on_zalo
        # Chatbots answer with the Models of this Brain and, at "Được ghi"/"Toàn quyền", its
        # tools (within the bot's own limits, runtime.policy).
        bots = self.chatbots.runtime
        bots.providers = self.chat.registry.metered("chatbot")
        bots.hub = self.tooling.hub if self.settings.chat_tools_enabled else None
        if bots.desk is not None:
            bots.desk.hear = self.core.voice.hear_customer
        bots.zone = lambda: self.jobs.tasks.tz
        bots.paused = lambda: self.paused
        bots.max_tokens = lambda: self.settings.chat_max_output_tokens
        self.chatbots.telegram.paused = lambda: self.paused
        self.chatbots.messenger.paused = lambda: self.paused
        self.chatbots.inbox.paused = lambda: self.paused
        if self.chatbots.zalo is not None:
            self.chatbots.zalo.paused = lambda: self.paused
            self.chatbots.zalo.owner_ref = lambda: self.channels.owner_ref("zalo_personal")
        # Webhook URLs are shown with the Brain id. A URL without it (made before the split)
        # still reaches the Brain marked ``legacy_webhooks`` (ADR 0012 section 4).
        self.channels.path_prefix = self.jobs.webhooks.path_prefix = f"/b/{self.brain_id}"
        self.meta.pages.path_prefix = self.channels.path_prefix
        self.meta.pages.taken = lambda page_id: any(
            other.meta.in_use(page_id) for other in self._other_brains()
        )
        self.threads.taken = lambda account_id: any(
            other.threads.find(account_id) is not None for other in self._other_brains()
        )

    def _owner_user_id(self) -> int | None:
        with self.core.db.session() as session:
            found = session.scalar(
                select(User.id)
                .where(User.role == "owner", User.is_active.is_(True))
                .order_by(User.id)
                .limit(1)
            )
            return int(found) if found is not None else None

    async def _loop_paused(self, loop: Loop, run: RunView) -> None:
        await self.incidents.report(
            "loop",
            loop.slug,
            loop.name,
            run.error or run.verify_reason or "kiểm chứng không đạt",
            tell=False,
        )

    async def _job_failed(self, job: JobView, error: str) -> None:
        source, ref = ("card", job.card_id) if job.card_id else ("job", job.id)
        await self.incidents.report(source, ref, job.name, error)

    async def _retry_job(self, source: str, ref: str) -> None:
        """Run a failed reminder or card job again, once (Eve Core's "retry")."""
        if source == "job":
            self.jobs.jobs.run_again(ref)
            return
        for job in await asyncio.to_thread(self.jobs.jobs.for_card, ref):
            self.jobs.jobs.run_again(job.id)
            return

    def _proposal_notice(self, proposal: ProposalView) -> None:
        """A learned instruction waits for the owner (H8). Its title, written from a chat,
        stays on the notification page: lock screens and channels get only the fixed title
        (``INBOX_ONLY_BODY``), so a web page read in a chat cannot speak there as Eve."""
        self.jobs.inbox.add(
            InboxKind.LEARNING,
            "Eve có đề xuất mới chờ duyệt",
            proposal.title,
            source_ref=f"proposal:{proposal.id}",
        )

    def local_back(self, provider: str) -> None:
        """A local card that failed answers again (Trung, table (a) B2): if chats of this
        Brain moved to the cloud when it failed, one notice leads to the newest of them, where
        a button takes it back."""
        count, newest = self.chat.left_local(provider)
        if not count or newest is None:
            return
        spec = catalog.card(provider)
        label = (spec.label if spec else provider).split(" (")[0]
        self.jobs.inbox.add(
            InboxKind.SYSTEM,
            f"{label} đã kết nối lại",
            f"{count} cuộc trò chuyện đã chuyển sang Model trên đám mây khi {label} lỗi. "
            f'Mở cuộc trò chuyện và bấm "Chuyển về {label}" để dùng lại {label}.',
            source_ref=f"chat:{newest}",
        )

    def _learning_notice(self, title: str, body: str) -> None:
        self.jobs.inbox.add(InboxKind.LEARNING, title, body, source_ref="learning:threshold")

    def _project_propose(self, project_id: str, candidate: Any, conversation_id: str) -> str | None:
        """A memory learned in a project chat in "Đề xuất" mode waits in "Chờ duyệt" as a
        memory of that project (v0.0.3 Đợt 5, 5F keep/remove table F8)."""
        target = self.projects.memory_target(project_id, candidate.content, conversation_id)
        if target is None:
            return None
        return self.improvements.propose_project_memory(conversation_id, target, candidate)

    def _learning_hold(self) -> str:
        """Why automatic learning waits: every account of the Model it runs on is resting
        after hitting its limit (H20 (f)). Eve has no meter of a plan's used share, so it
        waits for the limit itself rather than 80 % of it."""
        registry = self.chat.registry
        provider = self.settings.learning_provider or registry.main()
        if not provider or provider not in registry.connected():
            return ""
        accounts = registry.models.view().accounts(provider, None)
        now = time.time()
        if accounts and all(until > now for _, until in accounts):
            return f"{provider} đang nghỉ vì hết lượt"
        return ""

    def _learning_digest(self, title: str, body: str) -> None:
        self.jobs.inbox.add(InboxKind.LEARNING_DIGEST, title, body, source_ref="learning:memories")

    def _skill_command(self, slug: str) -> str | None:
        """The text of an enabled skill called with "/slug" (v0.0.3 S3)."""
        from eve.skills.tools import render_skill

        for skill in self.skills.enabled():
            if skill.slug == slug:
                self.skills.note_use(slug, suggested=False)
                return render_skill(skill, full=True)
        return None

    def _mcp_status(self, server_id: str) -> dict[str, Any]:
        """The state of one connection for a department goal: ``known``, ``ok``, ``error``."""
        try:
            view = self.tooling.servers.view(server_id)
        except (NotFoundError, EveError):
            return {"known": False}
        error = view.last_error or ("đã ngắt kết nối" if not view.enabled else "")
        # Connection errors can carry URLs or tokens: they go into chat and job briefs.
        return {"known": True, "ok": not error, "error": redact_text(error), "label": view.name}

    def _team_test(self, command: str, folder: Path | None) -> dict[str, Any]:
        """A department goal's check command (written by the owner, 4D S3): run in the shared
        eve-sandbox without network, on a copy of the team's working folder."""
        import shlex

        from eve.sandbox.client import SandboxError, SandboxJob

        try:
            argv = shlex.split(command)
        except ValueError:
            return {"ran": False, "error": "lệnh không đọc được"}
        inputs: dict[str, Path | bytes] = {"team": folder} if folder is not None else {}
        job = SandboxJob(
            argv=argv,
            inputs=inputs,
            cwd="src/team" if folder is not None else "work",
            timeout=max(1, min(120, self.settings.sandbox_timeout_s)),
            writable=True,
        )
        try:
            result = self.core.sandbox.run(job)
        except SandboxError as exc:
            return {"ran": False, "error": exc.message}
        code = result.exit_code if result.exit_code is not None else 1
        if result.timed_out:
            code = 124
        return {"ran": True, "exit": code, "output": redact_text(result.output or "")}

    def _team_check(self, command: str, inputs: dict[str, Path]) -> dict[str, Any]:
        """A job's acceptance check command (written by the owner, 4E S3): run in the shared
        eve-sandbox without network, on a temporary copy of what it needs under ``brain/``
        (S1, S2); the exit code and the last 4000 characters of output are kept."""
        import shlex

        from eve.sandbox.client import SandboxError, SandboxJob

        try:
            argv = shlex.split(command)
        except ValueError:
            return {"ran": False, "error": "lệnh không đọc được"}
        if not argv:
            return {"ran": False, "error": "lệnh trống"}
        job = SandboxJob(
            argv=argv,
            inputs=dict(inputs),
            cwd="src/brain" if inputs else "work",
            timeout=max(1, min(120, self.settings.sandbox_timeout_s)),
            tail=4000,
            writable=True,
        )
        try:
            result = self.core.sandbox.run(job)
        except SandboxError as exc:
            return {"ran": False, "error": exc.message}
        code = result.exit_code if result.exit_code is not None else 1
        if result.timed_out:
            code = 124
        from eve.mcp.guard import SecretGuard

        # Private-key blocks too; a credential cut at the start of the kept tail is dropped.
        output = SecretGuard.scrub(result.output or "")
        if result.truncated and "\n" in output[:200]:
            output = output.split("\n", 1)[1]
        return {"ran": True, "exit": code, "output": output}

    def _note_title(self, path: str) -> str | None:
        try:
            return self.brain.read(path).title
        except (NotFoundError, InvalidPathError):
            return None

    def _other_brains(self) -> list[AppState]:
        """Every other open Brain of this Eve."""
        found: list[AppState] = []
        for info in self.core.brains.infos():
            if info.id != self.brain_id:
                with contextlib.suppress(BrainNotFoundError):  # closed while we looked
                    found.append(self.core.brains.get(info.id))
        return found

    def _channel_peers(self) -> list[tuple[str, ChannelService]]:
        """Channels of every other open Brain: one bot serves one Brain (ADR 0012)."""
        peers: list[tuple[str, ChannelService]] = []
        for info in self.core.brains.infos():
            if info.id == self.brain_id:
                continue
            try:
                peers.append((info.label, self.core.brains.get(info.id).channels))
            except BrainNotFoundError:  # closed or deleted while we looked
                continue
        return peers

    def _chatbot_on_bot(self, channel_id: str, token: str) -> str | None:
        """The customer Chatbot account, in any Brain, that answers on this Telegram bot."""
        if channel_id != "telegram":
            return None
        uid = token.split(":", 1)[0]
        if not uid:
            return None
        for info in self.core.brains.infos():
            try:
                brain = self if info.id == self.brain_id else self.core.brains.get(info.id)
            except BrainNotFoundError:  # closed or deleted while we looked
                continue
            bots = brain.chatbots
            for account in bots.store.accounts():
                if account.channel != "telegram":
                    continue
                theirs = account.external_uid
                if not theirs:  # an account added before the bot id was kept
                    try:
                        theirs = bots.secrets.get(token_secret(account.id)).split(":", 1)[0]
                    except NotFoundError:
                        continue
                if theirs == uid:
                    return f'tài khoản "{account.label}" ở "{info.label}"'
        return None

    # ------------------------------------------------------------------ shared services
    @property
    def settings(self) -> Settings:
        """Server settings (shared)."""
        return self.core.settings

    @settings.setter
    def settings(self, value: Settings) -> None:
        self.core.settings = value

    @property
    def auth(self) -> AuthService:
        """Accounts and sessions (shared: one login for every Brain)."""
        return self.core.auth

    @property
    def api_limiter(self) -> RateLimiter:
        return self.core.api_limiter

    @property
    def login_limiter(self) -> RateLimiter:
        return self.core.login_limiter

    @property
    def chat_limiter(self) -> RateLimiter:
        return self.core.chat_limiter

    # ------------------------------------------------------------------------ building
    @classmethod
    def build(cls, core: CoreState, paths: BrainPaths, db: Database, vault: Vault) -> AppState:
        """Wire one Brain's services. ``db`` is migrated and ``vault`` holds the Brain's key."""
        settings = core.settings
        audit = core.audit.for_brain(paths.id)
        brain = BrainStore(paths.vault_dir, git_dir=paths.outside_git)
        secrets = SecretStore(db, vault, audit, core=core.secrets)
        tooling = build_tooling(settings, db, vault, audit, secrets, root=paths.root)
        # A chat inside a project reads its own project and the common notes only (H5).
        scope = ProjectScope(db)
        tooling.files.hidden_for = lambda ctx: scope.hides_file(ctx, brain.root)
        # No EVE_PUBLIC_URL: MCP servers with OAuth use the Remote access address (v0.1.0).
        tooling.servers.redirect_source = lambda: (
            f"{url}/api/mcp/oauth/callback"
            if (url := settings.local_url or core.remote.public_url())
            else None
        )
        # Google Workspace through Google's own MCP servers (v0.1.3).
        google = GoogleWorkspace(
            secrets,
            audit,
            version=__version__,
            public_url=lambda: settings.local_url or core.remote.public_url(),
            call_timeout=max(5.0, settings.tool_timeout_seconds - 5),
        )
        tooling.hub.add_provider(google)
        # Facebook Pages: one connection for the Chatbots, the channel and the tools (v0.1.3).
        meta_pages = MetaPages(
            secrets,
            audit,
            Graph(settings.messenger_graph_version),
            public_url=lambda: channels.public_url(),
        )
        brain_context = BrainContext(brain)
        evidence = EvidenceStore(db)
        # Skills (v0.0.3 A8): one folder per skill, counters in a sidecar next to the database.
        skills = SkillStore(brain, paths.root / "skills-state.json")
        finder = SkillFinder(skills)
        skill_tools = SkillTools(skills, finder)
        for tool in skill_tools.tools():
            tooling.hub.register(tool)
        # The wiki layer searched instead of read whole (v0.0.3 Wiki).
        recall = WikiRecall(brain, paths.root / "wiki-index.db")
        tooling.hub.register(recall.tool())
        # Vault memory and skills for the system prompt (CHAT-02, EVE-032), ranked with
        # learning evidence (EVE-043).
        runtime = ContextRuntime(
            brain_context, evidence, skills=finder, index_max=settings.memory_index_max
        )
        runtime.on_suggested = skill_tools.remember_suggested
        registry = ProviderRegistry(
            settings, secrets, workspace=paths.workspace, models=core.models
        )
        # Counts the tokens of calls no chat message records (v0.1.0, B7).
        registry.ledger = UsageLedger(db)
        chat = ChatService(
            db, registry, settings, audit, context_hook=runtime.hook_detailed, hub=tooling.hub
        )
        chat.wiki_recall = recall
        channels = ChannelService(
            db, secrets, audit, chat, settings, accounts=core.db, public_url=core.remote.public_url
        )
        zalo = channels.adapters["zalo_personal"]
        if isinstance(zalo, ZaloPersonalAdapter):
            zalo.address = core.zalo_address
            tooling.hub.add_provider(ZaloTools(zalo, brain, scope=scope.view))  # M12a, 3D
        jobs = JobsModule.build(settings, db, secrets, audit, push=core.push)
        # The bell's filter by talking (2E, G2): account-wide, every change undoable.
        tooling.hub.register(NotifyTools(core.notify_policy, scope=scope.view).tool())
        # The checklist card of "Kế hoạch việc dài" (v0.1.0); the owner switches it in the "+" menu.
        tooling.hub.register(plan_tool())
        # The Brain's memory by talking (v0.0.3 Đợt 5, H1/H17): "nhớ giúp", "quên", profile.
        learning = LearningService(db, brain, registry, evidence, audit, settings)
        # "Học về X" straight into the wiki, only while Tự học allows it (v0.1.2).
        direct = DirectWiki(
            learning,
            tooling.seen,
            lambda: {f.path for a in AgentStore(brain).all() for f in a.files},
        )
        tooling.hub.add_provider(direct)
        # Notes, tasks and reminders from a chat (v0.0.3 B3), each with "Hoàn tác".
        # A Google Doc from text Eve wrote (v0.1.35), kept in the owner's own Drive.
        tooling.hub.register(DocumentTools(google, db, audit).tool())
        brain_tools = BrainTools(brain, jobs)
        brain_tools.scope = scope.view
        brain_tools.direct_wiki = direct.enabled
        for tool in brain_tools.tools():
            tooling.hub.register(tool)
        # Trợ lý and Quy trình (v0.0.3 A1, A8): notes in the Brain, lessons and runs here.
        agents = AgentStore(brain)
        workflows = WorkflowStore(brain)
        lessons = LessonStore(db)
        persona = PersonaService(db, agents, lessons, workflows)
        for tool in AgentTools(agents, workflows).tools():
            tooling.hub.register(tool)
        tooling.hub.register(
            memory_tool(
                ChatMemory(
                    learning,
                    MemoryWiring(
                        about_get=core.auth.about,
                        about_set=lambda uid, text: core.auth.set_about(uid, text, via="chat"),
                        lessons=lessons,
                        agents=agents,
                        scope=scope.view,
                    ),
                )
            )
        )
        # Eve improves itself on the owner's word (v0.0.3 Đợt 5, H18/H19): change #N, undo.
        improvements = ImprovementService(db, brain, evidence, audit)
        # Skills, assistants, workflows and tasks learned from chats: proposals only (5G, H5).
        learning.capability_writer = CapabilityWriter(
            skills=skills,
            agents=agents,
            workflows=workflows,
            proposals=improvements,
            kanban=jobs.kanban,
        )
        # Learning from mistakes (5G, H8): off until the owner turns it on.
        fixer = AutoLearner(
            learning, skills=skills, agents=agents, workflows=workflows, proposals=improvements
        )
        learning.auto = fixer
        skill_tools.on_use = fixer.note_skill_use
        chat.on_answered = functools.partial(
            _answered, fixer, functools.partial(_log_turn, brain, learning)
        )
        improve = Improvements(
            brain,
            paths.root / "improve-changes.json",
            ImproveWiring(
                proposals=improvements,
                versions=lambda: _versions(core),
                repo=settings.report_repo,
                scope=scope.view,
            ),
        )
        tooling.hub.register(improve_tool(ImproveTool(improve)))
        chat.about_of = core.auth.about
        chat.memory_note = lambda: MEMORY_OFF_NOTE if learning.prefs().paused else ""
        # "Hỏi Eve về chính Eve" (v0.1.0): the user guide, found before each turn and offered
        # as the tool eve_help. Switched off with the tool in Cài đặt > Công cụ.
        guide = HelpDocs()
        chat.guide = guide
        tooling.hub.register(help_tool(guide))
        chat.help_of = lambda question, recent, tools: (
            help_before_turn(guide, question, recent, tools=tools)
            if tooling.hub.find("eve_help") is not None
            else None
        )
        # Working folder of a chat and the undo of what Eve changed there (v0.1.0).
        work = WorkService(
            db,
            settings,
            vault,
            tooling.hub.guard,
            audit,
            others=lambda: [Path(v) for v in core.registry.vault_dirs().values()],
        )
        chat.work = work
        for tool in work.tools():
            tooling.hub.register(tool)
        work.purge_old()
        # The GitHub connection (the token slot of the backup) and repository snapshots a chat
        # reads, kept in a store of their own so audit uploads never push them out (v0.1.0).
        github = GitHubService(
            db,
            core.secrets,
            audit,
            AuditWorkspaces(paths.root / "repos", tooling.hub.guard),
            oauth=DeviceFlow(settings.github_client_id, settings.github_app_slug),
            sync_enabled=lambda: bool(core.github_sync.config().get("enabled")),
            sync_off=lambda actor: core.github_sync.configure(actor=actor, enabled=False),
        )
        chat.github = github
        tooling.hub.register(repo_tool(github))
        runner = WorkflowRunner(
            db,
            persona,
            registry,
            BackgroundTools(tooling.hub) if settings.chat_tools_enabled else None,
            max_tokens=lambda: settings.chat_max_output_tokens,
        )
        # Việc định kỳ (v0.0.3 C8): loops are notes, their state and incidents live here.
        loops = LoopService(db, LoopStore(brain), audit, jobs.inbox, brain_id=paths.id)
        for tool in LoopTools(loops).tools():
            tooling.hub.register(tool)
        incidents = IncidentService(db, jobs.inbox)
        auto = AutoService(db, jobs.inbox, audit, agents, brain_id=paths.id)
        goals = GoalService(db, jobs.inbox, audit, agents, brain, auto, brain_id=paths.id)
        resonance_tools = ResonanceTools(db, auto, goals)
        teams = TeamService(db, jobs.inbox, audit, agents, brain_id=paths.id)
        # Manage teams and give them jobs by talking, from the chat or a channel (4B, F2/F3).
        for tool in TeamTools(teams, agents, db).tools():
            tooling.hub.register(tool)
        resonance_tools.zone = lambda: jobs.tasks.tz
        teams.zone = lambda: jobs.tasks.tz
        for tool in resonance_tools.tools():
            tooling.hub.register(tool)
        # The shared sandbox and the security-audit skill (2F): uploaded code stays outside
        # the vault, in the Brain's own folder, for at most 7 days.
        audit_ws = AuditWorkspaces(paths.root / "audit")
        # Not only when the list is opened: uploaded code goes after its 7 days (DEV5-14).
        jobs.upkeep.append(audit_ws.sweep)
        tooling.hub.register(
            SandboxTools(
                core.sandbox,
                skills=skills,
                workspaces=audit_ws,
                brain=brain,
                max_timeout=settings.sandbox_timeout_s,
            ).tool()
        )
        audit_tools = AuditTools(
            audit_ws,
            brain,
            skills,
            core.sandbox,
            background=lambda: (
                BackgroundTools(tooling.hub, rounds=AUDIT_DELEGATE_ROUNDS)
                if settings.chat_tools_enabled
                else None
            ),
            registry=registry.metered("background"),
            max_tokens=lambda: settings.chat_max_output_tokens,
        )
        for tool in audit_tools.tools():
            tooling.hub.register(tool)
        approvals = ApprovalService(db, vault, audit)
        approvals.notify = lambda view: jobs.inbox.add(
            InboxKind.SYSTEM,
            f"Cần bạn duyệt: {view.title}",
            view.summary[:600],
            level=Level.WARNING,
            source_ref=f"approval:{view.id}",
            untrusted=view.untrusted,
            group="question",
            priority="important",
        )
        # Chatbot (v0.0.3 Đợt 3, 3A): bots that answer customers as one Trợ lý.
        chatbot_store = ChatbotStore(db, vault, audit, brain, agents)
        chatbot_docs = BotDocs(brain)
        chatbot_runtime = ChatbotRuntime(
            chatbot_store,
            chatbot_docs,
            agents,
            lessons,
            approvals,
            brain_id=paths.id,
            judge=JudgeStore(db, vault),
        )
        # Pictures, videos and voice messages of customers: files for 24 hours beside (never
        # inside) the Brain's own folder, so no backup holds them; what they show as notes.
        chatbot_runtime.desk = MediaDesk(
            MediaStore(settings.data_dir / "chatbot-media", paths.id),
            SeenNotes(lambda: brain.root),
            program=settings.ffmpeg_bin,
            fetchers=chatbot_runtime.senders.get,
        )
        # Off for every bot until its owner ticks "Dùng tài liệu hướng dẫn Eve để trả lời".
        chatbot_runtime.guide = guide
        if chatbot_runtime.judge is not None:
            # What bots learned travels with the Brain folder (bảng 3C, C8).
            chatbot_runtime.mirror = JudgeMirror(
                chatbot_runtime.judge.store,
                brain,
                paths.root / "judge-mirror.json",
                chatbot_store.bots,
                chatbot_store.accounts,
            )
        chatbots = Chatbots(
            store=chatbot_store,
            docs=chatbot_docs,
            runtime=chatbot_runtime,
            telegram=TelegramChatbots(chatbot_store, chatbot_runtime, secrets),
            messenger=MessengerChatbots(
                chatbot_store,
                chatbot_runtime,
                secrets,
                version=settings.messenger_graph_version,
                pages=meta_pages,
            ),
            zalo=(
                ZaloChatbots(chatbot_store, chatbot_runtime, zalo)
                if isinstance(zalo, ZaloPersonalAdapter)
                else None
            ),
            secrets=secrets,
            approvals=approvals,
            channels=channels,
            inbox=Inbox(chatbot_store),
        )
        meta = MetaHub(meta_pages, channels, chatbots, secrets)
        threads = ThreadsAccounts(secrets, audit, meta_pages, chatbots)
        tooling.hub.add_provider(
            PageTools(meta_pages, FileArea(brain), lambda: jobs.tasks.tz, scope=scope.view)
        )
        if isinstance(zalo, ZaloPersonalAdapter):
            zalo.on_account_removed(chatbots.on_zalo_account_removed)
        # Bộ phán xử nhóm (3C): the daily review tells the owner; owner-only chat tools.
        reviewer = chatbot_runtime.reviewer
        if reviewer is not None:

            def judge_notice(title: str, body: str) -> None:
                jobs.inbox.add(
                    InboxKind.SYSTEM,
                    title,
                    body[:1500],
                    level=Level.INFO,
                    source_ref="chatbot-judge",
                    untrusted=True,
                    group="chatbot",
                    priority="important",
                )

            reviewer.notify = judge_notice
            for tool in JudgeTools(chatbot_store, reviewer).tools():
                tooling.hub.register(tool)
        return cls(
            core=core,
            brain_id=paths.id,
            paths=paths,
            db=db,
            vault=vault,
            audit=audit,
            secrets=secrets,
            brain=brain,
            brain_context=brain_context,
            skills=skills,
            chat=chat,
            tooling=tooling,
            context_runtime=runtime,
            skill_tools=skill_tools,
            learning=learning,
            improvements=improvements,
            improve=improve,
            skill_runs=SkillRuns(brain, skills, registry, paths.root / "skill-runs"),
            jobs=jobs,
            channels=channels,
            projects=ProjectService(
                db, brain, audit, max_file_bytes=settings.project_max_file_mb * 1024 * 1024
            ),
            agents=agents,
            lessons=lessons,
            workflows=workflows,
            persona=persona,
            workflow_runner=runner,
            loops=loops,
            incidents=incidents,
            auto=auto,
            goals=goals,
            audit_workspaces=audit_ws,
            approvals=approvals,
            chatbots=chatbots,
            google=google,
            meta=meta,
            threads=threads,
            teams=teams,
            team_runner=TeamRunner(teams),
            team_docs=TeamDocs(db, FileArea(brain)),
            team_mandates=TeamMandates(db, teams, audit),
        )

    # ------------------------------------------------------- 5H: Cải tiến có kiểm chứng
    def _chatbot_on_zalo(self) -> bool:
        return any(a.channel == "zalo_personal" for a in self.chatbots.store.accounts())

    def _wire_meetings(self) -> None:
        settings = self.settings
        self.meetings = MeetingService(
            self.db,
            self.vault,
            self.audit,
            SoundStore(self.paths.meetings),
            self.jobs.inbox,
            limits=Limits(
                max_minutes=settings.meeting_max_minutes,
                max_upload_bytes=settings.meeting_max_upload_mb * 1024 * 1024,
                audio_days=settings.meeting_audio_days,
            ),
            min_free_mb=settings.meeting_min_free_mb,
        )
        self.meetings.on_ready = self.core.meetings.wake
        words = self.meetings.transcripts
        words.ready = lambda: bool(self.core.models.usable(LISTEN_CARD))
        ear = self.core.meetings.ear
        if isinstance(ear, Listener):
            words.free = ear.free
        words.count = self._count_heard
        mind = ModelMind(self.chat.registry.metered("background"))
        self.meetings.reviews.ready = mind.ready
        self.meetings.reviews.ask = mind
        self.meetings.reviews.zone = lambda: self.jobs.tasks.tz
        self.projects.on_purged = self.meetings.forget_project
        minutes = self.meetings.minutes
        minutes.zone = lambda: self.jobs.tasks.tz
        minutes.brain, minutes.documents = self.brain, self.projects
        self.meetings.post.zalo = ZaloCarrier(lambda: self.channels)
        self.meetings.post.mail = GmailCarrier(lambda: self.google)

    def _count_heard(self, model: str, tokens_in: int, tokens_out: int) -> None:
        ledger = self.chat.registry.ledger
        if ledger is not None:
            ledger.record("background", LISTEN_CARD, model, tokens_in, tokens_out)

    def _wire_improvement(self) -> None:
        """Build "Cải tiến có kiểm chứng" (5H) and its read hooks: an applied skill version
        in one assistant's chat, the procedure of an assistant per surface, the routing
        descriptions of the main chat. Nothing here calls a Model."""
        finder = self.context_runtime.skills
        self.improvement = Improvement(
            self.db,
            self.brain.root,
            # Like ma_nguon-mau: one server folder, a sub-folder per Brain, the server key.
            Blobs(self.core.settings.data_dir / "improvement", self.brain_id, self.core.vault),
            self.vault,
            self.chat.registry.metered("background"),
            finder,
            is_system_skill=self._system_skill,
            skill_enabled=self._skill_enabled,
            agent_text=self._agent_text,
            memory_text=self._agent_memory,
            team=self._team_info,
            member=self._member_info,
            acceptance=self._acceptance,
            version=__version__,
        )
        if self.skill_tools is not None:
            self.skill_tools.agent_of = self._conv_agent
            self.skill_tools.overlay = self.improvement.skill_text
        self.persona.procedure_block = self.improvement.procedure_block
        self.agents.on_deleted.append(self.improvement.skills.suspend_agent)
        finder.main_descriptions = self.improvement.main_descriptions
        self.context_runtime.main_chat = self._main_chat
        writer = self.learning.capability_writer
        if writer is not None:
            writer.procedure_draft = self.improvement.procedures.stage_learned

    def _system_skill(self, slug: str) -> bool:
        try:
            return self.skills.get(slug).readonly
        except EveError:
            return False

    def _skill_enabled(self, slug: str) -> bool:
        try:
            return self.skills.get(slug).enabled
        except EveError:
            return False

    def _agent_text(self, slug: str) -> str | None:
        try:
            path = f"{self.agents.FOLDER}/{slug}.md"
            if not self.agents.exists(slug):
                return None
            note = self.brain.read(path)
            return render_note(note.frontmatter, note.body)
        except (EveError, OSError):
            return None

    def _agent_memory(self, slug: str) -> str:
        try:
            return self.agents.memory(slug)
        except (EveError, OSError):
            return ""

    def _conv_persona(self, conversation_id: str) -> tuple[bool, str | None]:
        """(the conversation exists, its persona)."""
        with self.db.session() as session:
            conv = session.get(Conversation, conversation_id)
            return (conv is not None, conv.persona if conv is not None else None)

    def _conv_agent(self, conversation_id: str) -> str | None:
        found, persona = self._conv_persona(conversation_id)
        if found and persona and persona.startswith("agent:"):
            return persona.split(":", 1)[1]
        return None

    def _main_chat(self, conversation_id: str) -> bool:
        found, persona = self._conv_persona(conversation_id)
        return found and not persona

    def _team_info(self, team_id: str) -> dict[str, Any] | None:
        try:
            view = self.teams.get(team_id)
        except EveError:
            return None
        return {
            "id": view.id,
            "status": view.status,
            "leader": view.leader,
            "approval": view.approval,
            "level": view.level,
            "members": [
                {"slug": m.slug, "role": "leader" if m.leader else (m.role or "member")}
                for m in view.members
                if not m.missing
            ],
        }

    def _member_info(self, slug: str) -> dict[str, Any] | None:
        """What a team pin holds for one member (5H, M7): hashes and the Model the team runner
        would pick now."""
        from eve.improvement.core import digest
        from eve.improvement.procedures import owner_rules_hash

        try:
            agent = self.agents.get(slug)
        except EveError:
            return None
        text = self._agent_text(slug) or ""
        steps = self.chat.registry.background(
            "mid", pin=agent.provider or None, model=agent.model or None
        )
        first = steps[0] if steps else None
        return {
            "agent_hash": digest(text),
            "rules_hash": owner_rules_hash(text, self._agent_memory(slug)),
            "skills": {
                s: self.improvement.core.current_hash("skill", s) or "" for s in agent.skills
            },
            "provider": first.provider if first else "",
            "model": (first.model or "") if first else "",
        }

    def _acceptance(self, team_id: str, job_id: str) -> Any:
        try:
            view = self.teams.acceptance.view(team_id, int(job_id))
        except (EveError, ValueError):
            return None
        return None if view is None else view.get("criteria")

    # ------------------------------------------------------------------- background work
    def init_vault(self) -> None:
        """Create the notes folder and its git repository when missing."""
        try:
            if self.brain.init():
                logger.info("vault initialised", extra={"brain": self.brain_id})
            # Skills kept as flat notes before v0.0.3 move into folders, once (A8).
            if self.skills.migrate_flat():
                logger.info("skills moved into folders", extra={"brain": self.brain_id})
            # Runs cut short by a restart are marked stopped, never run again by themselves.
            if self.loops.recover():
                logger.info("loop rounds stopped by a restart", extra={"brain": self.brain_id})
            if self.workflow_runner.recover():
                logger.info("workflow runs stopped by a restart", extra={"brain": self.brain_id})
            # An approved action cut short by a restart is never run again (3A).
            if self.approvals.recover():
                logger.info("approved actions stopped by a restart", extra={"brain": self.brain_id})
        except EveError as exc:
            logger.warning("vault not ready: %s", exc.message, extra={"brain": self.brain_id})
        except OSError as exc:
            logger.warning("vault not ready: %s", exc, extra={"brain": self.brain_id})

    async def start(self) -> None:
        """Start the Brain's background work (not for a paused Brain, round 7 B6)."""
        if self._tasks:
            return
        settings = self.settings
        name = self.brain_id
        self._tasks.append(asyncio.create_task(self.tooling.servers.loop(), name=f"eve-mcp-{name}"))
        self._tasks.append(asyncio.create_task(self.google.loop(), name=f"eve-google-{name}"))
        self._tasks.append(asyncio.create_task(self.meta.settle(), name=f"eve-meta-{name}"))
        self._tasks.append(asyncio.create_task(self.threads.loop(), name=f"eve-threads-{name}"))
        if settings.learning_enabled:
            self._tasks.append(
                asyncio.create_task(self.learning.loop(), name=f"eve-learning-{name}")
            )
        await self.jobs.start()
        self._tasks.append(asyncio.create_task(self.loops.loop_forever(), name=f"eve-loops-{name}"))
        self._tasks.append(asyncio.create_task(self.auto.loop_forever(), name=f"eve-auto-{name}"))
        self._tasks.append(asyncio.create_task(self.goals.loop_forever(), name=f"eve-goals-{name}"))
        self._tasks.append(
            asyncio.create_task(self.team_runner.loop_forever(), name=f"eve-teams-{name}")
        )
        self._tasks.append(
            asyncio.create_task(self.projects.purge_loop(), name=f"eve-project-trash-{name}")
        )
        # Customer bots (3A): Telegram long polls, Zalo cá nhân feed, customer profiles.
        self._tasks.extend(self.chatbots.start(name))
        # Zalo cá nhân (v0.1.0): write the sidecar's link again if this Brain has the channel on,
        # e.g. after the link volume was recreated or the secret was set by hand before.
        try:
            if await asyncio.to_thread(lambda: self.channels.get("zalo_personal").enabled):
                await asyncio.to_thread(self.channels.zalo_link)
        except EveError as exc:
            logger.warning("zalo link: %s", exc.message, extra={"brain": self.brain_id})
        # Telegram / Zalo Bot without a public address: Eve asks for new messages itself.
        # Started for every channel that can poll: each one idles while Eve has a public
        # address (Remote access may be turned on and off while the server runs).
        for cid in self.channels.poll_candidates():
            self._tasks.append(
                asyncio.create_task(self.channels.poll_loop(cid), name=f"eve-poll-{name}-{cid}")
            )

    @property
    def paused(self) -> bool:
        """Whether the owner paused this Brain: no background work, webhooks wait (B6)."""
        try:
            return self.core.brains.info(self.brain_id).paused
        except EveError:
            return False

    @property
    def running(self) -> bool:
        """Whether background work is on."""
        return bool(self._tasks)

    async def stop(self) -> None:
        """Stop background work and close MCP connections. The Brain stays open for requests."""
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        self.channels.cancel_pending()
        self.chatbots.stop()
        self.jobs.shutdown()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        await self.tooling.servers.close()

    def close(self) -> None:
        """Release the database (after :meth:`stop`)."""
        self.db.dispose()


def _versions(core: CoreState) -> tuple[str, str, bool]:
    """(running version, newest known release or "", a newer one exists) for eve_improve."""
    try:
        view = core.updates.view()
    except Exception:
        logger.debug("update status unreadable", exc_info=True)
        return __version__, "", False
    latest = view.latest.version if view.latest is not None else ""
    return __version__, latest, bool(view.newer)


def brain_state(connection: HTTPConnection) -> AppState:
    """The Brain for this request or WebSocket: the id in its URL, else the default Brain."""
    core: CoreState = connection.app.state.eve
    return core.brains.for_scope(connection.scope)


def get_state(request: Request) -> AppState:
    """FastAPI dependency returning the open Brain's service container."""
    return brain_state(request)


def get_core(request: Request) -> CoreState:
    """FastAPI dependency for routes that are not about one Brain (``/api/brains``)."""
    core: CoreState = request.app.state.eve
    return core
