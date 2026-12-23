// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/learning (self-learning Level 1 and improvement proposals).
import { request } from './api';

export interface LearningStatus {
  enabled: boolean;
  /** "Tạm dừng tự học" of this Brain (M9 PR8b, H6). */
  paused: boolean;
  level: number;
  vault_is_git: boolean;
  provider: string | null;
  idle_minutes: number;
  min_confidence: number;
  max_per_run: number;
  memories: number;
  /** Memories still kept (not deleted or undone): the summary line of H1. */
  memories_kept: number;
  /** v0.0.3 Đợt 5, H20: how the loop writes, what it learns, and the chats it reads now. */
  mode?: LearnMode;
  kinds?: Record<LearnKind, boolean>;
  min_turns?: number;
  running?: string[];
  runs: number;
  last_run_at: string | null;
  evidence: Record<string, number>;
  harness2: { vendored: boolean; license_present: boolean; note: string };
}

export interface LearnedMemory {
  id: number;
  path: string;
  title: string;
  category: string;
  confidence: number;
  conversation_id: string | null;
  message_ids: number[];
  commit: string | null;
  status: 'active' | 'edited' | 'deleted' | 'reverted' | 'missing' | 'superseded';
  exists: boolean;
  body: string | null;
  content_hash: string | null;
  created_at: string;
  updated_at: string;
  /** Title of the chat it was learned from ("Học từ: ...", H2): "" when untitled, null when
   * the chat no longer exists. */
  conversation_title: string | null;
  /** The memory that replaced this one (v0.0.3 Đợt 5, H4). */
  superseded_by?: string | null;
  /** eve-learned (background learning) or eve-chat (asked in a chat). */
  origin?: string | null;
}

/** How the loop writes (H20 (a)): writes, sends to review, or only tries. */
export type LearnMode = 'auto' | 'suggest' | 'dry_run';
/** What the loop learns (H20 (b)). */
export type LearnKind = 'memory' | 'wiki' | 'skill' | 'agent' | 'workflow' | 'task';
export const LEARN_KINDS: LearnKind[] = ['memory', 'wiki', 'skill', 'agent', 'workflow', 'task'];
/** Kinds the loop can learn in this version; the others are shown switched off. */
export const READY_KINDS: LearnKind[] = ['memory', 'wiki', 'skill', 'agent', 'workflow', 'task'];

/** What this Brain's learning uses (H6): the owner's choice, else the server default. */
export interface LearningSettings {
  paused: boolean;
  idle_minutes: number;
  min_confidence: number;
  max_per_run: number;
  mode: LearnMode;
  kinds: Record<LearnKind, boolean>;
  /** Owner messages a chat needs before an automatic batch; Eve moves it by itself (1-4). */
  min_turns: number;
  defaults: { idle_minutes: number; min_confidence: number; max_per_run: number };
  /** The numbers the owner chose; the others follow the defaults. */
  chosen: ('idle_minutes' | 'min_confidence' | 'max_per_run')[];
  updated_at: string | null;
  updated_by: string | null;
  /** The owner's advice on what to learn, at most 12 lines (5G, H9). */
  guidance?: string;
  /** Curator (H13): on/off and when it last ran on schedule. */
  curator_on?: boolean;
  curator_at?: string | null;
  /** Learning from mistakes (H8): off by default. */
  auto_fix?: boolean;
  /** Write pages learned from the web straight into wiki/ (v0.1.2): off by default. */
  wiki_direct?: boolean;
}

export type SettingsChange = Partial<{
  guidance: string;
  curator_on: boolean;
  auto_fix: boolean;
  wiki_direct: boolean;
  paused: boolean;
  mode: LearnMode | null;
  kinds: Partial<Record<LearnKind, boolean>>;
  idle_minutes: number | null;
  min_confidence: number | null;
  max_per_run: number | null;
}>;

export interface Run {
  id: number;
  conversation_id: string;
  through_message_id: number;
  status: string;
  provider: string | null;
  candidates: number;
  written: number;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  /** Title of the chat it read, if the chat still exists. */
  conversation_title: string | null;
}

export interface Check {
  name: string;
  ok: boolean;
  detail: string;
}

export interface Report {
  ok: boolean;
  checks: Check[];
  cases: number;
  baseline_passed: number;
  candidate_passed: number;
  warnings: string[];
  harness2: { vendored: boolean; note: string };
}

export type ProposalStatus =
  | 'draft'
  | 'passed'
  | 'failed'
  | 'applied'
  | 'rejected'
  | 'rolled_back';

