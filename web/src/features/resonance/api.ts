// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Auto and Cộng hưởng (v0.0.3 Q4): an assistant's own rhythm, its check-backs, the goals it
// works on in the background, the emoji on its answers and the lessons on how it presents.
// Owner session only: nothing here can be switched from a chat line.
import { request } from '../../api';

export interface Checkback {
  id: number;
  due_at: string;
  note: string;
  status: string;
}

export interface AutoState {
  agent: string;
  auto: boolean;
  /** 0 = every 15 minutes … 7 = monthly; 8 = asleep until the owner answers. */
  tier: number;
  interval_minutes: number | null;
  next_wake_at: string | null;
  last_wake_at: string | null;
  last_result: string;
  turns_today: number;
  daily_cap: number;
  score: number;
  checkbacks: Checkback[];
}

export type GoalStatus = 'open' | 'waiting' | 'paused' | 'blocked' | 'succeeded' | 'cancelled';
export type GoalScope = 'none' | 'pending' | 'granted' | 'denied' | 'revoked';

export interface GoalEvent {
  kind: string;
  detail: string;
  model_called: boolean;
  revision: number;
  created_at: string;
}

/** Who checks a criterion: code on the product, the owner, or the model (Eve's plain sentence). */
/** Who checks a criterion, as ma_nguon-mau: code, or the owner (bảng 2C B2). */
export type Evaluator = 'artifact_contract' | 'human_confirmation';

export interface CheckParams {
  path?: string;
  min_chars?: number;
  must_contain?: string[];
}

export interface Criterion {
  id: string;
  description: string;
  evaluator: Evaluator;
  params: CheckParams;
}

export interface CriterionInput {
  description: string;
  evaluator: Evaluator;
  params?: CheckParams;
}

/** A condition that must stay true while the goal runs; code observes it. */
export interface Guard {
  id: string;
  description: string;
  evaluator: string;
  params: CheckParams;
}

export type HorizonKind = 'deadline' | 'review' | 'event' | 'maintain';

export interface Horizon {
  kind: HorizonKind;
  at?: string;
  event?: string;
  reason?: string;
  /** The owner said it (a real deadline); otherwise an internal review moment. */
  from_user?: boolean;
  quote?: string;
}

export interface GoalFrame {
  understanding?: string;
  relevant_quote?: string;
  horizon?: Horizon;
  stage?: 'discovery' | 'delivery';
  mode?: 'achieve' | 'maintain';
  assumptions?: string[];
  constraints?: string[];
  targets?: { text: string; quote?: string }[];
  open_questions?: string[];
}

export interface FrameInput {
  understanding?: string;
  horizon?: { kind: HorizonKind; at?: string; event?: string; reason?: string };
  stage?: 'discovery' | 'delivery';
  mode?: 'achieve' | 'maintain';
  assumptions?: string[];
  constraints?: string[];
  open_questions?: string[];
  guards?: { description: string; params: CheckParams }[];
}

export interface Submission {
  id: string;
  revision: number;
  sha256: string;
  size: number;
  source: string;
  status: string;
  created_at: string;
}

export interface SubmissionText extends Submission {
  goal_id: number;
  text: string;
}

export interface MethodTrial {
  id: number;
  revision: number;
  from_method: string;
  to_method: string;
  to_label: string;
  status: string;
  reason: string;
  results: Record<string, unknown>[];
  calls: number;
}

export interface Goal {
  id: number;
  agent: string;
  title: string;
  criteria: Criterion[];
  target_path: string;
  revision: number;
  status: GoalStatus;
  scope: GoalScope;
  budget: number;
  calls_used: number;
  attempts: number;
  last_score: number;
  last_reason: string;
  deadline: string | null;
  next_wake_at: string | null;
  wake_reason: string;
  has_draft: boolean;
  untrusted: boolean;
  created_at: string;
  events: GoalEvent[];
  frame: GoalFrame;
  guards: Guard[];
  guard_state: Record<string, unknown>;
  /** Why it waits or is blocked: scope, confirm, guard, stuck, budget, review_rounds, … */
  block_reason: string;
  /** Maintain goals: healthy or drifted. */
  health: string;
  accepted_sha: string;
  reviewer: string;
  /** "active" while a reviewer assistant checks the product, "detached" after "Bỏ yêu cầu review". */
  team: string;
  maker_used: number;
  reviewer_used: number;
  review_rounds: number;
  review_verdict: string;
  review_fixes: string;
  method: string;
  method_label: string;
  held_calls: number;
  confirmations: Record<string, { verdict: string; comment: string }>;
  submissions: Submission[];
  trial: MethodTrial | null;
  /** The owner's chat message the goal came from ("Theo đuổi tin này"). */
  source_message_id?: number | null;
}

export interface GoalInput {
  agent: string;
  title: string;
  criteria: (string | CriterionInput)[];
  target_path: string;
  deadline: string | null;
  budget: number;
  allow_write: boolean;
  frame?: FrameInput;
}

