// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A working folder for a chat and the undo of what Eve changed in it (v0.1.0). The server
// never sends a folder's real path: a folder is a root's position plus a path inside it.
import { type Conversation, request } from '../api';

export interface WorkListing {
  enabled: boolean;
  roots: string[];
  root: number;
  path: string;
  folders: string[];
  /** False when Eve cannot write into this folder (wrong permissions on the server). */
  writable: boolean;
}

export interface WorkFolder {
  name: string;
  exists: boolean;
}

export interface WorkChange {
  id: number;
  path: string;
  kind: 'create' | 'modify' | 'delete';
  at: string;
  undone: boolean;
}

const base = (id: string) => `/api/chat/conversations/${encodeURIComponent(id)}`;

export function listWorkFolders(root: number, path: string): Promise<WorkListing> {
  const query = `?root=${root}&path=${encodeURIComponent(path)}`;
  return request<WorkListing>('GET', `/api/chat/work-folders${query}`);
}

export function getWorkFolder(id: string): Promise<{ folder: WorkFolder | null; enabled: boolean }> {
  return request('GET', `${base(id)}/work-folder`, undefined, { background: true });
}

/** A new empty folder inside the one being browsed; gives its path under the root. */
export function makeWorkFolder(root: number, path: string, name: string): Promise<{ path: string }> {
  return request('POST', '/api/chat/work-folders', { root, path, name });
}

export function pinWorkFolder(id: string, root: number, path: string): Promise<{ folder: WorkFolder }> {
  return request('PUT', `${base(id)}/work-folder`, { root, path });
}

export function unpinWorkFolder(id: string): Promise<void> {
  return request('DELETE', `${base(id)}/work-folder`);
}

export function listWorkChanges(id: string): Promise<{ changes: WorkChange[] }> {
  return request('GET', `${base(id)}/changes`);
}

export function undoWorkChange(id: string, change: number): Promise<void> {
  return request('POST', `${base(id)}/changes/${change}/undo`);
}

/** An empty chat, so a folder can be pinned before the first question (v0.1.0). */
export function createEmptyChat(provider: string | null, model: string, projectId?: string): Promise<Conversation> {
  return request<Conversation>('POST', '/api/chat/conversations', {
    provider: provider || null,
    model: model || null,
    title: '',
    ...(projectId ? { project_id: projectId } : {}),
  });
}
