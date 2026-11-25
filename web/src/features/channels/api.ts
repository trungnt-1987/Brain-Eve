// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/channels (EVE-046..052). Tokens are never sent to or shown in the browser:
// they are set on the server with `eve secret set`.

import { request } from '../../api';

export interface ChannelInfo {
  id: string;
  label: string;
  available: boolean;
  unavailable_reason: string;
  enabled: boolean;
  auto_webhook: boolean;
  missing_secrets: string[];
  owner_bound: boolean;
  owner_label: string | null;
  pairing_active: boolean;
  webhook_path: string;
  webhook_url: string | null;
  received_count: number;
  rejected_count: number;
  last_received_at: string | null;
}

export interface PairingCode {
  channel: string;
  code: string;
  expires_at: string;
}

const base = (id: string) => `/api/channels/${encodeURIComponent(id)}`;

export function listChannels(): Promise<ChannelInfo[]> {
  return request<ChannelInfo[]>('GET', '/api/channels');
}

export function setChannelEnabled(id: string, enabled: boolean): Promise<ChannelInfo> {
  return request<ChannelInfo>('PUT', `${base(id)}/enabled`, { enabled });
}

export function startPairing(id: string): Promise<PairingCode> {
  return request<PairingCode>('POST', `${base(id)}/pairing`);
}

export function unpairChannel(id: string): Promise<ChannelInfo> {
  return request<ChannelInfo>('DELETE', `${base(id)}/owner`);
}

export function registerWebhook(id: string): Promise<ChannelInfo> {
  return request<ChannelInfo>('POST', `${base(id)}/webhook`);
}

export function rotatePath(id: string): Promise<ChannelInfo> {
  return request<ChannelInfo>('POST', `${base(id)}/rotate-path`);
}

export interface ChannelSession {
  state: 'unknown' | 'logged_out' | 'qr' | 'scanned' | 'logged_in';
  qr?: string | null;
  reason?: string | null;
  display_name?: string | null;
  updated_at: string | null;
}

/** `background`: a poll while the QR login runs, which must not keep Eve from locking. */
export function getSession(id: string, background = false): Promise<ChannelSession> {
  return request<ChannelSession>('GET', `${base(id)}/session`, undefined, { background });
}

export function loginChannel(id: string): Promise<ChannelSession> {
  return request<ChannelSession>('POST', `${base(id)}/login`);
}

export function logoutChannel(id: string): Promise<ChannelSession> {
  return request<ChannelSession>('POST', `${base(id)}/logout`);
}
