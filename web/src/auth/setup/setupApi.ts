// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// /api/auth/setup (v0.0.3 Đợt 1, D2): first owner account with a one-time setup code.
import { request } from '../../api';

export interface SetupStatus {
  has_owner: boolean;
  code_pending: boolean;
  expires_at: string | null;
  /** Clouds this server has an app for (client ID in .env); older servers leave it out. */
  clouds?: SetupRestoreSource[];
}

export interface SetupBegin {
  secret: string;
  uri: string;
  /** SVG QR code of ``uri``, as a ``data:`` URL made by the server. */
  qr: string;
}

export function getSetupStatus(): Promise<SetupStatus> {
  return request<SetupStatus>('GET', '/api/auth/setup');
}

export function beginSetup(code: string, username: string): Promise<SetupBegin> {
  return request<SetupBegin>('POST', '/api/auth/setup/begin', { code, username });
}

/** Create the owner. ``secret`` and ``totp`` only when two-factor is turned on now (optional
 * since v0.0.3 Đợt 5, 5B); the recovery codes come back once, empty without it. */
export function finishSetup(body: {
  code: string;
  username: string;
  password: string;
  secret?: string;
  totp?: string;
}): Promise<{ recovery_codes: string[] }> {
  return request<{ recovery_codes: string[] }>('POST', '/api/auth/setup/finish', body);
}

// ---- Restore an earlier Eve before any account exists (v0.0.3 Đợt 2, 2E, design C2) -------
// /api/auth/setup/restore: setup code + recovery file, then a cloud sign-in or an archive
// already in the server's backups folder.

export type SetupRestoreSource = 'local' | 'google' | 'microsoft';

export interface SetupRestoreArchive {
  name: string;
  size: number | null;
  created: string | null;
}

export interface SetupRestoreView {
  session: string;
  source: SetupRestoreSource;
  archives?: SetupRestoreArchive[];
  signin?: {
    user_code: string;
    verification_url: string;
    qr: string;
    expires_at: number;
    status: 'pending' | 'done' | 'denied' | 'expired' | 'error';
    message: string;
    account: string;
    locations: { id: string; name: string }[];
  };
}

export function beginSetupRestore(code: string, source: SetupRestoreSource, recovery: string): Promise<SetupRestoreView> {
  return request<SetupRestoreView>('POST', '/api/auth/setup/restore/begin', { code, source, recovery });
}

export function getSetupRestore(session: string): Promise<SetupRestoreView> {
  return request<SetupRestoreView>('GET', `/api/auth/setup/restore/${encodeURIComponent(session)}`, undefined, {
    background: true,
  });
}

export function listSetupRestore(session: string, location: string): Promise<{ archives: SetupRestoreArchive[] }> {
  const query = new URLSearchParams({ location }).toString();
  return request('GET', `/api/auth/setup/restore/${encodeURIComponent(session)}/archives?${query}`);
}

export function startSetupRestore(
  session: string,
  body: { code: string; name: string; location?: string },
): Promise<{ restarting: boolean }> {
  return request('POST', `/api/auth/setup/restore/${encodeURIComponent(session)}/start`, body);
}
