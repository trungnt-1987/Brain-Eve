// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/brain (Second Brain vault).
import { brainPath, request } from './api';
import type { IndexNote } from './notes/dataview';

export interface NoteSummary {
  path: string;
  title: string;
  folder: string;
  tags: string[];
  /** When the file last changed (only in the list). */
  modified_at?: string | null;
}

export interface Note extends NoteSummary {
  frontmatter: Record<string, unknown>;
  body: string;
  links: string[];
  backlinks: string[];
  content_hash: string;
}

export interface SearchHit {
  path: string;
  title: string;
  score: number;
  snippet: string;
}

export interface GraphNode {
  id: string;
  title: string;
  folder: string;
  tags: string[];
  missing: boolean;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: { source: string; target: string }[];
}

const enc = (path: string) => path.split('/').map(encodeURIComponent).join('/');

export const listNotes = () => request<NoteSummary[]>('GET', '/api/brain/notes');
export const readNote = (path: string) => request<Note>('GET', `/api/brain/notes/${enc(path)}`);
export const searchNotes = (q: string) =>
  request<SearchHit[]>('GET', `/api/brain/search?q=${encodeURIComponent(q)}`);
export const getGraph = () => request<GraphData>('GET', '/api/brain/graph');
/** When each note came into the brain (unix seconds), for the graph timelapse. */
export const getGraphTimeline = () => request<Record<string, number>>('GET', '/api/brain/graph/timeline');
/** Deletes a note; ``commit`` is what "Hoàn tác" undoes (null: the Brain keeps no history). */
export const deleteNote = (path: string) =>
  request<{ commit: string | null } | undefined>('DELETE', `/api/brain/notes/${enc(path)}`);
export const revertCommit = (sha: string) => request<{ commit: string }>('POST', '/api/brain/revert', { sha });
export interface SaveOptions {
  /** A save from the note editor: the server folds an editing session into one commit. */
  session?: boolean;
  /** "Restore this version": the commit the text came from (named in the history). */
  restoredFrom?: string;
  /** "New note": the server refuses (409) instead of replacing a note that exists. */
  create?: boolean;
}

export interface Saved {
  note: Note;
  commit: string | null;
  /** Folded into the editing session's commit. */
  merged?: boolean;
}

export const saveNote = (
  path: string,
  body: string,
  frontmatter: Record<string, unknown>,
  baseHash: string | null,
  options: SaveOptions = {},
) =>
  request<Saved>('PUT', `/api/brain/notes/${enc(path)}`, {
    body,
    frontmatter,
    base_hash: baseHash,
    session: options.session ?? false,
    restored_from: options.restoredFrom ?? null,
    create: options.create ?? false,
  });

export interface HistoryEntry {
  sha: string;
  date: string;
  author: string;
  message: string;
}

export const noteHistory = (path: string, limit = 50) =>
  request<HistoryEntry[]>('GET', `/api/brain/history?path=${encodeURIComponent(path)}&limit=${limit}`);
export const noteVersion = (path: string, sha: string) =>
  request<Note>('GET', `/api/brain/history/version?path=${encodeURIComponent(path)}&sha=${encodeURIComponent(sha)}`);

// ------------------------------------------------------------------ Task and Dataview (C7)
export interface TaskChange {
  path: string;
  line: number;
  raw: string;
  checked: boolean;
  commit: string | null;
}

export const checkTask = (path: string, line: number, checked: boolean, expect: string) =>
  request<TaskChange>('POST', '/api/brain/tasks/check', { path, line, checked, expect });

export const addTask = (text: string, due: string) =>
  request<{ path: string; raw: string; commit: string | null }>('POST', '/api/brain/tasks/add', { text, due });

interface IndexCache {
  etag: string;
  files: IndexNote[];
  at: number;
}

const INDEX_FRESH_MS = 15000;
const indexCache = new Map<string, IndexCache>();
const indexListeners = new Set<() => void>();

/** Ask every dataview block on the page to read the index again (after a tick or "+ Việc"). */
export function invalidateIndex(): void {
  for (const entry of indexCache.values()) entry.at = 0;
  for (const listener of indexListeners) listener();
}

export function onIndexChange(listener: () => void): () => void {
  indexListeners.add(listener);
  return () => indexListeners.delete(listener);
}

/** The notes index for dataview blocks, kept 15 s in the page and revalidated with an ETag. */
export async function mdIndex(folders: string[]): Promise<IndexNote[]> {
  const key = [...folders].sort().join('\n');
  const cached = indexCache.get(key);
  if (cached && Date.now() - cached.at < INDEX_FRESH_MS) return cached.files;
  const query = folders.map((f) => `path=${encodeURIComponent(f)}`).join('&');
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (cached) headers['If-None-Match'] = cached.etag;
  const res = await fetch(brainPath(`/api/brain/mdindex${query ? `?${query}` : ''}`), { credentials: 'same-origin', headers });
  if (res.status === 304 && cached) {
    cached.at = Date.now();
    return cached.files;
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = (await res.json()) as { files: IndexNote[]; etag: string };
  indexCache.set(key, { etag: body.etag, files: body.files, at: Date.now() });
  return body.files;
}
