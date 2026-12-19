// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Calls of Cài đặt > Tài khoản và bảo mật and Giới thiệu (M9 PR9, round 12 S3 to S7).
import { ApiError, brainPath, request, requestBytes, setCsrfToken, type SessionInfo } from '../../api';

export interface PasswordResult extends SessionInfo {
  sessions_ended: number;
}

/** Change the password. The server signs every other device out and gives this one a new
 * cookie value and CSRF token, which the next requests use. */
export async function changePassword(current: string, next: string, totp: string): Promise<PasswordResult> {
  const result = await request<PasswordResult>('POST', '/api/auth/password', {
    current_password: current,
    new_password: next,
    totp,
  });
  setCsrfToken(result.csrf_token);
  return result;
}

/** Save the name shown for the account; empty goes back to the sign-in name (M12 D2-31). */
export function saveProfile(displayName: string): Promise<SessionInfo> {
  return request<SessionInfo>('PUT', '/api/auth/profile', { display_name: displayName });
}

/** Store a new profile picture: a square PNG made in the browser (avatarImage.ts). */
/** The user profile every Brain reads (v0.0.3 Đợt 5, H16). */
export interface About {
  about: string;
  max: number;
}
export const getAbout = () => request<About>('GET', '/api/auth/about');
export const saveAbout = (about: string) => request<About>('PUT', '/api/auth/about', { about });

export function uploadAvatar(png: Blob): Promise<SessionInfo> {
  return requestBytes<SessionInfo>('PUT', '/api/auth/avatar', png, undefined, 'image/png');
}

/** Go back to the letter avatar. */
export function removeAvatar(): Promise<SessionInfo> {
  return request<SessionInfo>('DELETE', '/api/auth/avatar');
}

export type DeviceKind = 'phone' | 'tablet' | 'desktop' | 'unknown';

export interface SignedInDevice {
  ref: string;
  current: boolean;
  device: { browser: string | null; os: string | null; kind: DeviceKind };
  ip: string | null;
  created_at: string;
  authenticated_at: string | null;
  last_seen_at: string;
  expires_at: string;
  locked: boolean;
  /** Signed in at the same time as this device or later: signing it out needs a code. */
  needs_code: boolean;
}

export interface DeviceList {
  /** Devices signed in at once; one more sign-in signs out the one signed in longest ago. */
  limit: number;
  sessions: SignedInDevice[];
}

export function listDevices(): Promise<DeviceList> {
  return request<DeviceList>('GET', '/api/auth/sessions');
}

/** Sign one other device out. A device that signed in after this one needs a fresh
 * two-factor code (Trung 28/11), so a stolen older session cannot keep signing the owner out. */
export function signOutDevice(ref: string, totp: string | null): Promise<void> {
  return request<undefined>('POST', `/api/auth/sessions/${encodeURIComponent(ref)}/end`, totp ? { totp } : {});
}

export async function signOutOtherDevices(totp: string | null): Promise<number> {
  return (await request<{ ended: number }>('POST', '/api/auth/sessions/end-others', totp ? { totp } : {})).ended;
}

export type LogCategory = 'login' | 'account' | 'data' | 'settings';
export type LogOutcome = 'ok' | 'denied';
export const LOG_CATEGORIES: readonly LogCategory[] = ['login', 'account', 'data', 'settings'];
export const LOG_DAYS = [7, 30, 90] as const;

export interface LogEntry {
  id: number;
  ts: string;
  action: string;
  category: LogCategory;
  outcome: string;
  ok: boolean;
  actor: string | null;
  target: string | null;
  ip: string | null;
  brain_id: string | null;
  brain: string | null;
  details: Record<string, unknown> | null;
}

export interface LogPage {
  entries: LogEntry[];
  next_before: number | null;
}

export interface LogFilter {
  days: number;
  category: LogCategory | null;
  outcome: LogOutcome | null;
  /** Only the events that matter for security (Trung 28/11); on by default. */
  important: boolean;
}

function logQuery(filter: LogFilter, extra: Record<string, string> = {}): string {
  const params = new URLSearchParams({ days: String(filter.days), ...extra });
  if (filter.category) params.set('category', filter.category);
  if (filter.outcome) params.set('outcome', filter.outcome);
  if (filter.important) params.set('important', 'true');
  return params.toString();
}

/** The page shows at most this many events; older ones are in the CSV file. */
export const LOG_PAGE_MAX = 30;

export function getSecurityLog(filter: LogFilter, before: number | null = null): Promise<LogPage> {
  const extra: Record<string, string> = { limit: String(LOG_PAGE_MAX) };
  if (before !== null) extra.before = String(before);
  return request<LogPage>('GET', `/api/auth/security-log?${logQuery(filter, extra)}`);
}

/** Fetch the CSV and hand it to the browser as a file (a plain link would let download
 * managers grab the address without the session cookie). */
export async function downloadSecurityLog(filter: LogFilter): Promise<void> {
  const response = await fetch(brainPath(`/api/auth/security-log.csv?${logQuery(filter)}`), {
    credentials: 'same-origin',
    headers: { Accept: 'text/csv' },
  });
  if (!response.ok) throw new ApiError(response.status, 'http_error', response.statusText || `HTTP ${response.status}`, null);
  const blob = await response.blob();
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'eve-nhat-ky-bao-mat.csv';
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Cài đặt > Giới thiệu (v0.1.16): the version and the release (build) date, any account. */
export interface AppVersion {
  version: string;
  released_at: string | null;
}

export function getAppVersion(): Promise<AppVersion> {
  return request<AppVersion>('GET', '/api/system/version');
}