export interface Proposal {
  id: string;
  title: string;
  rationale: string;
  action: 'write' | 'delete';
  target_path: string;
  status: ProposalStatus;
  report: Report | null;
  created_by: string;
  created_at: string;
  tested_at: string | null;
  decided_by: string | null;
  decided_at: string | null;
  applied_commit: string | null;
  rollback_commit: string | null;
  /** The full text before and after (H4, "Xem toàn văn"); null when there is none. */
  current_text: string | null;
  proposed_text: string | null;
  diff: string;
}

export type ProposalAction = 'test' | 'approve' | 'reject' | 'rollback';

export const getStatus = () => request<LearningStatus>('GET', '/api/learning/status');
export const listMemories = (conversationId?: string) =>
  request<LearnedMemory[]>(
    'GET',
    conversationId
      ? `/api/learning/memories?conversation_id=${encodeURIComponent(conversationId)}`
      : '/api/learning/memories',
  );
/** The move of Eve's memories to the new kinds (v0.0.3 Đợt 5, N4). */
export interface Migration {
  commit: string;
  files: number;
  at: string;
  undone: boolean;
}
export const getMigration = () => request<Migration | null>('GET', '/api/learning/migration');
export const undoMigration = () => request<undefined>('POST', '/api/learning/migration/undo');
export const getSettings = () => request<LearningSettings>('GET', '/api/learning/settings');
export const patchSettings = (change: SettingsChange) =>
  request<LearningSettings>('PATCH', '/api/learning/settings', change);
export interface Metrics {
  memories: number;
  wiki: number;
  tokens: number;
  tokens_today: number;
  commits: number;
}
export interface LearnCommit {
  commit: string;
  at: string;
  run_id: number | null;
  titles: string[];
  status: string;
}
export interface LogDay {
  day: string;
  runs: number;
  written: string[];
  proposed: number;
  tried: string[];
  /** Reason -> how many were refused ("Bị chặn"). */
  blocked: Record<string, number>;
  errors: number;
  tokens: number;
}
export const getMetrics = () => request<Metrics>('GET', '/api/learning/metrics');
export const listCommits = (limit = 30) => request<LearnCommit[]>('GET', `/api/learning/commits?limit=${limit}`);
export const getLog = (days = 14) => request<LogDay[]>('GET', `/api/learning/log?days=${days}`);
export const stopLearning = () => request<{ stopped: boolean }>('POST', '/api/learning/stop');
export const undoLastRun = () =>
  request<{ run: number; undone: string[]; kept: string[] }>('POST', '/api/learning/runs/last/undo');
export const listRuns = (limit = 20) => request<Run[]>('GET', `/api/learning/runs?limit=${limit}`);
export const editMemory = (id: number, body: string, baseHash: string) =>
  request<LearnedMemory>('PUT', `/api/learning/memories/${id}`, { body, base_hash: baseHash });
export const deleteMemory = (id: number, options: { keepalive?: boolean } = {}) =>
  request<undefined>('DELETE', `/api/learning/memories/${id}`, undefined, options);
export const undoMemory = (id: number) =>
  request<{ commit: string }>('POST', `/api/learning/memories/${id}/undo`);
/** What one manual "Học thêm" run did (H6: works while learning is paused). */
export interface ExtractResult {
  conversation_id: string;
  status: 'ok' | 'empty' | 'partial' | 'error' | 'busy' | 'project_chat' | 'nothing_new' | 'unsaved';
  written: string[];
  candidates: number;
  rejected: Record<string, number>;
  error: string | null;
  proposed: string[];
}

/** One thing Eve would remember after "Học thêm", shown with a tick box (PR8b table, C1). */
export interface PreviewItem {
  index: number;
  title: string;
  category: string;
  content: string;
  confidence: number;
}
/** What "Học thêm" found. ``review``: ``items`` wait for the owner's ticks under
 * ``preview_id`` until ``expires_at``; any other status is final, nothing to choose. */
export interface PreviewResult {
  conversation_id: string;
  status: 'review' | ExtractResult['status'];
  preview_id: string | null;
  items: PreviewItem[];
  rejected: Record<string, number>;
  expires_at: string | null;
  error: string | null;
}
export const previewLearning = (conversationId: string) =>
  request<PreviewResult>('POST', `/api/learning/extract/${encodeURIComponent(conversationId)}/preview`);
/** Write the ticked suggestions; what was not ticked is not learned. */
export const keepPreview = (previewId: string, chosen: number[]) =>
  request<ExtractResult>('POST', `/api/learning/previews/${encodeURIComponent(previewId)}`, { chosen });
/** The owner closed the list: nothing is written, the chat is left as it was. */
export const cancelPreview = (previewId: string, options: { keepalive?: boolean } = {}) =>
  request<undefined>('DELETE', `/api/learning/previews/${encodeURIComponent(previewId)}`, undefined, options);
