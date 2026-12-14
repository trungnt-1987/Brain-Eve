// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/meta (v0.1.3). The app secret is write-only and no token ever arrives here.

import { request } from '../../api';

export type CommentMode = 'off' | 'inbox' | 'reply';

export interface MetaPage {
  id: string;
  name: string;
  instagram_name: string;
  has_instagram: boolean;
  connected_at: string;
  comments: CommentMode;
  private_reply: boolean;
  instagram: boolean;
  /** Who answers on this Page: the owner's own chat, a Chatbot, or nobody yet. */
  use: '' | 'owner' | 'chatbot';
  bot: string;
  account_id: string;
}

export interface MetaStatus {
  redirect_url: string | null;
  privacy_url: string | null;
  app_id: string | null;
  pages: MetaPage[];
}

export interface MetaSignin {
  status: 'none' | 'waiting' | 'ready' | 'failed';
  pages: { id: string; name: string; instagram: string }[];
  error: string;
}

/** One line of the check: ok, broken (false) or an extra that is missing (null). */
export interface MetaCheck {
  id: string;
  ok: boolean | null;
  detail: string;
  repair: boolean;
}

export interface MetaStart {
  app_id?: string;
  app_secret?: string;
  basic: boolean;
  code: string;
}

export interface MetaOptions {
  comments?: CommentMode;
  private_reply?: boolean;
  instagram?: boolean;
}

export const getMeta = () => request<MetaStatus>('GET', '/api/meta');
export const getMetaSignin = () => request<MetaSignin>('GET', '/api/meta/signin');
export const startMeta = (body: MetaStart) =>
  request<{ authorization_url: string }>('POST', '/api/meta/signin', body);
export const finishMeta = (page_ids: string[]) =>
  request<MetaStatus>('POST', '/api/meta/signin/finish', { page_ids });
export const cancelMeta = () => request<null>('DELETE', '/api/meta/signin');
export const setMetaOptions = (page_id: string, options: MetaOptions) =>
  request<MetaStatus>('POST', '/api/meta/pages/options', { page_id, ...options });
export const assignMetaPage = (page_id: string, use: 'owner' | 'chatbot', label = '') =>
  request<MetaStatus>('POST', '/api/meta/pages/use', { page_id, use, label });
export const checkMeta = (page_id: string) =>
  request<MetaCheck[]>('POST', '/api/meta/pages/check', { page_id });
export const repairMeta = (page_id: string) =>
  request<MetaCheck[]>('POST', '/api/meta/pages/repair', { page_id });
export const disconnectMeta = (page_id: string, code: string) =>
  request<MetaStatus>('POST', '/api/meta/pages/disconnect', { page_id, code });

// -- Threads: its own sign-in, its own app id and secret ----------------------------------------

export interface ThreadsAccount {
  id: string;
  username: string;
  app_id: string;
  connected_at: string;
  comments: CommentMode;
  /** The Chatbot that answers; empty when none is assigned. */
  bot: string;
}

export interface ThreadsStatus {
  redirect_url: string | null;
  uninstall_url: string | null;
  delete_url: string | null;
  webhook_url: string | null;
  verify_token: string;
  accounts: ThreadsAccount[];
}

export interface ThreadsSignin {
  status: 'none' | 'waiting' | 'ready' | 'failed';
  username: string;
  error: string;
}

export const getThreads = () => request<ThreadsStatus>('GET', '/api/meta/threads');
export const getThreadsSignin = () => request<ThreadsSignin>('GET', '/api/meta/threads/signin');
export const startThreads = (body: { app_id: string; app_secret: string; code: string }) =>
  request<{ authorization_url: string }>('POST', '/api/meta/threads/signin', body);
export const finishThreads = () =>
  request<ThreadsStatus>('POST', '/api/meta/threads/signin/finish');
export const cancelThreads = () => request<null>('DELETE', '/api/meta/threads/signin');
export const setThreadsComments = (account_id: string, comments: CommentMode) =>
  request<ThreadsStatus>('POST', '/api/meta/threads/options', { account_id, comments });
export const checkThreads = (account_id: string) =>
  request<MetaCheck[]>('POST', '/api/meta/threads/check', { account_id });
export const disconnectThreads = (account_id: string, code: string) =>
  request<ThreadsStatus>('POST', '/api/meta/threads/disconnect', { account_id, code });
