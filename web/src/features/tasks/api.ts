// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for reminders/jobs, task cards, inbox, push and webhooks (EVE-037..040, M9 PR6).
import { request, type RequestOptions } from '../../api';
import type { Category } from '../notify/api';

function call<T>(method: string, path: string, body?: unknown, options?: RequestOptions): Promise<T> {
  return request<T>(method, path, body, options);
}

/** A look the page takes by itself (a poll while Eve works): it does not keep the session awake. */
const quietly = (background?: boolean): RequestOptions | undefined => (background ? { background } : undefined);

// -- jobs ------------------------------------------------------------------------------------

export type ScheduleKind = 'once' | 'cron' | 'interval';

export interface ScheduleInput {
  kind: ScheduleKind;
  cron?: string;
  run_at?: string;
  interval_minutes?: number;
  timezone?: string;
}

export interface Job {
  id: string;
  name: string;
  schedule_kind: ScheduleKind;
  cron: string | null;
  run_at: string | null;
  interval_minutes: number | null;
  timezone: string;
  action: 'remind' | 'prompt' | 'site_sync';
  payload: string;
  provider: string | null;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_error: string | null;
  run_count: number;
  /** The project the reminder belongs to (EVE-095), or null. */
  project_id?: string | null;
  created_at: string;
  /** The task card that owns this job (its "remind me", or Eve working on it), or null. */
  card_id?: string | null;
  /** "Bỏ qua lần tới": the run at this moment is skipped (E3). */
  skip_until?: string | null;
  /** A run is under way now. */
  running?: boolean;
  /** "Tự làm rồi báo": what the run may do, and whether it gets its last report (v0.0.3 C8). */
  tool_mode?: ToolMode;
  remember_last?: boolean;
  /** The next three runs of a repeating job. */
  next_runs?: string[];
}

export type ToolMode = 'readonly' | 'safe' | 'full';

export type RunStatus = 'running' | 'ok' | 'error' | 'stopped' | 'skipped';

/** One run of a job (E2): kept 30 days, at most 200 per job, first 2,000 characters. */
export interface JobRun {
  id: number;
  job_id: string;
  card_id: string | null;
  trigger: 'manual' | 'schedule';
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  error: string | null;
  output: string;
  job_name: string;
}

/** Runs of one job on one calendar day (E5). */
export interface Upcoming {
  job_id: string;
  day: string;
  first_at: string;
  count: number;
}

export interface JobsMeta {
  timezone: string;
  now: string;
  scheduler_running: boolean;
}

export interface JobInput {
  name: string;
  schedule: ScheduleInput;
  action: 'remind' | 'prompt';
  payload: string;
  provider?: string | null;
  project_id?: string | null;
  tool_mode?: ToolMode;
  remember_last?: boolean;
  /** "Toàn quyền" confirmed in the dialog. */
}

export const jobsMeta = (background?: boolean) => call<JobsMeta>('GET', '/api/jobs/meta', undefined, quietly(background));
export const listJobs = (projectId?: string, background?: boolean) =>
  call<Job[]>(
    'GET',
    projectId ? `/api/jobs?project_id=${encodeURIComponent(projectId)}` : '/api/jobs',
    undefined,
    quietly(background),
  );
export const createJob = (input: JobInput) => call<Job>('POST', '/api/jobs', input);
export const patchJob = (id: string, patch: Partial<JobInput> & { enabled?: boolean }) =>
  call<Job>('PATCH', `/api/jobs/${encodeURIComponent(id)}`, patch);
export const deleteJob = (id: string) => call<undefined>('DELETE', `/api/jobs/${encodeURIComponent(id)}`);
export const runJob = (id: string) => call<Job>('POST', `/api/jobs/${encodeURIComponent(id)}/run`);
export const stopJob = (id: string) => call<Job>('POST', `/api/jobs/${encodeURIComponent(id)}/stop`);
export const skipJob = (id: string) => call<Job>('POST', `/api/jobs/${encodeURIComponent(id)}/skip`);
export const unskipJob = (id: string) => call<Job>('DELETE', `/api/jobs/${encodeURIComponent(id)}/skip`);
export const duplicateJob = (id: string) => call<Job>('POST', `/api/jobs/${encodeURIComponent(id)}/duplicate`);
export const jobRuns = (id: string) => call<JobRun[]>('GET', `/api/jobs/${encodeURIComponent(id)}/runs`);
export const failedRuns = (days = 7, background?: boolean) =>
  call<JobRun[]>('GET', `/api/jobs/runs/failed?days=${days}`, undefined, quietly(background));
