"""Per-application service container stored on ``app.state.eve``."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from eve.auth.service import AuthService
from eve.brain.context import BrainContext
from eve.brain.store import BrainStore
from eve.chat.service import ChatService
from eve.core.config import Settings
from eve.core.db import Database
from eve.engines.registry import EngineRegistry
from eve.jobs.module import JobsModule
from eve.learning.evidence import EvidenceStore
from eve.learning.runtime import ContextRuntime
from eve.learning.sandbox import ImprovementService
from eve.learning.service import LearningService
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
    chat: ChatService
    chat_limiter: RateLimiter
    brain: BrainStore
    brain_context: BrainContext
    context_runtime: ContextRuntime
    learning: LearningService
    improvements: ImprovementService
    jobs: JobsModule

    def __post_init__(self) -> None:
        self.jobs.bind_engines(self.chat.registry)

    @classmethod
    def build(cls, settings: Settings, db: Database, vault: Vault) -> AppState:
        """Wire services together."""
        audit = AuditLog(db)
        secrets = SecretStore(db, vault, audit)
        brain = BrainStore(settings.resolved_brain_dir)
        brain_context = BrainContext(brain)
        evidence = EvidenceStore(db)
        runtime = ContextRuntime(brain_context, evidence)
        registry = EngineRegistry(settings, secrets)
        return cls(
            settings=settings,
            db=db,
            vault=vault,
            audit=audit,
            secrets=secrets,
            auth=AuthService(db, vault, audit, settings),
            api_limiter=RateLimiter(settings.rate_limit_per_minute),
            login_limiter=RateLimiter(settings.login_rate_limit_per_minute),
            chat=ChatService(db, registry, settings, audit, context_hook=runtime.hook),
            chat_limiter=RateLimiter(settings.chat_sends_per_minute),
            brain=brain,
            brain_context=brain_context,
            context_runtime=runtime,
            learning=LearningService(db, brain, registry, evidence, audit, settings),
            improvements=ImprovementService(db, brain, evidence, audit),
            jobs=JobsModule.build(settings, db, secrets, audit),
        )


def get_state(request: Request) -> AppState:
    """FastAPI dependency returning the service container."""
    state: AppState = request.app.state.eve
    return state
