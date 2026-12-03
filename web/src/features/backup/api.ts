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
