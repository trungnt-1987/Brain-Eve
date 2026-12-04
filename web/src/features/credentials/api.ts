// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/secrets (M11 EVE-105, shared with M10 Provider AI). Values are write-only: the
// server never returns them, at most the last four characters of a long one. Setting or removing
// a value needs the password or PIN (missing: 400 secret_required; TOTP until M12).

import { request } from '../../api';

export interface SecretInfo {
  name: string;
  label: string;
  group: string;
  set: boolean;
  hint: string | null;
  updated_at: string | null;
}

const path = (name: string) => `/api/secrets/${encodeURIComponent(name)}`;

export function listSecrets(group?: string): Promise<SecretInfo[]> {
  const query = group ? `?group=${encodeURIComponent(group)}` : '';
  return request<SecretInfo[]>('GET', `/api/secrets${query}`);
}

export function setSecret(name: string, value: string, code?: string): Promise<SecretInfo> {
  return request<SecretInfo>('PUT', path(name), { value, code });
}

export function deleteSecret(name: string, code?: string): Promise<SecretInfo> {
  return request<SecretInfo>('DELETE', path(name), { code });
}

/** Several values with one TOTP code (a channel tab saves its fields together). All or nothing. */
export function setSecrets(values: Record<string, string>, code?: string): Promise<SecretInfo[]> {
  return request<SecretInfo[]>('PUT', '/api/secrets', { values, code });
}
