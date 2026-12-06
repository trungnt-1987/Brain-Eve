// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/backup (M11 EVE-106). The server never sends paths or secrets.

import { request } from '../../api';

export type JobKind = 'backup' | 'restore_test';
export type Role = 'primary' | 'standby' | 'extra';
export type Provider = 'google_drive' | 'onedrive' | 'sftp' | 'webdav' | 'other' | 'unknown';

export interface BackupJob {
  kind: JobKind;
  actor: string;
  started_at: string;
  finished_at: string | null;
  ok: boolean | null;
  summary: string;
}

export interface Archive {
  name: string;
  size: number;
  created: string;
  /** Result of the newest restore test of this archive, or null when never tested. */
  restore_test: boolean | null;
}

export interface Target {
  role: Role;
  remote: string;
  provider: Provider;
  last_push: { at: string; ok: boolean; message: string } | null;
}

export interface BackupStatus {
  schedule: string;
  timezone: string;
  next_run: string;
  keep: number;
  remote_keep_days: number;
  last_backup: { at: string; ok: boolean; file: string | null; size: number | null; actor: string | null } | null;
  /** No good backup in the last 26 hours: the daily timer probably did not run. */
  stale: boolean;
  last_restore_test: { at: string; ok: boolean; file: string; errors: string[] } | null;
  archives: Archive[];
  targets: Target[];
  rclone_config: boolean;
  synology: 'in_development';
  running: BackupJob | null;
  last_jobs: Partial<Record<JobKind, BackupJob>>;
  wait_seconds: Record<JobKind, number>;
}

export function getBackup(background = false): Promise<BackupStatus> {
  return request<BackupStatus>('GET', '/api/backup', undefined, { background });
}

/** One job at a time, each at most once every 10 minutes (round 6, E3). */
export function startJob(kind: JobKind): Promise<BackupStatus> {
  return request<BackupStatus>('POST', `/api/backup/jobs/${kind}`);
}

/** Fresh TOTP code, then a one-time link valid for 60 seconds. */
/** A one-minute link to one archive. No code (M12, owner 03/12). */
export function offerDownload(name: string): Promise<{ url: string; expires_in: number }> {
  return request<{ url: string; expires_in: number }>(
    'POST',
    `/api/backup/archives/${encodeURIComponent(name)}/download`,
    {},
  );
}

// ---- Two-way sync with a private GitHub repository (v0.0.3 Đợt 2, 2E) ----------------------
// /api/backup/github. The token is write-only: answers only say whether one is saved.

export interface SyncConflict {
  path: string;
  winner: 'local' | 'remote';
  saved: string;
}

export interface SyncRound {
  at: number;
  summary: string;
  ok: boolean;
  pushed: boolean;
  applied: number;
  deleted: number;
  conflicts: SyncConflict[];
  restored: string[];
  created: string[];
  trashed: string[];
  media_skipped: number;
  media_bytes: number;
  warnings: string[];
  error: string;
}

export interface GitHubSyncStatus {
  repo_url: string;
  branch: string;
  enabled: boolean;
  interval_hours: number;
  sync_images: boolean;
  token_set: boolean;
  has_git: boolean;
  running: boolean;
  last: SyncRound | null;
  /** Unix seconds of the next automatic round, when it is on. */
  next_run: number | null;
  brains: { id: string; label: string; folder: string | null; synced: boolean }[];
}

export interface GitHubSyncInput {
  repo_url?: string;
  token?: string;
  branch?: string;
  enabled?: boolean;
  interval_hours?: number;
  sync_images?: boolean;
}

export const SYNC_INTERVALS = [1, 2, 3, 6, 12, 24] as const;

export function getGitHubSync(background = false): Promise<GitHubSyncStatus> {
  return request<GitHubSyncStatus>('GET', '/api/backup/github', undefined, { background });
}

export function saveGitHubSync(input: GitHubSyncInput): Promise<GitHubSyncStatus> {
  return request<GitHubSyncStatus>('PUT', '/api/backup/github', input);
}

export function testGitHubSync(): Promise<{ ok: boolean; error?: string; private?: boolean | null }> {
  return request('POST', '/api/backup/github/test', {});
}

export function runGitHubSync(): Promise<GitHubSyncStatus> {
  return request<GitHubSyncStatus>('POST', '/api/backup/github/run', {});
}

export function disconnectGitHubSync(): Promise<GitHubSyncStatus> {
  return request<GitHubSyncStatus>('DELETE', '/api/backup/github');
}
