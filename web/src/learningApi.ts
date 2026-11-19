// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
// Client for /api/learning (self-learning Level 1 and improvement proposals).
import { request } from './api';

export interface LearningStatus {
  enabled: boolean;
  level: number;
  vault_is_git: boolean;
  engine: string | null;
  idle_minutes: number;
  min_confidence: number;
  memories: number;
  runs: number;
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
  status: 'active' | 'edited' | 'deleted' | 'reverted' | 'missing';
  exists: boolean;
  body: string | null;
  content_hash: string | null;
  created_at: string;
  updated_at: string;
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
  applied_commit: string | null;
  diff: string;
}

export type ProposalAction = 'test' | 'approve' | 'reject' | 'rollback';

export const getStatus = () => request<LearningStatus>('GET', '/api/learning/status');
export const listMemories = () => request<LearnedMemory[]>('GET', '/api/learning/memories');
export const editMemory = (id: number, body: string, baseHash: string) =>
  request<LearnedMemory>('PUT', `/api/learning/memories/${id}`, { body, base_hash: baseHash });
export const deleteMemory = (id: number) =>
  request<undefined>('DELETE', `/api/learning/memories/${id}`);
export const undoMemory = (id: number) =>
  request<{ commit: string }>('POST', `/api/learning/memories/${id}/undo`);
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
