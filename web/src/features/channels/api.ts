// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/channels (EVE-046..052, M11 EVE-105). Channel tokens are set through the
// write-only secrets API (features/credentials/api.ts); this client never sees a token.

import type { TFunction } from 'i18next';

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
  /** Why the last poll failed (short, no secrets); null when polling works (v0.1.24). */
  poll_error?: string | null;
  /** The Trợ lý that answers the owner here (v0.1.2); null: Eve herself. */
  agent_slug?: string | null;
  /** Secret name -> pattern its value must match (v0.1.24, the Telegram bot token). */
  formats?: Record<string, string>;
}

export interface PairingCode {
  channel: string;
  code: string;
  expires_at: string;
}

const base = (id: string) => `/api/channels/${encodeURIComponent(id)}`;

/** The channels under their names in the page's language (the server sends the Vietnamese one). */
export function namedChannels(channels: ChannelInfo[], t: TFunction): ChannelInfo[] {
  return channels.map((c) => ({ ...c, label: t(`channels.name.${c.id}`, { defaultValue: c.label }) }));
}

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

/** Which Trợ lý answers the owner on this channel; null: Eve herself. */
export function setChannelAgent(id: string, agent: string | null): Promise<ChannelInfo> {
  return request<ChannelInfo>('PUT', `${base(id)}/agent`, { agent });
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

// -- Zalo personal accounts (M12a, like ma_nguon-mau's "Zalo Agent MCP") ----------------------

export interface ZaloAccount {
  id: string;
  /** The name the owner chose ("Tên gợi nhớ"); may be empty. */
  nickname: string;
  /** The name Zalo reports for the account after login. */
  zalo_name: string;
  /** The account Eve's Zalo channel talks through. */
  chat: boolean;
  state: 'unknown' | 'logged_out' | 'qr' | 'scanned' | 'logged_in' | 'error';
  login_running: boolean;
  qr: string | null;
  reason: string | null;
}

const zalo = '/api/channels/zalo_personal/accounts';
const one = (id: string) => `${zalo}/${encodeURIComponent(id)}`;

export function listZaloAccounts(): Promise<ZaloAccount[]> {
  return request<ZaloAccount[]>('GET', zalo);
}

/** `background`: a poll while the QR dialog is open, which must not keep Eve from locking. */
export function getZaloAccount(id: string, background = false): Promise<ZaloAccount> {
  return request<ZaloAccount>('GET', one(id), undefined, { background });
}

/** A new account and its QR login; the owner pressed "Tôi hiểu rủi ro, hiện mã QR". */
export function addZaloAccount(nickname: string): Promise<ZaloAccount> {
  return request<ZaloAccount>('POST', zalo, { nickname, accept_risk: true });
}

export function loginZaloAccount(id: string): Promise<ZaloAccount> {
  return request<ZaloAccount>('POST', `${one(id)}/login`);
}

/** Close the dialog: stop the login; an account that never logged in goes away (null). */
export function cancelZaloAccount(id: string): Promise<ZaloAccount | null> {
  return request<ZaloAccount | null>('POST', `${one(id)}/cancel`);
}

export function renameZaloAccount(id: string, nickname: string): Promise<ZaloAccount> {
  return request<ZaloAccount>('PUT', `${one(id)}/name`, { nickname });
}

export function chatWithZaloAccount(id: string): Promise<ZaloAccount> {
  return request<ZaloAccount>('POST', `${one(id)}/chat`);
}

export function removeZaloAccount(id: string): Promise<null> {
  return request<null>('DELETE', one(id));
}

// -- sign-in button (Zalo OA; v0.1.0) --------------------------------------------

/** Channels that connect with a sign-in button instead of pasted tokens. */
export const OAUTH_CHANNELS = new Set(['zalo_oa']);

export interface OAuthStatus {
  /** none, waiting (on the platform's page), ready (back with a grant) or failed. */
  status: 'none' | 'waiting' | 'ready' | 'failed';
  /** Zalo: the OA's name. */
  name: string;
  error: string;
  /** Address to paste in the platform app (null without a public HTTPS address). */
  redirect_url: string | null;
}

export interface OAuthStart {
  app_id?: string;
  app_secret?: string;
  oa_secret_key?: string;
  code: string;
}

export function startOAuth(id: string, body: OAuthStart): Promise<{ authorization_url: string }> {
  return request<{ authorization_url: string }>('POST', `${base(id)}/oauth/start`, body);
}

export function getOAuth(id: string): Promise<OAuthStatus> {
  return request<OAuthStatus>('GET', `${base(id)}/oauth`);
}

export function finishOAuth(id: string): Promise<ChannelInfo> {
  return request<ChannelInfo>('POST', `${base(id)}/oauth/finish`, {});
}

export function cancelOAuth(id: string): Promise<null> {
  return request<null>('DELETE', `${base(id)}/oauth`);
}
