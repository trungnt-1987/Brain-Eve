// Client for /api/channels (EVE-046..052). Tokens are never sent to or shown in the browser:
// they are set on the server with `eve secret set`.

import { request } from '../../api';

export interface ChannelInfo {
  id: string;
  label: string;
  available: boolean;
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