export type GoalAction =
  | 'approve_scope'
  | 'deny_scope'
  | 'revoke'
  | 'pause'
  | 'resume'
  | 'cancel'
  | 'feedback'
  | 'revise'
  | 'add_budget'
  | 'confirm'
  | 'drop_guard'
  | 'drop_deadline'
  | 'detach_review'
  | 'revert_method';

export interface GoalCommand {
  action: GoalAction;
  note?: string;
  title?: string;
  criteria?: (string | CriterionInput)[];
  target_path?: string;
  criterion?: string;
  verdict?: 'met' | 'not_met';
  guard_id?: string;
  frame?: FrameInput;
}

export interface PresentationLesson {
  id: number;
  agent: string;
  /** "compact": shorter messages; "quiet": fewer of them. */
  rule: string;
  text: string;
  status: 'proposed' | 'applied' | 'dismissed' | 'revoked' | string;
  evidence: { old?: string; new?: string; reason?: string };
  created_at: string;
}

export interface Reaction {
  emoji: string | null;
  speak: 'speak' | 'silent' | null;
  /** The assistant sent it by itself (Auto). */
  auto?: boolean;
}

export type Verdict = 'useful' | 'not_ok';
export type Reason = 'too_long' | 'too_many' | 'unclear';

export interface Feedback {
  verdict: Verdict | null;
  reason: Reason | null;
}

export interface ChatResonance {
  choices: string[];
  reactions: Record<string, Reaction>;
  feedback: Record<string, Feedback>;
  /** The owner's messages already pursued: message id -> goal id ("Theo đuổi tin này"). */
  pursued?: Record<string, number>;
}

const slugOf = (s: string) => encodeURIComponent(s);

export const getAuto = (slug: string) => request<AutoState>('GET', `/api/auto/${slugOf(slug)}`);

export const setAuto = (slug: string, on: boolean, confirm: boolean) =>
  request<AutoState>('POST', `/api/auto/${slugOf(slug)}`, { on, confirm });

export const cancelCheckback = (slug: string, id: number) => request<Checkback>('DELETE', `/api/auto/${slugOf(slug)}/checkbacks/${id}`);

export const listGoals = (agent: string) => request<Goal[]>('GET', `/api/goals?agent=${slugOf(agent)}`);

export const createGoal = (body: GoalInput) => request<Goal>('POST', '/api/goals', body);

export const goalCommand = (id: number, body: GoalCommand) => request<Goal>('POST', `/api/goals/${id}/commands`, body);

export const getDraft = (goalId: number, submissionId: string) =>
  request<SubmissionText>('GET', `/api/goals/${goalId}/drafts/${encodeURIComponent(submissionId)}`);

export const getReviewer = (slug: string) => request<{ agent: string; reviewer: string }>('GET', `/api/goals/reviewer/${slugOf(slug)}`);

export const setReviewer = (slug: string, reviewer: string) =>
  request<{ agent: string; reviewer: string }>('PUT', `/api/goals/reviewer/${slugOf(slug)}`, { reviewer });

export const listMethodLessons = (agent: string) => request<MethodTrial[]>('GET', `/api/goals/methods?agent=${slugOf(agent)}`);

export const listPresentationLessons = (agent: string) => request<PresentationLesson[]>('GET', `/api/goals/lessons?agent=${slugOf(agent)}`);

export const decidePresentationLesson = (id: number, action: 'apply' | 'dismiss' | 'revoke') =>
  request<null>('POST', `/api/goals/lessons/${id}`, { action });

export const chatResonance = (conversationId: string) =>
  request<ChatResonance>('GET', `/api/reactions?conversation_id=${encodeURIComponent(conversationId)}`);

export const react = (messageId: number, emoji: string | null, speak: 'speak' | 'silent' | null = null) =>
  request<{ message_id: number; emoji: string | null; speak: string | null }>('POST', `/api/reactions/${messageId}`, {
    emoji,
    speak,
  });

export const sendFeedback = (messageId: number, verdict: Verdict | null, reason: Reason | null = null) =>
  request<{
    message_id: number;
    verdict: Verdict | null;
    reason: Reason | null;
  }>('POST', `/api/goals/feedback/${messageId}`, { verdict, reason });

/** "Theo đuổi tin này": one goal from one of the owner's messages in an assistant's chat. */
export const pursueMessage = (conversationId: string, messageId: number) =>
  request<{ goal: Goal; created: boolean }>('POST', '/api/goal-requests', {
    conversation_id: conversationId,
    message_id: messageId,
  });

/** "Gán cho trợ lý": a goal whose assistant was deleted goes to another one, once. */
export const assignGoal = (id: number, agent: string, expectedRevision: number) =>
  request<Goal>('POST', `/api/goals/${id}/assign`, { agent, expected_revision: expectedRevision });

/** Goal lists listen to this to reload after a goal is set outside them. */
export const GOALS_CHANGED = 'eve:goals-changed';
