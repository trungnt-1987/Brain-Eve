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

export interface Goal {
  id: number;
  agent: string;
  title: string;
  criteria: string[];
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
}

export interface GoalInput {
  agent: string;
  title: string;
  criteria: string[];
  target_path: string;
  deadline: string | null;
  budget: number;
  allow_write: boolean;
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
  | 'add_budget';

export interface GoalCommand {
  action: GoalAction;
  note?: string;
  title?: string;
  criteria?: string[];
  target_path?: string;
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
}

const slugOf = (s: string) => encodeURIComponent(s);

export const getAuto = (slug: string) => request<AutoState>('GET', `/api/auto/${slugOf(slug)}`);

export const setAuto = (slug: string, on: boolean, confirm: boolean) =>
  request<AutoState>('POST', `/api/auto/${slugOf(slug)}`, { on, confirm });

export const cancelCheckback = (slug: string, id: number) =>
  request<Checkback>('DELETE', `/api/auto/${slugOf(slug)}/checkbacks/${id}`);

export const listGoals = (agent: string) => request<Goal[]>('GET', `/api/goals?agent=${slugOf(agent)}`);

export const createGoal = (body: GoalInput) => request<Goal>('POST', '/api/goals', body);

export const goalCommand = (id: number, body: GoalCommand) =>
  request<Goal>('POST', `/api/goals/${id}/commands`, body);

export const listPresentationLessons = (agent: string) =>
  request<PresentationLesson[]>('GET', `/api/goals/lessons?agent=${slugOf(agent)}`);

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
  request<{ message_id: number; verdict: Verdict | null; reason: Reason | null }>(
    'POST',
    `/api/goals/feedback/${messageId}`,
    { verdict, reason },
  );
