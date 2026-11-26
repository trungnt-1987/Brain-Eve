// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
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
  /** `error.details` from the API envelope, e.g. limits used to fill a translated message. */
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    retryAfter: number | null,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
    this.details = details;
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
    let details: Record<string, unknown> = {};
    try {
      const data = (await response.json()) as {
        error?: { code?: string; message?: string; details?: Record<string, unknown> };
      };
      code = data.error?.code ?? code;
      message = data.error?.message ?? message;
      details = data.error?.details ?? details;
    } catch {
      // body was not JSON; keep the defaults
    }
    const retry = response.headers.get('Retry-After');
    throw new ApiError(response.status, code, message, retry ? Number(retry) : null, details);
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

// ---- Engines and chat (M2) ------------------------------------------------------------

export interface EngineInfo {
  id: string;
  label: string;
  default_model: string;
  context_window: number;
  supports_tools: boolean;
  offline: boolean;
  configured: boolean;
  note: string | null;
}

export interface EngineList {
  default: string;
  engines: EngineInfo[];
}

export interface Conversation {
  id: string;
  title: string;
  engine: string;
  model: string | null;
  has_summary: boolean;
  /** The project the chat belongs to (EVE-095), or null. */
  project_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  engine: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  tokens_estimated: boolean;
  status: 'complete' | 'cancelled' | 'error';
  /** Project chats: the documents used and memories saved; failed answers: the error code. */
  meta?: {
    sources?: { document_id: string; name: string; kind: 'file' | 'note'; parts: number[] }[];
    memories?: { status: 'saved' | 'proposed'; id: string; text: string }[];
    /** Failed answers: the error code, e.g. "engine_unavailable". */
    error?: string;
  } | null;
  created_at: string;
}

export interface SearchHit {
  message_id: number;
  conversation_id: string;
  conversation_title: string;
  role: string;
  snippet: { text: string; match: boolean }[];
  created_at: string;
  project_id?: string | null;
}

export function listEngines(): Promise<EngineList> {
  return request<EngineList>('GET', '/api/engines');
}

/** Chats outside every project (project chats are listed on the project's page). */
export function listConversations(): Promise<Conversation[]> {
  return request<Conversation[]>('GET', '/api/chat/conversations?outside_projects=true');
}

export function listMessages(conversationId: string): Promise<ChatMessage[]> {
  return request<ChatMessage[]>(
    'GET',
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
  );
}

export function updateConversation(
  conversationId: string,
  patch: { title?: string; engine?: string; model?: string },
): Promise<Conversation> {
  return request<Conversation>(
    'PATCH',
    `/api/chat/conversations/${encodeURIComponent(conversationId)}`,
    patch,
  );
}

export function deleteConversation(conversationId: string): Promise<void> {
  return request<undefined>('DELETE', `/api/chat/conversations/${encodeURIComponent(conversationId)}`);
}

export function searchMessages(query: string): Promise<SearchHit[]> {
  return request<SearchHit[]>('GET', `/api/chat/search?q=${encodeURIComponent(query)}`);
}

export function currentCsrfToken(): string | null {
  return csrfToken;
}