export const upcomingRuns = (start: Date, end: Date, timeZone?: string) => {
  const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
  if (timeZone) query.set('tz', timeZone);
  return call<Upcoming[]>('GET', `/api/jobs/upcoming?${query.toString()}`);
};

// -- kanban ----------------------------------------------------------------------------------

export const COLUMNS = ['backlog', 'todo', 'doing', 'done'] as const;
export type ColumnId = (typeof COLUMNS)[number];
export type Priority = 'low' | 'normal' | 'high';
export type EveState = 'queued' | 'running' | 'done' | 'failed';

/** One checklist item (C3). A new one has no id until the server gives it one. */
export interface Subtask {
  id?: string;
  text: string;
  done: boolean;
}

export interface Card {
  id: string;
  title: string;
  description: string;
  column: ColumnId;
  position: number;
  priority: Priority;
  labels: string[];
  /** A date without a time is midnight UTC of its calendar day (``due_all_day``). */
  due_at: string | null;
  due_all_day?: boolean;
  /** "Nhắc tôi trước": minutes before the due time, or null for no reminder (C5). */
  remind_minutes?: number | null;
  subtasks?: Subtask[];
  /** Who works on it: the owner, or Eve (G1), and where Eve is with it. */
  assignee?: 'me' | 'eve';
  eve_state?: EveState | null;
  link_count?: number;
  source: string;
  version: number;
  completed_at: string | null;
  /** The project the card belongs to (EVE-095), or null. */
  project_id?: string | null;
  /** Someone of the meeting directory it was given to; the name stays when they leave it. */
  member_id?: string | null;
  member_name?: string;
  /** The meeting it comes from (v0.1.30). */
  meeting_id?: string | null;
  created_at: string;
  updated_at: string;
}

export type Board = Record<ColumnId, Card[]>;

export type LinkKind = 'note' | 'chat';

/** A note or conversation attached to a card (C4); ``missing`` when it is gone. */
export interface CardLink {
  id: number;
  card_id: string;
  kind: LinkKind;
  target: string;
  created_at: string;
  title: string;
  missing: boolean;
}

export interface CardInput {
  title: string;
  description?: string;
  column?: ColumnId;
  priority?: Priority;
  labels?: string[];
  due_at?: string | null;
  due_all_day?: boolean;
  remind_minutes?: number | null;
  subtasks?: Subtask[];
  links?: { kind: LinkKind; target: string }[];
  source?: 'web' | 'chat';
  project_id?: string | null;
}

export interface CardPatch {
  version: number;
  title?: string;
  description?: string;
  priority?: Priority;
  labels?: string[];
  due_at?: string | null;
  due_all_day?: boolean;
  clear_due?: boolean;
  remind_minutes?: number | null;
  subtasks?: Subtask[];
  project_id?: string | null;
  member_id?: string | null;
}

/** A card moved by "Dời tất cả sang hôm nay", with the due date it had (for "Hoàn tác"). */
export interface Rescheduled {
  id: string;
  version: number;
  due_at: string | null;
  due_all_day: boolean;
}

const cardPath = (id: string) => `/api/kanban/cards/${encodeURIComponent(id)}`;
const projectQuery = (projectId?: string) => (projectId ? `?project_id=${encodeURIComponent(projectId)}` : '');

export const getBoard = (projectId?: string, background?: boolean) =>
  call<Board>('GET', `/api/kanban${projectQuery(projectId)}`, undefined, quietly(background));
export const doneCards = (projectId?: string) => call<Card[]>('GET', `/api/kanban/done${projectQuery(projectId)}`);
export const getCard = (id: string, background?: boolean) => call<Card>('GET', cardPath(id), undefined, quietly(background));
export const createCard = (input: CardInput) => call<Card>('POST', '/api/kanban/cards', input);
export const patchCard = (id: string, patch: CardPatch) => call<Card>('PATCH', cardPath(id), patch);
export const moveCard = (id: string, version: number, column: ColumnId, index: number) =>
  call<Card>('POST', `${cardPath(id)}/move`, { version, column, index });
export const deleteCard = (id: string, version: number) =>
  call<undefined>('DELETE', `${cardPath(id)}?version=${version}`);
export const delegateCard = (id: string, when: 'now' | 'due') => call<Card>('POST', `${cardPath(id)}/delegate`, { when });
export const undelegateCard = (id: string) => call<Card>('POST', `${cardPath(id)}/undelegate`);
export const cardRuns = (id: string, background?: boolean) =>
  call<JobRun[]>('GET', `${cardPath(id)}/runs`, undefined, quietly(background));
