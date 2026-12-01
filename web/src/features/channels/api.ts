// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/channels (EVE-046..052, M11 EVE-105). Channel tokens are set through the
// write-only secrets API (features/credentials/api.ts); this client never sees a token.

import { request } from '../../api';

export interface ChannelInfo {
  id: string;
  label: string;
  available: boolean;
  unavailable_reason: string;
  enabled: boolean;
  auto_webhook: boolean;
  /** Eve fetches messages itself (no public address): no webhook needed. */
  polling: boolean;
  can_check: boolean;
  needs_risk_ack: boolean;
  /** Full secret names the channel needs, such as channel.telegram.bot_token. */
  secrets: string[];
  missing_secrets: string[];
  /** Auto-webhook channels: whether Eve registered a webhook for the current token. */
  webhook_set: boolean | null;
  owner_bound: boolean;
  owner_label: string | null;
  pairing_active: boolean;
  webhook_path: string;
  webhook_url: string | null;
  received_count: number;
  rejected_count: number;
  last_received_at: string | null;
  /** Long polls that failed in a row; 0 when polling works or is not used. */
  poll_failures?: number;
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

/** `acceptRisk`: the owner ticked "I understand the risk" (Zalo personal, round 6 D3). */
export function setChannelEnabled(id: string, enabled: boolean, acceptRisk = false): Promise<ChannelInfo> {
  return request<ChannelInfo>('PUT', `${base(id)}/enabled`, { enabled, accept_risk: acceptRisk });
}

/** Ask the platform which bot the stored token belongs to (Telegram, Zalo Bot). */
export function checkChannel(id: string): Promise<{ channel: string; account: string }> {
  return request<{ channel: string; account: string }>('POST', `${base(id)}/check`);
}

/** One-time /pair code, 10 minutes. No TOTP here (owner decision, M11 26/11). */
export function startPairing(id: string): Promise<PairingCode> {
  return request<PairingCode>('POST', `${base(id)}/pairing`);
}

/** "Gửi test": a short message to the paired owner account (channel on and paired). */
export function sendTest(id: string): Promise<null> {
  return request<null>('POST', `${base(id)}/test`);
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
