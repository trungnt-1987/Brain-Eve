// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for notifications (M9 PR8a, round 11): the owner's choices of Settings › Thông báo,
// the lists, counts and search of the Thông báo page, and the unread count of every Brain.
import { request } from '../../api';
import type { InboxItem } from '../tasks/api';

/** The six kinds of notice, in the order the table and the filter show them (T4). */
export const CATEGORIES = ['reminder', 'job', 'job_error', 'webhook', 'system', 'learning', 'learning_digest', 'loop'] as const;
export type Category = (typeof CATEGORIES)[number];

/** The three ways a notice can reach the owner: the bell, the phone, the messaging channels. */
export const WAYS = ['bell', 'push', 'channel'] as const;
/** The switches Settings › Thông báo shows: whether the bell rings is the filter's job (2E). */
export const SHOWN_WAYS = ['push', 'channel'] as const;
export type Way = (typeof WAYS)[number];
export type Route = Record<Way, boolean>;

export interface NotifyPrefs {
  version: 1;
  routes: Record<Category, Route>;
  /** Read items are removed after this many days; 0 keeps them (T8). */
  read_days: number;
  archived_days: number;
  /** Pushes a day before the rest wait for the digest; 0 = no limit (2E, N12). */
  push_daily: number;
  /** A push at 11:30 and 17:30 counting the notices that did not buzz. */
  digest: boolean;
  /** Chat answers on the phone (2E N4): only those that took a while, or every answer. */
  turn_done: 'long' | 'all';
}

export interface NotifyChange {
  routes?: Partial<Record<Category, Route>>;
  read_days?: number;
  archived_days?: number;
  push_daily?: number;
  digest?: boolean;
  turn_done?: 'long' | 'all';
}

export const getNotify = () => request<NotifyPrefs>('GET', '/api/auth/notify');
export const changeNotify = (change: NotifyChange) => request<NotifyPrefs>('PATCH', '/api/auth/notify', change);

// -- the Thông báo page -------------------------------------------------------------------------

/** Chưa đọc · Tất cả · Đã lưu trữ (T3) · Đã lọc (2E). */
export const VIEWS = ['unread', 'all', 'archived', 'filtered'] as const;
export type View = (typeof VIEWS)[number];

export interface InboxCounts {
  views: Record<View, number>;
  categories: Record<Category, number>;
}

export const PAGE_SIZE = 50;
export const MAX_QUERY = 100;

export interface NoticeQuery {
  view: View;
  category?: Category | null;
  q?: string;
  beforeId?: number;
  limit?: number;
}

export function listNotices(query: NoticeQuery, background = false): Promise<InboxItem[]> {
  const p = new URLSearchParams({ view: query.view, limit: String(query.limit ?? PAGE_SIZE) });
  if (query.category) p.set('category', query.category);
  const words = query.q?.trim().slice(0, MAX_QUERY);
  if (words) p.set('q', words);
  if (query.beforeId) p.set('before_id', String(query.beforeId));
  return request<InboxItem[]>('GET', `/api/inbox?${p.toString()}`, undefined, background ? { background } : undefined);
}

export const inboxCounts = (view: View) => request<InboxCounts>('GET', `/api/inbox/counts?view=${view}`);

// -- every Brain (T7) ---------------------------------------------------------------------------

export interface BrainUnread {
  id: string;
  label: string;
  unread: number;
}

/** Counted by the server for each open Brain; no text of another Brain reaches this page. */
export const brainsUnread = () =>
  request<BrainUnread[]>('GET', '/api/brains/unread', undefined, { background: true });

// -- where a notice leads (T2) --------------------------------------------------------------------

/** The screen a notice opens: its card, the run history of its job, or the notice itself on the
 * Thông báo page. Same rule as the server's push links (``eve.jobs.module.notice_url``). */
export function sourcePath(item: Pick<InboxItem, 'id' | 'source_ref'>): string {
  const ref = item.source_ref ?? '';
  const at = ref.indexOf(':');
  const kind = at < 0 ? ref : ref.slice(0, at);
  const ident = at < 0 ? '' : ref.slice(at + 1);
  if (kind === 'card' && ident) return `/tasks?card=${encodeURIComponent(ident)}`;
  if (kind === 'loop' && ident) return `/recurring?loop=${encodeURIComponent(ident)}`;
  if (kind === 'incident' && ident) return '/recurring?tab=incidents';
  // An assistant spoke by itself or a goal reports (Auto, Cộng hưởng).
  if (kind === 'persona' && ident) return `/partners?p=${encodeURIComponent(ident)}`;
  if (kind === 'job' && ident) return `/tasks?tab=eve&job=${encodeURIComponent(ident)}`;
  // A team finished a job, waits for a decision or needs the owner (v0.0.3 A4).
  if (kind === 'team' && ident) return `/teams?team=${encodeURIComponent(ident)}`;
  // Self-learning (M9 PR8b, H8): a proposal waiting for approval, or the day's memories.
  if (kind === 'proposal' && ident) return `/learning?proposal=${encodeURIComponent(ident)}`;
  if (kind === 'learning' && ident === 'memories') return '/learning?tab=memories';
  // A chat that can go back to a local card (EVE-100, table (a) B2).
  if (kind === 'chat' && ident) return `/chat?c=${encodeURIComponent(ident)}`;
  // A Claude plan token about to run out (EVE-100 part (c)).
  if (kind === 'models' && ident) return '/settings/models';
  // A new release found by the host updater (M9 PR11a).
  if (kind === 'update' && ident) return '/settings/update';
  // Eve muted a kind the owner kept ignoring on the phone (2E table N2).
  if (kind === 'settings' && ident === 'notify') return '/settings/notify';
  // A recording was read, or could not be (v0.1.30).
  if (kind === 'meeting' && ident) return `/meetings/${encodeURIComponent(ident)}`;
  // Something waits on the Phê duyệt page (v0.0.3 Đợt 3, 3A).
  if (kind === 'approval' && ident) return '/approvals';
  return `/notifications?item=${item.id}`;
}

