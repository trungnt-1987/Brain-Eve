// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// /api/auth/setup (v0.0.3 Đợt 1, D2): first owner account with a one-time setup code.
import { request } from '../../api';

export interface SetupStatus {
  has_owner: boolean;
  code_pending: boolean;
  expires_at: string | null;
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

export function finishSetup(body: {
  code: string;
  username: string;
  password: string;
  secret: string;
  totp: string;
}): Promise<undefined> {
  return request<undefined>('POST', '/api/auth/setup/finish', body);
}
