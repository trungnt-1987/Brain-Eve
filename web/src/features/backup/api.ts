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
  /** A command-line backup (the host's eve-backup.timer) succeeded in the last 7 days. Older
   * servers do not send it: treat that as a timer, as before. */
  timer_seen?: boolean;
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

// ---- One-click cloud backup and restoring (v0.0.3 Đợt 2, 2E, design A1-D2) -----------------
// /api/backup/cloud and /api/backup/restore. Tokens and keys never come back to the browser,
// except the recovery file the owner asks for (password + TOTP).

export type CloudProvider = 'google' | 'microsoft';

export interface CloudTarget {
  provider: CloudProvider;
  label: string;
  role: 'primary' | 'standby';
  /** This Eve has an app (client ID) for this cloud. */
  available: boolean;
  connected: boolean;
  account: string;
  folder: string;
  link: string;
  connected_at: number | null;
  needs_login: boolean;
  /** The cloud refuses this server's own app (wrong client secret or ID). */
  client_bad?: boolean;
  /** Where the app comes from: entered here ("ui"), the server's .env ("env") or none. */
  client_source?: 'ui' | 'env' | '';
  /** The Client ID of the Google app (never the secret). */
  client_id?: string;
  encrypted: boolean;
}

export interface SignIn {
  id: string;
  provider: CloudProvider;
  purpose: 'connect' | 'restore';
  user_code: string;
  verification_url: string;
  /** SVG QR code of the link, as a ``data:`` URL. */
  qr: string;
  expires_at: number;
  status: 'pending' | 'done' | 'denied' | 'expired' | 'error';
  message: string;
  account: string;
  locations: { id: string; name: string }[];
}

export interface RestoreInfo {
  stamp: string;
  archive: string;
  keys: boolean;
  brains: number;
  actor: string;
  source: string;
  at: string;
  old_data?: string;
}

export interface CloudStatus {
  targets: CloudTarget[];
  encrypt: boolean;
  schedule: { enabled: boolean; time: string };
  next_run: string | null;
  key: { created: boolean; downloaded_at: number | null; confirmed: boolean; stale_brains: number };
  flows: SignIn[];
  restore_pending: RestoreInfo | null;
  restore_done: RestoreInfo | null;
}

export interface CloudArchive {
  name: string;
  size: number;
  created: string;
}

export function getCloud(background = false): Promise<CloudStatus> {
  return request<CloudStatus>('GET', '/api/backup/cloud', undefined, { background });
}

/** The recovery code in groups (password + TOTP). */
export function showRecoveryCode(secret: string, totp: string): Promise<{ code: string }> {
  return request<{ code: string }>('POST', '/api/backup/cloud/key/code', { secret, totp });
}

/** The recovery file, base64 (password + TOTP). */
export function getRecoveryFile(secret: string, totp: string): Promise<{ name: string; content: string }> {
  return request<{ name: string; content: string }>('POST', '/api/backup/cloud/key/file', { secret, totp });
}

export function confirmRecoveryCode(code: string): Promise<CloudStatus> {
  return request<CloudStatus>('POST', '/api/backup/cloud/key/confirm', { code });
}

export function saveCloudSchedule(enabled: boolean, time: string): Promise<CloudStatus> {
  return request<CloudStatus>('PUT', '/api/backup/cloud/schedule', { enabled, time });
}

export function setCloudEncrypt(on: boolean, totp?: string, acceptRisk = false): Promise<CloudStatus> {
  return request<CloudStatus>('POST', '/api/backup/cloud/encrypt', { on, totp, accept_risk: acceptRisk });
}

export function connectCloud(provider: CloudProvider, totp: string, folder = ''): Promise<SignIn> {
  return request<SignIn>('POST', `/api/backup/cloud/${provider}/connect`, { totp, folder });
}

export function getSignIn(id: string): Promise<SignIn> {
  return request<SignIn>('GET', `/api/backup/cloud/flows/${encodeURIComponent(id)}`, undefined, {
    background: true,
  });
}

export function cancelSignIn(id: string): Promise<undefined> {
  return request<undefined>('DELETE', `/api/backup/cloud/flows/${encodeURIComponent(id)}`);
}

export function setGoogleApp(
  clientId: string,
  clientSecret: string,
  secret: string,
): Promise<CloudStatus> {
  return request<CloudStatus>('PUT', '/api/backup/cloud/google/client', {
    client_id: clientId,
    client_secret: clientSecret,
    secret,
  });
}

export function clearGoogleApp(secret: string): Promise<CloudStatus> {
  return request<CloudStatus>('DELETE', '/api/backup/cloud/google/client', { secret });
}

export function disconnectCloud(provider: CloudProvider, totp: string): Promise<CloudStatus> {
  return request<CloudStatus>('POST', `/api/backup/cloud/${provider}/disconnect`, { totp });
}

export function listCloudArchives(provider: CloudProvider): Promise<{ archives: CloudArchive[] }> {
  return request<{ archives: CloudArchive[] }>('GET', `/api/backup/cloud/${provider}/archives`);
}

export type RestoreSource = 'local' | CloudProvider;

/** Stage an archive and restart the server (TOTP; the recovery file only from another machine). */
export function startRestore(body: {
  source: RestoreSource;
  name: string;
  totp: string;
  recovery?: string;
}): Promise<{ restarting: boolean } & RestoreInfo> {
  return request('POST', '/api/backup/restore', body);
}

export function undoRestore(totp: string): Promise<{ restarting: boolean }> {
  return request('POST', '/api/backup/restore/undo', { totp });
}

/** Read a picked file as base64 (the recovery file goes to the server this way). */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result ?? '');
      resolve(url.slice(url.indexOf(',') + 1));
    };
    reader.onerror = () => reject(reader.error ?? new Error('read failed'));
    reader.readAsDataURL(file);
  });
}

/** Save base64 content as a file in the browser. */
export function saveBase64(name: string, content: string, type = 'application/json'): void {
  const bytes = Uint8Array.from(atob(content), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** After a restore starts: wait until the server answers again, then reload the app. */
export async function waitForRestart(maxSeconds = 180): Promise<boolean> {
  const started = Date.now();
  await new Promise((r) => window.setTimeout(r, 4000));
  while (Date.now() - started < maxSeconds * 1000) {
    try {
      const res = await fetch('/api/health', { cache: 'no-store' });
      if (res.ok) return true;
    } catch {
      // Still restarting.
    }
    await new Promise((r) => window.setTimeout(r, 2000));
  }
  return false;
}