export const listProposals = () => request<Proposal[]>('GET', '/api/learning/proposals');
export const createProposal = (input: {
  title: string;
  rationale: string;
  target_path: string;
  action: 'write' | 'delete';
  body: string | null;
}) => request<Proposal>('POST', '/api/learning/proposals', input);
export const actOnProposal = (id: string, action: ProposalAction) =>
  request<Proposal>('POST', `/api/learning/proposals/${id}/${action}`);


// ---------------------------------------------------------------- 5G: Curator, H8, K5, H7
export interface CuratorRun {
  id: number;
  status: string;
  at: string;
  reason: string;
  memory: string;
  wiki_scope: string;
  wiki_reason: string;
  issues: string[];
  error: string | null;
}
export interface CuratorInfo {
  on: boolean;
  last: string | null;
  runs: CuratorRun[];
}
export const getCurator = () => request<CuratorInfo>('GET', '/api/learning/curator');
export const runCurator = () => request<Record<string, unknown>>('POST', '/api/learning/curator/run');

export interface AutoRunRow {
  id: string;
  target: string;
  kind: string;
  slug: string;
  state: string;
  verdict: string;
  error: string;
  proposal_id: string | null;
  started_at: string;
  finished_at: string | null;
  outcomes: { win: number; tie: number; loss: number } | null;
  p_value: number | null;
}
export interface AutoInfo {
  on: boolean;
  pending: number;
  mistakes: Record<string, number>;
  judged_today: number;
  runs_today: number;
  caps: { judged: number; runs: number; mistakes: number };
  runs: AutoRunRow[];
}
export const getAuto = () => request<AutoInfo>('GET', '/api/learning/auto');

export type LessonWhere = 'all' | 'dm' | 'team' | 'customers' | 'project';
export interface LessonRow {
  id: number;
  agent: string;
  agent_name: string;
  scope: string;
  where: LessonWhere;
  team_name: string;
  /** Set for a lesson of one project: the assistant uses it there only. */
  project_name?: string;
  kind: string;
  text: string;
  source: string;
  created_at: string;
}
export const listLessons = (filter: { agent?: string; where?: LessonWhere } = {}) => {
  const q = new URLSearchParams();
  if (filter.agent) q.set('agent', filter.agent);
  if (filter.where) q.set('where', filter.where);
  const qs = q.toString();
  return request<LessonRow[]>('GET', `/api/learning/lessons${qs ? `?${qs}` : ''}`);
};
export const revokeLesson = (agent: string, id: number) =>
  request<unknown>('DELETE', `/api/agents/${encodeURIComponent(agent)}/lessons/${id}`);

export interface SkillRun {
  run_id: string;
  slug: string;
  state: 'running' | 'done' | 'failed' | 'cancelled';
  created_at: number;
  finished_at: number | null;
  estimated_calls: number;
  progress: number;
  error: string;
  chosen: string | null;
  verdict: string | null;
  outcomes: { win: number; tie: number; loss: number } | null;
  p_value: number | null;
  regressions: string[] | null;
  base_pass_rate: number | null;
  candidate_pass_rate: number | null;
  chosen_text: string | null;
  applied_at: number | null;
  undone_at: number | null;
}
export interface SkillRunStatus {
  examples: { ok: true; tuning: number; qualification: number; estimated_calls: number } | { ok: false; reason: string };
  protected: boolean;
  runs: SkillRun[];
}
export const getSkillRuns = (slug: string) =>
  request<SkillRunStatus>('GET', `/api/learning/skill-runs/${encodeURIComponent(slug)}`);
export const saveSkillExamples = (slug: string, items: unknown[]) =>
  request<{ commit: string | null }>('PUT', `/api/learning/skill-runs/${encodeURIComponent(slug)}/examples`, { items });
export const startSkillRun = (slug: string) =>
  request<SkillRun>('POST', `/api/learning/skill-runs/${encodeURIComponent(slug)}`, { k: 1 });
export const actOnSkillRun = (runId: string, action: 'cancel' | 'apply' | 'undo') =>
  request<Record<string, unknown>>('POST', `/api/learning/skill-runs/run/${runId}/${action}`);

/** The daily copy of eveone.vn into the wiki (v0.1.2): off until the owner turns it on. */
export interface EveOneSync {
  on: boolean;
  job_id: string | null;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_error: string | null;
}

export const getEveOne = () => request<EveOneSync>('GET', '/api/learning/eveone');
export const setEveOne = (on: boolean) => request<EveOneSync>('PUT', '/api/learning/eveone', { on });
