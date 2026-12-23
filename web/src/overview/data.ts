// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the Overview cards show, read from the APIs the other screens already use. Every
// source loads on its own, so one that fails leaves the others on screen. Refreshes the page
// makes by itself are sent as background requests: they must not keep the session from
// locking (M9 PR2).
import { type ProviderList, request } from '../api';
import type { NoteSummary } from '../brainApi';
import type { ChannelInfo } from '../features/channels/api';
import type { Board, Job, JobsMeta } from '../features/tasks/api';
import { isOverdue, zoneOrDevice } from '../features/tasks/dates';
import { groupOf } from '../notes/groups';
import type { Proposal } from '../learningApi';
import { currentOptions, formatDate } from '../ui/datetime';

export interface OverviewData {
  jobs?: Job[];
  meta?: JobsMeta;
  board?: Board;
  unread?: number;
  proposals?: Proposal[];
  channels?: ChannelInfo[];
  providers?: ProviderList;
  notes?: NoteSummary[];
  version?: string;
}

export type Source = keyof OverviewData;

type Loaders = { [K in Source]: (background: boolean) => Promise<OverviewData[K]> };

const get = <T>(path: string, background: boolean) =>
  request<T>('GET', path, undefined, { background });

export const LOADERS: Loaders = {
  jobs: (bg) => get<Job[]>('/api/jobs', bg),
  meta: (bg) => get<JobsMeta>('/api/jobs/meta', bg),
  board: (bg) => get<Board>('/api/kanban', bg),
  // The bell already polls this one in the background; so does the Overview.
  unread: () => get<{ count: number }>('/api/inbox/unread-count', true).then((r) => r.count),
  proposals: (bg) => get<Proposal[]>('/api/learning/proposals', bg),
  channels: (bg) => get<ChannelInfo[]>('/api/channels', bg),
  providers: (bg) => get<ProviderList>('/api/models', bg),
  notes: (bg) => get<NoteSummary[]>('/api/brain/notes', bg),
  version: (bg) => get<{ version: string }>('/api/health', bg).then((r) => r.version),
};

// -- channels ------------------------------------------------------------------------------

/** Failed long polls in a row before a channel counts as "not receiving". */
export const POLL_ALERT_AFTER = 3;

export type ChannelProblem = 'token' | 'owner' | 'webhook' | 'polling';
export type ChannelHealth =
  | { state: 'off' }
  | { state: 'ok' }
  | { state: 'attention'; problem: ChannelProblem; failures?: number };

export function channelHealth(channel: ChannelInfo): ChannelHealth {
  if (!channel.available || !channel.enabled) return { state: 'off' };
  if (channel.missing_secrets.length > 0) return { state: 'attention', problem: 'token' };
  const failures = channel.poll_failures ?? 0;
  if (channel.polling && failures >= POLL_ALERT_AFTER)
    return { state: 'attention', problem: 'polling', failures };
  if (!channel.polling && channel.auto_webhook && channel.webhook_set === false)
    return { state: 'attention', problem: 'webhook' };
  if (!channel.owner_bound) return { state: 'attention', problem: 'owner' };
  return { state: 'ok' };
}

// -- "for you to handle" ----------------------------------------------------------------------

export type TodoKind = 'channel' | 'inbox' | 'learning' | 'overdue' | 'jobError';

export interface TodoItem {
  kind: TodoKind;
  /** Count, or the channel's label for kind "channel". */
  count: number;
  label?: string;
  problem?: ChannelProblem;
  /** Failed long polls in a row, for problem "polling". */
  failures?: number;
  to: string;
}

const OPEN_PROPOSALS = new Set(['draft', 'passed', 'failed']);

export function todoItems(data: OverviewData, now: Date): TodoItem[] {
  const items: TodoItem[] = [];
  for (const channel of data.channels ?? []) {
    const health = channelHealth(channel);
    if (health.state === 'attention')
      items.push({
        kind: 'channel',
        count: 1,
        label: channel.label,
        problem: health.problem,
        failures: health.failures,
        to: '/channels',
      });
  }
  if (data.unread) items.push({ kind: 'inbox', count: data.unread, to: '/notifications' });
  const open = (data.proposals ?? []).filter((p) => OPEN_PROPOSALS.has(p.status)).length;
  if (open) items.push({ kind: 'learning', count: open, to: '/learning' });
  const cards = data.board ? Object.values(data.board).flat() : [];
  // Overdue as on Nhiệm vụ: a day without a time is late from the next day on (round 10).
  const zone = zoneOrDevice(currentOptions().timeZone);
  const overdue = cards.filter((c) => isOverdue(c, now, zone)).length;
  if (overdue) items.push({ kind: 'overdue', count: overdue, to: '/tasks?filter=overdue' });
  const failed = (data.jobs ?? []).filter((j) => j.enabled && j.last_status === 'error').length;
  if (failed) items.push({ kind: 'jobError', count: failed, to: '/tasks?tab=eve' });
  return items;
}

// -- today's reminders --------------------------------------------------------------------------

export interface TodayEntry {
  job: Job;
  at: Date;
  past: boolean;
  failed: boolean;
}

const sameDay = (a: Date, b: Date) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** Runs of today (in the browser's time zone): those done earlier and those still to come. */
export function todayEntries(jobs: readonly Job[], now: Date): TodayEntry[] {
  const entries: TodayEntry[] = [];
  for (const job of jobs) {
    if (job.last_run_at) {
      const last = new Date(job.last_run_at);
      if (sameDay(last, now))
        entries.push({ job, at: last, past: true, failed: job.last_status === 'error' });
    }
    if (job.enabled && job.next_run_at) {
      const next = new Date(job.next_run_at);
      if (sameDay(next, now) && next >= now) entries.push({ job, at: next, past: false, failed: false });
    }
  }
  return entries.sort((a, b) => a.at.getTime() - b.at.getTime());
}

/** The next background run (an AI prompt job), for the strip under the greeting. */
export function nextBackgroundRun(jobs: readonly Job[], now: Date): { job: Job; at: Date } | null {
  let best: { job: Job; at: Date } | null = null;
  for (const job of jobs) {
    if (!job.enabled || job.action !== 'prompt' || !job.next_run_at) continue;
    const at = new Date(job.next_run_at);
    if (at < now) continue;
    if (!best || at < best.at) best = { job, at };
  }
  return best;
}

// -- recent notes -------------------------------------------------------------------------------

/** Files Eve runs on (skills, assistants, workflows) are notes of the Brain too, but not what
 * the owner wrote: one package from the Store filled all six rows with them (QA7-018). */
const NOT_OWN_NOTES = new Set(['skills', 'agents', 'workflows']);

export function recentNotes(notes: readonly NoteSummary[], limit = 6): NoteSummary[] {
  return notes
    .filter((n) => n.modified_at && !NOT_OWN_NOTES.has(groupOf(n.path)))
    .sort((a, b) => (b.modified_at ?? '').localeCompare(a.modified_at ?? ''))
    .slice(0, limit);
}

// -- "25 minutes ago" ----------------------------------------------------------------------------

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['day', 86_400_000],
  ['hour', 3_600_000],
  ['minute', 60_000],
];

/** How long ago (or how soon) `when` is, in words; a plain date after a week. */
export function sinceText(when: Date, now: Date, locale: string): string {
  const diff = when.getTime() - now.getTime();
  if (Math.abs(diff) >= 7 * 86_400_000)
    return formatDate(when);
  const format = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });
  for (const [unit, ms] of UNITS)
    if (Math.abs(diff) >= ms) return format.format(Math.round(diff / ms), unit);
  return format.format(diff < 0 ? -1 : 1, 'minute');
}
