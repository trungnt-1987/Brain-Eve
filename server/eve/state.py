# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Per-application service container stored on ``app.state.eve``."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from eve.auth.service import AuthService
from eve.brain.context import BrainContext
from eve.brain.store import BrainStore
from eve.channels.service import ChannelService
from eve.chat.service import ChatService
from eve.core.config import Settings
from eve.core.db import Database
from eve.engines.registry import EngineRegistry
from eve.jobs.module import JobsModule
from eve.learning.evidence import EvidenceStore
from eve.learning.runtime import ContextRuntime
from eve.learning.sandbox import ImprovementService
from eve.learning.service import LearningService
from eve.mcp.setup import Tooling, build_tooling
from eve.security.audit import AuditLog
from eve.security.secrets import SecretStore
from eve.security.vault import Vault
from eve.security.web import RateLimiter


@dataclass
class AppState:
    """Everything a request handler may need. Built once in ``create_app``."""

    settings: Settings
    db: Database
    vault: Vault
    audit: AuditLog
    secrets: SecretStore
    auth: AuthService
    api_limiter: RateLimiter
    login_limiter: RateLimiter
    brain: BrainStore
    brain_context: BrainContext
    chat: ChatService
    chat_limiter: RateLimiter
    tooling: Tooling
    context_runtime: ContextRuntime
    learning: LearningService
    improvements: ImprovementService
    jobs: JobsModule
    channels: ChannelService

    def __post_init__(self) -> None:
        self.jobs.bind_engines(self.chat.registry)
        self.learning.proposer = self.improvements.propose_learned

    @classmethod
    def build(cls, settings: Settings, db: Database, vault: Vault) -> AppState:
        """Wire services together."""
        audit = AuditLog(db)
        brain = BrainStore(settings.resolved_brain_dir)
        secrets = SecretStore(db, vault, audit)
        tooling = build_tooling(settings, db, vault, audit, secrets)
        brain_context = BrainContext(brain)
        evidence = EvidenceStore(db)
        # Vault memory and skills for the system prompt (CHAT-02, EVE-032), ranked with
        # learning evidence (EVE-043).
        runtime = ContextRuntime(brain_context, evidence)
        registry = EngineRegistry(settings, secrets)
        chat = ChatService(
            db, registry, settings, audit, context_hook=runtime.hook, hub=tooling.hub
        )
        return cls(
            settings=settings,
            db=db,
            vault=vault,
            audit=audit,
            secrets=secrets,
            auth=AuthService(db, vault, audit, settings),
            api_limiter=RateLimiter(settings.rate_limit_per_minute),
            login_limiter=RateLimiter(settings.login_rate_limit_per_minute),
            brain=brain,
            brain_context=brain_context,
            chat=chat,
            chat_limiter=RateLimiter(settings.chat_sends_per_minute),
            tooling=tooling,
            context_runtime=runtime,
            learning=LearningService(db, brain, registry, evidence, audit, settings),
            improvements=ImprovementService(db, brain, evidence, audit),
            jobs=JobsModule.build(settings, db, secrets, audit),
            channels=ChannelService(db, secrets, audit, chat, settings),
        )


def get_state(request: Request) -> AppState:
    """FastAPI dependency returning the service container."""
    state: AppState = request.app.state.eve
    return state
