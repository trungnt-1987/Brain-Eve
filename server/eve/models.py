# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Import every ORM model so that ``metadata`` is complete for Alembic and tests."""

from eve.agents.models import AgentLesson, AgentLessonEvent, PersonaState, WorkflowRun
from eve.approvals.models import Approval
from eve.auth.models import AuthSession, User
from eve.brains.models import BrainRecord
from eve.channels.models import ChannelState
from eve.chat.models import ChatMessage, Conversation
from eve.chatbots.judge.models import (
    JudgeCase,
    JudgeChange,
    JudgeDecision,
    JudgeLesson,
    JudgeOffset,
    JudgeProfile,
    JudgeQuestion,
    JudgeReview,
    JudgeTuning,
    JudgeWatch,
)
from eve.chatbots.models import (
    Chatbot,
    ChatbotAccount,
    ChatbotAgentNote,
    ChatbotChat,
    ChatbotChatTag,
    ChatbotCustomer,
    ChatbotEvent,
    ChatbotLink,
    ChatbotLinkSend,
    ChatbotMessage,
    ChatbotTag,
)
from eve.core.db import Base
from eve.documents.models import GoogleDocMade
from eve.github.models import ChatRepo
from eve.jobs.models import (
    CardLink,
    InboxItem,
    JobRun,
    KanbanCard,
    PushSubscription,
    ScheduledJob,
    WebhookEndpoint,
)
from eve.learning.models import Evidence, LearnedMemory, LearningRun, Proposal
from eve.loops.models import Incident, LoopRun, LoopState
from eve.mcp.models import McpServer, PluginState, ToolResultRecord, ToolSetting
from eve.meetings.models import (
    Meeting,
    MeetingAttendee,
    MeetingChunk,
    MeetingLine,
    MeetingMember,
    MeetingMemberProject,
    MeetingPart,
    MeetingTake,
    MeetingTerm,
    MeetingVoice,
)
from eve.projects.models import Project, ProjectChunk, ProjectDocument
from eve.providers.models import ModelsSettingRecord
from eve.resonance.models import (
    AgentCheckback,
    AgentPulse,
    Goal,
    GoalEvent,
    MessageFeedback,
    MessageReaction,
    PresentationLesson,
    ProactiveMessage,
    PulseSignal,
)
from eve.security.models import AuditEvent, SecretRecord
from eve.teams.models import (
    Team,
    TeamApproval,
    TeamDecision,
    TeamJob,
    TeamMember,
    TeamMessage,
    TeamStep,
    TeamTurn,
)
from eve.usage.models import UsageEvent
from eve.work.models import WorkChange, WorkFolder

metadata = Base.metadata

__all__ = [
    "AgentCheckback",
    "AgentLesson",
    "AgentLessonEvent",
    "AgentPulse",
    "Approval",
    "AuditEvent",
    "AuthSession",
    "BrainRecord",
    "CardLink",
    "ChannelState",
    "ChatMessage",
    "ChatRepo",
    "Chatbot",
    "ChatbotAccount",
    "ChatbotAgentNote",
    "ChatbotChat",
    "ChatbotChatTag",
    "ChatbotCustomer",
    "ChatbotEvent",
    "ChatbotLink",
    "ChatbotLinkSend",
    "ChatbotMessage",
    "ChatbotTag",
    "Conversation",
    "Evidence",
    "Goal",
    "GoalEvent",
    "GoogleDocMade",
    "InboxItem",
    "Incident",
    "JobRun",
    "JudgeCase",
    "JudgeChange",
    "JudgeDecision",
    "JudgeLesson",
    "JudgeOffset",
    "JudgeProfile",
    "JudgeQuestion",
    "JudgeReview",
    "JudgeTuning",
    "JudgeWatch",
    "KanbanCard",
    "LearnedMemory",
    "LearningRun",
    "LoopRun",
    "LoopState",
    "McpServer",
    "Meeting",
    "MeetingAttendee",
    "MeetingChunk",
    "MeetingLine",
    "MeetingMember",
    "MeetingMemberProject",
    "MeetingPart",
    "MeetingTake",
    "MeetingTerm",
    "MeetingVoice",
    "MessageFeedback",
    "MessageReaction",
    "ModelsSettingRecord",
    "PersonaState",
    "PluginState",
    "PresentationLesson",
    "ProactiveMessage",
    "Project",
    "ProjectChunk",
    "ProjectDocument",
    "Proposal",
    "PulseSignal",
    "PushSubscription",
    "ScheduledJob",
    "SecretRecord",
    "Team",
    "TeamApproval",
    "TeamDecision",
    "TeamJob",
    "TeamMember",
    "TeamMessage",
    "TeamStep",
    "TeamTurn",
    "ToolResultRecord",
    "ToolSetting",
    "UsageEvent",
    "User",
    "WebhookEndpoint",
    "WorkChange",
    "WorkFolder",
    "WorkflowRun",
    "metadata",
]
