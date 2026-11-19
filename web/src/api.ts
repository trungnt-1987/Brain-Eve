// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
// Minimal client for the Eve API. Cookies are HttpOnly and same-origin; state-changing
// requests carry the per-session CSRF token returned by /api/auth/login and /session.

export interface SessionInfo {
  username: string;
  role: string;
  csrf_token: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryAfter: number | null;

  constructor(status: number, code: string, message: string, retryAfter: number | null) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken;
  const response = await fetch(path, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let code = 'http_error';
    let message = response.statusText;
    try {
      const data = (await response.json()) as { error?: { code?: string; message?: string } };
      code = data.error?.code ?? code;
      message = data.error?.message ?? message;
    } catch {
      // body was not JSON; keep the defaults
    }
    const retry = response.headers.get('Retry-After');
    throw new ApiError(response.status, code, message, retry ? Number(retry) : null);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function getSession(): Promise<SessionInfo | null> {
  try {
    const info = await request<SessionInfo>('GET', '/api/auth/session');
    setCsrfToken(info.csrf_token);
    return info;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export async function login(username: string, password: string, totp: string): Promise<SessionInfo> {
  const info = await request<SessionInfo>('POST', '/api/auth/login', { username, password, totp });
  setCsrfToken(info.csrf_token);
  return info;
}

export async function logout(): Promise<void> {
  try {
    await request<undefined>('POST', '/api/auth/logout');
  } finally {
    setCsrfToken(null);
  }
}
