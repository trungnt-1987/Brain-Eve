// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/google (v0.1.3). The client secret is write-only and no token ever arrives here.

import { request } from '../../api';

export interface GoogleAccount {
  email: string;
  services: string[];
  /** Services for which a box was left unticked on Google's page. */
  partial: string[];
  connected_at: string;
  expired: boolean;
}

export interface GoogleStatus {
  redirect_url: string | null;
  client_id: string | null;
  services: { id: string; product: string }[];
  accounts: GoogleAccount[];
  tools: number;
  errors: { service: string; message: string }[];
}

export interface GoogleSignin {
  status: 'none' | 'waiting' | 'ready' | 'failed';
  email: string;
  error: string;
}

export interface GoogleStart {
  client_id?: string;
  client_secret?: string;
  services: string[];
  email?: string;
  code: string;
}

export const getGoogle = () => request<GoogleStatus>('GET', '/api/google');
export const getGoogleSignin = () => request<GoogleSignin>('GET', '/api/google/signin');
export const startGoogle = (body: GoogleStart) =>
  request<{ authorization_url: string }>('POST', '/api/google/signin', body);
export const finishGoogle = () => request<GoogleStatus>('POST', '/api/google/signin/finish');
export const cancelGoogle = () => request<null>('DELETE', '/api/google/signin');
export const disconnectGoogle = (email: string, code: string) =>
  request<GoogleStatus>('POST', '/api/google/disconnect', { email, code });
