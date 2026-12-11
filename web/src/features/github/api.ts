// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The GitHub connection and the repositories a chat reads (v0.4.0). The token is only ever sent
// to the server; nothing here receives it back.
import { request } from '../../api';

export interface GitHubStatus {
  connected: boolean;
  /** ``none`` (no token), ``ok``, ``rejected`` (GitHub says no) or ``unknown`` (could not check). */
  state: 'none' | 'ok' | 'rejected' | 'unknown';
  login: string | null;
  kind: 'fine-grained' | 'classic' | 'app' | null;
  backup_uses_it: boolean;
}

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
  return request<void>('DELETE', `${chatBase(id)}/${attach}`);
}
