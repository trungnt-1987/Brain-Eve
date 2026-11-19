"""Import every ORM model so that ``metadata`` is complete for Alembic and tests."""

from eve.auth.models import AuthSession, User
from eve.chat.models import ChatMessage, Conversation
from eve.core.db import Base
from eve.jobs.models import InboxItem, KanbanCard, PushSubscription, ScheduledJob, WebhookEndpoint
from eve.learning.models import Evidence, LearnedMemory, LearningRun, Proposal
from eve.security.models import AuditEvent, SecretRecord

metadata = Base.metadata

__all__ = [
    "AuditEvent",
    "AuthSession",
    "ChatMessage",
    "Conversation",
    "Evidence",
    "InboxItem",
    "KanbanCard",
    "LearnedMemory",
    "LearningRun",
    "Proposal",
    "PushSubscription",
    "ScheduledJob",
    "SecretRecord",
    "User",
    "WebhookEndpoint",
    "metadata",
]
