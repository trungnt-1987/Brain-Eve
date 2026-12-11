// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Truy cập từ xa (v0.0.4): the Cloudflare Tunnel run by the tunnel container. The
// token is write-only: the server only says whether one is saved.
import { request } from '../../api';

export interface RemoteAccess {
  /** The tunnel container is part of this install (Docker since v0.0.4). */
  available: boolean;
  enabled: boolean;
  mode: 'quick' | 'token';
  has_token: boolean;
  hostname: string;
  state: 'off' | 'starting' | 'connected' | 'error';
  url: string | null;
  error: string;
  /** EVE_PUBLIC_URL is set on the server: that address is used. */
  fixed_url: string | null;
}

export interface EnableRemote {
  mode: 'quick' | 'token';
  token?: string;
  hostname?: string;
  code: string;
}

export function getRemote(): Promise<RemoteAccess> {
  return request<RemoteAccess>('GET', '/api/remote-access');
}

export function enableRemote(body: EnableRemote): Promise<RemoteAccess> {
  return request<RemoteAccess>('POST', '/api/remote-access/enable', body);
}

export function disableRemote(): Promise<RemoteAccess> {
  return request<RemoteAccess>('POST', '/api/remote-access/disable');
}
