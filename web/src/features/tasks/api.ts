// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for reminders/jobs, Kanban, inbox, push and webhooks (EVE-037..040).
import { ApiError, currentCsrfToken } from '../../api';

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const token = currentCsrfToken();
  if (method !== 'GET' && token) headers['X-CSRF-Token'] = token;
  const response = await fetch(path, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let code = 'http_error';
    let message = response.statusText;
    let details: Record<string, unknown> = {};
    try {
      const data = (await response.json()) as {
        error?: { code?: string; message?: string; details?: Record<string, unknown> };
      };
      code = data.error?.code ?? code;
      message = data.error?.message ?? message;
      details = data.error?.details ?? details;
    } catch {
      // not JSON
    }
    const retry = response.headers.get('Retry-After');
    throw new ApiError(response.status, code, message, retry ? Number(retry) : null, details);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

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
  action: 'remind' | 'prompt';
  payload: string;
  engine: string | null;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_error: string | null;
  run_count: number;
  /** The project the reminder belongs to (EVE-095), or null. */
  project_id?: string | null;
  created_at: string;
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
  engine?: string | null;
  project_id?: string | null;
}

export const jobsMeta = () => call<JobsMeta>('GET', '/api/jobs/meta');
export const listJobs = (projectId?: string) =>
  call<Job[]>('GET', projectId ? `/api/jobs?project_id=${encodeURIComponent(projectId)}` : '/api/jobs');
export const createJob = (input: JobInput) => call<Job>('POST', '/api/jobs', input);
export const patchJob = (id: string, patch: Partial<JobInput> & { enabled?: boolean }) =>
  call<Job>('PATCH', `/api/jobs/${encodeURIComponent(id)}`, patch);
export const deleteJob = (id: string) => call<undefined>('DELETE', `/api/jobs/${encodeURIComponent(id)}`);
export const runJob = (id: string) => call<Job>('POST', `/api/jobs/${encodeURIComponent(id)}/run`);

// -- kanban ----------------------------------------------------------------------------------

export const COLUMNS = ['backlog', 'todo', 'doing', 'done'] as const;
export type ColumnId = (typeof COLUMNS)[number];
export type Priority = 'low' | 'normal' | 'high';

export interface Card {
  id: string;
  title: string;
  description: string;
  column: ColumnId;
  position: number;
  priority: Priority;
  labels: string[];
  due_at: string | null;
  source: string;
  version: number;
  completed_at: string | null;
  /** The project the card belongs to (EVE-095), or null. */
  project_id?: string | null;
  created_at: string;
  updated_at: string;
}

export type Board = Record<ColumnId, Card[]>;

export const getBoard = (projectId?: string) =>
  call<Board>('GET', projectId ? `/api/kanban?project_id=${encodeURIComponent(projectId)}` : '/api/kanban');
export const createCard = (input: {
  title: string;
  column?: ColumnId;
  priority?: Priority;
  labels?: string[];
  project_id?: string | null;
}) =>
  call<Card>('POST', '/api/kanban/cards', input);
export const patchCard = (id: string, patch: { version: number; title?: string; priority?: Priority }) =>
  call<Card>('PATCH', `/api/kanban/cards/${encodeURIComponent(id)}`, patch);
export const moveCard = (id: string, version: number, column: ColumnId, index: number) =>
  call<Card>('POST', `/api/kanban/cards/${encodeURIComponent(id)}/move`, { version, column, index });
export const deleteCard = (id: string, version: number) =>
  call<undefined>('DELETE', `/api/kanban/cards/${encodeURIComponent(id)}?version=${version}`);

// -- inbox -----------------------------------------------------------------------------------

export interface InboxItem {
  id: number;
  kind: 'reminder' | 'job' | 'webhook' | 'kanban' | 'system';
  level: 'info' | 'warning' | 'error';
  title: string;
  body: string;
  source_ref: string | null;
  untrusted: boolean;
  read: boolean;
  archived: boolean;
  created_at: string;
}

export const listInbox = (params: { unread?: boolean; archived?: boolean } = {}) => {
  const query = new URLSearchParams();
  if (params.unread) query.set('unread', 'true');
  if (params.archived) query.set('archived', 'true');
  const suffix = query.toString() ? `?${query.toString()}` : '';
  return call<InboxItem[]>('GET', `/api/inbox${suffix}`);
};
export const unreadCount = () => call<{ count: number }>('GET', '/api/inbox/unread-count');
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