/** Whether a click opens another screen (a card, a job or Tự học), not just this notice. */
export function hasSource(item: Pick<InboxItem, 'source_ref'>): boolean {
  return (
    /^(card|loop|incident|persona|job|team|proposal|chat|models|update|approval|meeting):./.test(item.source_ref ?? '') ||
    item.source_ref === 'learning:memories' ||
    item.source_ref === 'settings:notify'
  );
}

/** A notice with no screen of its own opens in the Eve Core chat, copied there once with its
 * group, Brain and time (2E table N1, as ma_nguon-mau). */
export const askCore = (id: number) =>
  request<{ conversation_id: string; path: string }>('POST', `/api/inbox/${id}/ask-core`, {});

/** Where a click on a notice goes: its own screen, or the Eve Core chat (N1). */
export async function openTarget(item: Pick<InboxItem, 'id' | 'source_ref'>): Promise<string> {
  if (hasSource(item)) return sourcePath(item);
  try {
    return (await askCore(item.id)).path;
  } catch {
    return sourcePath(item);
  }
}

/** A page path in a push link, inside this site and this Brain's frame, or ``null``. */
export function pagePath(url: string, origin: string, brainId: string): { brain: string; path: string } | null {
  let target: URL;
  try {
    target = new URL(url, origin);
  } catch {
    return null;
  }
  if (target.origin !== origin) return null;
  const match = /^\/b\/([a-z0-9]{8})(\/.*)?$/.exec(target.pathname);
  const brain = match?.[1] ?? brainId;
  const rest = match ? (match[2] ?? '/') : target.pathname;
  // Defence in depth: "//host" or "/\\host" would read as another site to some routers.
  if (/^\/[/\\]/.test(rest)) return null;
  return { brain, path: `${rest}${target.search}` };
}

// -- the bell's filter (v0.0.3 Đợt 2, 2E) -------------------------------------------------------

export const GROUPS = [
  'reminder',
  'question',
  'job',
  'agent',
  'suggest',
  'team',
  'incident',
  'connection',
  'chatbot',
  'cost',
  'update',
  'answer',
  'other',
] as const;
export type NoticeGroup = (typeof GROUPS)[number];
export const MODES = ['all', 'important', 'urgent', 'off'] as const;
export type NoticeMode = (typeof MODES)[number];

export interface PolicyGroup {
  group: NoticeGroup;
  mode: NoticeMode;
  /** owner, eve (moved by feedback) or default. */
  set_by: string;
  default: NoticeMode;
  /** Notices dropped while the group was off. */
  dropped: number;
}

export interface PolicyRule {
  group: NoticeGroup;
  sig: string;
  rule: 'mute' | 'always';
  set_by: string;
  label: string;
}

export interface PolicyChange {
  id: string;
  at: number;
  kind: 'group' | 'rule';
  target: string;
  from: string | null;
  to: string | null;
  set_by: string;
  reason: string;
  label: string;
  undone: boolean;
  /** One sentence about it, written by the server. */
  text?: string;
}

export interface PolicyDay {
  day: string;
  loud: number;
  quiet: number;
  drop: number;
  push: number;
  held: number;
  digest: number;
}

export interface NotifyPolicy {
  groups: PolicyGroup[];
  rules: PolicyRule[];
  changes: PolicyChange[];
  stats: PolicyDay[];
  push_today: number;
}

export const getPolicy = () => request<NotifyPolicy>('GET', '/api/notify/policy');
export const setGroupMode = (group: NoticeGroup, mode: NoticeMode) =>
  request<NotifyPolicy>('PUT', `/api/notify/policy/groups/${group}`, { mode });
export const removeRule = (rule: PolicyRule) =>
  request<NotifyPolicy>('POST', '/api/notify/policy/rules', { group: rule.group, sig: rule.sig, rule: null });
export const undoChange = (id: string) => request<NotifyPolicy>('POST', '/api/notify/policy/undo', { id });

export interface FeedbackResult {
  item: InboxItem;
  changes: PolicyChange[];
}

/** "Nên báo" / "Không cần báo" under a notice; the same value again takes it back. */
export const sendFeedback = (id: number, value: 'needed' | 'not_needed') =>
  request<FeedbackResult>('POST', `/api/inbox/${id}/feedback`, { value });
