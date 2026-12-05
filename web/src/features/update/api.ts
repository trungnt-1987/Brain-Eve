// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13). What the server runs and what the host updater found
// (ADR 0013). Eve itself never asks GitHub: "Kiểm tra lại" only leaves a request for the updater.
import { request } from '../../api';

export type SectionKind = 'features' | 'fixes' | 'security' | 'notes' | 'other';

export interface ReleaseItem {
  title: string;
  summary: string;
}

export interface ReleaseSection {
  kind: SectionKind;
  title: string;
  items: ReleaseItem[];
}

export interface Release {
  tag: string;
  version: string;
  commit: string;
  date: string | null;
  /** Database changes between the server's checkout and this release; null when unknown. */
  migrations: number | null;
  /** Signed with the key pinned on the server: "Cập nhật ngay" is offered only then (PR11b). */
  signed: boolean;
  sections: ReleaseSection[];
}

export interface VersionRef {
  version: string | null;
  tag: string | null;
  commit: string | null;
}

export type StepKey = 'verify' | 'code' | 'build' | 'stop' | 'backup' | 'restore' | 'start' | 'health' | 'revert';
export type StepState = 'pending' | 'running' | 'done' | 'failed' | 'skipped';
export type RunResult = 'success' | 'refused' | 'failed' | 'reverted' | 'revert_failed' | 'interrupted';

export interface RunInfo {
  id: string;
  action: 'update' | 'rollback';
  state: 'running' | 'done';
  result: RunResult | null;
  error: string | null;
  started_at: string | null;
  updated_at: string | null;
  finished_at: string | null;
  origin: VersionRef;
  target: VersionRef;
  steps: { key: StepKey; state: StepState }[];
}

export interface HistoryEntry {
  id: string;
  action: 'update' | 'rollback';
  by: string;
  requested_at: string | null;
  finished_at: string | null;
  result: RunResult;
  error: string | null;
  origin: VersionRef;
  target: VersionRef;
  migrations: number | null;
  data_restored: boolean;
  count: number;
}

export interface RollbackOffer {
  update_id: string;
  target: VersionRef;
  until: string;
  restores_data: boolean;
  backup_at: string | null;
}

/** "Cập nhật ngay" and "Quay lại bản trước" (M9 PR11b): the host's apply step. */
export interface ApplyInfo {
  installed: boolean;
  ready: boolean;
  /** Why "Cập nhật ngay" is off; null when it can be used. */
  update_blocked: string | null;
  /** Why "Quay lại bản trước" is off while an offer exists; null when it can be used. */
  rollback_blocked: string | null;
  pending: boolean;
  cooldown_until: string | null;
  run: RunInfo | null;
  history: HistoryEntry[];
  rollback: RollbackOffer | null;
  /** Warnings that never block, e.g. ``no_buildx`` (v0.0.3, K8). */
  warnings: string[];
}

export interface UpdateInfo {
  installed: boolean;
  problem: 'unreadable' | 'too_large' | null;
  running: Running;
  checked_at: string | null;
  check_ok: boolean | null;
  check_error: string | null;
  latest: Release | null;
  available: boolean;
  newer: Release[];
  earlier: Release[];
  /** The server is further behind than the list goes: older new versions are left out. */
  more_newer: boolean;
  pending_check: boolean;
  can_check: boolean;
  apply: ApplyInfo;
}

/** The server that answers: its version, the commit it was built from and when. */
export interface Running {
  version: string;
  commit: string | null;
  built_at: string | null;
  tag: string | null;
}

export interface UpdateBrief {
  available: boolean;
  version: string | null;
  /** Null until the server answered (or for anyone but the owner). */
  running: Running | null;
}

/** ``background``: a poll of the page, not something the owner did (no activity, review N9). */
export function getUpdate(background = false): Promise<UpdateInfo> {
  return request<UpdateInfo>('GET', '/api/system/update', undefined, background ? { background: true } : undefined);
}

export function getUpdateBrief(): Promise<UpdateBrief> {
  return request<UpdateBrief>('GET', '/api/system/update/brief', undefined, { background: true });
}

export function checkAgain(): Promise<{ id: string; made: boolean }> {
  return request<{ id: string; made: boolean }>('POST', '/api/system/update/check');
}

/** "Cập nhật ngay" to the newest release the page shows (no TOTP code, Trung 28/11/2026). */
export function applyUpdate(tag: string, commit: string): Promise<{ id: string }> {
  return request<{ id: string }>('POST', '/api/system/update/apply', { tag, commit });
}

/** "Quay lại bản trước" within 7 days of an update; needs a fresh TOTP code. */
export function rollbackUpdate(updateId: string, code: string): Promise<{ id: string }> {
  return request<{ id: string }>('POST', '/api/system/update/rollback', { update_id: updateId, code });
}

/** Fired after the Update page learned something new, so the menu's red dot follows at once. */
export const UPDATE_EVENT = 'eve-update-changed';

export function announceUpdate(brief: UpdateBrief): void {
  window.dispatchEvent(new CustomEvent<UpdateBrief>(UPDATE_EVENT, { detail: brief }));
}
