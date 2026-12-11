// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The GitHub connection and the repositories a chat reads (v0.1.0). The token is only ever sent
// to the server; nothing here receives it back.
import { request } from '../../api';

export interface GitHubStatus {
  connected: boolean;
  /** ``none`` (no token), ``ok``, ``rejected`` (GitHub says no) or ``unknown`` (could not check). */
  state: 'none' | 'ok' | 'rejected' | 'unknown';
  login: string | null;
  kind: 'fine-grained' | 'classic' | 'app' | null;
  backup_uses_it: boolean;
  /** Sign in with a short code: whether the button is offered, and the page that picks the
   * repositories the App may see. */
  signin?: { enabled: boolean; install_url: string | null };
}

/** What the server says about one sign-in with a short code (the device code stays there). */
export type SigninStart =
  | { status: 'pending'; user_code: string; verification_uri: string; interval: number; expires_in: number; install_url: string | null }
  | { status: 'error'; reason: string };
export type SigninPoll = { status: 'pending' } | { status: 'error'; reason: string } | ({ status: 'connected' } & GitHubStatus);

export interface GitHubRepo {
  full_name: string;
  private: boolean;
  default_branch: string;
  pushed_at: string;
  size_kb: number;
  archived: boolean;
}

export interface ChatRepo {
  id: number;
  workspace: string;
  repo: string;
  ref: string;
  private: boolean;
  files: number;
  fetched_at: string;
}

const chatBase = (id: string) => `/api/chat/conversations/${encodeURIComponent(id)}/repos`;

export function getGitHub(): Promise<GitHubStatus> {
  return request<GitHubStatus>('GET', '/api/github', undefined, { background: true });
}

export function connectGitHub(token: string, code: string): Promise<GitHubStatus> {
  return request<GitHubStatus>('PUT', '/api/github/token', { token, code });
}

export function startGitHubSignin(code: string): Promise<SigninStart> {
  return request<SigninStart>('POST', '/api/github/oauth/start', { code });
}

export function pollGitHubSignin(): Promise<SigninPoll> {
  return request<SigninPoll>('POST', '/api/github/oauth/poll', undefined, { background: true });
}

export function cancelGitHubSignin(): Promise<undefined> {
  return request<undefined>('POST', '/api/github/oauth/cancel');
}

export function disconnectGitHub(code: string): Promise<GitHubStatus> {
  return request<GitHubStatus>('POST', '/api/github/disconnect', { code });
}

export function listGitHubRepos(q: string): Promise<{ repos: GitHubRepo[] }> {
  return request('GET', `/api/github/repos?q=${encodeURIComponent(q)}`);
}

export function listChatRepos(id: string): Promise<{ repos: ChatRepo[] }> {
  return request('GET', chatBase(id), undefined, { background: true });
}

export function attachChatRepo(id: string, owner: string, name: string, ref: string): Promise<ChatRepo> {
  return request<ChatRepo>('POST', chatBase(id), { owner, name, ref });
}

export function detachChatRepo(id: string, attach: number): Promise<void> {
  return request('DELETE', `${chatBase(id)}/${attach}`);
}
