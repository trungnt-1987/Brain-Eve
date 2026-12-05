// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Việc định kỳ (v0.0.3 C8): loops, their log and the incidents of background work. A row of
// another Brain (the "Mọi bộ não" view) is changed through that Brain's own address.
import { request } from '../../api';

export type LoopMode = 'suggest' | 'draft' | 'full';

export interface LoopRow {
  slug: string;
  brain: string;
  brain_label: string;
  name: string;
  task: string;
  enabled: boolean;
  mode: LoopMode;
  interval_minutes: number;
  quiet_hours: string;
  max_runs_per_day: number;
  notify: boolean;
  untrusted: boolean;
  broken: string;
  content_hash: string;
  running: boolean;
  last_run_at: string | null;
  last_status: string | null;
  last_summary: string;
  last_verify: string | null;
  last_verify_reason: string;
  fail_streak: number;
  paused_at: string | null;
  paused_reason: string;
  runs_today: number;
  next_at: string | null;
  needs_confirm: boolean;
}

export interface LoopList {
  loops: LoopRow[];
  running: { brain: string; slug: string } | null;
}

export interface LoopInput {
  name: string;
  task: string;
  mode: LoopMode;
  interval_minutes: number;
  quiet_hours: string;
  max_runs_per_day: number;
  notify: boolean;
  confirm_full?: boolean;
  base_hash?: string | null;
}

export interface LoopRun {
  id: number;
  slug: string;
  name: string;
  trigger: string;
  mode: string;
  status: string;
  summary: string;
  verify: string | null;
  verify_reason: string;
  error: string;
  refused: string;
  paused: boolean;
  started_at: string;
  finished_at: string | null;
}

export interface Incident {
  id: number;
  source: string;
  ref: string;
  title: string;
  error: string;
  cause: string;
  decision: string;
  by_model: boolean;
  retried: boolean;
  status: string;
  note: string;
  created_at: string;
  closed_at: string | null;
}

export interface Incidents {
  open: Incident[];
  recent: Incident[];
  by_cause: { cause: string; count: number }[];
}

/** Calls for a row go to the row's own Brain. */
const inBrain = (brain: string | null, path: string) => (brain ? `/api/b/${brain}${path}` : `/api${path}`);
const loop = (brain: string | null, slug: string) => inBrain(brain, `/loops/${encodeURIComponent(slug)}`);

export const listLoops = (all: boolean) => request<LoopList>('GET', `/api/loops${all ? '?all=true' : ''}`);
export const createLoop = (input: LoopInput) => request<{ slug: string }>('POST', '/api/loops', input);
export const updateLoop = (brain: string | null, slug: string, input: LoopInput) =>
  request<{ slug: string }>('PUT', loop(brain, slug), input);
/** ``contentHash``: the note as the page shows it; a note changed since then is refused (409),
 * so "Bật" and "Toàn quyền" confirm exactly the task on screen. */
export const setLoopEnabled = (
  brain: string | null,
  slug: string,
  enabled: boolean,
  contentHash: string,
  confirmFull = false,
) =>
  request<{ slug: string }>('POST', `${loop(brain, slug)}/enabled`, {
    enabled,
    confirm_full: confirmFull,
    content_hash: contentHash,
  });
export const runLoop = (brain: string | null, slug: string) => request<{ slug: string }>('POST', `${loop(brain, slug)}/run`);
export const stopRound = () => request<null>('POST', '/api/loops/stop');
export const deleteLoop = (brain: string | null, slug: string) => request<{ slug: string }>('DELETE', loop(brain, slug));
export const moveLoop = (brain: string | null, slug: string, to: string) =>
  request<{ slug: string }>('POST', `${loop(brain, slug)}/move`, { brain: to });
export const loopRuns = (slug?: string) =>
  request<LoopRun[]>('GET', `/api/loops/runs${slug ? `?slug=${encodeURIComponent(slug)}` : ''}`);
export const listIncidents = () => request<Incidents>('GET', '/api/incidents');
export const closeIncident = (id: number) => request<Incident>('POST', `/api/incidents/${id}/close`);