export const cardLinks = (id: string) => call<CardLink[]>('GET', `${cardPath(id)}/links`);
export const addCardLink = (id: string, kind: LinkKind, target: string) =>
  call<CardLink>('POST', `${cardPath(id)}/links`, { kind, target });
export const removeCardLink = (id: string, linkId: number) =>
  call<undefined>('DELETE', `${cardPath(id)}/links/${linkId}`);
export const linkedCards = (kind: LinkKind, target: string) =>
  call<Card[]>('GET', `/api/kanban/linked?${new URLSearchParams({ kind, target }).toString()}`);
export const rescheduleOverdue = (projectId?: string) =>
  call<Rescheduled[]>('POST', '/api/kanban/reschedule-overdue', projectId ? { project_id: projectId } : {});
export const restoreDue = (items: Rescheduled[]) => call<Card[]>('POST', '/api/kanban/restore-due', { items });

// -- inbox -----------------------------------------------------------------------------------

export interface InboxItem {
  id: number;
  kind: 'reminder' | 'job' | 'webhook' | 'kanban' | 'system' | 'learning' | 'learning_digest' | 'loop';
  level: 'info' | 'warning' | 'error';
  /** One of the kinds of Settings › Thông báo (M9 PR8, round 11 T4 and H8). */
  category: Category;
  title: string;
  body: string;
  source_ref: string | null;
  untrusted: boolean;
  read: boolean;
  archived: boolean;
  created_at: string;
  /** The bell's filter (v0.0.3 Đợt 2, 2E): the group and priority of the notice, why it did
   * not ring (null: it rang) and the owner's "Nên báo" / "Không cần báo". */
  group?: string;
  priority?: 'info' | 'important' | 'urgent';
  filtered?: 'mode' | 'repeat' | 'muted' | null;
  feedback?: 'needed' | 'not_needed' | null;
}

export const listInbox = (params: { unread?: boolean; archived?: boolean } = {}) => {
  const query = new URLSearchParams();
  if (params.unread) query.set('unread', 'true');
  if (params.archived) query.set('archived', 'true');
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return call<InboxItem[]>('GET', `/api/inbox${suffix}`);
};
// The bell count is refreshed on its own, so it does not count as the owner using Eve.
export const unreadCount = () =>
  request<{ count: number }>('GET', '/api/inbox/unread-count', undefined, { background: true });
export const patchInbox = (id: number, patch: { read?: boolean; archived?: boolean }) =>
  call<InboxItem>('PATCH', `/api/inbox/${id}`, patch);
export const readAll = () => call<{ count: number }>('POST', '/api/inbox/read-all');
export const deleteInbox = (id: number) => call<undefined>('DELETE', `/api/inbox/${id}`);

// -- push ------------------------------------------------------------------------------------

export const pushKey = () => call<{ public_key: string; show_body: boolean }>('GET', '/api/push/key');
export const pushSubscribe = (subscription: PushSubscriptionJSON) =>
  call<unknown>('POST', '/api/push/subscriptions', subscription);
export const pushUnsubscribe = (endpoint: string) =>
  call<undefined>('POST', '/api/push/unsubscribe', { endpoint });
export const pushTest = () => call<{ count: number }>('POST', '/api/push/test');

// -- webhooks --------------------------------------------------------------------------------

export interface Webhook {
  id: string;
  name: string;
  scheme: 'eve' | 'github';
  action: 'inbox' | 'kanban';
  enabled: boolean;
  received_count: number;
  last_received_at: string | null;
  created_at: string;
  path: string;
}

export interface WebhookSecret {
  endpoint: Webhook;
  secret: string;
}

export const listWebhooks = () => call<Webhook[]>('GET', '/api/webhooks');
export const createWebhook = (input: { name: string; scheme: Webhook['scheme']; action: Webhook['action'] }) =>
  call<WebhookSecret>('POST', '/api/webhooks', input);
export const rotateWebhook = (id: string) =>
  call<WebhookSecret>('POST', `/api/webhooks/${encodeURIComponent(id)}/rotate`);
export const setWebhookEnabled = (id: string, enabled: boolean) =>
  call<Webhook>('PATCH', `/api/webhooks/${encodeURIComponent(id)}`, { enabled });
export const deleteWebhook = (id: string) =>
  call<undefined>('DELETE', `/api/webhooks/${encodeURIComponent(id)}`);
