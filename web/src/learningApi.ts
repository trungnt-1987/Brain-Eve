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
export const READY_KINDS: LearnKind[] = ['memory', 'wiki'];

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
}

export type SettingsChange = Partial<{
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
